# -*- coding: utf-8 -*-
"""ミネルバ・ゲートタウンの文章を、十諦論演算エンジン（jutai_engine、
土台 gemini）で実際に生成し、engine_outputs/ へ JSON で保存する。
ゲーム本体（index.html）はこの生成結果（三諦・点検・清浄・根本の記録）を
内蔵して使う。再実行すると同じ問いでも生成結果は変わり得る。
"""
import json
import os
import subprocess
import sys

ENGINE_DIR = "/home/hatch/workspace/jutai-large"
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "engine_outputs")

QUESTIONS = [
    ("q1_library", "文化を受け継ぐとは、どういう事ですか"),
    ("q2_school", "学ぶ事が苦手な子に、先生はどう寄り添えばよいですか"),
    ("q3_fountain", "意見の違う人同士が、平和に暮らすには何が要りますか"),
    ("q4_park", "街の自然を守るために、出来る事は何ですか"),
    ("q5_shopping", "困っている人を見た時、どう声をかけますか"),
    ("q6_observatory", "星空を見上げる事は、人に何を与えますか"),
    ("q7_station", "新しい仲間と友達になるには、どうすればよいですか"),
]


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    # 使い方: generate_content.py [provider] [key ...]
    # 2026-12-07 の生成では q1〜q3 を gemini、無料枠の制限（429）のため
    # q4〜q7 を groq で生成した（各出力 JSON の config に土台が残る）。
    provider = "gemini"
    keys = None
    argv = sys.argv[1:]
    if argv and not argv[0].startswith("q"):
        provider = argv.pop(0)
    if argv:
        keys = argv
    for key, question in QUESTIONS:
        if keys and key not in keys:
            continue
        out_path = os.path.join(OUT_DIR, key + ".json")
        r = subprocess.run(
            [sys.executable, "-m", "jutai_engine", question, "--provider", provider],
            cwd=ENGINE_DIR, capture_output=True, text=True, timeout=300)
        try:
            data = json.loads(r.stdout)
        except Exception:
            print(key, "FAILED to parse:", r.stdout[:300], r.stderr[:300])
            return 1
        if data.get("status") != "ok":
            print(key, "status:", data.get("status"), data.get("reason", "")[:200])
            return 1
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        print(key, "ok, answer chars:", len(data.get("answer", "")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
