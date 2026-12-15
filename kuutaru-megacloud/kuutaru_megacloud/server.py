# -*- coding: utf-8 -*-
"""
HTTP 受け口（v0.4.0で追加）

他の仕組み（将来のブルーウィング8のサーバー等）から、CLI を介さずに
クウタル・メガクラウドを使えるようにする HTTP の受け口。
標準ライブラリの http.server だけで作る。

経路:
  GET  /health                     疎通確認（認証なし）
  GET  /v1/objects                 一覧（JSON）
  PUT  /v1/objects/<名前>          格納（本文が生データ。?source=出典）
  GET  /v1/objects/<名前>          取り出し（生データ。応答ヘッダ
                                   X-Kuutaru-Sha256 に全体の要約）
  GET  /v1/objects/<名前>/verify   照合結果（JSON）
  GET  /v1/objects/<名前>/prove    証明書（JSON）

認証:
  - 仮キーの台帳（<base>/vkeys.json）がある場合: ヘッダ
    X-Virtual-Key で仮キーを提示する。照合は操作ごとに行い、
    無効化は次のリクエストから即時に効く（auth.py）。
  - 台帳が無く、従来の access.key が設定されている場合:
    ヘッダ X-Access-Key（または X-Virtual-Key）で照合する。
  - どちらも無い場合: 認証なし。既定の待ち受けは 127.0.0.1 のみで、
    外部へ開く使い方は想定しない（この受け口は「作って、この環境で
    試験する」までの範囲。本番サービスへの組み込みはしていない）。

暗号化:
  サーバを起動する側が暗号化の鍵を持っていれば（CLI の serve が
  環境変数／鍵ファイルから渡す）、格納は暗号化され、取り出しは
  復号されて返る。鍵の値はサーバ側でもディスクに残さない。
"""
import hmac
import json
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .megacloud import MegaCloudError

MAX_BODY = 512 * 1024 * 1024  # 受け付ける格納データの上限（512MiB）


class _Service:
    """受け口の実体。MegaCloud 本体と認証の材料を持つ。

    MegaCloud 本体には authorizer を付けない（二重に数えないため）。
    認証はリクエストごとにここで行う。
    """

    def __init__(self, cloud, key_store=None, static_key=None):
        self.cloud = cloud
        self.key_store = key_store
        self.static_key = static_key

    def authorize(self, plain_vkey, access_key, op):
        """通れば None、拒否なら (HTTP状態, 理由コード) を返す。"""
        if self.key_store is not None:
            ok, code = self.key_store.check(plain_vkey or "", op)
            if not ok:
                return (401 if code == "unknown_key" else 403), code
            # 使った回数を数える（台帳へ記録される）
            self.key_store.authorize(plain_vkey, op)
            return None
        if self.static_key:
            given = access_key or plain_vkey or ""
            if not given:
                return 401, "key_required"
            if not hmac.compare_digest(given.strip(), self.static_key):
                return 401, "key_mismatch"
            return None
        return None


def make_handler(service: _Service):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        # ---------- 応答の補助 ----------
        def _send_json(self, status, obj):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _fail(self, status, code, message):
            self._send_json(status, {"ok": False,
                                     "error": {"code": code,
                                               "message": message}})

        def _auth(self, op):
            denied = service.authorize(
                self.headers.get("X-Virtual-Key"),
                self.headers.get("X-Access-Key"), op)
            if denied is not None:
                status, code = denied
                self._fail(status, code, f"認証に失敗しました: {code}")
                return False
            return True

        def _route(self):
            """(名前, 末尾の動作) を返す。対象外なら (None, None)。"""
            parsed = urllib.parse.urlparse(self.path)
            parts = [urllib.parse.unquote(p)
                     for p in parsed.path.split("/") if p != ""]
            if len(parts) < 2 or parts[0] != "v1" or parts[1] != "objects":
                return None, None, parsed
            if len(parts) == 2:
                return "", None, parsed  # 一覧
            if len(parts) == 3:
                return parts[2], None, parsed
            if len(parts) == 4 and parts[3] in ("verify", "prove"):
                return parts[2], parts[3], parsed
            return None, None, parsed

        # ---------- GET ----------
        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path.rstrip("/") in ("/health", ""):
                self._send_json(200, {"ok": True,
                                      "service": "kuutaru-megacloud",
                                      "version": _version()})
                return
            name, action, _ = self._route()
            if name is None:
                self._fail(404, "not_found", "ない経路です")
                return
            try:
                if name == "" and action is None:
                    if not self._auth("list"):
                        return
                    self._send_json(200, {"ok": True,
                                          "objects": service.cloud.list_objects()})
                elif action == "verify":
                    if not self._auth("verify"):
                        return
                    self._send_json(200, {"ok": True,
                                          "result": service.cloud.verify(name)})
                elif action == "prove":
                    if not self._auth("prove"):
                        return
                    self._send_json(200, {"ok": True,
                                          "result": service.cloud.prove(name)})
                elif action is None:
                    if not self._auth("get"):
                        return
                    data, report = service.cloud.get(name)
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("X-Kuutaru-Sha256", report["sha256"])
                    self.send_header("X-Kuutaru-Name",
                                     urllib.parse.quote(name, safe=""))
                    self.end_headers()
                    self.wfile.write(data)
                else:
                    self._fail(404, "not_found", "ない経路です")
            except MegaCloudError as e:
                self._fail(404 if "not found" in str(e) else 400,
                           "megacloud_error", str(e))

        # ---------- PUT ----------
        def do_PUT(self):
            name, action, parsed = self._route()
            if name is None or name == "" or action is not None:
                self._fail(404, "not_found", "ない経路です")
                return
            if not self._auth("put"):
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length <= 0 or length > MAX_BODY:
                self._fail(400, "bad_body",
                           "格納するデータの大きさが不正です")
                return
            body = self.rfile.read(length)
            qs = urllib.parse.parse_qs(parsed.query)
            source = (qs.get("source") or [""])[0]
            try:
                m = service.cloud.put(name, body, source=source)
            except MegaCloudError as e:
                self._fail(400, "megacloud_error", str(e))
                return
            self._send_json(200, {"ok": True, "result": {
                "name": m["name"], "size": m["size"], "sha256": m["sha256"],
                "capsules": len(m["capsules"]),
                "grand_total": m["grand_total"],
                "encrypted": "encryption" in m,
            }})

    return Handler


def _version():
    from . import __version__
    return __version__


def make_server(cloud, host="127.0.0.1", port=8792,
                key_store=None, static_key=None):
    service = _Service(cloud, key_store=key_store, static_key=static_key)
    return ThreadingHTTPServer((host, port), make_handler(service))


def serve(cloud, host="127.0.0.1", port=8792, key_store=None,
          static_key=None):
    server = make_server(cloud, host, port, key_store=key_store,
                         static_key=static_key)
    try:
        server.serve_forever()
    finally:
        server.server_close()
