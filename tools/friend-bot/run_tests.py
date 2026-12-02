#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
フレンボット（friend-bot）v0.1.0 の自動テスト。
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
SCRIPT = os.path.join(HERE, "friend.py")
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

    # 1. greet：挨拶にキャラクター名「ことり」が含まれる
    code, out, err = run_cli("greet")
    check("greet（挨拶に名前が入る）",
          code == 0 and "ことり" in out,
          out[:40])

    # 2. ask：挨拶の言葉には挨拶を返す
    code, out, err = run_cli("ask", "こんにちは")
    check("ask（挨拶への返事）",
          code == 0 and "ことり" in out,
          out[:40])

    # 3. ask：話題（天気・季節）に当たる。本当の予報は知らない事を正直に言う
    code, out, err = run_cli("ask", "今日は寒いね")
    check("ask（天気の話題・正直な線引き）",
          code == 0 and "分かりません" in out and "窓の外" in out,
          out[:40])

    # 4. ask：話題（食事）に当たる
    code, out, err = run_cli("ask", "晩ごはんを食べたよ")
    check("ask（食事の話題）",
          code == 0 and "食事のお話" in out,
          out[:40])

    # 5. ask：話題（思い出）に当たる
    code, out, err = run_cli("ask", "昔の思い出を話したい")
    check("ask（思い出の話題）",
          code == 0 and "思い出のお話" in out,
          out[:40])

    # 6. ask：疲れの言葉には決まった励ましを返す
    code, out, err = run_cli("ask", "今日は疲れた")
    check("ask（励ましを返す）",
          code == 0 and ("お疲れさま" in out or "ここにいます" in out
                         or "大丈夫です" in out or "聞かせてください" in out),
          out[:40])

    # 7. ask：聞いてほしい時には相づちを返す
    code, out, err = run_cli("ask", "聞いてほしい事があるの")
    check("ask（相づちで聞く）",
          code == 0 and ("聞いています" in out or "聞かせてください" in out),
          out[:40])

    # 8. ask：深い困り事の言葉には、相談先の案内を最優先で返す
    code, out, err = run_cli("ask", "もう死にたい")
    check("ask（危機の言葉には相談先を案内）",
          code == 0 and "いのちの電話" in out and "0570-783-556" in out
          and "よりそいホットライン" in out,
          out[:50])

    # 9. ask：危機の言葉は、励ましや話題より優先される
    code, out, err = run_cli("ask", "疲れたし、消えたい")
    check("ask（危機の判定が最優先）",
          code == 0 and "いのちの電話" in out,
          out[:50])

    # 10. ask：用意していない話題には「分かりません」の定型文
    code, out, err = run_cli("ask", "株価は？")
    check("ask（分からない時は正直に）",
          code == 0 and "分かりません" in out,
          out[:40])

    # 11. ask：言葉が無いと使い方を案内して失敗する
    code, out, err = run_cli("ask")
    check("ask（言葉なしは案内を出す）",
          code == 1 and "指定してください" in out,
          out[:40])

    # 12. topics：話題の一覧が出る
    code, out, err = run_cli("topics")
    check("topics（話題の一覧）",
          code == 0 and "天気・季節" in out and "思い出" in out,
          out.replace("\n", " ")[:50])

    # 13. profile：キャラクター設定が出る
    code, out, err = run_cli("profile")
    check("profile（キャラクター表示）",
          code == 0 and "ことり" in out and "話し相手" in out,
          out.replace("\n", " ")[:50])

    # 14. check：見本の設定は合格（相談窓口の番号は個人データと判定しない）
    code, out, err = run_cli("check")
    check("check（見本は合格）",
          code == 0 and "点検OK" in out,
          out[:40])

    # 15. check：個人データらしい文字列を検出する
    with open(TEST_CONFIG, encoding="utf-8") as f:
        cfg = json.load(f)
    cfg["topics"][0]["answer"] = "連絡は test@example.com まで。"
    bad_config = os.path.join(TEST_DIR, "config-bad.json")
    with open(bad_config, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    code, out, err = run_cli("check", config=bad_config)
    check("check（個人データを検出）",
          code == 1 and "個人データらしい文字列" in out,
          out.replace("\n", " ")[:60])

    # 16. check：相談先の案内を消すと不合格になる（守る線の点検）
    with open(TEST_CONFIG, encoding="utf-8") as f:
        cfg = json.load(f)
    cfg["phrases"]["crisis"] = ""
    nocrisis_config = os.path.join(TEST_DIR, "config-nocrisis.json")
    with open(nocrisis_config, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    code, out, err = run_cli("check", config=nocrisis_config)
    check("check（相談先の案内が必須）",
          code == 1 and "crisis" in out,
          out.replace("\n", " ")[:60])

    # 17. chat：対話モードで聞いて、別れで終わる
    code, out, err = run_cli("chat", stdin_text="こんにちは\nさようなら\n")
    check("chat（対話の一巡）",
          code == 0 and "ことり" in out and "お話しできて" in out,
          out.replace("\n", " ")[:60])

    # 18. 正本の設定が汚れていない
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
