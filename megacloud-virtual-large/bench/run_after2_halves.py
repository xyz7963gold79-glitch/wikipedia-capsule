# -*- coding: utf-8 -*-
"""after2 ベンチを前半・後半に分けて回す運転スクリプト。

サービス再起動で途中終了しても、終わった半分は結果ファイルに
残る形にする。判定（judge）と構成は bench_v080.py と同じ。
結果は bench-v080-after2a-*.json / after2b-*.json に bench と
同じ形式（rows）で残す。合計は2つの JSON を合わせて数える。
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

model = VirtualLargeModel(field_routing=True, integrator="jutai")
for label, subset in (("after2a", all_q[:9]), ("after2b", all_q[9:])):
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
               "question_kind": res.get("question_kind"),
               "guard": res.get("guard"),
               "chosen_route": res["chosen_route"],
               "sourced": bool(res["sources"]),
               "sources": [s.get("citation", "")
                           for s in res["sources"]],
               "disagreements": len(res["disagreements"]),
               "score": bench.judge(item, res["answer"])}
        rows.append(row)
        print("Q: %s" % item["q"], flush=True)
        print("  -> %s (%.1fs, field=%s, basis=%s, ok=%s)"
              % ((res["display_answer"] or "")[:60], elapsed,
                 res.get("field"), res["basis"], row["score"]),
              flush=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    totals = {"score": sum(1 for r in rows if r["score"]),
              "wrong_adopted": sum(1 for r in rows
                                   if r["answer"] is not None
                                   and not r["score"]),
              "sourced": sum(1 for r in rows if r["sourced"]),
              "time": round(sum(r["elapsed_s"] for r in rows), 1),
              "total": len(rows)}
    out = {"label": label, "at": stamp, "version": MODEL_VERSION,
           "config": "field_routing=True, integrator=jutai",
           "totals": totals, "rows": rows}
    path = os.path.join(ROOT, "results",
                        "bench-v080-%s-%s.json" % (label, stamp))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("half %s done: %s totals=%s" % (label, path, totals),
          flush=True)
print("ALL HALVES DONE", flush=True)
