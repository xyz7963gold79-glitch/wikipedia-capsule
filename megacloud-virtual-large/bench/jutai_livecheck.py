#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
思考推論エンジン接続の実走確認（2026-12-20）。

仮想大規模モデル（integrator="jutai"）に、jutai-large の実物の
思考推論エンジン（ReasoningEngine v0.10.0）を接続して回す。
土台モデルだけは jutai-large 純正の疑似土台（FakeProvider）を
使い、回線と実モデルは使わない。経路側の答えも疑似バックエンド
で与える。確かめるのは接続の配線と判定の流れであり、実モデル
の答えの質ではない（その線引きは結果JSONと接続記録に明記）。

ケース:
  A 出典あり（出典つきが誤った出典なしより優先されるか）
  B 出典なし・経路同士の食い違い（分からないに倒すか）
  C 出典あり同士の食い違い・照合で定まらない（分からないか）
  D 出典なし・全経路の一致（答えが出るか）

使い方: python3 bench/jutai_livecheck.py
結果は results/jutai-livecheck-2026-12-20.json へ残す。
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
from virtual_large import VirtualLargeModel  # noqa: E402

SRC_FUJI = [{"title": "富士山", "citation": "出典: 記事「富士山」",
             "text": "富士山の標高は3776メートルである。"}]
SRC_A = [{"title": "A", "citation": "出典A", "text": "高さは100である。"}]
SRC_B = [{"title": "B", "citation": "出典B", "text": "高さは200である。"}]


def fake_backend(table):
    def backend(route, messages):
        v = table[route]
        if isinstance(v, tuple):
            return v
        return (v, "fake-model", [])
    return backend


def make_model(engine, routes, table):
    return VirtualLargeModel(routes=routes, backend=fake_backend(table),
                             record_enabled=False, integrator="jutai",
                             jutai_engine=engine)


def main():
    engine = ReasoningEngine(
        config={"default_provider": "fake"},
        provider_factory=jutai_providers.get_provider,
        premise_source=lambda question: [])
    cases = []

    model = make_model(engine, ["gemini", "local-grounded", "local"], {
        "gemini": "富士山の標高は3000メートルです",
        "local-grounded": ("標高は3776メートルです", "fake", SRC_FUJI),
        "local": "富士山は高い山です"})
    res = model.ask("富士山の標高は何メートルですか？")
    cases.append(("A 出典あり", res,
                  res["chosen_route"] == "local-grounded"
                  and bool(res["jutai"] and res["jutai"]["used"])))

    model = make_model(engine, ["gemini", "local"], {
        "gemini": "日本の首都は東京です",
        "local": "日本の首都は京都です"})
    res = model.ask("日本の首都はどこですか？")
    cases.append(("B 出典なし・食い違い", res, res["answer"] is None))

    model = make_model(engine, ["local-grounded", "local"], {
        "local-grounded": ("高さは100です", "fake", SRC_A),
        "local": ("高さは200です", "fake", SRC_B)})
    res = model.ask("塔の高さは何メートルですか？")
    cases.append(("C 出典同士の食い違い", res, res["answer"] is None))

    model = make_model(engine, ["gemini", "local"], {
        "gemini": "日本の首都は東京です",
        "local": "日本の首都は東京です"})
    res = model.ask("日本の首都はどこですか？")
    cases.append(("D 出典なし・全一致", res,
                  res["answer"] is not None
                  and bool(res["jutai"] and res["jutai"]["used"])))

    out = {"engine": "jutai-large ReasoningEngine v0.10.0",
           "base_provider": "fake（jutai-large純正の疑似土台）",
           "cases": []}
    all_ok = True
    for name, res, ok in cases:
        all_ok = all_ok and ok
        out["cases"].append({
            "case": name, "ok": ok, "answer": res["answer"],
            "basis": res["basis"], "chosen_route": res["chosen_route"],
            "checks": res["checks"], "jutai": res["jutai"],
            "disagreements": len(res["disagreements"]),
            "elapsed_s": res["elapsed_s"]})
        print("%s: %s answer=%r basis=%s"
              % (name, "OK" if ok else "NG", res["answer"], res["basis"]))
    path = os.path.join(BASE, "results", "jutai-livecheck-2026-12-20.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("結果: %s" % path)
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
