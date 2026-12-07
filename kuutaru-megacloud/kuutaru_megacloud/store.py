# -*- coding: utf-8 -*-
"""
分散配置層（ノード）

「ノード」はデータの置き場所1つを表す。ノードの差し替えができるよう、
置く・取る・有無だけの小さな interface にしてある。

ノードの種類:
  - DirNode: ローカルディレクトリ（従来どおり）。
  - S3Node（v0.3.0で追加）: S3互換ストレージ（AWS S3 / MinIO 等）への
    接続口。標準ライブラリだけで AWS Signature Version 4 の署名を行い、
    HTTP でオブジェクトを出し入れする。認証情報は環境変数からのみ読み、
    コードや設定ファイルには書かない。実在のクラウドでの実走確認は
    未実施（テストはローカルの疑似S3サーバで実施）。

配置の方針:
  カプセル i の主ノード = sha256(capsule_id) をノード数で割った余り。
  複製は続く (replication - 1) 個のノードへ環状に置く。
"""
import hashlib
import hmac
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone


class StoreError(Exception):
    """ノードへの出し入れの失敗（接続・認証・応答の異常）。"""

class DirNode:
    def __init__(self, node_id: str, root: str):
        self.node_id = node_id
        self.root = root
        os.makedirs(os.path.join(root, "capsules"), exist_ok=True)

    def _path(self, capsule_id_hex: str) -> str:
        return os.path.join(self.root, "capsules", capsule_id_hex + ".kcap")

    def put(self, capsule_id_hex: str, blob: bytes):
        tmp = self._path(capsule_id_hex) + ".tmp"
        with open(tmp, "wb") as f:
            f.write(blob)
        os.replace(tmp, self._path(capsule_id_hex))

    def get(self, capsule_id_hex: str):
        p = self._path(capsule_id_hex)
        if not os.path.exists(p):
            return None
        with open(p, "rb") as f:
            return f.read()

    def has(self, capsule_id_hex: str) -> bool:
        return os.path.exists(self._path(capsule_id_hex))

def placement(capsule_id: bytes, n_nodes: int, replication: int):
    """カプセルを置くノード番号のリスト（主ノード先頭）。"""
    if n_nodes <= 0:
        raise ValueError("no nodes")
    r = max(1, min(replication, n_nodes))
    start = int.from_bytes(hashlib.sha256(capsule_id).digest()[:8], "big") % n_nodes
    return [(start + k) % n_nodes for k in range(r)]


