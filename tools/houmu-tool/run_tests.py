#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
法務資料係（houmu-tool）v0.1.0 の自動テスト。
テストは道具のコピーを一時フォルダに置いて行う。
正本の contracts.json は汚さない（前後でチェックサムを照合する）。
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
ORIGINAL_DATA = os.path.join(HERE, "contracts.json")

results = []


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s ― %s" % ("PASS" if cond else "FAIL", name, evidence))


def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def main():
    before = file_hash(ORIGINAL_DATA) if os.path.exists(ORIGINAL_DATA) else None

    tmp = tempfile.mkdtemp(prefix="houmu-test-")
    try:
        script = os.path.join(tmp, "houmu.py")
        shutil.copy(os.path.join(HERE, "houmu.py"), script)
        data = os.path.join(tmp, "contracts.json")

        def run(today, *args):
            proc = subprocess.run(
                [sys.executable, script, "--data", data, "--today", today] + list(args),
                capture_output=True, text=True)
            return proc.returncode, proc.stdout.strip()

        # 1. add：契約を登録できる
        code, out = run("2026-12-02", "add", "--name", "試験の回線契約", "--partner", "試験通信",
                        "--signed", "2026-04-01", "--due", "2026-12-20",
                        "--location", "/tmp/docs/kaisen.pdf", "--category", "契約")
        check("add（契約の登録）",
              code == 0 and "H-0001" in out and "試験の回線契約" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 2. add：番号が単調増加する（周期つき）
        code, out = run("2026-12-02", "add", "--name", "試験の月額サービス", "--partner", "試験クラウド",
                        "--due", "2026-12-12", "--cycle", "毎月")
        check("add（番号の単調増加）",
              code == 0 and "H-0002" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 3. add：期限なしの契約も登録できる
        code, out = run("2026-12-02", "add", "--name", "試験の無期限の覚書", "--partner", "試験商店")
        check("add（期限なし）",
              code == 0 and "H-0003" in out and "期限 なし" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 4. list：全件と合計が出る
        code, out = run("2026-12-02", "list")
        check("list（一覧と合計）",
              code == 0 and "合計：3件" in out and "あと18日" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[-1] if out else ""))

        # 5. show：詳細（相手・結んだ日・置き場所）が出る
        code, out = run("2026-12-02", "show", "H-0001")
        check("show（詳細表示）",
              code == 0 and "相手：試験通信" in out and "結んだ日：2026-04-01" in out
              and "文書の置き場所：/tmp/docs/kaisen.pdf" in out,
              "exit=%d, 出力「%s」" % (code, out.replace("\n", " / ")))

        # 6. due：近い期限が拾える（警告30日以内）
        code, out = run("2026-12-02", "due")
        check("due（近い期限の拾い出し）",
              code == 0 and "H-0001" in out and "H-0002" in out and "【近い】" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 7. due：遠い期限は拾われない
        code, out = run("2026-12-02", "add", "--name", "試験の遠い契約", "--partner", "試験保険",
                        "--due", "2027-12-31")
        code2, out2 = run("2026-12-02", "due")
        check("due（遠い期限は出ない）",
              code == 0 and code2 == 0 and "H-0004" not in out2,
              "exit=%d, due出力「%s」" % (code2, out2.splitlines()[0] if out2 else ""))

        # 8. due：過ぎた期限は【超過】で拾える
        code, out = run("2026-12-02", "add", "--name", "試験の過ぎた契約", "--partner", "試験リース",
                        "--due", "2026-11-01")
        code2, out2 = run("2026-12-02", "due")
        check("due（過ぎた期限と超過表示）",
              code == 0 and code2 == 0 and "31日超過" in out2 and "【超過】" in out2,
              "exit=%d, due出力「%s」" % (code2, out2.splitlines()[0] if out2 else ""))

        # 9. due：警告日数のカスタム（warn-days 3 なら 10日先は出ない）
        code, out = run("2026-12-02", "add", "--name", "試験の警告日数", "--partner", "試験警備",
                        "--due", "2026-12-12", "--warn-days", "3")
        code2, out2 = run("2026-12-02", "due")
        check("警告日数（カスタムの線引き）",
              code == 0 and code2 == 0 and "試験の警告日数" not in out2,
              "exit=%d, due出力「%s」" % (code2, out2.splitlines()[0] if out2 else ""))

        # 10. 周期：過ぎた毎月期限は直近の到来日で数える（2026-12-12 → 2027-02-12）
        code, out = run("2027-02-01", "show", "H-0002")
        check("周期（直近の到来日の計算）",
              code == 0 and "直近の到来日 2027-02-12" in out and "あと11日" in out,
              "exit=%d, 出力「%s」" % (code, out.replace("\n", " / ")))

        # 11. index：名前と置き場所だけが並ぶ
        code, out = run("2026-12-02", "index")
        check("index（所在の一覧）",
              code == 0 and "文書の所在の一覧" in out
              and "/tmp/docs/kaisen.pdf" in out and "（置き場所の記録なし）" in out
              and "試験通信" not in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 12. report：報告書ができ、中身に件数と所在が入る
        code, out = run("2026-12-02", "report")
        report_dir = os.path.join(tmp, "reports")
        files = os.listdir(report_dir) if os.path.isdir(report_dir) else []
        body = ""
        if files:
            with open(os.path.join(report_dir, files[0]), encoding="utf-8") as f:
                body = f.read()
        check("report（報告書の出力）",
              code == 0 and len(files) == 1 and "契約の記録：6件" in body
              and "文書の所在" in body and "/tmp/docs/kaisen.pdf" in body
              and "契約の解釈や法務の助言はしません" in body,
              "exit=%d, ファイル=%s" % (code, files))

        # 13. 番人：相手にメールアドレスがあると add が止まる
        code, out = run("2026-12-02", "add", "--name", "普通の契約",
                        "--partner", "連絡は abc@example.com へ")
        check("番人（相手のメールアドレスで登録を止める）",
              code == 1 and "個人データ" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 14. 番人：メモに電話番号らしい文字列があると add が止まる
        code, out = run("2026-12-02", "add", "--name", "普通の契約", "--partner", "普通の会社",
                        "--memo", "担当への電話 090-1234-5678")
        check("番人（メモの電話番号で登録を止める）",
              code == 1 and "個人データ" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 15. 異常系：期限の形が違うとエラー
        code, out = run("2026-12-02", "add", "--name", "普通の契約", "--partner", "普通の会社",
                        "--due", "2026/12/31")
        check("異常系（期限の形式）",
              code == 1 and "YYYY-MM-DD" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 16. 異常系：結んだ日の形が違うとエラー
        code, out = run("2026-12-02", "add", "--name", "普通の契約", "--partner", "普通の会社",
                        "--signed", "2026年4月1日")
        check("異常系（結んだ日の形式）",
              code == 1 and "YYYY-MM-DD" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 17. 異常系：周期だけあって期限が無いとエラー
        code, out = run("2026-12-02", "add", "--name", "普通の契約", "--partner", "普通の会社",
                        "--cycle", "毎月")
        check("異常系（周期には期限が要る）",
              code == 1 and "期限（最初の到来日）も書いてください" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 18. 異常系：無い契約への show はエラー
        code, out = run("2026-12-02", "show", "H-9999")
        check("異常系（無い契約）",
              code == 1 and "台帳にありません" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 19. 異常系：相手が空だとエラー
        code, out = run("2026-12-02", "add", "--name", "普通の契約", "--partner", " ")
        check("異常系（相手が空）",
              code == 1 and "相手が空です" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 20. 台帳の中身：登録した内容が正しく残っている
        with open(data, encoding="utf-8") as f:
            saved = json.load(f)
        by_id = {c["id"]: c for c in saved["contracts"]}
        check("台帳の中身（登録内容の保持）",
              by_id["H-0001"]["partner"] == "試験通信"
              and by_id["H-0001"]["signed"] == "2026-04-01"
              and by_id["H-0001"]["location"] == "/tmp/docs/kaisen.pdf"
              and by_id["H-0002"]["cycle"] == "毎月"
              and by_id["H-0002"]["due"] == "2026-12-12",
              "H-0001相手=%s / H-0002周期=%s" % (
                  by_id["H-0001"]["partner"], by_id["H-0002"]["cycle"]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # 21. 正本の台帳が汚れていない
    after = file_hash(ORIGINAL_DATA) if os.path.exists(ORIGINAL_DATA) else None
    check("正本 contracts.json の不変", before == after,
          "テスト前後でチェックサム一致" if before == after else "チェックサムが変わりました")

    print()
    failed = [r for r in results if not r[1]]
    print("合計 %d 件中 %d 件 PASS" % (len(results), len(results) - len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
