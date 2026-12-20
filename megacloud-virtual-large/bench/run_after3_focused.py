# -*- coding: utf-8 -*-
"""after3 重点確認: 範囲ガードの影響を受ける最上級の質問と対照。

物差し全体（after2）の数字はそのままに、ガード追加で変わり得る
質問だけを同じ判定で測り直す。結果は bench-v080-after3focused-*.json。
"""
import importlib.util
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location(
    "bench_v080", os.path.join(HERE, "bench_v080.py"))
bench = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bench)
from virtual_large import VirtualLargeModel, MODEL_VERSION  # noqa: E402

with open(os.path.join(HERE, "questions_v080.json"),
          encoding="utf-8") as f:
    all_q = json.load(f)
want = ["日本で一番大きい湖は何ですか？", "世界で一番大きい湖は何ですか？",
        "日本で一番深い湖は何ですか？", "世界で一番深い湖は何ですか？",
        "日本一大きい湖は何ですか？", "富士山の標高は何メートルですか？",
        "フランスの首都はどこですか？", "富士山の高さはどれくらいですか？"]
subset = [q for q in all_q if q["q"] in want]
print("focused questions:", len(subset), flush=True)
model = VirtualLargeModel(field_routing=True, integrator="jutai")
rows = []
for item in subset:
    t0 = time.time()
    res = model.ask(item["q"])
    elapsed = round(time.time() - t0, 2)
    row = {"question": item["q"], "note": item["note"],
           "answer": res["answer"],
           "display_answer": res["display_answer"],
           "elapsed_s": elapsed, "basis": res["basis"],
           "field": res.get("field"),
           "chosen_route": res["chosen_route"],
           "sourced": bool(res["sources"]),
           "score": bench.judge(item, res["answer"])}
    rows.append(row)
    print("Q: %s" % item["q"], flush=True)
    print("  -> %s (%.1fs, basis=%s, ok=%s)"
          % ((res["display_answer"] or "")[:60], elapsed,
             res["basis"], row["score"]), flush=True)
stamp = time.strftime("%Y%m%d-%H%M%S")
totals = {"score": sum(1 for r in rows if r["score"]),
          "wrong_adopted": sum(1 for r in rows
                               if r["answer"] is not None
                               and not r["score"]),
          "sourced": sum(1 for r in rows if r["sourced"]),
          "time": round(sum(r["elapsed_s"] for r in rows), 1),
          "total": len(rows)}
out = {"label": "after3focused", "at": stamp, "version": MODEL_VERSION,
       "config": "field_routing=True, integrator=jutai",
       "totals": totals, "rows": rows}
path = os.path.join(ROOT, "results",
                    "bench-v080-after3focused-%s.json" % stamp)
with open(path, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=1)
print("focused done:", path, totals, flush=True)
