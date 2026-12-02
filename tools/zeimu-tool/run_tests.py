#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
税務資料係（zeimu-tool）v0.1.0 の自動テスト。
テストは道具のコピーを一時フォルダに置いて行う。
正本の records.json は汚さない（前後でチェックサムを照合する）。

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
ORIGINAL_DATA = os.path.join(HERE, "records.json")

results = []


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s ― %s" % ("PASS" if cond else "FAIL", name, evidence))


def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def main():
    before = file_hash(ORIGINAL_DATA) if os.path.exists(ORIGINAL_DATA) else None

    tmp = tempfile.mkdtemp(prefix="zeimu-test-")
    try:
        script = os.path.join(tmp, "zeimu.py")
        shutil.copy(os.path.join(HERE, "zeimu.py"), script)
        data = os.path.join(tmp, "records.json")

        def run(*args):
            proc = subprocess.run(
                [sys.executable, script, "--data", data] + list(args),
                capture_output=True, text=True)
            return proc.returncode, proc.stdout.strip()

        # 1. add：記録を登録できる（番号 Z-0001）
        code, out = run("add", "--date", "2026-12-02", "--category", "通信費",
                        "--amount", "1500", "--payee", "見本の通信会社",
                        "--memo", "12月分の通信費")
        check("add（記録の登録）",
              code == 0 and "Z-0001" in out and "1,500円" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 2. add：別の分類・別の月も登録でき、番号が進む
        code, out = run("add", "--date", "2026-12-03", "--category", "通信費",
                        "--amount", "2500")
        code2, out2 = run("add", "--date", "2026-11-15", "--category", "材料費",
                          "--amount", "3000", "--payee", "見本の材料店")
        check("add（番号の単調増加）",
              code == 0 and "Z-0002" in out and code2 == 0 and "Z-0003" in out2,
              "exit=%d/%d, Z-0002 と Z-0003 を確認" % (code, code2))

        # 3. list：全件が出て、合計も出る
        code, out = run("list")
        check("list（全件と合計）",
              code == 0 and "Z-0001" in out and "Z-0003" in out
              and "合計：3件／7,000円" in out,
              "exit=%d, 出力の末尾「%s」" % (code, out.splitlines()[-1] if out else ""))

        # 4. list --month：月で絞れる
        code, out = run("list", "--month", "2026-12")
        check("list（月で絞り込み）",
              code == 0 and "合計：2件／4,000円" in out and "Z-0003" not in out,
              "exit=%d, 出力の末尾「%s」" % (code, out.splitlines()[-1] if out else ""))

        # 5. list --category：分類で絞れる
        code, out = run("list", "--category", "通信費")
        check("list（分類で絞り込み）",
              code == 0 and "合計：2件／4,000円" in out and "材料費" not in out,
              "exit=%d, 出力の末尾「%s」" % (code, out.splitlines()[-1] if out else ""))

        # 6. total：月ごと・分類ごとの合計が合う
        code, out = run("total")
        check("total（月ごと・分類ごとの合計）",
              code == 0 and "2026-11：3,000円（1件）" in out
              and "2026-12：4,000円（2件）" in out
              and "通信費：4,000円（2件）" in out
              and "材料費：3,000円（1件）" in out
              and "総合計：7,000円（3件）" in out,
              "exit=%d, 出力「%s」" % (code, out.replace("\n", " / ")))

        # 7. total --month：その月の分類別内訳が出る
        code, out = run("total", "--month", "2026-12")
        check("total（月の分類別内訳）",
              code == 0 and "通信費：4,000円（2件）" in out
              and "合計：4,000円（2件）" in out and "材料費" not in out,
              "exit=%d, 出力「%s」" % (code, out.replace("\n", " / ")))

        # 8. pack：材料ファイルができ、合計・件数・分類別内訳が入る
        code, out = run("pack", "--month", "2026-12")
        pack_path = os.path.join(tmp, "reports", "税理士へ渡す材料-2026-12.md")
        body = ""
        if os.path.exists(pack_path):
            with open(pack_path, encoding="utf-8") as f:
                body = f.read()
        check("pack（税理士へ渡す材料の生成）",
              code == 0 and "件数：2件" in body and "合計：4,000円" in body
              and "通信費：4,000円（2件）" in body and "Z-0001" in body
              and "税務の助言は含まれていません" in body,
              "exit=%d, ファイル=%s" % (code, os.path.exists(pack_path)))

        # 9. report：報告書ができ、全体の合計が入る
        code, out = run("report")
        report_dir = os.path.join(tmp, "reports")
        files = [f for f in os.listdir(report_dir) if f.startswith("税務資料報告書-")] \
            if os.path.isdir(report_dir) else []
        body = ""
        if files:
            with open(os.path.join(report_dir, files[0]), encoding="utf-8") as f:
                body = f.read()
        check("report（報告書の出力）",
              code == 0 and len(files) == 1 and "総合計：7,000円" in body,
              "exit=%d, ファイル=%s" % (code, files))

        # 10. 番人：支払先にメールアドレスがあると add が止まる
        code, out = run("add", "--date", "2026-12-05", "--category", "通信費",
                        "--amount", "100", "--payee", "連絡は abc@example.com へ")
        check("番人（メールアドレスで登録を止める）",
              code == 1 and "個人データ" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 11. 番人：メモに電話番号らしい文字列があると add が止まる
        code, out = run("add", "--date", "2026-12-05", "--category", "通信費",
                        "--amount", "100", "--memo", "電話 090-1234-5678 の件")
        check("番人（電話番号で登録を止める）",
              code == 1 and "個人データ" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 12. 異常系：金額が数値でないとエラー
        code, out = run("add", "--date", "2026-12-05", "--category", "通信費",
                        "--amount", "たくさん")
        check("異常系（金額が数値でない）",
              code == 1 and "数値で書いてください" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 13. 異常系：金額が負数だとエラー
        code, out = run("add", "--date", "2026-12-05", "--category", "通信費",
                        "--amount", "-500")
        check("異常系（金額が負数）",
              code == 1 and "0 以上" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 14. 異常系：日付の形が違うとエラー
        code, out = run("add", "--date", "2026/12/05", "--category", "通信費",
                        "--amount", "100")
        check("異常系（日付の形）",
              code == 1 and "YYYY-MM-DD" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 15. 異常系：記録の無い月の pack はエラー
        code, out = run("pack", "--month", "2027-01")
        check("異常系（記録の無い月の材料）",
              code == 1 and "材料は作れません" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 16. 異常系：月の形が違うと total がエラー
        code, out = run("total", "--month", "2026-13")
        check("異常系（月の形）",
              code == 1 and "YYYY-MM" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 17. 台帳の中身：登録した3件だけが残っている（番人・異常系は記録されていない）
        with open(data, encoding="utf-8") as f:
            saved = json.load(f)
        total_amount = sum(r["amount"] for r in saved["records"])
        check("台帳の集計（登録件数と金額の合計）",
              len(saved["records"]) == 3 and total_amount == 7000,
              "記録 %d 件 / 金額合計 %s" % (len(saved["records"]), total_amount))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # 18. 正本の台帳が汚れていない
    after = file_hash(ORIGINAL_DATA) if os.path.exists(ORIGINAL_DATA) else None
    check("正本 records.json の不変", before == after,
          "テスト前後でチェックサム一致" if before == after else "チェックサムが変わりました")

    print()
    failed = [r for r in results if not r[1]]
    print("合計 %d 件中 %d 件 PASS" % (len(results), len(results) - len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
