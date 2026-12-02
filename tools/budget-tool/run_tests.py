#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
予算係（budget-tool）v0.1.0 の自動テスト。
テストは道具のコピーを一時フォルダに置いて行う。
正本の budget.json は汚さない（前後でチェックサムを照合する）。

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
ORIGINAL_DATA = os.path.join(HERE, "budget.json")

results = []


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s ― %s" % ("PASS" if cond else "FAIL", name, evidence))


def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def main():
    before = file_hash(ORIGINAL_DATA) if os.path.exists(ORIGINAL_DATA) else None

    tmp = tempfile.mkdtemp(prefix="budget-test-")
    try:
        script = os.path.join(tmp, "budget.py")
        shutil.copy(os.path.join(HERE, "budget.py"), script)
        data = os.path.join(tmp, "budget.json")

        def run(*args):
            proc = subprocess.run(
                [sys.executable, script, "--data", data] + list(args),
                capture_output=True, text=True)
            return proc.returncode, proc.stdout.strip()

        # 1. set：予算を作れる（既定の警告線 70,90）
        code, out = run("set", "--name", "試験トークン", "--total", "1000",
                        "--unit", "トークン", "--reset", "2026-12-05")
        check("set（予算の作成）",
              code == 0 and "B-0001" in out and "70%" in out and "90%" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 2. use：記録でき、残りと使用率が出る
        code, out = run("use", "B-0001", "--amount", "400", "--memo", "試験の使用")
        check("use（使用の記録と残り表示）",
              code == 0 and "残り 600トークン" in out and "40.0%" in out,
              "exit=%d, 出力「%s」" % (code, out.replace("\n", " / ")))

        # 3. status：一覧に使用率とリセット日までの日数が出る
        code, out = run("status")
        check("status（現況一覧）",
              code == 0 and "使用率 40.0%" in out and "リセット日 2026-12-05" in out
              and "あと" in out and "合計：1件" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 4. 注意の線：70%を越えると「注意」
        code, out = run("use", "B-0001", "--amount", "350")
        check("警告の線・注意（70%超）",
              code == 0 and "75.0%" in out and "注意" in out,
              "exit=%d, 出力「%s」" % (code, out.replace("\n", " / ")))

        # 5. 警告の線：90%を越えると「警告」
        code, out = run("use", "B-0001", "--amount", "200")
        check("警告の線・警告（90%超）",
              code == 0 and "95.0%" in out and "警告" in out,
              "exit=%d, 出力「%s」" % (code, out.replace("\n", " / ")))

        # 6. 超過：100%を越えると「超過」で、残りはマイナス
        code, out = run("use", "B-0001", "--amount", "100")
        check("超過の表示（100%超）",
              code == 0 and "超過" in out and "残り -50トークン" in out,
              "exit=%d, 出力「%s」" % (code, out.replace("\n", " / ")))

        # 7. show：内訳と履歴が出る
        code, out = run("show", "B-0001")
        check("show（内訳と履歴）",
              code == 0 and "使用の記録：4件" in out and "試験の使用" in out,
              "exit=%d, 履歴4件とメモを確認" % code)

        # 8. report：報告書ファイルが reports/ にでき、中身に現況が入る
        code, out = run("report")
        report_dir = os.path.join(tmp, "reports")
        files = os.listdir(report_dir) if os.path.isdir(report_dir) else []
        body = ""
        if files:
            with open(os.path.join(report_dir, files[0]), encoding="utf-8") as f:
                body = f.read()
        check("report（報告書の出力）",
              code == 0 and len(files) == 1 and "試験トークン" in body
              and "使用率：105.0%" in body,
              "exit=%d, ファイル=%s" % (code, files))

        # 9. 番人：分類メモにメールアドレスがあると set が止まる
        code, out = run("set", "--name", "悪い予算", "--total", "100",
                        "--unit", "円", "--memo", "連絡は abc@example.com へ")
        check("番人（メールアドレスで登録を止める）",
              code == 1 and "個人データ" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 10. 番人：使用メモに電話番号らしい文字列があると use が止まる
        code, out = run("use", "B-0001", "--amount", "10",
                        "--memo", "電話 090-1234-5678 の件")
        check("番人（電話番号で記録を止める）",
              code == 1 and "個人データ" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 11. 異常系：無い予算への use はエラー
        code, out = run("use", "B-9999", "--amount", "10")
        check("異常系（無い予算）",
              code == 1 and "台帳にありません" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 12. 異常系：総量 0 はエラー
        code, out = run("set", "--name", "ゼロ予算", "--total", "0", "--unit", "円")
        check("異常系（総量0）",
              code == 1 and "0 より大きい" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 13. 台帳の中身：使用の集計が合っている
        with open(data, encoding="utf-8") as f:
            saved = json.load(f)
        total_used = sum(h["amount"] for h in saved["budgets"][0]["history"])
        check("台帳の集計（使用済みの合計）",
              len(saved["budgets"]) == 1 and total_used == 1050,
              "予算 %d 件 / 使用済み合計 %s" % (len(saved["budgets"]), total_used))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # 14. 正本の台帳が汚れていない
    after = file_hash(ORIGINAL_DATA) if os.path.exists(ORIGINAL_DATA) else None
    check("正本 budget.json の不変", before == after,
          "テスト前後でチェックサム一致" if before == after else "チェックサムが変わりました")

    print()
    failed = [r for r in results if not r[1]]
    print("合計 %d 件中 %d 件 PASS" % (len(results), len(results) - len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
