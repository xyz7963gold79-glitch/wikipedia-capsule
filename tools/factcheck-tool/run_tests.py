#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
裏取り係（factcheck-tool）v0.1.0 の自動テスト。
テストは道具のコピーを一時フォルダに置いて行う。
正本の facts.json は汚さない（前後でチェックサムを照合する）。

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
ORIGINAL_DATA = os.path.join(HERE, "facts.json")

results = []


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s ― %s" % ("PASS" if cond else "FAIL", name, evidence))


def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def main():
    before = file_hash(ORIGINAL_DATA) if os.path.exists(ORIGINAL_DATA) else None

    tmp = tempfile.mkdtemp(prefix="factcheck-test-")
    try:
        script = os.path.join(tmp, "factcheck.py")
        shutil.copy(os.path.join(HERE, "factcheck.py"), script)
        data = os.path.join(tmp, "facts.json")

        def run(*args):
            proc = subprocess.run(
                [sys.executable, script, "--data", data] + list(args),
                capture_output=True, text=True)
            return proc.returncode, proc.stdout.strip()

        # 1. add：主張と出典を登録でき、状態は未確認で始まる
        code, out = run("add", "--claim", "試験の登録者は3人", "--source", "試験用の記録",
                        "--category", "試験")
        check("add（登録・未確認で開始）",
              code == 0 and "F-0001" in out and "未確認" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 2. unchecked：未確認の一覧に出る
        code, out = run("unchecked")
        check("unchecked（未確認の一覧）",
              code == 0 and "F-0001" in out and "未確認：1件" in out,
              "exit=%d, 出力「%s」" % (code, out.replace("\n", " / ")))

        # 3. verify：確認済みになり、確認日と方法が残る
        code, out = run("verify", "F-0001", "--method", "試験用の台帳で数えた",
                        "--date", "2026-12-02")
        check("verify（確認済み・確認日と方法）",
              code == 0 and "確認済みにしました" in out and "2026-12-02" in out
              and "試験用の台帳で数えた" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 4. show：全文に確認の方法が出る
        code, out = run("show", "F-0001")
        check("show（全文表示）",
              code == 0 and "確認の方法：試験用の台帳で数えた" in out
              and "確認日 2026-12-02" in out,
              "exit=%d, 出力「%s」" % (code, out.replace("\n", " / ")))

        # 5. unchecked：確認済みになったので未確認は無し
        code, out = run("unchecked")
        check("unchecked（確認後は空）",
              code == 0 and "未確認の記録はありません" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 6. deny：2件目を登録して否定にし、記録が残る
        code, out = run("add", "--claim", "試験の売上は9円", "--source", "伝聞")
        code2, out2 = run("deny", "F-0002", "--reason", "公式の記録では別の数字だった",
                          "--date", "2026-12-02")
        check("deny（否定・理由つき）",
              code == 0 and code2 == 0 and "否定にしました" in out2
              and "公式の記録では別の数字だった" in out2,
              "exit=%d, 出力「%s」" % (code2, out2.splitlines()[0] if out2 else ""))

        # 7. list：状態ごとの件数が出て、否定の記録も残っている
        code, out = run("list")
        check("list（件数と否定の残存）",
              code == 0 and "合計：2件（未確認 0／確認済み 1／否定 1）" in out
              and "F-0002" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[-1] if out else ""))

        # 8. search：語で探せる
        code, out = run("search", "公式の記録")
        check("search（否定の理由から検索）",
              code == 0 and "F-0002" in out and "検索結果：1件" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[-1] if out else ""))

        # 9. report：報告書が reports/ にでき、中身に状態別の記録が入る
        code, out = run("report")
        report_dir = os.path.join(tmp, "reports")
        files = os.listdir(report_dir) if os.path.isdir(report_dir) else []
        body = ""
        if files:
            with open(os.path.join(report_dir, files[0]), encoding="utf-8") as f:
                body = f.read()
        check("report（報告書の出力）",
              code == 0 and len(files) == 1 and "試験の登録者は3人" in body
              and "確認日：2026-12-02" in body and "否定の理由：公式の記録では別の数字だった" in body,
              "exit=%d, ファイル=%s" % (code, files))

        # 10. 番人：主張にメールアドレスがあると add が止まる
        code, out = run("add", "--claim", "連絡は abc@example.com へ", "--source", "伝聞")
        check("番人（メールアドレスで登録を止める）",
              code == 1 and "個人データ" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 11. 番人：出典に電話番号らしい文字列があると add が止まる
        code, out = run("add", "--claim", "試験の主張", "--source", "電話 090-1234-5678 の話")
        check("番人（電話番号で登録を止める）",
              code == 1 and "個人データ" in out,
              "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

        # 12. 異常系：無い番号への verify はエラー
        code, out = run("verify", "F-9999", "--method", "何か")
        check("異常系（無い番号）",
              code == 1 and "台帳にありません" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 13. 異常系：確認済みの物をもう一度 verify するとエラー
        code, out = run("verify", "F-0001", "--method", "もう一度")
        check("異常系（二重の確認）",
              code == 1 and "すでに確認済みです" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 14. 異常系：否定の物を verify するとエラー（記録は残る）
        code, out = run("verify", "F-0002", "--method", "何か")
        check("異常系（否定の確認）",
              code == 1 and "否定になっています" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 15. 異常系：出典が空だと add が止まる（出典は必須）
        code, out = run("add", "--claim", "出典のない主張", "--source", "  ")
        check("異常系（出典なし）",
              code == 1 and "出典が空です" in out,
              "exit=%d, 出力「%s」" % (code, out))

        # 16. 台帳の中身：番号が単調増加し、状態が正しく残っている
        with open(data, encoding="utf-8") as f:
            saved = json.load(f)
        facts = saved["facts"]
        check("台帳の中身（番号と状態）",
              [f["id"] for f in facts] == ["F-0001", "F-0002"]
              and facts[0]["status"] == "確認済み" and facts[1]["status"] == "否定"
              and facts[1]["deny_reason"] == "公式の記録では別の数字だった",
              "台帳 %d 件 / 状態 %s" % (len(facts), [f["status"] for f in facts]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # 17. 正本の台帳が汚れていない
    after = file_hash(ORIGINAL_DATA) if os.path.exists(ORIGINAL_DATA) else None
    check("正本 facts.json の不変", before == after,
          "テスト前後でチェックサム一致" if before == after else "チェックサムが変わりました")

    print()
    failed = [r for r in results if not r[1]]
    print("合計 %d 件中 %d 件 PASS" % (len(results), len(results) - len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