class S3Node:
    """S3互換ストレージをノードとして使う接続口（v0.3.0で追加）。

    認証情報は環境変数 KUUTARU_S3_ACCESS_KEY_ID /
    KUUTARU_S3_SECRET_ACCESS_KEY からのみ読む（引数で渡す事もできるが、
    値その物をコード・設定ファイル・台帳に書かない運用が前提）。
    接続先は KUUTARU_S3_ENDPOINT（例: MinIO の http://host:9000）が
    あればパス形式、無ければ AWS S3 のバーチャルホスト形式を使う。
    地域は KUUTARU_S3_REGION（既定 us-east-1）。
    """

    def __init__(self, node_id: str, bucket: str, prefix: str = "",
                 endpoint: str = None, region: str = None,
                 access_key_id: str = None, secret_access_key: str = None):
        self.node_id = node_id
        self.bucket = bucket
        self.prefix = prefix.strip("/")
        self.endpoint = (endpoint
                         or os.environ.get("KUUTARU_S3_ENDPOINT") or None)
        self.region = (region or os.environ.get("KUUTARU_S3_REGION")
                       or "us-east-1")
        self.access_key_id = (access_key_id
                              or os.environ.get("KUUTARU_S3_ACCESS_KEY_ID"))
        self.secret_access_key = (
            secret_access_key
            or os.environ.get("KUUTARU_S3_SECRET_ACCESS_KEY"))
        if not self.access_key_id or not self.secret_access_key:
            raise StoreError(
                "S3Node: 認証情報がありません（環境変数 "
                "KUUTARU_S3_ACCESS_KEY_ID / KUUTARU_S3_SECRET_ACCESS_KEY "
                "で渡してください）")

    def _object_key(self, capsule_id_hex: str) -> str:
        base = f"capsules/{capsule_id_hex}.kcap"
        return f"{self.prefix}/{base}" if self.prefix else base

    def _url(self, key: str) -> str:
        if self.endpoint:
            return f"{self.endpoint.rstrip('/')}/{self.bucket}/{key}"
        return (f"https://{self.bucket}.s3.{self.region}.amazonaws.com/"
                f"{key}")

    def _sign(self, method: str, url: str, body: bytes, amz_date: str,
              datestamp: str, payload_hash: str) -> str:
        """AWS Signature Version 4 の Authorization ヘッダを作る。"""
        from urllib.parse import urlparse
        host = urlparse(url).netloc
        canonical_uri = urlparse(url).path
        canonical_headers = (f"host:{host}\n"
                             f"x-amz-content-sha256:{payload_hash}\n"
                             f"x-amz-date:{amz_date}\n")
        signed_headers = "host;x-amz-content-sha256;x-amz-date"
        canonical_request = "\n".join(
            [method, canonical_uri, "", canonical_headers, signed_headers,
             payload_hash])
        scope = f"{datestamp}/{self.region}/s3/aws4_request"
        string_to_sign = "\n".join(
            ["AWS4-HMAC-SHA256", amz_date, scope,
             hashlib.sha256(canonical_request.encode()).hexdigest()])

        def _hmac(key, msg):
            return hmac.new(key, msg.encode(), hashlib.sha256).digest()

        k_date = _hmac(("AWS4" + self.secret_access_key).encode(), datestamp)
        k_region = _hmac(k_date, self.region)
        k_service = _hmac(k_region, "s3")
        k_signing = _hmac(k_service, "aws4_request")
        signature = hmac.new(k_signing, string_to_sign.encode(),
                             hashlib.sha256).hexdigest()
        return (f"AWS4-HMAC-SHA256 "
                f"Credential={self.access_key_id}/{scope}, "
                f"SignedHeaders={signed_headers}, Signature={signature}")

    def _request(self, method: str, capsule_id_hex: str, body: bytes = None):
        key = self._object_key(capsule_id_hex)
        url = self._url(key)
        payload = body if body is not None else b""
        payload_hash = hashlib.sha256(payload).hexdigest()
        now = datetime.now(timezone.utc)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        datestamp = now.strftime("%Y%m%d")
        headers = {
            "X-Amz-Date": amz_date,
            "X-Amz-Content-Sha256": payload_hash,
            "Authorization": self._sign(method, url, payload, amz_date,
                                        datestamp, payload_hash),
        }
        req = urllib.request.Request(url, data=body, method=method,
                                     headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()
        except Exception as e:
            raise StoreError(f"S3Node {method} failed: {e}") from e

    def put(self, capsule_id_hex: str, blob: bytes):
        st, body = self._request("PUT", capsule_id_hex, body=blob)
        if st not in (200, 201):
            raise StoreError(
                f"S3Node PUT failed: HTTP {st}: {body[:200]!r}")

    def get(self, capsule_id_hex: str):
        st, body = self._request("GET", capsule_id_hex)
        if st == 404:
            return None
        if st != 200:
            raise StoreError(
                f"S3Node GET failed: HTTP {st}: {body[:200]!r}")
        return body

    def has(self, capsule_id_hex: str) -> bool:
        st, _ = self._request("HEAD", capsule_id_hex)
        return st == 200


def make_node(spec: str, idx: int):
    """ノード指定の文字列からノードを作る。

    形式: "dir:/置き場所のパス" または "s3://バケット名[/プレフィックス]"。
    """
    if spec.startswith("dir:"):
        return DirNode(f"ext-dir-{idx}", spec[4:])
    if spec.startswith("s3://"):
        rest = spec[5:]
        bucket, _, prefix = rest.partition("/")
        if not bucket:
            raise ValueError(f"bad s3 node spec: {spec}")
        return S3Node(f"ext-s3-{idx}", bucket, prefix=prefix)
    raise ValueError(f"unknown node spec: {spec}（dir: か s3:// で指定）")
