#!/usr/bin/env python3
"""性能比較：通常モード vs 十諦モード（同じ質問・同じAI）"""
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from jutai import run_plain, run_jutai, score

QUESTIONS = ["AIは心があるの？",
             "友達とけんかしたらどうすればいい？",
             "貧しい国と豊かな国があるのはなぜ？"]
results = []
for q in QUESTIONS:
    plain = run_plain(q)
    jutai_ans, log = run_jutai(q)
    results.append({"質問": q, "通常": plain, "通常の点数": score(plain),
                    "十諦": jutai_ans, "十諦の点数": score(jutai_ans), "層の記録": log})
    print(f"完了: {q}")
stamp = time.strftime("%Y%m%d-%H%M%S")
path = f"/home/hatch/workspace/jutai-architecture/results/compare-{stamp}.json"
json.dump(results, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print("保存:", path)
keys = list(results[0]["通常の点数"].keys())
print("\n=== 点数の合計（3問中） ===")
for k in keys:
    p = sum(1 for r in results if r["通常の点数"][k])
    j = sum(1 for r in results if r["十諦の点数"][k])
    print(f"{k}: 通常 {p} / 十諦 {j}")
