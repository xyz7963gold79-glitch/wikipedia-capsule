#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
実測: 単体／従来（全経路）／分野毎 の3方式の比べ（2026-12-19）。

同じ質問群を3方式へ出し、答え・所要時間・参考スコア（期待キーワード
の有無）を記録する。スコアは粗い参考値であり、能力の絶対評価では
ない。

  - single : 手元の小モデル1つ（会話エンジンの local 経路）
  - legacy : 仮想大規模モデル・分野振り分けなし（全経路の並列連装。
             2026-12-19 前回の方式）
  - field  : 仮想大規模モデル・分野毎の振り分けあり

  python3 bench/bench_compare.py
結果は results/bench-<日時>.json と .md に残す。
"""
import importlib.util
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from virtual_large import VirtualLargeModel  # noqa: E402

MC_CONV = os.path.expanduser(
    "~/workspace/kuutaru-megacloud/kuutaru_megacloud/conversation.py")


def load_single():
    spec = importlib.util.spec_from_file_location("bench_mc_conv", MC_CONV)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.ConversationEngine(routes=["local"])


def score(text, item):
    if item.get("unknown_is_correct"):
        if text is None:
            return True
        t = text or ""
        return any(w in t for w in ("分からない", "分かりません",
                                    "知らない", "知りません"))
    if not text:
        return False
    return any(k in text for k in item["expect_any"])


def vscore(res, item):
    if item.get("unknown_is_correct"):
        return res["answer"] is None
    return score(res["answer"], item)


def run_virtual(model, q, item):
    t0 = time.time()
    res = model.ask(q)
    elapsed = round(time.time() - t0, 2)
    return {"answer": res["answer"], "display_answer": res["display_answer"],
            "elapsed_s": elapsed, "basis": res["basis"],
            "chosen_route": res["chosen_route"],
            "sources": [s.get("citation", "") for s in res["sources"]],
            "disagreements": len(res["disagreements"]),
            "candidates": res["candidates"],
            "field": res.get("field"), "field_reasons": res.get("field_reasons"),
            "score": vscore(res, item)}


def main():
    with open(os.path.join(HERE, "questions.json"), encoding="utf-8") as f:
        questions = json.load(f)
    single = load_single()
    legacy = VirtualLargeModel(field_routing=False)
    field = VirtualLargeModel(field_routing=True)
    rows = []
    for item in questions:
        q = item["q"]
        t0 = time.time()
        sres = single.chat([{"role": "user", "content": q}])
        s_elapsed = round(time.time() - t0, 2)
        s_text = sres.get("answer") if sres.get("ok") else None

        lres = run_virtual(legacy, q, item)
        fres = run_virtual(field, q, item)

        row = {"question": q, "note": item["note"],
               "expected_field": item.get("field"),
               "single": {"answer": s_text, "elapsed_s": s_elapsed,
                          "route": sres.get("route"),
                          "score": score(s_text, item)},
               "legacy": lres, "field": fres}
        rows.append(row)
        print("Q: %s" % q)
        print("  単体  : %s（%.1f秒, ○×=%s）"
              % ((s_text or "（失敗）")[:50], s_elapsed, row["single"]["score"]))
        print("  従来  : %s（%.1f秒, 根拠=%s, ○×=%s）"
              % ((lres["display_answer"] or "")[:50], lres["elapsed_s"],
                 lres["basis"], lres["score"]))
        print("  分野毎: %s（%.1f秒, 分野=%s, 根拠=%s, ○×=%s）"
              % ((fres["display_answer"] or "")[:50], fres["elapsed_s"],
                 fres["field"], fres["basis"], fres["score"]))
        sys.stdout.flush()

    stamp = time.strftime("%Y%m%d-%H%M%S")
    out_json = os.path.join(ROOT, "results", "bench-%s.json" % stamp)
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)

    totals = {}
    for key in ("single", "legacy", "field"):
        totals[key] = {
            "score": sum(1 for r in rows if r[key]["score"]),
            "time": round(sum(r[key]["elapsed_s"] for r in rows), 1)}
    lines = ["# 実測結果（単体 vs 従来 vs 分野毎） %s" % stamp, "",
             "質問数: %d" % len(rows),
             "参考スコア（期待キーワードの有無）: 単体 %d / 従来 %d / 分野毎 %d"
             % (totals["single"]["score"], totals["legacy"]["score"],
                totals["field"]["score"]),
             "合計所要時間: 単体 %.1f 秒 / 従来 %.1f 秒 / 分野毎 %.1f 秒"
             % (totals["single"]["time"], totals["legacy"]["time"],
                totals["field"]["time"]),
             "",
             "| 質問 | 単体（秒） | 従来（秒） | 分野毎（秒） | 分野 | 従来の根拠 | 分野毎の根拠 |",
             "|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append("| %s | %.1f | %.1f | %.1f | %s | %s | %s |"
                     % (r["question"][:40], r["single"]["elapsed_s"],
                        r["legacy"]["elapsed_s"], r["field"]["elapsed_s"],
                        r["field"]["field"] or "",
                        r["legacy"]["basis"], r["field"]["basis"]))
    out_md = os.path.join(ROOT, "results", "bench-%s.md" % stamp)
    with open(out_md, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("----")
    print("参考スコア: 単体 %d / 従来 %d / 分野毎 %d" % (
        totals["single"]["score"], totals["legacy"]["score"],
        totals["field"]["score"]))
    print("合計時間: 単体 %.1f秒 / 従来 %.1f秒 / 分野毎 %.1f秒" % (
        totals["single"]["time"], totals["legacy"]["time"],
        totals["field"]["time"]))
    print("結果: %s / %s" % (out_json, out_md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
