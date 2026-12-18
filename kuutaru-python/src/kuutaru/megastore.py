# -*- coding: utf-8 -*-
"""
MegaStore（大規模格納）: 1TB規模を扱うための、Vault の上の区間層。

設計は docs/1TBストレージ設計.md。考え方の要点:

- 1オブジェクトを「区間（セグメント）」に割り、各区間を1つの
  Vault オブジェクトとして、いずれかのシャード（Vault の組）へ
  逐次に格納する。カプセルの目次は各シャードの Vault の
  マニフェストに任せ、MegaStore のカタログは区間の単位でだけ持つ
  （二重に持たない）。
- 容量はシャードごとに宣言でき、使用量はカタログに記録した
  実測の格納バイト数（stored_physical_bytes）の積み上げで集計する。
  格納の可否は、区間ごとに悪い側の見積もりで事前に判定する。
- 区間は任意で複数のシャードへ複製でき（区間複製）、取り出しは
  置き場所を順に試す。シャードまるごとの喪失は、verify で
  missing と数え、取り出しでは IntegrityError で正直に失敗する。

メモリの線引き: 入力の流れから区間サイズ分を切り分ける読み手は、
元の流れから必要な分だけ引く。メモリに載るのは切り分けの残り
（入力チャンク1つ分まで）と Vault 側の現在のカプセル分
（最大4MiB）だけで、オブジェクト全体も区間全体も載せない。
"""
import hashlib
import json
import os
import time
import uuid

from .errors import IntegrityError, KuutaruError, NotFoundError, QuotaError
from .vault import Vault

DEFAULT_SEGMENT_BYTES = 64 << 20  # 区間の既定の大きさ（64MiB）
_ESTIMATE_MARGIN = 1.10           # 事前判定の見積もり係数（悪い側）
_FILE_CHUNK = 1 << 20             # put_file がファイルを読む単位（1MiB）


class _ChunkSource:
    """バイト列の反復子から、必要な分だけ引いて区間に切り分ける読み手。

    read_segment(limit) は最大 limit バイトを返す反復子を返す。
    内部の残りは入力チャンク1つ分までに限られる。通過したバイトは
    その場で全体のハッシュと総量に数える（タップ）。
    """

    def __init__(self, chunks):
        self._it = iter(chunks)
        self._buf = bytearray()
        self._eof = False
        self.hash = hashlib.sha256()
        self.total = 0

    def _pull(self):
        """次の入力チャンクを1つ引いて残りに足す。尽きたら False。"""
        if self._eof:
            return False
        try:
            chunk = next(self._it)
        except StopIteration:
            self._eof = True
            return False
        chunk = bytes(chunk)
        if chunk:
            self.hash.update(chunk)
            self.total += len(chunk)
            self._buf.extend(chunk)
        return True

    def has_more(self) -> bool:
        """まだ読めるバイトがあるか（必要なら1チャンク引いて確かめる）。"""
        while not self._buf and not self._eof:
            self._pull()
        return bool(self._buf)

    def read_segment(self, limit: int):
        remaining = limit
        while remaining > 0:
            if not self._buf:
                if not self._pull():
                    break
                continue
            take = min(remaining, len(self._buf))
            yield bytes(self._buf[:take])
            del self._buf[:take]
            remaining -= take


