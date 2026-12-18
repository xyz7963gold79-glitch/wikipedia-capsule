# -*- coding: utf-8 -*-
"""v0.2 の前後比較ベンチ: 見本判定の当たり外れ、put 時間と格納量、
逐次形のメモリ使用量。

実行: python3 bench/bench_v02.py
結果は標準出力と bench/results-v02.json に出す。
数値はこのマシンの実測であり、環境が変われば変わる。

「前」の見本判定は v0.1 の実装（先頭8KiBだけを見る）をこのファイル
内に写したものを使い、put の比較では codec.compress_block を差し替
えて同じ Vault で測る（カプセル形式・配置は同一条件）。
"""
import json
import lzma
import os
import random
import sys
import tempfile
import time
import tracemalloc

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from kuutaru import Vault, codec  # noqa: E402

BLOCK = codec.BLOCK_BYTES
MARGIN = 0.95
TEXT = ("雨はどうして降るのですか。空気が上空で冷えると水蒸気が水滴に"
        "なり、雲ができます。気圧は空気の重さです。").encode()


def text_bytes(n, rng):
    out = bytearray()
    while len(out) < n:
        out += TEXT
    return bytes(out[:n])


# ---------------- 見本判定の当たり外れ ----------------

def legacy_probe(block):
    """v0.1 の見本判定: 先頭8KiBだけを見る。"""
    sample = block[:8192]
    probe = lzma.compress(sample, preset=6)
    return len(probe) < len(sample) * MARGIN


def ground_truth(block):
    """全体を圧縮して 0.95 倍未満に縮むなら「圧縮する価値あり」。"""
    return len(lzma.compress(block, preset=6)) < len(block) * MARGIN


def make_blocks(kind, rng):
    if kind == "uniform_text":
        return text_bytes(BLOCK, rng)
    if kind == "uniform_random":
        return rng.randbytes(BLOCK)
    if kind == "head_random_tail_text":
        return rng.randbytes(8192) + text_bytes(BLOCK - 8192, rng)
    if kind == "head_text_tail_random":
        return text_bytes(8192, rng) + rng.randbytes(BLOCK - 8192)
    if kind == "mid_text":
        return (rng.randbytes(24576) + text_bytes(16384, rng)
                + rng.randbytes(BLOCK - 24576 - 16384))
    raise ValueError(kind)


def probe_accuracy():
    kinds = ["uniform_text", "uniform_random", "head_random_tail_text",
             "head_text_tail_random", "mid_text"]
    per_kind = {}
    tot_old_err = tot_new_err = tot = 0
    for kind in kinds:
        rng = random.Random(hash(kind) & 0xFFFF)
        old_err = new_err = n = 0
        for _ in range(12):
            block = make_blocks(kind, rng)
            truth = ground_truth(block)
            if legacy_probe(block) != truth:
                old_err += 1
            if codec.probe_compressible(block) != truth:
                new_err += 1
            n += 1
        per_kind[kind] = {"blocks": n, "v01_errors": old_err,
                          "v02_errors": new_err}
        tot_old_err += old_err
        tot_new_err += new_err
        tot += n
    return {"per_kind": per_kind, "total_blocks": tot,
            "v01_errors": tot_old_err, "v02_errors": tot_new_err}


# ---------------- put 時間と格納量 ----------------

def legacy_compress_block(block):
    """v0.1 の compress_block の写し。"""
    if not block:
        return block, False
    sample = block[:8192]
    probe = lzma.compress(sample, preset=6)
    if len(probe) >= len(sample) * MARGIN:
        return block, False
    comp = lzma.compress(block, preset=6)
    if len(comp) < len(block):
        return comp, True
    return block, False


def run_put(data, compress_fn):
    base = tempfile.mkdtemp(prefix="kuutaru-bench2-")
    orig = codec.compress_block
    codec.compress_block = compress_fn
    try:
        v = Vault(base, compress=True)
        t0 = time.perf_counter()
        r = v.put("bench", data, source="bench-v02")
        dt = time.perf_counter() - t0
    finally:
        codec.compress_block = orig
    return {"stored_payload_bytes": r["stored_payload_bytes"],
            "ratio": round(r["stored_payload_bytes"] / r["size"], 4),
            "put_sec": round(dt, 3)}


