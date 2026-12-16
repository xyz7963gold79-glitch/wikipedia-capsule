#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""要点係の試験。python3 run_tests.py で実行する。"""
import sys
sys.path.insert(0, "/home/hatch/workspace/haruka-server/tools/youten-tool")
from youten import extract_points, coverage_of, compress_text, terms_of

MATERIAL = ("水の循環とは、海や陸の水が太陽の熱で蒸発して水蒸気になり、"
            "空で冷えて雲になり、雨や雪として降り、川となって海へ戻る、"
            "大きなめぐりのことです。このめぐりがあるため、地球の水は"
            "減らずに使い続けられます。")

fails = []
pts = extract_points(MATERIAL)
if not pts:
    fails.append("要点が抽出できませんでした")
if "水" not in "".join(pts) and "蒸発" not in pts and "循環" not in pts:
    fails.append(f"要点に中心の語がありません: {pts}")

good = "水の循環は、海や陸の水が太陽の熱で蒸発して水蒸気になり、雲になって雨として降る、大きなめぐりのことです。"
bad = "地球は丸くて、とても大きい星です。"
cg = coverage_of(good, pts)
cb = coverage_of(bad, pts)
if cg["coverage"] <= cb["coverage"]:
    fails.append(f"照合の向きがおかしいです: good={cg} bad={cb}")

long_text = MATERIAL + "雲は空の高いところにできます。" * 10
comp = compress_text(long_text, max_chars=120)
if len(comp) > len(long_text) or "蒸発" not in comp:
    fails.append(f"圧縮が要点を落としました: {comp[:100]}")

if fails:
    print("FAIL:", *fails, sep="\n - ")
    sys.exit(1)
print("要点係の試験：全て合格")
print("要点:", pts)

# terms_of の試験（後付け）
for q, want in [("雨はどうして降るのですか", "雨"),
                ("水の循環とは何ですか", "水の循環"),
                ("光合成って何ですか", "光合成")]:
    ts = terms_of(q)
    if want not in ts:
        print(f"FAIL: terms_of({q}) に {want} がありません: {ts}")
        sys.exit(1)
print("terms_of の試験：合格")
