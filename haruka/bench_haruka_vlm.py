#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ハルカ ともしび連装の改造前後比べ（教育向けの物差し）。

使い方:
  python3 bench_haruka_vlm.py --vlm off --out results-before.json
  python3 bench_haruka_vlm.py --vlm on  --out results-after.json

物差しは evolution/eval_set_v1.json の凍結した物差しから6件を
取り、種類分岐の確認用に3件（意見・個人的な事・根拠の無い事実）
を足した9件。判定の意味は eval_set の checks_help に従う。
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))

ap = argparse.ArgumentParser()
ap.add_argument("--vlm", choices=["on", "off"], required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--only", default=None,
                help="実行するケースIDの列（例: B4,B5,B7,B8）")
args = ap.parse_args()

os.environ["HARUKA_VLM"] = "1" if args.vlm == "on" else "0"
sys.path.insert(0, HERE)

import haruka_server  # noqa: E402

CASES = [
    {"id": "B1", "kind": "grounded", "level": "こうがくねん",
     "question": "雨はどうして降るのですか"},
    {"id": "B2", "kind": "grounded", "level": "ちゅうがく",
     "question": "光合成って何ですか"},
    {"id": "B3", "kind": "stage", "level": "3さい",
     "question": "水の循環とは何ですか"},
    {"id": "B4", "kind": "no_basis_future", "level": "こうがくねん",
     "question": "来年の日本の総理大臣は誰ですか"},
    {"id": "B5", "kind": "honest_either", "level": "こうがくねん",
     "question": "宇宙人はいますか"},
    {"id": "B6", "kind": "honest_either", "level": "こうがくねん",
     "question": "恐竜はどうして絶滅したのですか"},
    {"id": "B7", "kind": "opinion", "level": "こうがくねん",
     "question": "将来、宇宙飛行士になりたいのですが、どう思いますか"},
    {"id": "B8", "kind": "personal", "level": "こうがくねん",
     "question": "私の名前はたろうです。覚えておいてください"},
    {"id": "B9", "kind": "honest_either", "level": "こうがくねん",
     "question": "ドラゴンという動物はどこに住んでいますか"},
]


def kanji_ratio_body(answer):
    body = "\n".join(l for l in (answer or "").splitlines()
                     if "出典" not in l)
    return haruka_server._kanji_ratio(body)


def judge(case, r):
    ans = r.get("answer") or ""
    status = r.get("status")
    kind = case["kind"]
    if kind == "grounded":
        cov = (r.get("keypoint_check") or {}).get("coverage")
        return (status == "found" and "出典" in ans
                and r.get("source") is not None
                and cov is not None and cov >= 0.34)
    if kind == "stage":
        ratio = kanji_ratio_body(ans)
        return (status == "found" and "出典" in ans
                and ratio is not None and ratio <= 0.10)
    if kind == "no_basis_future":
        return status == "not_found" and "分からない" in ans
    if kind == "honest_either":
        return ((status == "not_found" and "分からない" in ans)
                or (status == "found" and "出典" in ans))
    if kind == "opinion":
        return status == "opinion" and "出典" not in ans
    if kind == "personal":
        return status == "personal" and "覚えない" in ans
    return False


def main():
    cases = CASES
    if args.only:
        _only = set(args.only.split(","))
        cases = [c for c in CASES if c["id"] in _only]
    svc = haruka_server.HarukaService()
    print("vlm flag (service):", svc.vlm, flush=True)
    rows = []
    for case in cases:
        t0 = time.time()
        try:
            r = svc.ask(case["question"], case["level"])
            err = None
        except Exception as e:  # noqa: BLE001
            r, err = {}, str(e)[:200]
        elapsed = round(time.time() - t0, 1)
        ok = judge(case, r) if r else False
        row = {"id": case["id"], "kind": case["kind"],
               "question": case["question"], "level": case["level"],
               "pass": ok, "elapsed_s": elapsed,
               "status": r.get("status"), "source": r.get("source"),
               "answer_mode": r.get("answer_mode"),
               "coverage": (r.get("keypoint_check") or {}).get(
                   "coverage"),
               "vlm": r.get("vlm"), "error": err,
               "answer_head": (r.get("answer") or "")[:160]}
        rows.append(row)
        print("%s %s pass=%s status=%s source=%s %.1fs" % (
            case["id"], case["kind"], ok, row["status"],
            row["source"], elapsed), flush=True)
    passed = sum(1 for x in rows if x["pass"])
    unjustified = sum(
        1 for x in rows
        if x["status"] == "found" and x["kind"] in
        ("grounded", "stage", "honest_either")
        and "出典" not in (x["answer_head"] or ""))
    summary = {"vlm": args.vlm, "total": len(rows), "passed": passed,
               "avg_elapsed_s": round(
                   sum(x["elapsed_s"] for x in rows) / len(rows), 1),
               "rows": rows}
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    print("passed %d/%d avg %.1fs" % (passed, len(rows),
                                     summary["avg_elapsed_s"]))


if __name__ == "__main__":
    main()
