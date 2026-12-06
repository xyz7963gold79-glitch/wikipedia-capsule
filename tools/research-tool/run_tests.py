#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
リサーチ係 v0.1.0 の自動テスト。
テスト用の台帳コピーだけで行い、正本の research.json は一切触りません。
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
SCRIPT_SRC = os.path.join(HERE, "research.py")
REAL_LEDGER = os.path.join(HERE, "research.json")
results = []


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s - %s" % ("PASS" if cond else "FAIL", name, evidence))


def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def main():
    real_hash_before = file_hash(REAL_LEDGER) if os.path.exists(REAL_LEDGER) else None
    tmp = tempfile.mkdtemp(prefix="research-test-")
    script = os.path.join(tmp, "research.py")
    shutil.copy(SCRIPT_SRC, script)
    ledger = os.path.join(tmp, "research-test.json")

    def run_cli(*args):
        cmd = [sys.executable, script, "--ledger", ledger] + list(args)
        proc = subprocess.run(cmd, capture_output=True, text=True)
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()

    def load_ledger():
        with open(ledger, encoding="utf-8") as f:
            return json.load(f)

    try:
        code, out, _ = run_cli("new", "--id", "R-0001", "--title", "テスト調査",
                               "--question", "対象は残っているか？")
        data = load_ledger()
        case = data["cases"][0] if data.get("cases") else {}
        check("new（調査の開始と台帳の作成）",
              code == 0 and case.get("id") == "R-0001" and case.get("status") == "調査中"
              and data.get("version") == "0.1.0",
              "exit=%d, 状態=%s, 版=%s" % (code, case.get("status"), data.get("version")))

        code, out, _ = run_cli("new", "--id", "R-0001", "--title", "重複", "--question", "重複")
        check("new（同じIDは拒否）", code == 1 and "NG" in out, "exit=%d" % code)

        run_cli("scope", "R-0001", "--item", "この機械のフォルダ全体")
        code, out, _ = run_cli("scope", "R-0001", "--item", "Google Driveのフォルダ")
        case = load_ledger()["cases"][0]
        check("scope（調査対象の整理）", code == 0 and len(case["scope"]) == 2,
              "件数=%d" % len(case["scope"]))

        code, out, _ = run_cli("fact", "R-0001", "--text", "出典なしの事実", "--source", "1")
        case = load_ledger()["cases"][0]
        check("fact（出典が無い事実は登録できない）",
              code == 1 and "NG" in out and len(case["facts"]) == 0,
              "exit=%d, 事実件数=%d" % (code, len(case["facts"])))

        code, out, _ = run_cli("source", "R-0001", "--location", "https://example.com/official",
                               "--title", "公式ページ", "--note", "仕様の確認", "--checked", "2026-12-06")
        case = load_ledger()["cases"][0]
        src = case["sources"][0] if case["sources"] else {}
        check("source（出典の登録）",
              code == 0 and src.get("n") == 1 and src.get("location") == "https://example.com/official"
              and src.get("checked") == "2026-12-06",
              "番号=%s, 場所=%s" % (src.get("n"), src.get("location")))

        code, out, _ = run_cli("fact", "R-0001", "--text", "対象は残っている", "--source", "1")
        case = load_ledger()["cases"][0]
        fact = case["facts"][0] if case["facts"] else {}
        check("fact（出典つきで記録）",
              code == 0 and fact.get("source_n") == 1
              and fact.get("source_location") == "https://example.com/official",
              "出典番号=%s" % fact.get("source_n"))

        code, out, _ = run_cli("fact", "R-0001", "--text", "場所指定の事実",
                               "--source", "https://example.com/official")
        case = load_ledger()["cases"][0]
        check("fact（出典は場所の文字列でも指定できる）",
              code == 0 and len(case["facts"]) == 2, "事実件数=%d" % len(case["facts"]))

        code, out, _ = run_cli("guess", "R-0001", "--text", "たぶん来週には増える")
        case = load_ledger()["cases"][0]
        check("guess（推測は分けて記録）",
              code == 0 and len(case["guesses"]) == 1 and len(case["facts"]) == 2,
              "推測=%d件, 事実=%d件" % (len(case["guesses"]), len(case["facts"])))

        report_path = os.path.join(tmp, "report.md")
        code, out, _ = run_cli("report", "R-0001", "--out", report_path)
        text = open(report_path, encoding="utf-8").read() if os.path.exists(report_path) else ""
        check("report（調査記録の形：結論・線引き・出典）",
              code == 0 and "## 結論（事実）" in text and "## 事実と推測の線引き" in text
              and "## 出典" in text and "https://example.com/official" in text
              and "（推測）たぶん来週には増える" in text
              and "対象は残っている（出典：https://example.com/official）" in text,
              "節の有無と出典表記を確認")

        code, out, _ = run_cli("done", "R-0001")
        case = load_ledger()["cases"][0]
        check("done（調査の完了）", code == 0 and case.get("status") == "完了",
              "状態=%s" % case.get("status"))

        code, out, _ = run_cli("check")
        check("check（点検：異常0件）", code == 0 and "異常0件" in out, "exit=%d" % code)

        code, out, _ = run_cli("list")
        check("list（一覧表示）", code == 0 and "R-0001" in out and "出典 1件" in out,
              "表示=%s" % out[:60])

        # 出典の無い事実を台帳へ直接混ぜた場合に、check が異常として拾う事
        data = load_ledger()
        data["cases"][0]["facts"].append(
            {"text": "混ぜ込んだ事実", "source_n": 99, "source_location": "?", "recorded": "2026-12-06"})
        with open(ledger, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        code, out, _ = run_cli("check")
        check("check（出典の無い事実を検出）", code == 1 and "異常" in out, "exit=%d" % code)

        real_hash_after = file_hash(REAL_LEDGER) if os.path.exists(REAL_LEDGER) else None
        check("正本の台帳は不変", real_hash_before == real_hash_after,
              "前後一致=%s" % (real_hash_before == real_hash_after))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    passed = sum(1 for _, ok in results if ok)
    print("")
    print("結果：%d/%d PASS" % (passed, len(results)))
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
