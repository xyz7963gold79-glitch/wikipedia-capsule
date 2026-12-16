# -*- coding: utf-8 -*-
"""
Vault（保管庫）: クウタルライブラリの中心API。

1つの置き場所（base_dir）の中に、索引層（マニフェスト）と複数の
ノード（カプセルの置き場所）を管理し、put / get / verify / prove /
list を提供する。

マニフェスト（JSON）:
  {
    "format": "kuutaru-manifest/1",
    "name": ..., "size": ...(元のバイト数), "sha256": ...(元データ全体),
    "source": ...(出典。put の時に記録する), "created_at": ...,
    "stored_payload_bytes": ...(圧縮・暗号化後のブロック合計。効率の記録),
    "grand_total": ...(全カプセルの Merkleルートの連結の SHA-256),
    "capsules": [{"capsule_id", "merkle_root", "stored_bytes", "nodes"}],
    "encryption": {"algorithm", "scope", "key_hint"}  # 暗号化時のみ
  }

取り出しは複製を順に照合し、健全な複製から組み立てる。全複製が
壊れていれば IntegrityError を正直に投げる。
"""
import hashlib
import json
import os
import time
import uuid

from . import capsule as capsule_mod
from . import codec
from . import crypto as crypto_mod
from .errors import IntegrityError, NotFoundError
from .store import DirNode, placement

BLOCKS_PER_CAPSULE = 64  # 64ブロック × 64KiB = カプセルあたり最大 4MiB


