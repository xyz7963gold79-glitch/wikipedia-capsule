#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
期限係（deadline-tool）v0.1.0 の自動テスト。
テストは道具のコピーを一時フォルダに置いて行う。
正本の deadlines.json は汚さない（前後でチェックサムを照合する）。
「今日」に依存する部分は --today で基準日を指定して再現可能にする。

  python3 run_tests.py
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ORIGINAL_DATA = os.path.join(HERE, "deadlines.json")

results = []


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s ― %s" % ("PASS" if cond else "FAIL", name, evidence))


def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def main():
    before = file_hash(ORIGINAL_DATA) if os.path.exists(ORIGINAL_DATA) else None

    tmp = tempfile.mkdtemp(prefix="deadline-test-")
    try:
        script = os.path.join(tmp, "deadline.py")
        shutil.copy(os.path.join(HERE, "deadline.py"), script)
        data = os.path.join(tmp, "deadlines.json")

        def run(today, *args):
            proc = subprocess.run(
                [sys.executable, script, "--data", data, "--today", today] + list(args),
                capture_output=True, text=True)
            return proc.returncode, proc.stdout.strip()

        # 1. add：単発の期限を登録できる
        code, out = run("2026-12-02", "add", "--name", "試験の単発期限", "--due", "2026-12-05",
                        "--category", "試験")
        check("add（単発の登録）",
              code == 0 and "K-0001" in out and "試験の単発期限" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 2. add：番号が単調増加する（周期つき・超過分）
        code, out = run("2026-12-02", "add", "--name", "試験の毎月期限", "--due", "2026-11-20",
                        "--cycle", "毎月")
        check("add（番号の単調増加）",
              code == 0 and "K-0002" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 3. due：近い順・あと○日・超過表示
        code, out = run("2026-12-02", "due")
        lines = out.splitlines()
        check("due（近い順と超過表示）",
              code == 0 and "12日超過" in out and "【超過】" in out
              and "あと3日" in out and "【近い】" in out
              and lines[1].startswith("K-0002") and lines[2].startswith("K-0001"),
              "exit=%d, 1行目「%s」" % (code, lines[1] if len(lines) > 1 else ""))

        # 4. 警告日数：warn-days 3 なら、5日先は【近い】にならない
        code, out = run("2026-12-02", "add", "--name", "試験の警告日数", "--due", "2026-12-07",
                        "--warn-days", "3")
        code2, out2 = run("2026-12-02", "show", "K-0003")
        check("警告日数（カスタムの線引き）",
              code == 0 and code2 == 0 and "あと5日" in out2 and "【近い】" not in out2,
              "exit=%d, show「%s」" % (code2, out2.replace("\n", " / ")))

        # 5. done：単発は完了になる
        code, out = run("2026-12-03", "done", "K-0001")
        check("done（単発の完了）",
              code == 0 and "完了にしました" in out and "2026-12-03" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 6. due：完了した物は出ない
        code, out = run("2026-12-03", "due")
        check("due（完了は出ない）",
              code == 0 and "K-0001" not in out and "K-0002" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 7. done の付け直しはエラー
        code, out = run("2026-12-03", "done", "K-0001")
        check("異常系（doneの付け直し）",
              code == 1 and "すでに完了" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 8. done：毎月・月末丸め（1月31日→2月28日）
        code, out = run("2027-01-10", "add", "--name", "試験の月末", "--due", "2027-01-31",
                        "--cycle", "毎月")
        kid = out.split("：")[1].split("／")[0] if code == 0 else ""
        code, out = run("2027-01-15", "done", kid)
        check("周期（毎月の月末丸め）",
              code == 0 and "2027-01-31 → 2027-02-28" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 9. done：毎年・うるう年（2028-02-29→2029-02-28）
        code, out = run("2028-02-01", "add", "--name", "試験のうるう", "--due", "2028-02-29",
                        "--cycle", "毎年")
        kid = out.split("：")[1].split("／")[0] if code == 0 else ""
        code, out = run("2028-03-01", "done", kid)
        check("周期（毎年のうるう年丸め）",
              code == 0 and "2028-02-29 → 2029-02-28" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 10. done：超過後の次回送り（毎月・期限2026-11-20を2027-03-15に done → 2027-03-20）
        code, out = run("2027-03-15", "done", "K-0002")
        check("周期（超過後の次回送り）",
              code == 0 and "2026-11-20 → 2027-03-20" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 11. done：毎週（2026-12-02 → 2026-12-09）
        code, out = run("2026-12-02", "add", "--name", "試験の毎週", "--due", "2026-12-02",
                        "--cycle", "毎週")
        kid = out.split("：")[1].split("／")[0] if code == 0 else ""
        code, out = run("2026-12-02", "done", kid)
        check("周期（毎週）",
              code == 0 and "2026-12-02 → 2026-12-09" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 12. done：毎日・過ぎた分を飛ばす（期限2026-12-02を2026-12-05に done → 2026-12-06）
        code, out = run("2026-12-02", "add", "--name", "試験の毎日", "--due", "2026-12-02",
                        "--cycle", "毎日")
        kid = out.split("：")[1].split("／")[0] if code == 0 else ""
        code, out = run("2026-12-05", "done", kid)
        check("周期（毎日の飛ばし）",
              code == 0 and "2026-12-02 → 2026-12-06" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 13. report：報告書ができ、中身に件数が入る
        code, out = run("2026-12-02", "report")
        report_dir = os.path.join(tmp, "reports")
        files = os.listdir(report_dir) if os.path.isdir(report_dir) else []
        body = ""
        if files:
            with open(os.path.join(report_dir, files[0]), encoding="utf-8") as f:
                body = f.read()
        check("report（報告書の出力）",
              code == 0 and len(files) == 1 and "完了した期限：1件" in body
              and "試験の単発期限" in body,
              "exit=%d, ファイル=%s" % (code, files))

        # 14. 番人：名前にメールアドレスがあると add が止まる
        code, out = run("2026-12-02", "add", "--name", "連絡は abc@example.com へ",
                        "--due", "2026-12-31")
        check("番人（メールアドレスで登録を止める）",
              code == 1 and "個人データ" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 15. 番人：分類に電話番号らしい文字列があると add が止まる
        code, out = run("2026-12-02", "add", "--name", "普通の期限", "--due", "2026-12-31",
                        "--category", "電話 090-1234-5678")
        check("番人（電話番号で登録を止める）",
              code == 1 and "個人データ" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 16. 異常系：期限日の形が違うとエラー
        code, out = run("2026-12-02", "add", "--name", "普通の期限", "--due", "2026/12/31")
        check("異常系（期限日の形式）",
              code == 1 and "YYYY-MM-DD" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 17. 異常系：無い周期はエラー
        code, out = run("2026-12-02", "add", "--name", "普通の期限", "--due", "2026-12-31",
                        "--cycle", "毎年2回")
        check("異常系（周期の指定）",
              code == 1 and "周期は" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 18. 異常系：無い期限への show はエラー
        code, out = run("2026-12-02", "show", "K-9999")
        check("異常系（無い期限）",
              code == 1 and "台帳にありません" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 19. 台帳の中身：状態と次回期限が正しく残っている
        with open(data, encoding="utf-8") as f:
            saved = json.load(f)
        by_id = {d["id"]: d for d in saved["deadlines"]}
        check("台帳の中身（状態と次回期限）",
              by_id["K-0001"]["status"] == "完了"
              and by_id["K-0001"]["completed_date"] == "2026-12-03"
              and by_id["K-0002"]["due"] == "2027-03-20"
              and by_id["K-0002"]["status"] == "有効",
              "K-0001=%s / K-0002期限=%s" % (
                  by_id["K-0001"]["status"], by_id["K-0002"]["due"]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # 20. 正本の台帳が汚れていない
    after = file_hash(ORIGINAL_DATA) if os.path.exists(ORIGINAL_DATA) else None
    check("正本 deadlines.json の不変", before == after,
          "テスト前後でチェックサム一致" if before == after else "チェックサムが変わりました")

    print()
    failed = [r for r in results if not r[1]]
    print("合計 %d 件中 %d 件 PASS" % (len(results), len(results) - len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
