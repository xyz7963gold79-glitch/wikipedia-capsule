# -*- coding: utf-8 -*-
"""
Vault（保管庫）: クウタルライブラリの中心API。

1つの置き場所（base_dir）の中に、索引層（マニフェスト）と複数の
ノード（カプセルの置き場所）を管理し、put / get / verify / prove /
list / delete を提供する。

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

v0.2 の追加:
  - put_stream / get_stream: データを少しずつ流す逐次（ストリーミング）
    の格納・取り出し。メモリに載るのは最大で1カプセル分（64ブロック）
    までで、データ全体は載せない。put_file は内部で逐次形を使う。
  - delete: マニフェストと全複製を整合を保って消す。同じ名前での
    再格納では、置き換えた古いカプセルを自動で片づける。
  - collect_garbage: どのマニフェストからも参照されていない
    カプセル（置き残し）を掃除する。
  - Vault.with_key_file: パスフレーズで包んだ鍵ファイルから開く定型。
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
_FILE_CHUNK = 1 << 20    # put_file がファイルを読む単位（1MiB）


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

    @classmethod
    def with_key_file(cls, base_dir: str, key_file: str, passphrase,
                      **kw):
        """パスフレーズで包んだ鍵ファイル（crypto.save_key_file で作成）
        から鍵を取り出して Vault を開く定型。"""
        key = crypto_mod.load_key_file(key_file, passphrase)
        return cls(base_dir, key=key, **kw)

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

    def _try_load_manifest(self, name: str):
        try:
            return self._load_manifest(name)
        except NotFoundError:
            return None

    # ---------- 格納 ----------
    def _prepare_block(self, block: bytes):
        """元ブロック -> (格納バイト列, フラグ)。圧縮 -> 暗号化の順。"""
        flags = 0
        stored = block
        if self.compress:
            stored, did = codec.compress_block(block)
            if did:
                flags |= codec.FLAG_COMPRESSED
        if self.key is not None:
            stored = crypto_mod.encrypt_block(self.key, stored)
            flags |= codec.FLAG_ENCRYPTED
        return stored, flags

    def _place_capsule(self, pending) -> dict:
        """pending（(格納バイト列, フラグ) の並び、最大64）を1カプセルに
        束ねて複製つきで置き、マニフェスト用の目次要素を返す。"""
        cid = uuid.uuid4().bytes
        blob = capsule_mod.build_capsule(cid, list(pending))
        cid_hex = cid.hex()
        node_ids = []
        for ix in placement(cid, len(self.nodes), self.replication):
            self.nodes[ix].put(cid_hex, blob)
            node_ids.append(self.nodes[ix].node_id)
        _, _, root, _, _ = capsule_mod.verify_capsule(blob)
        return {
            "capsule_id": cid_hex,
            "merkle_root": root.hex(),
            "stored_bytes": len(blob),
            "nodes": node_ids,
        }

    def _store(self, name: str, raw_blocks, source: str, totals: dict):
        """格納の中心。raw_blocks は元ブロックの反復子。

        totals は生産側が反復の終わりまでに {"size", "sha256"} を
        埋める辞書。メモリに載るのは現在のカプセルの分（最大64
        ブロック）だけで、データ全体は載せない。
        """
        stored_payload = 0
        cap_entries = []
        pending = []
        for block in raw_blocks:
            stored, flags = self._prepare_block(block)
            pending.append((stored, flags))
            stored_payload += len(stored)
            if len(pending) >= BLOCKS_PER_CAPSULE:
                cap_entries.append(self._place_capsule(pending))
                pending = []
        if pending:
            cap_entries.append(self._place_capsule(pending))
        grand = hashlib.sha256(
            b"".join(bytes.fromhex(c["merkle_root"]) for c in cap_entries)
        ).hexdigest()
        old = self._try_load_manifest(name)
        m = {
            "format": "kuutaru-manifest/1",
            "name": name,
            "size": totals["size"],
            "sha256": totals["sha256"],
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
        if old is not None:
            # 再格納で置き換えた古いカプセルは、新しい目次に無い物だけ
            # 片づける（マニフェスト差し替え後に行うので、途中で止まって
            # も索引と実体の不整合は「残る」側に倒れる）。
            keep = {c["capsule_id"] for c in cap_entries}
            self._remove_capsules(old, keep_ids=keep)
        return {
            "name": name,
            "size": m["size"],
            "sha256": m["sha256"],
            "stored_payload_bytes": stored_payload,
            "capsules": len(cap_entries),
            "grand_total": grand,
        }

    def put(self, name: str, data: bytes, source: str = "") -> dict:
        """データを格納し、受領書（マニフェストの要約）を返す。"""
        data = bytes(data)
        totals = {"size": len(data),
                  "sha256": hashlib.sha256(data).hexdigest()}
        return self._store(name, codec.iter_blocks(data), source, totals)

    def put_stream(self, name: str, chunks, source: str = "") -> dict:
        """バイト列の反復子（chunks）から逐次に格納する。

        chunks の各要素は任意の大きさのバイト列でよい。内部で
        64KiBブロックへ組み直しながら処理するため、データ全体を
        メモリに載せない。受領書は put と同じ形。
        """
        totals = {}
        h = hashlib.sha256()
        state = {"size": 0}

        def raw_blocks():
            buf = bytearray()
            for chunk in chunks:
                chunk = bytes(chunk)
                if not chunk:
                    continue
                h.update(chunk)
                state["size"] += len(chunk)
                buf.extend(chunk)
                while len(buf) >= codec.BLOCK_BYTES:
                    yield bytes(buf[:codec.BLOCK_BYTES])
                    del buf[:codec.BLOCK_BYTES]
            if buf:
                yield bytes(buf)
            totals["size"] = state["size"]
            totals["sha256"] = h.hexdigest()

        return self._store(name, raw_blocks(), source, totals)

    def put_file(self, name: str, path: str, source: str = "") -> dict:
        """ファイルから逐次に格納する（ファイル全体は読み込まない）。"""
        def chunks():
            with open(path, "rb") as f:
                while True:
                    c = f.read(_FILE_CHUNK)
                    if not c:
                        break
                    yield c
        return self.put_stream(name, chunks(),
                               source=source or f"local-file:{path}")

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

    def _check_key_for(self, m: dict):
        if "encryption" in m:
            if self.key is None:
                raise IntegrityError(
                    "このデータは暗号化されています（復号の鍵が必要です）")
            want = (m.get("encryption") or {}).get("key_hint")
            if want and want != self._key_hint:
                raise IntegrityError("復号の鍵が、格納時に使った鍵と合いません")

    def _decode_block(self, stored: bytes, flags: int) -> bytes:
        b = stored
        if flags & codec.FLAG_ENCRYPTED:
            b = crypto_mod.decrypt_block(self.key, b)
        if flags & codec.FLAG_COMPRESSED:
            b = codec.decompress_block(b)
        return b

    def get(self, name: str):
        """(data, report) を返す。report は証明つき取り出しの記録。"""
        m = self._load_manifest(name)
        self._check_key_for(m)
        parts = []
        cap_reports = []
        for entry in m["capsules"]:
            blob, nid, tried = self._fetch_capsule(entry)
            if blob is None:
                raise IntegrityError(
                    f"capsule {entry['capsule_id']} unrecoverable: {tried}")
            _, blocks, _ = capsule_mod.parse_capsule(blob)
            for stored, flags, _digest in blocks:
                parts.append(self._decode_block(stored, flags))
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

    def get_stream(self, name: str):
        """取り出しの逐次形。復元したブロックを順に返す反復子。

        全体をメモリに載せない。照合は流しながら行い、最後のブロック
        を返し終えた時点で全体の SHA-256 を照合する（合わなければ
        IntegrityError）。例外は反復の途中で起きうる。
        """
        m = self._load_manifest(name)
        self._check_key_for(m)
        h = hashlib.sha256()
        total = 0
        for entry in m["capsules"]:
            blob, _nid, tried = self._fetch_capsule(entry)
            if blob is None:
                raise IntegrityError(
                    f"capsule {entry['capsule_id']} unrecoverable: {tried}")
            _, blocks, _ = capsule_mod.parse_capsule(blob)
            for stored, flags, _digest in blocks:
                b = self._decode_block(stored, flags)
                h.update(b)
                total += len(b)
                yield b
        if total != m["size"] or h.hexdigest() != m["sha256"]:
            raise IntegrityError("whole-data digest mismatch after reassembly")

    def get_data(self, name: str) -> bytes:
        data, _ = self.get(name)
        return data

    def get_text(self, name: str) -> str:
        return self.get_data(name).decode("utf-8")

    # ---------- 削除と掃除 ----------
    def _remove_capsules(self, m: dict, keep_ids=None):
        """マニフェスト m が指すカプセルの複製をノードから消す。
        keep_ids に含まれるカプセルは消さない。
        戻り値: (消した複製数, 元々無かった・届かなかった複製数)。"""
        by_id = {n.node_id: n for n in self.nodes}
        removed = 0
        missing = 0
        for entry in m["capsules"]:
            if keep_ids and entry["capsule_id"] in keep_ids:
                continue
            for nid in entry["nodes"]:
                node = by_id.get(nid)
                if node is None or not hasattr(node, "delete"):
                    missing += 1
                    continue
                if node.delete(entry["capsule_id"]):
                    removed += 1
                else:
                    missing += 1
        return removed, missing

    def delete(self, name: str) -> dict:
        """名前のデータを消す（マニフェストと全カプセルの全複製）。

        戻り値 = {name, capsules, replicas_removed, replicas_missing}。
        replicas_missing は、元々無かった・ノードに届かなかった複製の
        数（不整合ではなく報告として残す）。名前が無ければ
        NotFoundError。
        """
        m = self._load_manifest(name)
        removed, missing = self._remove_capsules(m)
        os.remove(self._manifest_path(name))
        return {
            "name": name,
            "capsules": len(m["capsules"]),
            "replicas_removed": removed,
            "replicas_missing": missing,
        }

    def collect_garbage(self) -> dict:
        """どのマニフェストからも参照されていないカプセル（置き残し）
        をノードから掃除する。list_ids を持たないノードは対象外として
        数える。戻り値 = {removed, capsule_ids, nodes_skipped}。"""
        referenced = set()
        for fn in sorted(os.listdir(self.index_dir)):
            if fn.endswith(".json"):
                with open(os.path.join(self.index_dir, fn),
                          encoding="utf-8") as f:
                    m = json.load(f)
                for c in m["capsules"]:
                    referenced.add(c["capsule_id"])
        removed = []
        skipped = 0
        for node in self.nodes:
            if not hasattr(node, "list_ids"):
                skipped += 1
                continue
            for cid in node.list_ids():
                if cid not in referenced and node.delete(cid):
                    removed.append(cid)
        return {
            "removed": len(set(removed)),
            "capsule_ids": sorted(set(removed)),
            "nodes_skipped": skipped,
        }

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
