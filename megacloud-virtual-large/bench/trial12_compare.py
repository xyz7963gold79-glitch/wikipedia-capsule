#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
12コア試行の比較測定: 現行構成と試行構成を同じ質問群で測る。

  python3 bench/trial12_compare.py

両構成とも統合は十諦論エンジン（integrator="jutai"）。
OpenRouter は煙テストで 429（枠の上限）となったため、
この測定では両構成から同条件で除く（trial12_plan.md 参照）。

結果は results/ へ JSON と MD で残す。
"""
import importlib.util
import json
import os
import statistics
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
RESULTS = os.path.join(ROOT, "results")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tb = _load("trial12_backend", os.path.join(HERE, "trial12_backend.py"))
from virtual_large import routes as vlm_routes  # noqa: E402
from virtual_large import VirtualLargeModel  # noqa: E402

tb.register_trial_routes()

EXCLUDE = {"openrouter", "openrouter-alt"}
TRIAL_ROUTES = [r for r in tb.TRIAL12_ROUTES if r not in EXCLUDE]
CURRENT_ROUTES = [r for r in vlm_routes.DEFAULT_ROUTES
                  if r not in EXCLUDE]

QUESTIONS = json.load(open(os.path.join(HERE, "questions12.json"),
                           encoding="utf-8"))


def judge(item, answer):
    """bench_compare と同じ物差しで正しさを判定する。"""
    text = answer or ""
    if item.get("unknown_is_correct"):
        return ("分からない" in text or "わかりません" in text
                or "不明" in text)
    expect = item.get("expect_any") or []
    if not expect:
        return None
    return any(e in text for e in expect)


def run_config(name, route_keys, backend):
    model = VirtualLargeModel(routes=route_keys, backend=backend,
                              integrator="jutai")
    rows = []
    for item in QUESTIONS:
        rec = model.ask(item["q"])
        ok = judge(item, rec.get("answer"))
        cands = rec.get("candidates") or []
        rows.append({
            "q": item["q"],
            "ok": ok,
            "decided_by": rec.get("chosen_route"),
            "sourced": bool(rec.get("sources")),
            "sources_n": len(rec.get("sources") or []),
            "seconds": rec.get("elapsed_s"),
            "routes_ok": sum(1 for c in cands
                             if c.get("status") == "ok"),
            "routes_total": len(cands),
            "answer": (rec.get("answer") or "")[:300],
        })
        print("[%s] %s ok=%s %.1f秒 出典=%s ← %s"
              % (name, item["q"][:22], ok,
                 rec.get("elapsed_s") or -1,
                 bool(rec.get("sources")), rec.get("chosen_route")))
        sys.stdout.flush()
    secs = [r["seconds"] for r in rows if r["seconds"]]
    summary = {
        "config": name,
        "routes": route_keys,
        "correct": sum(1 for r in rows if r["ok"] is True),
        "wrong": sum(1 for r in rows if r["ok"] is False),
        "unjudged": sum(1 for r in rows if r["ok"] is None),
        "total": len(rows),
        "sourced_answers": sum(1 for r in rows if r["sourced"]),
        "avg_seconds": round(statistics.mean(secs), 1) if secs else None,
        "max_seconds": round(max(secs), 1) if secs else None,
    }
    return {"summary": summary, "rows": rows}


def main():
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "questions": len(QUESTIONS),
           "excluded": sorted(EXCLUDE),
           "integrator": "jutai",
           "configs": []}
    out["configs"].append(run_config("current", CURRENT_ROUTES, None))
    out["configs"].append(run_config("trial12", TRIAL_ROUTES,
                                     tb.trial_backend))
    os.makedirs(RESULTS, exist_ok=True)
    jpath = os.path.join(RESULTS, "trial12-%s.json" % stamp)
    with open(jpath, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    lines = ["# 12コア試行の比較測定（%s）" % stamp, "",
             "質問 %d件／統合は十諦論エンジン（jutai）／"
             "OpenRouter系は枠の上限のため両構成から除外" %
             len(QUESTIONS), ""]
    for cfg in out["configs"]:
        s = cfg["summary"]
        lines.append("## %s（%d経路）" % (s["config"], len(s["routes"])))
        lines.append("- 経路: %s" % "、".join(s["routes"]))
        lines.append("- 正解 %d／不正解 %d／判定外 %d（全%d件）"
                     % (s["correct"], s["wrong"], s["unjudged"],
                        s["total"]))
        lines.append("- 出典つきの答え: %d件" % s["sourced_answers"])
        lines.append("- 所要時間: 平均 %s秒／最大 %s秒"
                     % (s["avg_seconds"], s["max_seconds"]))
        lines.append("")
    mpath = os.path.join(RESULTS, "trial12-%s.md" % stamp)
    with open(mpath, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print("saved:", jpath)
    print("saved:", mpath)
    for cfg in out["configs"]:
        print(cfg["summary"])


if __name__ == "__main__":
    main()
