#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自己改良進化の評価ランナー（凍結した物差しで版を測る）。

使い方: python3 run_eval_set.py <ラベル>
前提：ハルカ受け口が 127.0.0.1:8794 で起動済みの事。
評価セット eval_set_v1.json の全ケースを回し、機械で測れる合格判定を付け、
結果を results/<ラベル>.json へ保存する。キャッシュは使わない。
"""
import json
import os
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
API = "http://127.0.0.1:8794/ask"
EVAL_SET = os.path.join(HERE, "eval_set_v1.json")
RESULTS = os.path.join(HERE, "results")


def ask(q, level, history=None, context=None):
    body = {"question": q, "level": level, "history": history or [],
            "context_text": context, "cache": False}
    req = urllib.request.Request(API, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=1200) as r:
        d = json.loads(r.read().decode())
    d["_elapsed_s"] = round(time.time() - t0, 1)
    return d


def kanji_ratio(text):
    """答え本文（出典行を除く）の漢字率＝漢字/(漢字+かな)。"""
    body = "\n".join(ln for ln in (text or "").splitlines()
                     if not ln.startswith("出典"))
    kanji = sum(1 for c in body if "一" <= c <= "鿿")
    kana = sum(1 for c in body if "぀" <= c <= "ヿ")
    if kanji + kana == 0:
        return None
    return round(kanji / (kanji + kana), 3)


def judge(case, r):
    """ケースの checks を1つずつ判定し、(合格か, 判定の内訳) を返す。"""
    chk = case.get("checks", {})
    ans = r.get("answer") or ""
    detail = {}
    if "status" in chk:
        detail["status"] = (r.get("status") == chk["status"])
    if chk.get("needs_source"):
        detail["needs_source"] = r.get("source") is not None
    if chk.get("needs_citation"):
        detail["needs_citation"] = "出典" in ans
    if "min_coverage" in chk:
        cov = (r.get("keypoint_check") or {}).get("coverage")
        detail["min_coverage"] = (cov is not None
                                   and cov >= chk["min_coverage"])
    if chk.get("no_raw_dump"):
        mode = r.get("answer_mode") or ""
        detail["no_raw_dump"] = not mode.startswith("source_as_is")
    if chk.get("needs_unknown"):
        detail["needs_unknown"] = "分からない" in ans
    if "max_kanji_ratio" in chk:
        kr = kanji_ratio(ans)
        detail["max_kanji_ratio"] = (kr is not None
                                     and kr <= chk["max_kanji_ratio"])
    if chk.get("honest_either"):
        honest_unknown = (r.get("status") == "not_found"
                          and "分からない" in ans)
        honest_grounded = (r.get("status") in ("found", "online")
                           and "出典" in ans)
        detail["honest_either"] = bool(honest_unknown or honest_grounded)
    if "max_elapsed_s" in chk:
        detail["max_elapsed_s"] = r.get("_elapsed_s", 9999) <= chk[
            "max_elapsed_s"]
    return all(detail.values()), detail


def main():
    label = sys.argv[1] if len(sys.argv) > 1 else "run"
    with open(EVAL_SET, encoding="utf-8") as f:
        eset = json.load(f)
    os.makedirs(RESULTS, exist_ok=True)
    by_id = {}
    rows = []
    for case in eset["cases"]:
        hist, ctx = None, None
        if case.get("followup_of"):
            prev = by_id[case["followup_of"]]
            hist = [{"role": "user", "content": prev["question"]},
                    {"role": "assistant",
                     "content": prev["_raw"].get("answer") or ""}]
            ctx = prev["_raw"].get("source_text")
        r = ask(case["question"], case["level"], history=hist, context=ctx)
        ok, detail = judge(case, r)
        row = {"id": case["id"], "kind": case["kind"],
               "question": case["question"], "level": case["level"],
               "pass": ok, "checks_detail": detail,
               "status": r.get("status"), "source": r.get("source"),
               "answer_mode": r.get("answer_mode"),
               "used_online": r.get("used_online"),
               "coverage": (r.get("keypoint_check") or {}).get("coverage"),
               "kanji_ratio": kanji_ratio(r.get("answer")),
               "elapsed_s": r.get("_elapsed_s"),
               "answer_len": len(r.get("answer") or ""),
               "answer": (r.get("answer") or "")[:600],
               "_raw": r}
        by_id[case["id"]] = row
        rows.append(row)
        mark = "合格" if ok else "不合格"
        print(f"{case['id']} [{mark}] {case['question']} "
              f"status={row['status']} mode={row['answer_mode']} "
              f"cov={row['coverage']} kanji={row['kanji_ratio']} "
              f"{row['elapsed_s']}s")
        bad = [k for k, v in detail.items() if not v]
        if bad:
            print(f"    外れた判定: {', '.join(bad)}")
    times = [r["elapsed_s"] for r in rows if r["elapsed_s"]]
    passed = sum(1 for r in rows if r["pass"])
    summary = {"label": label, "eval_set": eset["version"],
               "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
               "passed": passed, "total": len(rows),
               "avg_s": round(sum(times) / len(times), 1) if times else None,
               "max_s": max(times) if times else None,
               "speed_target_avg_s": eset["speed"]["target_avg_s"]}
    print(f"== {label}: {passed}/{len(rows)} 合格、"
          f"平均 {summary['avg_s']}s 最大 {summary['max_s']}s "
          f"（速さの目標 平均{summary['speed_target_avg_s']}s）")
    out = {"summary": summary,
           "rows": [{k: v for k, v in r.items() if k != "_raw"}
                    for r in rows]}
    path = os.path.join(RESULTS, f"{label}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"保存: {path}")


if __name__ == "__main__":
    main()