class Vault:
    def __init__(self, base_dir: str, n_nodes: int = 4, replication: int = 2,
                 key: bytes = None, compress: bool = True, nodes=None):
        self.base_dir = base_dir
        self.index_dir = os.path.join(base_dir, "index")
        os.makedirs(self.index_dir, exist_ok=True)
        if nodes is not None:
            self.nodes = list(nodes)
        else:
            self.nodes = [
                DirNode(f"node-{i:02d}", os.path.join(base_dir, "nodes", f"node-{i:02d}"))
                for i in range(n_nodes)
            ]
        self.replication = replication
        self.compress = compress
        self.key = None
        self._key_hint = None
        if key is not None:
            self.key = crypto_mod.validate_key(key)
            self._key_hint = crypto_mod.key_hint(self.key)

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
            raise NotFoundError(f"not found: {name}")
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    # ---------- 格納 ----------
    def put(self, name: str, data: bytes, source: str = "") -> dict:
        """データを格納し、受領書（マニフェストの要約）を返す。"""
        data = bytes(data)
        file_sha = hashlib.sha256(data).hexdigest()
        prepared = []  # (格納バイト列, フラグ)
        stored_payload = 0
        for block in codec.iter_blocks(data):
            flags = 0
            stored = block
            if self.compress:
                stored, did = codec.compress_block(block)
                if did:
                    flags |= codec.FLAG_COMPRESSED
            if self.key is not None:
                stored = crypto_mod.encrypt_block(self.key, stored)
                flags |= codec.FLAG_ENCRYPTED
            prepared.append((stored, flags))
            stored_payload += len(stored)
        cap_entries = []
        for j in range(0, len(prepared), BLOCKS_PER_CAPSULE):
            chunk = prepared[j:j + BLOCKS_PER_CAPSULE]
            cid = uuid.uuid4().bytes
            blob = capsule_mod.build_capsule(cid, chunk)
            cid_hex = cid.hex()
            node_ids = []
            for ix in placement(cid, len(self.nodes), self.replication):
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
            "format": "kuutaru-manifest/1",
            "name": name,
            "size": len(data),
            "sha256": file_sha,
            "source": source,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "block_bytes": codec.BLOCK_BYTES,
            "blocks_per_capsule": BLOCKS_PER_CAPSULE,
            "compress": self.compress,
            "stored_payload_bytes": stored_payload,
            "grand_total": grand,
            "capsules": cap_entries,
        }
        if self.key is not None:
            m["encryption"] = {
                "algorithm": crypto_mod.ALGORITHM,
                "scope": "block",
                "key_hint": self._key_hint,
            }
        self._save_manifest(m)
        return {
            "name": name,
            "size": m["size"],
            "sha256": file_sha,
            "stored_payload_bytes": stored_payload,
            "capsules": len(cap_entries),
            "grand_total": grand,
        }

    def put_file(self, name: str, path: str, source: str = "") -> dict:
        with open(path, "rb") as f:
            data = f.read()
        return self.put(name, data, source=source or f"local-file:{path}")

    def put_text(self, name: str, text: str, source: str = "") -> dict:
        return self.put(name, text.encode("utf-8"), source=source)

    # ---------- 取り出し ----------
    def _fetch_capsule(self, entry: dict):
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
        m = self._load_manifest(name)
        encrypted = "encryption" in m
        if encrypted:
            if self.key is None:
                raise IntegrityError(
                    "このデータは暗号化されています（復号の鍵が必要です）")
            want = (m.get("encryption") or {}).get("key_hint")
            if want and want != self._key_hint:
                raise IntegrityError("復号の鍵が、格納時に使った鍵と合いません")
        parts = []
        cap_reports = []
        for entry in m["capsules"]:
            blob, nid, tried = self._fetch_capsule(entry)
            if blob is None:
                raise IntegrityError(
                    f"capsule {entry['capsule_id']} unrecoverable: {tried}")
            _, blocks, _ = capsule_mod.parse_capsule(blob)
            for stored, flags, _digest in blocks:
                b = stored
                if flags & codec.FLAG_ENCRYPTED:
                    b = crypto_mod.decrypt_block(self.key, b)
                if flags & codec.FLAG_COMPRESSED:
                    b = codec.decompress_block(b)
                parts.append(b)
            cap_reports.append({"capsule_id": entry["capsule_id"],
                                "served_by": nid, "tried": tried})
        data = b"".join(parts)[: m["size"]]
        digest = hashlib.sha256(data).hexdigest()
        if digest != m["sha256"]:
            raise IntegrityError("whole-data digest mismatch after reassembly")
        report = {
            "name": name,
            "size": m["size"],
            "sha256": digest,
            "source": m["source"],
            "verified": True,
            "capsules": cap_reports,
        }
        return data, report

    def get_data(self, name: str) -> bytes:
        data, _ = self.get(name)
        return data

    def get_text(self, name: str) -> str:
        return self.get_data(name).decode("utf-8")

    # ---------- 照合と証明 ----------
    def verify(self, name: str) -> dict:
        """全カプセルの全複製を照合する（データは組み立てない）。
        暗号化されたデータでも照合は格納バイト列に対して行うため鍵は要らない。"""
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
                per_node.append({
                    "node": nid,
                    "result": "ok" if good else f"corrupt (bad block: {bad})",
                })
                all_ok &= good
            results.append({"capsule_id": entry["capsule_id"],
                            "replicas": per_node})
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
        """証明書（JSON化できる辞書）。出典・全体ハッシュ・カプセルごとの
        Merkleルートと置き場所・その時点の照合結果を1枚にまとめたもの。"""
        m = self._load_manifest(name)
        v = self.verify(name)
        cert = {
            "certificate": "kuutaru-proof/1",
            "name": m["name"],
            "source": m["source"],
            "created_at": m["created_at"],
            "size": m["size"],
            "sha256": m["sha256"],
            "grand_total": m["grand_total"],
            "capsule_count": len(m["capsules"]),
            "capsules": [
                {"capsule_id": c["capsule_id"],
                 "merkle_root": c["merkle_root"],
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
            cert["encryption"] = {
                "algorithm": m["encryption"].get("algorithm"),
                "scope": m["encryption"].get("scope"),
            }
        return cert

    def list(self):
        out = []
        for fn in sorted(os.listdir(self.index_dir)):
            if fn.endswith(".json"):
                with open(os.path.join(self.index_dir, fn),
                          encoding="utf-8") as f:
                    m = json.load(f)
                out.append({
                    "name": m["name"],
                    "size": m["size"],
                    "sha256": m["sha256"],
                    "source": m["source"],
                    "capsules": len(m["capsules"]),
                    "stored_payload_bytes": m.get("stored_payload_bytes"),
                })
        return out
