# -*- coding: utf-8 -*-
"""MegaStore（1TB規模の大規模格納）の自動テスト。

実行: python3 run_tests.py （このフォルダの1つ上）または
      python3 -m pytest tests/ でも流れる形にしてある。

規模の線引き: 実データ1TBの格納はこの環境では行わない（ディスク
空きの都合）。規模の確認は、(a) 容量1TBを宣言した上での集計と
上限の等価試験、(b) 区間を小さくした多区間の等価試験、
(c) スパースファイルによる大きな論理サイズの往復、の範囲。
"""
import hashlib
import os
import sys
import tempfile
import tracemalloc

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from kuutaru import (  # noqa: E402
    IntegrityError, MegaStore, NotFoundError, QuotaError, crypto,
)

TIB = 1 << 40


def _tmp():
    return tempfile.mkdtemp(prefix="kuutaru-mega-test-")


def _sha(data_iter):
    h = hashlib.sha256()
    n = 0
    for c in data_iter:
        h.update(c)
        n += len(c)
    return h.hexdigest(), n


def test_multisegment_roundtrip():
    ms = MegaStore(_tmp(), n_shards=3, segment_bytes=150_000)
    data = os.urandom(1_000_000)
    r = ms.put("big", data, source="test:big")
    assert r["segments"] >= 7, r
    got, report = ms.get("big")
    assert got == data
    assert report["verified"] is True
    items = ms.list()
    assert len(items) == 1 and items[0]["segments"] == r["segments"]
    cert = ms.prove("big")
    assert cert["sha256"] == r["sha256"]
    assert cert["verification"]["overall"] == "ok"
    v = ms.verify("big", full=True)
    assert v["overall"] == "ok", v


def test_streaming_odd_chunks():
    ms = MegaStore(_tmp(), n_shards=2, segment_bytes=100_000)
    data = os.urandom(432_109)

    def chunks():
        i = 0
        sizes = [1, 7, 65536, 3, 100_000, 999]
        k = 0
        while i < len(data):
            n = sizes[k % len(sizes)]
            k += 1
            yield data[i:i + n]
            i += n

    r = ms.put_stream("streamed", chunks(), source="test:stream")
    assert r["size"] == len(data)
    digest, n = _sha(ms.get_stream("streamed"))
    assert n == len(data)
    assert digest == hashlib.sha256(data).hexdigest()


def test_empty_and_small():
    ms = MegaStore(_tmp(), n_shards=2, segment_bytes=1000)
    ms.put("empty", b"")
    assert ms.get_data("empty") == b""
    ms.put("one", b"x")
    assert ms.get_data("one") == b"x"
    v = ms.verify("empty")
    assert v["overall"] == "ok"


def test_reput_replaces():
    ms = MegaStore(_tmp(), n_shards=2, segment_bytes=50_000)
    ms.put("doc", os.urandom(120_000), source="v1")
    new_data = "新しい内容".encode() * 100
    r2 = ms.put("doc", new_data, source="v2")
    assert ms.get_data("doc") == new_data
    items = ms.list()
    assert len(items) == 1 and items[0]["sha256"] == r2["sha256"]
    # 旧世代の区間が残っていない事（掃除の結果が0）
    g = ms.collect_garbage()
    assert g["removed_capsules"] == 0, g


def test_quota_enforced_and_rollback():
    base = _tmp()
    shards = [{"dir": os.path.join(base, "s0"), "capacity_bytes": 300_000},
              {"dir": os.path.join(base, "s1"), "capacity_bytes": 300_000}]
    ms = MegaStore(base_dir=base, shards=shards, segment_bytes=100_000)
    try:
        ms.put("toobig", os.urandom(250_000))
        raise AssertionError("should have raised QuotaError")
    except QuotaError:
        pass
    # 途中までのオブジェクトは残らない
    assert ms.list() == []
    st = ms.stats()
    assert st["total_used_bytes"] == 0, st
    assert st["objects"] == 0


def test_capacity_accounting_1tb_declared():
    base = _tmp()
    per = TIB // 4
    shards = [{"dir": os.path.join(base, f"s{i}"), "capacity_bytes": per}
              for i in range(4)]
    ms = MegaStore(base_dir=base, shards=shards, segment_bytes=64_000)
    st0 = ms.stats()
    assert st0["total_capacity_bytes"] == TIB, st0
    data = os.urandom(200_000)
    r = ms.put("obj", data, source="test:1tb-declared")
    st = ms.stats()
    assert st["total_capacity_bytes"] == TIB
    assert st["total_used_bytes"] == r["stored_physical_bytes"] > 0
    assert st["logical_bytes"] == len(data)
    for s in st["shards"]:
        assert s["free_bytes"] == s["capacity_bytes"] - s["used_bytes"]
    assert sum(s["used_bytes"] for s in st["shards"]) == st["total_used_bytes"]


