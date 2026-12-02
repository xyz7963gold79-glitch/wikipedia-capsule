#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
要約係（summary-tool）v0.1.0 の自動テスト。
テスト用データは test-run/checkpoints.json にだけ作る（正本の台帳とは混ぜない）。
正本の checkpoints.json は、テストの前後で内容が変わっていない事も確かめる。

  python3 run_tests.py
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "summary.py")
REAL_DATA = os.path.join(HERE, "checkpoints.json")
TEST_DIR = os.path.join(HERE, "test-run")
DATA = os.path.join(TEST_DIR, "checkpoints.json")

results = []


def run_cli(*args):
    proc = subprocess.run(
        [sys.executable, SCRIPT, "--data", DATA] + list(args),
        capture_output=True, text=True)
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s ― %s" % ("PASS" if cond else "FAIL", name, evidence))


def main():
    real_hash_before = file_hash(REAL_DATA)
    if os.path.exists(TEST_DIR):
        shutil.rmtree(TEST_DIR)
    os.makedirs(TEST_DIR, exist_ok=True)

    # 1. 保存の正常系：番号 S-0001 が付く
    code, out, err = run_cli(
        "save", "--title", "長い作業の途中経過テスト",
        "--purpose", "テスト用の目的",
        "--position", "半分まで進んだ所",
        "--decisions", "方針Aにする;道具は標準機能だけで作る",
        "--pending", "残りの実装;テストの実施",
        "--next", "残りの実装を進める",
        "--caution", "正本の台帳を汚さない")
    check("保存の正常系（S-0001が付く）",
          code == 0 and "S-0001" in out,
          "exit=%d, 出力「%s」" % (code, out.replace("\n", " / ")))

    # 2. 番号の単調増加：2件目は S-0002
    code, out, err = run_cli(
        "save", "--title", "2件目のチェックポイント",
        "--purpose", "番号の確認", "--position", "保存した所")
    check("番号の単調増加（S-0002）",
          code == 0 and "S-0002" in out,
          "exit=%d, 出力「%s」" % (code, out.replace("\n", " / ")))

    # 3. 一覧：2件出る
    code, out, err = run_cli("list")
    check("一覧（2件）",
          code == 0 and "S-0001" in out and "S-0002" in out and "合計：2件" in out,
          "exit=%d, 出力「%s」" % (code, out.replace("\n", " / ")))

    # 4. 全文表示：保存した項目が全部出る
    code, out, err = run_cli("show", "S-0001")
    check("全文表示（show）",
          code == 0 and "テスト用の目的" in out and "方針Aにする" in out
          and "残りの実装" in out and "正本の台帳を汚さない" in out,
          "exit=%d" % code)

    # 5. 読み戻し：最新（S-0002）が読み戻し用の形で出る
    code, out, err = run_cli("latest")
    check("読み戻し（latest）",
          code == 0 and "【読み戻し用チェックポイント】" in out and "S-0002" in out
          and "次の一手" in out,
          "exit=%d, 出力「%s」" % (code, out.replace("\n", " / ")[:120]))

    # 6. 検索：語で探せる／無い語は0件と正直に出る
    code, out, err = run_cli("search", "方針A")
    code2, out2, err2 = run_cli("search", "存在しない語xyz")
    check("検索（search）",
          code == 0 and "S-0001" in out and "合計：1件" in out
          and code2 == 0 and "ありません" in out2,
          "ヒット時 exit=%d / 無い時「%s」" % (code, out2))

    # 7. 番人：メールアドレスを含む保存は止まる（台帳にも増えない）
    code, out, err = run_cli(
        "save", "--title", "連絡先 test@example.com の件",
        "--purpose", "番人の確認", "--position", "保存前")
    with open(DATA, encoding="utf-8") as f:
        count = len(json.load(f)["checkpoints"])
    check("番人（メールアドレスで登録を止める）",
          code == 1 and "メールアドレスや電話番号らしい" in out and count == 2,
          "exit=%d, 台帳の件数=%d" % (code, count))

    # 8. 番人：電話番号らしい文字列を含む保存は止まる
    code, out, err = run_cli(
        "save", "--title", "電話の件", "--purpose", "番人の確認",
        "--position", "保存前", "--pending", "090-1234-5678 へ連絡する")
    with open(DATA, encoding="utf-8") as f:
        count = len(json.load(f)["checkpoints"])
    check("番人（電話番号らしい文字列で登録を止める）",
          code == 1 and "メールアドレスや電話番号らしい" in out and count == 2,
          "exit=%d, 台帳の件数=%d" % (code, count))

    # 9. 無い番号の表示はエラーになる
    code, out, err = run_cli("show", "S-9999")
    check("無い番号の表示（エラー）",
          code == 1 and "ありません" in out,
          "exit=%d, 出力「%s」" % (code, out))

    # 10. 必須項目の不足はエラーになる（目的が無い）
    code, out, err = run_cli("save", "--title", "目的なし", "--position", "ここ")
    check("必須項目の不足（エラー）",
          code != 0,
          "exit=%d" % code)

    # 11. 正本の台帳が汚れていない
    real_hash_after = file_hash(REAL_DATA)
    check("正本の台帳は不変",
          real_hash_before == real_hash_after,
          "SHA-256 先頭16桁：%s" % real_hash_after[:16])

    print()
    failed = [r for r in results if not r[1]]
    print("合計 %d 件中 %d 件 PASS" % (len(results), len(results) - len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
