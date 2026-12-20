#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
中心化の第1段の実モデル確認（2026-12-20、v0.4.0）。

標準の入口（VirtualLargeEngine）を既定（integrator 未指定 =
"jutai"）のまま、offline（手元経路だけ）で1件回す。思考推論
エンジンも手元モデル（local）を土台に実物を使う。確かめるのは
既定の切り替えが実経路でも働く事であり、答えの質の評価では
ない。手元経路の土台（llama-server 等）が落ちている時は、
その状態も含めて結果JSONへ残す。

使い方: python3 bench/center_localcheck.py
結果は results/center-localcheck-2026-12-20.json へ残す。
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from virtual_large import VirtualLargeEngine  # noqa: E402

QUESTION = "富士山の標高は何メートルですか？"


def main():
    engine = VirtualLargeEngine(offline=True, record_enabled=False)
    status = engine.vlm.status()
    out = engine.chat([{"role": "user", "content": QUESTION}])
    vlm = out["vlm"]
    result = {
        "entry": "virtual_large.engine_adapter.VirtualLargeEngine",
        "integrator_status": status.get("integrator"),
        "question": QUESTION, "adapter_ok": out.get("ok"),
        "answer": vlm["answer"], "basis": vlm["basis"],
        "chosen_route": vlm["chosen_route"], "sources": vlm["sources"],
        "checks": vlm["checks"], "jutai": vlm["jutai"],
        "candidates": vlm["candidates"],
        "disagreements": len(vlm["disagreements"]),
        "elapsed_s": vlm["elapsed_s"]}
    path = os.path.join(BASE, "results",
                        "center-localcheck-2026-12-20.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    print(json.dumps(result, ensure_ascii=False, indent=1))
    print("結果: %s" % path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
