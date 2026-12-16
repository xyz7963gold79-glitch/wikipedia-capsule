# -*- coding: utf-8 -*-
"""効率の実測: 圧縮あり／なしで、格納量と put/get の時間を比べる。

実行: python3 bench/bench.py
結果は標準出力と bench/results.json に出す。
数値はこのマシンの実測であり、環境が変われば変わる。
"""
import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from kuutaru import Vault  # noqa: E402

JP = ("雨はどうして降るのですか。空気が上空で冷えると水蒸気が水滴になり、"
      "雲ができます。水滴が重くなると雨として降ります。"
      "気圧は空気の重さで、高い所を高気圧、低い所を低気圧といいます。")
JSONISH = "".join(
    f'{{"id": {i}, "title": "記事{i}", "lang": "ja", "chars": {1000 + i}}}\n'
    for i in range(4000))


def datasets():
    return {
        "japanese_text_2MB": (JP.encode() * 2600),
        "json_lines_280KB": JSONISH.encode(),
        "random_1MB": os.urandom(1 << 20),
    }


def run_one(data: bytes, compress: bool):
    base = tempfile.mkdtemp(prefix="kuutaru-bench-")
    v = Vault(base, compress=compress)
    t0 = time.perf_counter()
    r = v.put("bench", data, source="bench")
    t_put = time.perf_counter() - t0
    t0 = time.perf_counter()
    got = v.get_data("bench")
    t_get = time.perf_counter() - t0
    assert got == data
    return {
        "size": r["size"],
        "stored_payload_bytes": r["stored_payload_bytes"],
        "ratio": round(r["stored_payload_bytes"] / r["size"], 4) if r["size"] else 1.0,
        "put_sec": round(t_put, 3),
        "get_sec": round(t_get, 3),
    }


def main():
    results = {}
    for name, data in datasets().items():
        results[name] = {
            "compress": run_one(data, True),
            "no_compress": run_one(data, False),
        }
        c, n = results[name]["compress"], results[name]["no_compress"]
        print(f"{name}: size={c['size']} "
              f"圧縮あり 格納={c['stored_payload_bytes']} ({c['ratio']:.2%}) "
              f"put={c['put_sec']}s get={c['get_sec']}s | "
              f"圧縮なし 格納={n['stored_payload_bytes']} "
              f"put={n['put_sec']}s get={n['get_sec']}s")
    out = os.path.join(os.path.dirname(__file__), "results.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)
    print(f"saved: {out}")


if __name__ == "__main__":
    main()
