#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
演出ボット（enshutsu-tool）v0.1.0 の自動テスト。
テスト用の台帳は test-run/plans.json にだけ作る（正本の台帳とは混ぜない）。
正本の plans.json は、テストの前後で内容が変わっていない事も確かめる。

  python3 run_tests.py
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "enshutsu.py")
REAL_DATA = os.path.join(HERE, "plans.json")
TEST_DIR = os.path.join(HERE, "test-run")
TEST_DATA = os.path.join(TEST_DIR, "plans.json")

results = []


def run_cli(*args, data=TEST_DATA):
    proc = subprocess.run(
        [sys.executable, SCRIPT, "--data", data] + list(args),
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
    shutil.copy(REAL_DATA, TEST_DATA)

    # 1. list：見本の企画が出る
    code, out, err = run_cli("list")
    check("list（見本の企画）",
          code == 0 and "AIS道具店の宣伝ショート" in out and "合計：1件" in out,
          out.replace("\n", " ")[:50])

    # 2. plan：見本の進行表が出る（場面・テロップ案・BGM）
    code, out, err = run_cli("plan", "E-0001")
    check("plan（見本の進行表）",
          code == 0 and "場面1" in out and "テロップ案" in out and "BGM" in out
          and "たたき台" in out,
          out.replace("\n", " ")[:60])

    # 3. plan：時間配分の合計が全体の長さ（15秒）と一致する
    spans_ok = False
    if code == 0:
        import re as _re
        spans = [int(m) for m in _re.findall(r"（(\d+)秒）｜", out)]
        spans_ok = len(spans) == 3 and sum(spans) == 15
    check("plan（時間配分の合計＝15秒）", spans_ok, out.replace("\n", " ")[:60])

    # 4. plan --out：ファイルに書き出せる
    out_path = os.path.join(TEST_DIR, "進行表.txt")
    code, out, err = run_cli("plan", "E-0001", "--out", out_path)
    file_ok = os.path.exists(out_path) and "進行表" in open(out_path, encoding="utf-8").read()
    check("plan（ファイル書き出し）",
          code == 0 and file_ok, out.replace("\n", " ")[:50])

    # 5. show：企画の内容が出る
    code, out, err = run_cli("show", "E-0001")
    check("show（企画の内容）",
          code == 0 and "タイトルロゴの表示" in out and "目的" in out,
          out.replace("\n", " ")[:50])

    # 6. add：新しい企画を登録できる（番号は E-0002）
    code, out, err = run_cli(
        "add", "--title", "テスト動画", "--purpose", "テストの目的",
        "--length", "30",
        "--scenes", "導入の挨拶|挨拶、名乗り;説明の場面|仕組みの説明;締め|お礼の挨拶")
    check("add（企画の登録）",
          code == 0 and "E-0002" in out,
          out.replace("\n", " ")[:50])

    # 7. plan：追加した企画の進行表（30秒・3場面）
    code, out, err = run_cli("plan", "E-0002")
    import re as _re
    spans = [int(m) for m in _re.findall(r"（(\d+)秒）｜", out)] if code == 0 else []
    check("plan（追加分の進行表・合計30秒）",
          code == 0 and len(spans) == 3 and sum(spans) == 30,
          out.replace("\n", " ")[:60])

    # 8. add：個人データらしい文字列があると登録を止める
    code, out, err = run_cli(
        "add", "--title", "連絡先つき動画", "--purpose", "申込は test@example.com まで",
        "--length", "10", "--scenes", "案内|店の案内")
    check("add（個人データで停止）",
          code == 1 and "個人データ" in out,
          out.replace("\n", " ")[:60])

    # 9. add：場面が無いと止める
    code, out, err = run_cli(
        "add", "--title", "場面なし", "--purpose", "目的だけ", "--length", "10", "--scenes", "")
    check("add（場面なしで停止）",
          code == 1 and "場面がありません" in out,
          out.replace("\n", " ")[:50])

    # 10. plan：無い番号はエラー
    code, out, err = run_cli("plan", "E-9999")
    check("plan（無い番号はエラー）",
          code == 1 and "台帳にありません" in out,
          out[:40])

    # 11. check：見本＋追加分の台帳は合格
    code, out, err = run_cli("check")
    check("check（台帳の点検）",
          code == 0 and "点検OK" in out,
          out[:50])

    # 12. check：個人データが混ざった台帳を検出する
    with open(TEST_DATA, encoding="utf-8") as f:
        data = json.load(f)
    data["plans"][0]["purpose"] = "電話は 090-1234-5678 まで"
    bad_data = os.path.join(TEST_DIR, "plans-bad.json")
    with open(bad_data, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    code, out, err = run_cli("check", data=bad_data)
    check("check（個人データを検出）",
          code == 1 and "電話番号らしい文字列" in out,
          out.replace("\n", " ")[:60])

    # 13. 正本の台帳が汚れていない
    check("正本の台帳は不変",
          file_hash(REAL_DATA) == real_hash_before,
          "sha256 一致")

    failed = [n for n, ok in results if not ok]
    print("\n%d/%d PASS" % (len(results) - len(failed), len(results)))
    if failed:
        print("FAIL: %s" % ", ".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
