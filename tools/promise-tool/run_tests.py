#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
約束係（promise-tool）v0.1.0 の自動テスト。
テストは道具のコピーを一時フォルダに置いて行う。
正本の promises.json は汚さない（前後でチェックサムを照合する）。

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
ORIGINAL_DATA = os.path.join(HERE, "promises.json")

results = []


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s ― %s" % ("PASS" if cond else "FAIL", name, evidence))


def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def main():
    before = file_hash(ORIGINAL_DATA) if os.path.exists(ORIGINAL_DATA) else None

    tmp = tempfile.mkdtemp(prefix="promise-test-")
    try:
        script = os.path.join(tmp, "promise.py")
        shutil.copy(os.path.join(HERE, "promise.py"), script)
        data = os.path.join(tmp, "promises.json")

        def run(*args):
            proc = subprocess.run(
                [sys.executable, script, "--data", data] + list(args),
                capture_output=True, text=True)
            return proc.returncode, proc.stdout.strip()

        # 1. make：約束を登録できる
        code, out = run("make", "--text", "試験の約束その1", "--partner", "試験の相手",
                        "--condition", "条件が来た時", "--due", "2026-12-31",
                        "--memo", "試験")
        check("make（約束の登録）",
              code == 0 and "P-0001" in out and "試験の約束その1" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 2. make：番号が単調増加する
        code, out = run("make", "--text", "試験の約束その2", "--partner", "試験の相手",
                        "--condition", "常時")
        check("make（番号の単調増加）",
              code == 0 and "P-0002" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 3. list：一覧に2件出る
        code, out = run("list")
        check("list（一覧）",
              code == 0 and "P-0001" in out and "P-0002" in out and "合計：2件" in out,
              "exit=%d, 合計行「%s」" % (code, out.splitlines()[-1] if out else ""))

        # 4. show：詳細に作成日が出る
        code, out = run("show", "P-0001")
        check("show（詳細）",
              code == 0 and "作成日" in out and "期限 2026-12-31" in out,
              "exit=%d, 出力「%s」" % (code, out.replace("\n", " / ")))

        # 5. pending：未達は2件
        code, out = run("pending")
        check("pending（未達の一覧）",
              code == 0 and "未達の約束：2件" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 6. done：果たした記録が付く
        code, out = run("done", "P-0001", "--date", "2026-12-05", "--memo", "果たした一言")
        check("done（果たした記録）",
              code == 0 and "果たした記録を付けました" in out and "2026-12-05" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 7. pending：果たした後は未達が1件になる
        code, out = run("pending")
        check("pending（履行後の未達）",
              code == 0 and "未達の約束：1件" in out and "P-0002" in out and "P-0001" not in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 8. done の付け直しはエラー
        code, out = run("done", "P-0001")
        check("異常系（doneの付け直し）",
              code == 1 and "すでに" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 9. broken：果たせなかった記録が理由つきで付く
        code, out = run("broken", "P-0002", "--reason", "試験の理由", "--date", "2026-12-06")
        check("broken（果たせなかった記録）",
              code == 0 and "果たせなかった記録を付けました" in out and "試験の理由" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 10. pending：全て決着したら未達なし
        code, out = run("pending")
        check("pending（決着後）",
              code == 0 and "未達の約束は、ありません" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 11. report：報告書ができ、中身に状態別の件数が入る
        code, out = run("report")
        report_dir = os.path.join(tmp, "reports")
        files = os.listdir(report_dir) if os.path.isdir(report_dir) else []
        body = ""
        if files:
            with open(os.path.join(report_dir, files[0]), encoding="utf-8") as f:
                body = f.read()
        check("report（報告書の出力）",
              code == 0 and len(files) == 1 and "果たした 1件" in body
              and "果たせなかった 1件" in body and "試験の理由" in body,
              "exit=%d, ファイル=%s" % (code, files))

        # 12. 番人：内容にメールアドレスがあると make が止まる
        code, out = run("make", "--text", "連絡は abc@example.com へ", "--partner", "相手",
                        "--condition", "常時")
        check("番人（メールアドレスで登録を止める）",
              code == 1 and "個人データ" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 13. 番人：相手に電話番号らしい文字列があると make が止まる
        code, out = run("make", "--text", "普通の約束", "--partner", "電話 090-1234-5678",
                        "--condition", "常時")
        check("番人（電話番号で登録を止める）",
              code == 1 and "個人データ" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 14. 異常系：無い約束への show はエラー
        code, out = run("show", "P-9999")
        check("異常系（無い約束）",
              code == 1 and "台帳にありません" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 15. 異常系：期限の形が違うとエラー
        code, out = run("make", "--text", "普通の約束", "--partner", "相手",
                        "--condition", "常時", "--due", "2026/12/31")
        check("異常系（期限の形式）",
              code == 1 and "YYYY-MM-DD" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 16. 台帳の中身：状態が正しく残っている
        with open(data, encoding="utf-8") as f:
            saved = json.load(f)
        by_id = {p["id"]: p for p in saved["promises"]}
        check("台帳の中身（状態と記録）",
              len(saved["promises"]) == 2
              and by_id["P-0001"]["status"] == "果たした"
              and by_id["P-0001"]["done_date"] == "2026-12-05"
              and by_id["P-0002"]["status"] == "果たせなかった"
              and by_id["P-0002"]["broken_reason"] == "試験の理由",
              "約束 %d 件 / P-0001=%s / P-0002=%s" % (
                  len(saved["promises"]),
                  by_id["P-0001"]["status"], by_id["P-0002"]["status"]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # 17. 正本の台帳が汚れていない
    after = file_hash(ORIGINAL_DATA) if os.path.exists(ORIGINAL_DATA) else None
    check("正本 promises.json の不変", before == after,
          "テスト前後でチェックサム一致" if before == after else "チェックサムが変わりました")

    print()
    failed = [r for r in results if not r[1]]
    print("合計 %d 件中 %d 件 PASS" % (len(results), len(results) - len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
