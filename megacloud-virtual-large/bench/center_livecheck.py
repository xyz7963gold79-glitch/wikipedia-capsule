#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
中心化の第1段の実走確認（2026-12-20、v0.4.0）。

標準の入口（virtual_large/engine_adapter.VirtualLargeEngine）を
経由し、integrator を指定しない（＝新しい既定 "jutai"）まま、
疑似バックエンドの4ケースを通す。思考推論エンジンは
jutai-large の実物（ReasoningEngine v0.10.0）を使い、土台だけ
純正の疑似土台（FakeProvider）にする。回線と実モデルは使わない。
確かめるのは、既定の切り替えと判定の流れであり、実モデルの
答えの質ではない。

ケース:
  A 出典あり（出典つきが採用されるか）
  B 出典なし・経路同士の食い違い（分からないに倒すか）
  C 出典あり同士の食い違い・照合で定まらない（分からないか）
  D 出典なし・全経路の一致（答えが出るか）
  E 対照: integrator="rules" 明示（従来どおり規則だけで採用され、
     jutai の記録が残らないか）

使い方: python3 bench/center_livecheck.py
結果は results/center-livecheck-2026-12-20.json へ残す。
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
JUTAI = os.path.join(os.path.dirname(BASE), "jutai-large")
sys.path.insert(0, JUTAI)

import providers as jutai_providers  # noqa: E402
from jutai_engine.reasoning import ReasoningEngine  # noqa: E402
from virtual_large import VirtualLargeEngine  # noqa: E402

SRC_FUJI = [{"title": "富士山", "citation": "出典: 記事「富士山」",
             "text": "富士山の標高は3776メートルである。"}]
SRC_A = [{"title": "A", "citation": "出典A", "text": "高さは100である。"}]
SRC_B = [{"title": "B", "citation": "出典B", "text": "高さは200である。"}]

ROUTES3 = ["gemini", "local-grounded", "local"]
ROUTES2 = ["gemini", "local"]
TABLE_A = {
    "gemini": "富士山の標高は3000メートルです",
    "local-grounded": ("標高は3776メートルです", "fake", SRC_FUJI),
    "local": "富士山は高い山です"}


def fake_backend(table):
    def backend(route, messages):
        v = table[route]
        if isinstance(v, tuple):
            return v
        return (v, "fake-model", [])
    return backend


def make_engine(jutai_engine, routes, table, **kwargs):
    return VirtualLargeEngine(
        routes=routes, backend=fake_backend(table), record_enabled=False,
        jutai_engine=jutai_engine, **kwargs)


def ask(engine, question):
    return engine.chat([{"role": "user", "content": question}])


def main():
    engine = ReasoningEngine(
        config={"default_provider": "fake"},
        provider_factory=jutai_providers.get_provider,
        premise_source=lambda question: [])
    cases = []

    out = ask(make_engine(engine, ROUTES3, TABLE_A),
              "富士山の標高は何メートルですか？")
    vlm = out["vlm"]
    cases.append(("A 出典あり", out,
                  out.get("ok") and out.get("route") == "local-grounded"
                  and vlm["integrator"] == "jutai"
                  and bool(vlm["jutai"] and vlm["jutai"]["used"])))

    out = ask(make_engine(engine, ROUTES2, {
        "gemini": "日本の首都は東京です",
        "local": "日本の首都は京都です"}), "日本の首都はどこですか？")
    cases.append(("B 出典なし・食い違い", out, not out.get("ok")))

    out = ask(make_engine(engine, ["local-grounded", "local"], {
        "local-grounded": ("高さは100です", "fake", SRC_A),
        "local": ("高さは200です", "fake", SRC_B)}),
        "塔の高さは何メートルですか？")
    cases.append(("C 出典同士の食い違い", out, not out.get("ok")))

    out = ask(make_engine(engine, ROUTES2, {
        "gemini": "日本の首都は東京です",
        "local": "日本の首都は東京です"}), "日本の首都はどこですか？")
    vlm = out["vlm"]
    cases.append(("D 出典なし・全一致", out,
                  out.get("ok")
                  and bool(vlm["jutai"] and vlm["jutai"]["used"])))

    out = ask(make_engine(engine, ROUTES3, TABLE_A, integrator="rules"),
              "富士山の標高は何メートルですか？")
    vlm = out["vlm"]
    cases.append(("E 対照・rules明示", out,
                  out.get("ok") and out.get("route") == "local-grounded"
                  and vlm["integrator"] == "rules"
                  and vlm["jutai"] is None))

    result = {"entry": "virtual_large.engine_adapter.VirtualLargeEngine",
              "integrator": "既定（未指定）= jutai、E のみ rules 明示",
              "engine": "jutai-large ReasoningEngine v0.10.0",
              "base_provider": "fake（jutai-large純正の疑似土台）",
              "version": "0.4.0",
              "cases": []}
    all_ok = True
    for name, out, ok in cases:
        all_ok = all_ok and bool(ok)
        vlm = out["vlm"]
        result["cases"].append({
            "case": name, "ok": bool(ok), "adapter_ok": out.get("ok"),
            "answer": vlm["answer"], "basis": vlm["basis"],
            "chosen_route": vlm["chosen_route"],
            "integrator": vlm["integrator"], "jutai": vlm["jutai"],
            "checks": vlm["checks"],
            "disagreements": len(vlm["disagreements"]),
            "elapsed_s": vlm["elapsed_s"]})
        print("%s: %s answer=%r basis=%s"
              % (name, "OK" if ok else "NG", vlm["answer"], vlm["basis"]))
    path = os.path.join(BASE, "results",
                        "center-livecheck-2026-12-20.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    print("結果: %s" % path)
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