class MegaStore:
    def __init__(self, base_dir: str = None, shards=None, n_shards: int = 4,
                 total_capacity_bytes: int = None,
                 segment_bytes: int = DEFAULT_SEGMENT_BYTES,
                 segment_replicas: int = 1, **vault_kw):
        """shards は {"dir": 置き場所, "capacity_bytes": 容量 or None} の
        辞書、または置き場所の文字列の並び。省略した場合は base_dir の
        下に n_shards 個のシャードを作り、total_capacity_bytes が
        あれば等分して上限にする。vault_kw は各シャードの Vault へ
        そのまま渡す（n_nodes / replication / key / compress 等）。"""
        if segment_bytes <= 0:
            raise KuutaruError("segment_bytes は正の値が必要です")
        if segment_replicas < 1:
            raise KuutaruError("segment_replicas は1以上が必要です")
        self.segment_bytes = int(segment_bytes)
        self.segment_replicas = int(segment_replicas)
        self._vault_kw = dict(vault_kw)
        self._replication = int(self._vault_kw.get("replication", 2))

        specs = []
        if shards is not None:
            for s in shards:
                if isinstance(s, str):
                    specs.append({"dir": s, "capacity_bytes": None})
                else:
                    specs.append({"dir": s["dir"],
                                  "capacity_bytes": s.get("capacity_bytes")})
            self.base_dir = base_dir or os.path.commonpath(
                [s["dir"] for s in specs] + ["."])
        else:
            if base_dir is None:
                raise KuutaruError("base_dir か shards のどちらかが必要です")
            self.base_dir = base_dir
            per = None
            if total_capacity_bytes is not None:
                per = int(total_capacity_bytes) // n_shards
            for i in range(n_shards):
                specs.append({
                    "dir": os.path.join(base_dir, f"shard-{i:02d}"),
                    "capacity_bytes": per,
                })
        if not specs:
            raise KuutaruError("シャードが1つもありません")
        if self.segment_replicas > len(specs):
            raise KuutaruError("segment_replicas がシャード数を超えています")
        self._specs = specs
        self.catalog_dir = os.path.join(self.base_dir, "megacatalog")
        os.makedirs(self.catalog_dir, exist_ok=True)
        self._vaults = {}

    # ---------- シャード ----------
    def shard(self, index: int) -> Vault:
        if index not in self._vaults:
            self._vaults[index] = Vault(self._specs[index]["dir"],
                                        **self._vault_kw)
        return self._vaults[index]

    def _shard_count(self) -> int:
        return len(self._specs)

    # ---------- カタログ ----------
    def _catalog_path(self, name: str) -> str:
        safe = hashlib.sha256(name.encode()).hexdigest()[:16]
        return os.path.join(self.catalog_dir, safe + ".json")

    def _save_catalog(self, cat: dict):
        tmp = self._catalog_path(cat["name"]) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cat, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self._catalog_path(cat["name"]))

    def _load_catalog(self, name: str) -> dict:
        p = self._catalog_path(name)
        if not os.path.exists(p):
            raise NotFoundError(f"not found: {name}")
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    def _try_load_catalog(self, name: str):
        try:
            return self._load_catalog(name)
        except NotFoundError:
            return None

    def _all_catalogs(self):
        out = []
        for fn in sorted(os.listdir(self.catalog_dir)):
            if fn.endswith(".json"):
                with open(os.path.join(self.catalog_dir, fn),
                          encoding="utf-8") as f:
                    out.append(json.load(f))
        return out

    # ---------- 容量 ----------
    def _used_by_shard(self):
        """カタログの実測（stored_physical_bytes）からシャードごとの
        使用量を積み上げる。"""
        used = [0] * self._shard_count()
        for cat in self._all_catalogs():
            for seg in cat["segments"]:
                for pl in seg["placements"]:
                    used[pl["shard"]] += pl["stored_physical_bytes"]
        return used

    def stats(self) -> dict:
        used = self._used_by_shard()
        shards = []
        for i, spec in enumerate(self._specs):
            cap = spec["capacity_bytes"]
            shards.append({
                "shard": i,
                "dir": spec["dir"],
                "capacity_bytes": cap,
                "used_bytes": used[i],
                "free_bytes": (cap - used[i]) if cap is not None else None,
            })
        cats = self._all_catalogs()
        total_cap = None
        if all(s["capacity_bytes"] is not None for s in shards):
            total_cap = sum(s["capacity_bytes"] for s in shards)
        return {
            "shards": shards,
            "total_capacity_bytes": total_cap,
            "total_used_bytes": sum(used),
            "objects": len(cats),
            "logical_bytes": sum(c["size"] for c in cats),
            "segments": sum(len(c["segments"]) for c in cats),
        }

    def _pick_shards(self, est_bytes: int, used, exclude=()):
        """見込み est_bytes が入るシャードを、空き率の大きい順に
        segment_replicas 個まで選ぶ。足りなければ選べた分だけ返す。"""
        cands = []
        for i, spec in enumerate(self._specs):
            if i in exclude:
                continue
            cap = spec["capacity_bytes"]
            if cap is None:
                free_ratio = 1.0
                fits = True
            else:
                free = cap - used[i]
                fits = free >= est_bytes
                free_ratio = free / cap if cap > 0 else 0.0
            if fits:
                cands.append((free_ratio, i))
        cands.sort(key=lambda t: (-t[0], t[1]))
        return [i for _r, i in cands[: self.segment_replicas]]

    # ---------- 格納 ----------
    def _segment_physical_bytes(self, vault: Vault, seg_name: str) -> int:
        """区間の実測の格納バイト数（カプセルの実バイト数 × 複製先
        ノード数の合計）を、シャードのマニフェストから数える。"""
        m = vault._load_manifest(seg_name)
        return sum(c["stored_bytes"] * len(c["nodes"])
                   for c in m["capsules"])

    def put_stream(self, name: str, chunks, source: str = "") -> dict:
        src = _ChunkSource(chunks)
        used = self._used_by_shard()
        gen = uuid.uuid4().hex[:8]
        seg_entries = []
        placed = []  # (shard index, seg_name) ロールバック用
        seq = 0
        try:
            while True:
                if seq > 0 and not src.has_more():
                    break
                seg_name = f"{name}#g{gen}s{seq:06d}"
                # この区間の格納量の見込み（最後の区間では余る事が
                # あるが、事前判定は悪い側でよい）
                est = int(self.segment_bytes * self._replication
                          * _ESTIMATE_MARGIN) + (1 << 16)
                targets = self._pick_shards(est, used)
                if len(targets) < self.segment_replicas:
                    raise QuotaError(
                        f"容量が足りません（区間 {seq} の置き場所が"
                        f" {len(targets)}/{self.segment_replicas} しか"
                        "確保できませんでした）")
                seg_hash = hashlib.sha256()
                seg_size = [0]

                def tapped(gen_iter=src.read_segment(self.segment_bytes)):
                    for c in gen_iter:
                        seg_hash.update(c)
                        seg_size[0] += len(c)
                        yield c

                placements = []
                first = targets[0]
                vault = self.shard(first)
                receipt = vault.put_stream(seg_name, tapped(), source=source)
                physical = self._segment_physical_bytes(vault, seg_name)
                placements.append({
                    "shard": first,
                    "seg_name": seg_name,
                    "grand_total": receipt["grand_total"],
                    "capsules": receipt["capsules"],
                    "stored_physical_bytes": physical,
                })
                placed.append((first, seg_name))
                used[first] += physical
                # 区間複製: 主置き場所から逐次に読み戻して別の
                # シャードへ入れる（区間全体はメモリに載せない）
                for ix in targets[1:]:
                    vault = self.shard(ix)
                    r2 = vault.put_stream(
                        seg_name,
                        self.shard(first).get_stream(seg_name),
                        source=source)
                    physical = self._segment_physical_bytes(vault, seg_name)
                    placements.append({
                        "shard": ix,
                        "seg_name": seg_name,
                        "grand_total": r2["grand_total"],
                        "capsules": r2["capsules"],
                        "stored_physical_bytes": physical,
                    })
                    placed.append((ix, seg_name))
                    used[ix] += physical
                seg_entries.append({
                    "seq": seq,
                    "size": seg_size[0],
                    "sha256": seg_hash.hexdigest(),
                    "placements": placements,
                })
                seq += 1
                if not src.has_more():
                    break
        except Exception:
            # 途中まで置いた区間を片づけてから、例外をそのまま投げる
            for ix, seg_name in placed:
                try:
                    self.shard(ix).delete(seg_name)
                except Exception:
                    pass
            raise
        cat = {
            "format": "kuutaru-megacatalog/1",
            "name": name,
            "size": src.total,
            "sha256": src.hash.hexdigest(),
            "source": source,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "segment_bytes": self.segment_bytes,
            "segments": seg_entries,
        }
        old = self._try_load_catalog(name)
        self._save_catalog(cat)
        if old is not None:
            keep = {(p["shard"], p["seg_name"])
                    for s in seg_entries for p in s["placements"]}
            self._remove_segments(old, keep=keep)
        return {
            "name": name,
            "size": cat["size"],
            "sha256": cat["sha256"],
            "segments": len(seg_entries),
            "stored_physical_bytes": sum(
                p["stored_physical_bytes"]
                for s in seg_entries for p in s["placements"]),
        }

    def put(self, name: str, data: bytes, source: str = "") -> dict:
        data = bytes(data)
        return self.put_stream(name, [data], source=source)

    def put_file(self, name: str, path: str, source: str = "") -> dict:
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
    def _segment_stream(self, seg: dict):
        """1区間のバイト列を流す。置き場所を順に試し、その区間の
        バイトを1つも出していない段階の失敗なら次の置き場所へ移る。"""
        errors = []
        for pl in seg["placements"]:
            vault = self.shard(pl["shard"])
            yielded = False
            try:
                for b in vault.get_stream(pl["seg_name"]):
                    yielded = True
                    yield b
                return
            except Exception as e:
                errors.append({"shard": pl["shard"], "error": str(e)})
                if yielded:
                    raise IntegrityError(
                        f"segment {seg['seq']} failed mid-stream: {errors}")
        raise IntegrityError(
            f"segment {seg['seq']} unrecoverable: {errors}")

    def get_stream(self, name: str):
        """取り出しの逐次形。区間を連番順に流し、最後に全体の
        SHA-256 と総量をカタログと照合する。"""
        cat = self._load_catalog(name)
        h = hashlib.sha256()
        total = 0
        for seg in cat["segments"]:
            seg_h = hashlib.sha256()
            seg_n = 0
            for b in self._segment_stream(seg):
                h.update(b)
                seg_h.update(b)
                total += len(b)
                seg_n += len(b)
                yield b
            if seg_n != seg["size"] or seg_h.hexdigest() != seg["sha256"]:
                raise IntegrityError(
                    f"segment {seg['seq']} digest mismatch on retrieval")
        if total != cat["size"] or h.hexdigest() != cat["sha256"]:
            raise IntegrityError("whole-data digest mismatch after reassembly")

    def get(self, name: str):
        """(data, report) を返す。小さい物向け（一括形）。"""
        cat = self._load_catalog(name)
        data = b"".join(self.get_stream(name))
        report = {
            "name": name,
            "size": cat["size"],
            "sha256": cat["sha256"],
            "source": cat["source"],
            "verified": True,
            "segments": len(cat["segments"]),
        }
        return data, report

    def get_data(self, name: str) -> bytes:
        data, _ = self.get(name)
        return data

    def get_text(self, name: str) -> str:
        return self.get_data(name).decode("utf-8")

    # ---------- 削除と掃除 ----------
    def _remove_segments(self, cat: dict, keep=()):
        removed = 0
        missing = 0
        for seg in cat["segments"]:
            for pl in seg["placements"]:
                key = (pl["shard"], pl["seg_name"])
                if key in keep:
                    continue
                try:
                    self.shard(pl["shard"]).delete(pl["seg_name"])
                    removed += 1
                except NotFoundError:
                    missing += 1
        return removed, missing

    def delete(self, name: str) -> dict:
        cat = self._load_catalog(name)
        removed, missing = self._remove_segments(cat)
        os.remove(self._catalog_path(name))
        return {
            "name": name,
            "segments": len(cat["segments"]),
            "segment_copies_removed": removed,
            "segment_copies_missing": missing,
        }

    def collect_garbage(self) -> dict:
        total = 0
        per_shard = []
        for i in range(self._shard_count()):
            r = self.shard(i).collect_garbage()
            per_shard.append({"shard": i, "removed": r["removed"]})
            total += r["removed"]
        return {"removed_capsules": total, "per_shard": per_shard}

    # ---------- 照合と証明 ----------
    def verify(self, name: str, full: bool = False) -> dict:
        """区間ごとに ok / degraded / missing を数える。

        軽い形（既定）: 置き場所のマニフェストと grand_total・
        サイズの一致まで。full=True: Vault の verify で全複製まで。
        """
        cat = self._load_catalog(name)
        seg_results = []
        overall = "ok"
        for seg in cat["segments"]:
            per = []
            ok_count = 0
            for pl in seg["placements"]:
                vault = self.shard(pl["shard"])
                try:
                    if full:
                        v = vault.verify(pl["seg_name"])
                        good = (v["grand_total_ok"] and v["all_replicas_ok"]
                                and v["size"] == seg["size"])
                    else:
                        m = vault._load_manifest(pl["seg_name"])
                        good = (m["grand_total"] == pl["grand_total"]
                                and m["size"] == seg["size"])
                    per.append({"shard": pl["shard"],
                                "result": "ok" if good else "mismatch"})
                    ok_count += 1 if good else 0
                except Exception as e:
                    per.append({"shard": pl["shard"],
                                "result": f"unavailable: {e}"})
            if ok_count == len(seg["placements"]):
                status = "ok"
            elif ok_count > 0:
                status = "degraded"
                if overall == "ok":
                    overall = "degraded"
            else:
                status = "missing"
                overall = "missing"
            seg_results.append({"seq": seg["seq"], "status": status,
                                "placements": per})
        return {
            "name": name,
            "size": cat["size"],
            "sha256": cat["sha256"],
            "overall": overall,
            "segments": seg_results,
        }

    def prove(self, name: str) -> dict:
        cat = self._load_catalog(name)
        v = self.verify(name)
        return {
            "certificate": "kuutaru-megaproof/1",
            "name": cat["name"],
            "source": cat["source"],
            "created_at": cat["created_at"],
            "size": cat["size"],
            "sha256": cat["sha256"],
            "segment_bytes": cat["segment_bytes"],
            "segments": [
                {"seq": s["seq"], "size": s["size"], "sha256": s["sha256"],
                 "placements": [
                     {"shard": p["shard"], "seg_name": p["seg_name"],
                      "grand_total": p["grand_total"],
                      "capsules": p["capsules"]}
                     for p in s["placements"]]}
                for s in cat["segments"]
            ],
            "verification": {
                "overall": v["overall"],
                "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            },
        }

    def list(self):
        return [{
            "name": c["name"],
            "size": c["size"],
            "sha256": c["sha256"],
            "source": c["source"],
            "segments": len(c["segments"]),
            "stored_physical_bytes": sum(
                p["stored_physical_bytes"]
                for s in c["segments"] for p in s["placements"]),
        } for c in self._all_catalogs()]
