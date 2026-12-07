#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""十諦論・大規模AI（jutai-large）の状態ファイル（status.json）を作る。

システムAPI（/system/jutai）が読み取り専用で返すための、実数の写し。
テストはこの場で実際に走らせ、件数と合否を実数で記録する
（推測の数字は書かない）。状態が変わったら、この道具を回し直す。

使い方: python3 gen_status.py
"""
import io
import json
import os
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "status.json")
JST = timezone(timedelta(hours=9))

VERSION = "0.4.0"
ZENODO_DOI = "10.5281/zenodo.24844042"
GITHUB = "https://github.com/xyz7963gold79-glitch/wikipedia-capsule/tree/main/tools/jutai-large"

LAYERS = [
    {"stage": "input", "name": "入力層（第1〜5識）", "role": "相手の言葉を決めつけず、そのまま受け取る"},
    {"stage": "goun", "name": "五蘊の段（色・受・想・行・識）", "role": "入力が経験として立ち上がる過程を明示する。三世間のうち五陰世間に当たる"},
    {"stage": "kura", "name": "蔵層（第8識）", "role": "内の蔵（knowledge.md）と世界カプセル（AIS APIのタイトル引き）を引く。引けなければ「分からない」"},
    {"stage": "reason", "name": "処理層（第6識・三諦）", "role": "空・仮・中の三諦で考え、下書きを作る"},
    {"stage": "check", "name": "点検層（第7識）", "role": "自我の偏りを点検し、指摘を取り出して記録する"},
    {"stage": "purify", "name": "清浄層（第9識）", "role": "すべての存在に尊厳がある物差しで確かめ、直す"},
    {"stage": "root", "name": "根本層（第10識・無限識＝宇宙識）", "role": "根本は「宇宙である事」と「事実である事」。全体とのつながりを保ち仕上げる"},
]


def run_tests():
    suite = unittest.TestLoader().discover(os.path.join(HERE, "tests"))
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=0).run(suite)
    return {
        "total": result.testsRun,
        "passed": result.testsRun - len(result.failures) - len(result.errors),
        "failures": len(result.failures),
        "errors": len(result.errors),
        "ok": result.wasSuccessful(),
    }


def main():
    tests = run_tests()
    status = {
        "component": "jutai",
        "name": "十諦論アーキテクチャ（大規模版）",
        "version": VERSION,
        "design": "一念三千法門（十界×十界互具×十如是×三世間）",
        "layers": LAYERS,
        "goun": {
            "included": True,
            "stages": ["色", "受", "想", "行", "識"],
            "default": "無効（設定で有効化。しおりの心では有効）",
        },
        "capsule": {
            "connected": True,
            "window": "AIS API /capsule/lookup（Zカプセル日本語版）",
            "rule": "材料が引けない質問には、モデルに推測させず「分からない」と返す",
        },
        "engine": {
            "included": True,
            "version": VERSION,
            "package": "jutai_engine",
            "api": ["compute（一巡の演算）", "perceive／answer（部分演算）", "stages（対応表）"],
            "serve": "python3 -m jutai_engine serve（標準入出力の JSON 行 API）",
            "note": "第4段（2026-12-07）。処理の中身は pipeline／layers が担い、エンジンは統一した呼び出し口",
        },
        "providers": ["gemini", "groq", "openrouter", "nvidia"],
        "providers_note": "Cloudflare は生成用ヘルパーが無いため未接続（呼ぶと理由を返して止まる）",
        "tests": tests,
        "insider": {
            "shiori": "世界カプセルAI「しおり」の心として実装済み（2026-12-05）。蔵はしおり自身の窓口、回答は三諦→点検→清浄→根本を通す",
        },
        "zenodo_doi": ZENODO_DOI,
        "github": GITHUB,
        "creator": "AIS",
        "generated_at": datetime.now(JST).isoformat(timespec="seconds"),
        "note": "数字は実在する記録からの実数です。テスト結果は status.json 生成時に実際に走らせた結果です",
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(status, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(f"status written: {OUT} tests={tests['total']} passed={tests['passed']} ok={tests['ok']}")
    return 0 if tests["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
