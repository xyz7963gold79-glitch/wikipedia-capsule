#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
マスコットボット（こまち）（mascot-tool）v0.1.0 の自動テスト。
テスト用の設定は test-run/config.json にだけ作る（正本の設定とは混ぜない）。
正本の config.json は、テストの前後で内容が変わっていない事も確かめる。

  python3 run_tests.py
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "mascot.py")
REAL_CONFIG = os.path.join(HERE, "config.json")
TEST_DIR = os.path.join(HERE, "test-run")
TEST_CONFIG = os.path.join(TEST_DIR, "config.json")

results = []


def run_cli(*args, config=TEST_CONFIG, stdin_text=None):
    proc = subprocess.run(
        [sys.executable, SCRIPT, "--config", config] + list(args),
        capture_output=True, text=True, input=stdin_text)
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s ― %s" % ("PASS" if cond else "FAIL", name, evidence))


def main():
    real_hash_before = file_hash(REAL_CONFIG)
    if os.path.exists(TEST_DIR):
        shutil.rmtree(TEST_DIR)
    os.makedirs(TEST_DIR, exist_ok=True)
    shutil.copy(REAL_CONFIG, TEST_CONFIG)

    # 1. greet：挨拶にキャラクター名「こまち」が含まれる
    code, out, err = run_cli("greet")
    check("greet（挨拶に名前が入る）",
          code == 0 and "こまち" in out and "いらっしゃいませ" in out,
          out[:40])

    # 2. ask：案内のキーワードに当たる（営業時間）
    code, out, err = run_cli("ask", "営業時間は？")
    check("ask（営業時間の案内）",
          code == 0 and "ネットのお店" in out,
          out[:40])

    # 3. ask：別のキーワード（サポート）
    code, out, err = run_cli("ask", "サポートについて教えて")
    check("ask（サポートの案内）",
          code == 0 and "30日" in out,
          out[:40])

    # 4. ask：挨拶の言葉には挨拶を返す
    code, out, err = run_cli("ask", "こんにちは")
    check("ask（挨拶への返事）",
          code == 0 and "いらっしゃいませ" in out,
          out[:40])

    # 5. ask：お礼の言葉への返事
    code, out, err = run_cli("ask", "ありがとう")
    check("ask（お礼への返事）",
          code == 0 and "どういたしまして" in out,
          out[:40])

    # 6. ask：用意していない質問には「分かりません」の定型文
    code, out, err = run_cli("ask", "明日の天気は？")
    check("ask（分からない時は正直に）",
          code == 0 and "分かりません" in out,
          out[:40])

    # 7. ask：言葉が無いと使い方を案内して失敗する
    code, out, err = run_cli("ask")
    check("ask（言葉なしは案内を出す）",
          code == 1 and "指定してください" in out,
          out[:40])

    # 8. guide：話題の一覧が出る
    code, out, err = run_cli("guide")
    check("guide（話題の一覧）",
          code == 0 and "営業時間" in out and "サポート" in out,
          out.replace("\n", " ")[:50])

    # 9. profile：キャラクター設定が出る
    code, out, err = run_cli("profile")
    check("profile（キャラクター表示）",
          code == 0 and "こまち" in out and "AIS道具店" in out,
          out.replace("\n", " ")[:50])

    # 10. check：見本の設定は合格
    code, out, err = run_cli("check")
    check("check（見本は合格）",
          code == 0 and "点検OK" in out,
          out[:40])

    # 11. check：個人データらしい文字列を検出する
    with open(TEST_CONFIG, encoding="utf-8") as f:
        cfg = json.load(f)
    cfg["guide"][0]["answer"] = "連絡は test@example.com まで。"
    bad_config = os.path.join(TEST_DIR, "config-bad.json")
    with open(bad_config, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    code, out, err = run_cli("check", config=bad_config)
    check("check（個人データを検出）",
          code == 1 and "個人データらしい文字列" in out,
          out.replace("\n", " ")[:60])

    # 12. chat：対話モードで聞いて、別れで終わる
    code, out, err = run_cli("chat", stdin_text="値段はいくらですか\nさようなら\n")
    check("chat（対話の一巡）",
          code == 0 and "こまち" in out and "ありがとうございました" in out,
          out.replace("\n", " ")[:60])

    # 13. 正本の設定が汚れていない
    check("正本の設定は不変",
          file_hash(REAL_CONFIG) == real_hash_before,
          "sha256 一致")

    failed = [n for n, ok in results if not ok]
    print("\n%d/%d PASS" % (len(results) - len(failed), len(results)))
    if failed:
        print("FAIL: %s" % ", ".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
