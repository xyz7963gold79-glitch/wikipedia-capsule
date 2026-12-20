#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
v0.8.0 改良の前後比べ（2026-12-20）。

物差しは bench/questions_v080.json の18件:
  - v0.7.0 の物差し（bench/questions_v070.json と同じ14件）
  - 資料引きの類題4件（イタリアの首都／世界で一番深い湖／
    日本一大きい湖（言い換え）／富士山の高さ（言い換え））

構成は bench_v070.py と同じ: 分野毎の振り分けあり、統合は
中心核の十諦論エンジン（integrator="jutai"）。判定も同じ
（unknown_is_correct の質問は answer=None が正解、それ以外は
expect_any のいずれかが答えに含まれれば正解）。従来14件分の
小計と、誤った答えの採用数（answer があり不正解の件数）も
併記する。

  python3 bench/bench_v080.py <ラベル>
結果は results/bench-v080-<ラベル>-<日時>.json と .md に残す。
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from virtual_large import VirtualLargeModel  # noqa: E402

ORIGINAL_COUNT = 14  # questions_v070.json と同じ従来の14件


def judge(item, answer):
    if item.get("unknown_is_correct"):
        return answer is None
    if not answer:
        return False
    return any(k in answer for k in item["expect_any"])


def main():
    label = sys.argv[1] if len(sys.argv) > 1 else "run"
    with open(os.path.join(HERE, "questions_v080.json"),
              encoding="utf-8") as f:
        questions = json.load(f)
    model = VirtualLargeModel(field_routing=True, integrator="jutai")
    rows = []
    for item in questions:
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
               "score": judge(item, res["answer"])}
        rows.append(row)
        print("Q: %s" % item["q"])
        print("  → %s（%.1f秒, 分野=%s, 根拠=%s, ○×=%s）"
              % ((res["display_answer"] or "")[:60], elapsed,
                 res.get("field"), res["basis"], row["score"]))
        sys.stdout.flush()

    stamp = time.strftime("%Y%m%d-%H%M%S")
    totals = {"score": sum(1 for r in rows if r["score"]),
              "score_original14":
                  sum(1 for r in rows[:ORIGINAL_COUNT] if r["score"]),
              "wrong_adopted":
                  sum(1 for r in rows
                      if r["answer"] is not None and not r["score"]),
              "sourced": sum(1 for r in rows if r["sourced"]),
              "time": round(sum(r["elapsed_s"] for r in rows), 1),
              "total": len(rows)}
    out = {"label": label, "at": stamp,
           "version": __import__("virtual_large").MODEL_VERSION,
           "config": "field_routing=True, integrator=jutai",
           "totals": totals, "rows": rows}
    out_json = os.path.join(ROOT, "results",
                            "bench-v080-%s-%s.json" % (label, stamp))
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    lines = ["# v0.8.0 改良比べ（%s） %s" % (label, stamp), "",
             "構成: 分野毎の振り分けあり、統合は十諦論エンジン（jutai）",
             "質問数: %d（従来の14件＋資料引きの類題4件）"
             % totals["total"],
             "参考スコア: %d / %d" % (totals["score"], totals["total"]),
             "従来の14件だけの小計: %d / %d"
             % (totals["score_original14"], ORIGINAL_COUNT),
             "誤った答えの採用: %d 件" % totals["wrong_adopted"],
             "出典つきの答え: %d / %d" % (totals["sourced"],
                                          totals["total"]),
             "合計所要時間: %.1f 秒" % totals["time"], "",
             "| 質問 | 答え（冒頭） | 秒 | 分野 | 根拠 | ○× |",
             "|---|---|---|---|---|---|"]
    for r in rows:
        lines.append("| %s | %s | %.1f | %s | %s | %s |"
                     % (r["question"][:30],
                        (r["display_answer"] or "")[:40].replace(
                            "\n", " "),
                        r["elapsed_s"], r["field"] or "",
                        r["basis"], "○" if r["score"] else "×"))
    out_md = os.path.join(ROOT, "results",
                          "bench-v080-%s-%s.md" % (label, stamp))
    with open(out_md, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("----")
    print("参考スコア: %d / %d（従来14件: %d / %d）, 誤答の採用 %d, "
          "出典つき %d, 合計 %.1f 秒"
          % (totals["score"], totals["total"],
             totals["score_original14"], ORIGINAL_COUNT,
             totals["wrong_adopted"], totals["sourced"],
             totals["time"]))
    print("結果: %s / %s" % (out_json, out_md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