def test_segment_replicas_failover():
    ms = MegaStore(_tmp(), n_shards=3, segment_bytes=50_000,
                   segment_replicas=2)
    data = os.urandom(80_000)
    ms.put("rep", data, source="test:rep")
    cat = ms._load_catalog("rep")
    seg = cat["segments"][0]
    assert len(seg["placements"]) == 2
    # 置き場所の1つを消す → degraded だが取り出せる
    p0 = seg["placements"][0]
    ms.shard(p0["shard"]).delete(p0["seg_name"])
    v = ms.verify("rep")
    assert v["overall"] == "degraded", v
    assert ms.get_data("rep") == data
    # 両方消す → missing で、取り出しは正直に失敗する
    p1 = seg["placements"][1]
    ms.shard(p1["shard"]).delete(p1["seg_name"])
    v = ms.verify("rep")
    assert v["overall"] == "missing", v
    try:
        ms.get_data("rep")
        raise AssertionError("should have raised IntegrityError")
    except IntegrityError:
        pass


def test_encrypted_roundtrip():
    key = crypto.generate_key()
    base = _tmp()
    ms = MegaStore(base, n_shards=2, segment_bytes=50_000, key=key)
    data = "秘密の大きな資料。".encode() * 5000
    ms.put("secret", data, source="test:secret")
    assert ms.get_data("secret") == data
    wrong = MegaStore(base, n_shards=2, segment_bytes=50_000,
                      key=crypto.generate_key())
    try:
        wrong.get_data("secret")
        raise AssertionError("should have raised IntegrityError")
    except IntegrityError:
        pass


def test_delete_and_stats():
    ms = MegaStore(_tmp(), n_shards=2, segment_bytes=50_000)
    ms.put("a", os.urandom(90_000))
    ms.put("b", os.urandom(10_000))
    assert ms.stats()["objects"] == 2
    rep = ms.delete("a")
    assert rep["segments"] >= 2 and rep["segment_copies_removed"] >= 2
    assert ms.stats()["objects"] == 1
    try:
        ms.get_data("a")
        raise AssertionError("should have raised NotFoundError")
    except NotFoundError:
        pass
    g = ms.collect_garbage()
    assert g["removed_capsules"] == 0, g


def test_many_segments_catalog():
    # 区間を小さくして区間数を稼ぐ等価試験（512区間）
    ms = MegaStore(_tmp(), n_shards=4, segment_bytes=4096)
    data = (b"0123456789abcdef" * 8192) * 16  # 2MiB、反復あり
    r = ms.put("many", data, source="test:many")
    assert r["segments"] == 512, r
    digest, n = _sha(ms.get_stream("many"))
    assert n == len(data) and digest == hashlib.sha256(data).hexdigest()
    v = ms.verify("many")
    assert v["overall"] == "ok"


def test_streaming_memory_bounded():
    # 圧縮なしで測る: MegaStore と Vault の逐次処理その物が全体を
    # 載せない事の確認。圧縮ありの場合のピークは、土台 codec の
    # xz（preset 6）が1ブロックの処理で約98MBを一時確保する性質に
    # 支配される（このVMでの実測。設計書の改善点に記録済み）。
    ms = MegaStore(_tmp(), n_shards=2, segment_bytes=1 << 20,
                   compress=False)
    chunk = os.urandom(65536)

    def gen():
        for _ in range(512):  # 合計32MiB
            yield chunk

    tracemalloc.start()
    try:
        r = ms.put_stream("mem", gen(), source="test:mem")
        _current, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert r["size"] == 32 << 20
    # 全体（32MiB）を載せていない事。区間（1MiB）とカプセル分
    # （最大4MiB）＋α に収まる目安として 16MiB 未満を見る
    assert peak < 16 << 20, peak


def test_sparse_large_scale():
    # スパースファイルで大きな論理サイズ（1GiB）の往復。
    # 実バイトは書かず、逐次処理・目次・照合がその規模で働く事を見る
    base = _tmp()
    path = os.path.join(base, "sparse.bin")
    size = 1 << 30
    with open(path, "wb") as f:
        f.truncate(size)
    ms = MegaStore(_tmp(), n_shards=4, segment_bytes=32 << 20)
    r = ms.put_file("sparse", path, source="test:sparse")
    assert r["size"] == size
    assert r["segments"] == 32, r
    # 圧縮が効くため、格納の実バイトは論理サイズよりずっと小さい
    assert r["stored_physical_bytes"] < size // 100, r
    digest, n = _sha(ms.get_stream("sparse"))
    assert n == size and digest == r["sha256"]
    v = ms.verify("sparse")
    assert v["overall"] == "ok"


ALL = [v for k, v in sorted(globals().items()) if k.startswith("test_")]


def main():
    failed = 0
    for t in ALL:
        try:
            t()
            print(f"ok - {t.__name__}")
        except Exception as e:
            failed += 1
            print(f"FAIL - {t.__name__}: {type(e).__name__}: {e}")
    print(f"{len(ALL) - failed}/{len(ALL)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
