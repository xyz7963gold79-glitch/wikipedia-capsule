# -*- coding: utf-8 -*-
"""
クウタル・メガクラウド（本体）

層0（索引層）= マニフェストを管理し、put / get / verify / prove を提供する。

マニフェスト（JSON、索引ノードに相当する場所に置く）:
  {
    "format": "kuutaru-megacloud-manifest/1",
    "name": ..., "size": ..., "sha256": ...(元データ全体),
    "source": ...(出典の文字列。put の時に記録する),
    "created_at": ...(ISO時刻),
    "symbols_per_block": ..., "blocks_per_capsule": ...,
    "grand_total": ...(総合トラック: 全カプセルの Merkleルートの連結の SHA-256),
    "capsules": [
       {"capsule_id": hex, "merkle_root": hex, "stored_bytes": int,
        "nodes": [node_id, ...]}, ...
    ]
  }

取り出し（get）は複製を順に試し、カプセルごとに照合してから組み立てる。
壊れた複製は飛ばし、健全な複製を使う。全ての複製が壊れていれば失敗を正直に返す。
"""
import hashlib
import json
import os
import time
import uuid

from . import capsule as capsule_mod
from . import crypto as crypto_mod
from .codec import iter_blocks, SYMBOLS_PER_BLOCK
from .store import DirNode, make_node, placement

BLOCKS_PER_CAPSULE = 64  # 64ブロック × 64KiB = カプセルあたり最大 4MiB

class MegaCloudError(Exception):
    pass