def put_compare():
    rng = random.Random(42)
    mixed_c = b"".join(make_blocks("head_random_tail_text", rng)
                       for _ in range(32))          # 2MiB
    mixed_d = b"".join(make_blocks("head_text_tail_random", rng)
                       for _ in range(32))          # 2MiB
    datasets = {
        "japanese_text": text_bytes(686_400, rng),
        "random_1MB": rng.randbytes(1 << 20),
        "mixed_head_random_tail_text_2MB": mixed_c,
        "mixed_head_text_tail_random_2MB": mixed_d,
    }
    out = {}
    for name, data in datasets.items():
        # v0.1形と v0.2形を交互に5回ずつ測り、中央値を取る
        # （共有CPUの負荷の揺れを相殺するため）。
        times = {"v01_probe": [], "v02_probe": []}
        last = {}
        for _ in range(5):
            for fn, label in ((legacy_compress_block, "v01_probe"),
                              (codec.compress_block, "v02_probe")):
                r = run_put(data, fn)
                times[label].append(r["put_sec"])
                last[label] = r
        med = {}
        for label, ts in times.items():
            ts_sorted = sorted(ts)
            med[label] = dict(last[label])
            med[label]["put_sec"] = ts_sorted[len(ts_sorted) // 2]
            med[label]["put_sec_all"] = ts
        out[name] = med
    return out


# ---------------- 逐次形のメモリ ----------------

def _peak_of(fn):
    tracemalloc.start()
    fn()
    _cur, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return peak


def memory_compare():
    size = 24 << 20  # 24MiB
    rng = random.Random(7)
    path = os.path.join(tempfile.mkdtemp(prefix="kuutaru-mem-"), "big.bin")
    with open(path, "wb") as f:
        written = 0
        while written < size:
            chunk = text_bytes(1 << 20, rng)
            f.write(chunk)
            written += len(chunk)
    with open(path, "rb") as f:
        expected = f.read()

    def bulk(compress):
        # 一括形: ファイル全体を読み、put に渡す（v0.1 の put_file の形）。
        # 測るのは格納だけ（読み戻しの照合は測定の外で行う）。
        def go():
            with open(path, "rb") as f:
                data = f.read()
            v = Vault(tempfile.mkdtemp(prefix="kuutaru-mem-a-"),
                      compress=compress)
            v.put("big", data, source="mem-bench")
            go.vault = v
        return go

    def streaming(compress):
        # 逐次形: v0.2 の put_file（内部で put_stream を使う）
        def go():
            v = Vault(tempfile.mkdtemp(prefix="kuutaru-mem-b-"),
                      compress=compress)
            v.put_file("big", path, source="mem-bench")
            go.vault = v
        return go

    # lzma.compress（preset 6）1回の呼び出し自体が抱える一時的な
    # 割り当て量。圧縮ありの peak はこの固定費に支配されるため、
    # データ経路その物の比較は圧縮なし条件でも測る。
    block = text_bytes(BLOCK, rng)
    lzma_peak = _peak_of(lambda: lzma.compress(block, preset=6))
    out = {"data_bytes": size, "lzma_single_call_peak_bytes": lzma_peak}
    for cond, comp in (("no_compress", False), ("compress", True)):
        b_go, s_go = bulk(comp), streaming(comp)
        b_peak = _peak_of(b_go)
        s_peak = _peak_of(s_go)
        # 照合は測定の外で
        assert b_go.vault.get_data("big") == expected
        assert b"".join(s_go.vault.get_stream("big")) == expected
        out[cond] = {"peak_bytes_bulk_put": b_peak,
                     "peak_bytes_streaming_put_file": s_peak}
    return out


def main():
    results = {}
    print("== 見本判定の当たり外れ ==")
    acc = probe_accuracy()
    for kind, r in acc["per_kind"].items():
        print(f"{kind}: {r['blocks']}ブロック中 "
              f"v0.1の誤判定 {r['v01_errors']} / v0.2の誤判定 {r['v02_errors']}")
    print(f"合計: {acc['total_blocks']}ブロック中 "
          f"v0.1 {acc['v01_errors']} / v0.2 {acc['v02_errors']}")
    results["probe_accuracy"] = acc

    print("== put 時間と格納量 ==")
    pc = put_compare()
    for name, r in pc.items():
        a, b = r["v01_probe"], r["v02_probe"]
        print(f"{name}: v0.1 put={a['put_sec']}s 格納={a['ratio']:.2%} | "
              f"v0.2 put={b['put_sec']}s 格納={b['ratio']:.2%}")
    results["put_compare"] = pc

    print("== メモリ（24MiBの格納、tracemalloc の peak） ==")
    mc = memory_compare()
    print(f"lzma.compress 1回の固定費 peak={mc['lzma_single_call_peak_bytes']:,}B")
    for cond in ("no_compress", "compress"):
        m = mc[cond]
        print(f"{cond}: 一括形 peak={m['peak_bytes_bulk_put']:,}B / "
              f"逐次形 peak={m['peak_bytes_streaming_put_file']:,}B")
    results["memory"] = mc

    out = os.path.join(os.path.dirname(__file__), "results-v02.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    print(f"saved: {out}")


if __name__ == "__main__":
    main()
