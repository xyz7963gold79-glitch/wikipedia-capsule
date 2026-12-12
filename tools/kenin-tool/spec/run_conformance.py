#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AIS記録受け渡し形式 ― 適合テスト一式のランナー。

samples/ の封筒サンプル（正常例1件・不適合例7件）を検査し、
samples/expected.json の期待結果と照合します。

既定では、このキットに同梱の検印係（../kenin.py）で検査します。
自分の道具で確かめたい場合は、検査の考え方（仕様書 第8節）と
expected.json の ok／不適合の別が共通の物差しです。項目名
（ng_items）は検印係の表示名です。

  python3 run_conformance.py
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import kenin as kn  # noqa: E402

SAMPLES = os.path.join(HERE, "samples")


def main():
    with open(os.path.join(SAMPLES, "expected.json"), encoding="utf-8") as f:
        expected = json.load(f)
    results = []
    for name in sorted(expected):
        path = os.path.join(SAMPLES, name)
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        items = kn.check_envelope(data)
        ng = [i["item"] for i in items if not i["ok"]]
        ok = not ng
        exp = expected[name]
        passed = (ok == exp["ok"]
                  and set(ng) == set(exp["ng_items"]))
        results.append((name, passed))
        print("%s %s ― 判定=%s / 不適合=%s"
              % ("PASS" if passed else "FAIL", name,
                 "適合" if ok else "不適合",
                 "、".join(ng) if ng else "なし"))
    failed = [n for n, ok in results if not ok]
    print("")
    print("合計 %d 件 / 合格 %d 件 / 失敗 %d 件"
          % (len(results), len(results) - len(failed), len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