class MegaCloud:
    def __init__(self, base_dir: str, n_nodes: int = 4, replication: int = 2,
                 node_specs=None, encryption_key: bytes = None,
                 authorizer=None):
        # 暗号化（v0.4.0）: 鍵が渡された場合、put でブロックを暗号化して
        # から置き、get で復号する。鍵の値はここでは保持するだけで、
        # ディスクへは書かない（マニフェストには照合用の控えだけ）。
        self.encryption_key = None
        self._key_hint = None
        if encryption_key is not None:
            self.encryption_key = crypto_mod.validate_key(encryption_key)
            self._key_hint = crypto_mod.key_hint(self.encryption_key)
        # 認証（v0.4.0）: authorizer は authorize(操作名) を持ち、拒否する
        # 時に MegaCloudError を投げる物（auth.PresentedKey 等）。
        # None の時は認証なし（従来どおり）。
        self.authorizer = authorizer
        self.base_dir = base_dir
        self.index_dir = os.path.join(base_dir, "index")
        os.makedirs(self.index_dir, exist_ok=True)
        self.nodes = []
        for i in range(n_nodes):
            nid = f"node-{i:02d}"
            self.nodes.append(DirNode(nid, os.path.join(base_dir, "nodes", nid)))
        # 外部ノード（v0.3.0で追加）: "dir:/path" や "s3://bucket/prefix"。
        # マニフェストにはノードIDが記録されるため、取り出し・照合の際は
        # 格納時と同じノード構成で開く必要がある（手順書に明記）。
        for j, spec in enumerate(node_specs or []):
            self.nodes.append(make_node(spec, j))
        self.replication = replication

    # ---------- マニフェスト ----------
    def _manifest_path(self, name: str) -> str:
        safe = hashlib.sha256(name.encode()).hexdigest()[:16]
        return os.path.join(self.index_dir, safe + ".json")

    def _save_manifest(self, m: dict):
        tmp = self._manifest_path(m["name"]) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self._manifest_path(m["name"]))

    def _load_manifest(self, name: str) -> dict:
        p = self._manifest_path(name)
        if not os.path.exists(p):
            raise MegaCloudError(f"not found: {name}")
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    # ---------- 演算リソース（多連装メガモジュール） ----------
    def attach_compute(self, **kw):
        """このクラウドのノード群へ演算エンジンを多連装で搭載し、
        ComputeFleet を返す。エンジン側は jutai_engine の serve モードを
        そのまま使う（compute.py が窓口）。"""
        from .compute import ComputeFleet
        return ComputeFleet(cloud=self, **kw)

    def _authorize(self, op: str):
        if self.authorizer is not None:
            self.authorizer.authorize(op)

    def list_objects(self):
        self._authorize("list")
        out = []
        for fn in sorted(os.listdir(self.index_dir)):
            if fn.endswith(".json"):
                with open(os.path.join(self.index_dir, fn), encoding="utf-8") as f:
                    m = json.load(f)
                out.append({"name": m["name"], "size": m["size"],
                            "capsules": len(m["capsules"]),
                            "sha256": m["sha256"]})
        return out

    # ---------- 格納 ----------
    def put(self, name: str, data: bytes, source: str = "") -> dict:
        self._authorize("put")
        file_sha = hashlib.sha256(data).hexdigest()
        blocks = list(iter_blocks(data, SYMBOLS_PER_BLOCK))
        if self.encryption_key is not None:
            # 置く前にブロックごと暗号化する。総和トークンと Merkle
            # ルートは暗号文に対して計算される（照合は鍵なしで可能）。
            blocks = [crypto_mod.encrypt_block(self.encryption_key, b)
                      for b in blocks]
        cap_entries = []
        for j in range(0, len(blocks), BLOCKS_PER_CAPSULE):
            chunk = blocks[j:j + BLOCKS_PER_CAPSULE]
            cid = uuid.uuid4().bytes
            blob = capsule_mod.build_capsule(cid, chunk)
            cid_hex = cid.hex()
            idxs = placement(cid, len(self.nodes), self.replication)
            node_ids = []
            for ix in idxs:
                self.nodes[ix].put(cid_hex, blob)
                node_ids.append(self.nodes[ix].node_id)
            _, _, root, _, _ = capsule_mod.verify_capsule(blob)
            cap_entries.append({
                "capsule_id": cid_hex,
                "merkle_root": root.hex(),
                "stored_bytes": len(blob),
                "nodes": node_ids,
            })
        grand = hashlib.sha256(
            b"".join(bytes.fromhex(c["merkle_root"]) for c in cap_entries)
        ).hexdigest()
        m = {
            "format": "kuutaru-megacloud-manifest/1",
            "name": name,
            "size": len(data),
            "sha256": file_sha,
            "source": source,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "symbols_per_block": SYMBOLS_PER_BLOCK,
            "blocks_per_capsule": BLOCKS_PER_CAPSULE,
            "grand_total": grand,
            "capsules": cap_entries,
        }
        if self.encryption_key is not None:
            m["encryption"] = {
                "algorithm": crypto_mod.ALGORITHM,
                "scope": "block",
                "key_hint": self._key_hint,
            }
        self._save_manifest(m)
        return m

    def put_file(self, name: str, path: str, source: str = "") -> dict:
        with open(path, "rb") as f:
            data = f.read()
        return self.put(name, data, source=source or f"local-file:{path}")

    # ---------- 取り出し ----------
    def _fetch_capsule(self, entry: dict):
        """健全な複製を探して (blob, node_id, tried) を返す。無ければ (None, None, tried)。"""
        tried = []
        by_id = {n.node_id: n for n in self.nodes}
        for nid in entry["nodes"]:
            node = by_id.get(nid)
            if node is None:
                continue
            blob = node.get(entry["capsule_id"])
            if blob is None:
                tried.append({"node": nid, "result": "missing"})
                continue
            ok, _, root, _, bad = capsule_mod.verify_capsule(blob)
            if ok and root.hex() == entry["merkle_root"]:
                tried.append({"node": nid, "result": "ok"})
                return blob, nid, tried
            tried.append({"node": nid, "result": f"corrupt (bad block: {bad})"})
        return None, None, tried

    def get(self, name: str):
        """(data, report) を返す。report は証明つき取り出しの記録。"""
        self._authorize("get")
        m = self._load_manifest(name)
        encrypted = "encryption" in m
        if encrypted:
            if self.encryption_key is None:
                raise MegaCloudError(
                    "このデータは暗号化されています"
                    "（復号の鍵が必要です。--enc-key-file か環境変数 "
                    "KUUTARU_MEGACLOUD_ENC_KEY で渡してください）")
            want = (m.get("encryption") or {}).get("key_hint")
            if want and want != self._key_hint:
                raise MegaCloudError(
                    "復号の鍵が、格納時に使った鍵と合いません")
        parts = []
        cap_reports = []
        for entry in m["capsules"]:
            blob, nid, tried = self._fetch_capsule(entry)
            if blob is None:
                raise MegaCloudError(
                    f"capsule {entry['capsule_id']} unrecoverable: {tried}")
            _, blocks, _ = capsule_mod.parse_capsule(blob)
            for bdata, _token in blocks:
                if encrypted:
                    try:
                        bdata = crypto_mod.decrypt_block(
                            self.encryption_key, bdata)
                    except crypto_mod.CryptoError as e:
                        raise MegaCloudError(str(e)) from e
                parts.append(bdata)
            cap_reports.append({"capsule_id": entry["capsule_id"],
                                "served_by": nid, "tried": tried})
        data = b"".join(parts)[: m["size"]]
        digest = hashlib.sha256(data).hexdigest()
        if digest != m["sha256"]:
            raise MegaCloudError("whole-file digest mismatch after reassembly")
        report = {
            "name": name,
            "size": m["size"],
            "sha256": digest,
            "verified": True,
            "capsules": cap_reports,
        }
        return data, report

    # ---------- 照合と証明 ----------
    def verify(self, name: str) -> dict:
        """全カプセルの全複製を照合し、結果を返す（データは組み立てない）。
        暗号化されたデータでも、照合は暗号文に対して行うため鍵は要らない。"""
        self._authorize("verify")
        return self._verify_impl(name)

    def _verify_impl(self, name: str) -> dict:
        m = self._load_manifest(name)
        by_id = {n.node_id: n for n in self.nodes}
        results = []
        all_ok = True
        for entry in m["capsules"]:
            per_node = []
            for nid in entry["nodes"]:
                node = by_id.get(nid)
                blob = node.get(entry["capsule_id"]) if node else None
                if blob is None:
                    per_node.append({"node": nid, "result": "missing"})
                    all_ok = False
                    continue
                ok, _, root, nb, bad = capsule_mod.verify_capsule(blob)
                good = ok and root.hex() == entry["merkle_root"]
                per_node.append({"node": nid,
                                 "result": "ok" if good else f"corrupt (bad block: {bad})"})
                all_ok &= good
            results.append({"capsule_id": entry["capsule_id"], "replicas": per_node})
        grand = hashlib.sha256(
            b"".join(bytes.fromhex(c["merkle_root"]) for c in m["capsules"])
        ).hexdigest()
        return {
            "name": name,
            "size": m["size"],
            "sha256": m["sha256"],
            "grand_total_ok": grand == m["grand_total"],
            "all_replicas_ok": all_ok,
            "capsules": results,
        }

    def prove(self, name: str) -> dict:
        """証明書（JSON化できる辞書）。出典と証明を1枚にまとめたもの。
        この証明書とマニフェストがあれば、第三者が verify で同じ照合を再現できる。"""
        self._authorize("prove")
        m = self._load_manifest(name)
        v = self._verify_impl(name)
        cert = {
            "certificate": "kuutaru-megacloud-proof/1",
            "name": m["name"],
            "source": m["source"],
            "created_at": m["created_at"],
            "size": m["size"],
            "sha256": m["sha256"],
            "grand_total": m["grand_total"],
            "capsule_count": len(m["capsules"]),
            "capsules": [
                {"capsule_id": c["capsule_id"], "merkle_root": c["merkle_root"],
                 "nodes": c["nodes"]}
                for c in m["capsules"]
            ],
            "verification": {
                "grand_total_ok": v["grand_total_ok"],
                "all_replicas_ok": v["all_replicas_ok"],
                "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            },
        }
        if "encryption" in m:
            # 暗号化されている事と方式だけを証明書にも出す（鍵の控えは出さない）。
            cert["encryption"] = {
                "algorithm": m["encryption"].get("algorithm"),
                "scope": m["encryption"].get("scope"),
            }
        return cert
