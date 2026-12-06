#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
システムネットワーク管理係 v0.1.0 の自動テスト。
テスト用の台帳コピーだけで行い、正本の sysnet.json は一切触りません。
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
SCRIPT_SRC = os.path.join(HERE, "sysnet.py")
REAL_LEDGER = os.path.join(HERE, "sysnet.json")
results = []


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s - %s" % ("PASS" if cond else "FAIL", name, evidence))


def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def main():
    real_hash_before = file_hash(REAL_LEDGER) if os.path.exists(REAL_LEDGER) else None
    tmp = tempfile.mkdtemp(prefix="sysnet-test-")
    script = os.path.join(tmp, "sysnet.py")
    shutil.copy(SCRIPT_SRC, script)
    ledger = os.path.join(tmp, "sysnet-test.json")

    def run_cli(*args):
        cmd = [sys.executable, script, "--ledger", ledger] + list(args)
        proc = subprocess.run(cmd, capture_output=True, text=True)
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()

    def load_ledger():
        with open(ledger, encoding="utf-8") as f:
            return json.load(f)

    try:
        code, out, _ = run_cli("new", "--id", "N-0001", "--title", "テスト案件",
                               "--problem", "ファイルが消えたように見える",
                               "--unknown", "本当に消えたのか、どこかに残っていないか")
        data = load_ledger()
        case = data["cases"][0] if data.get("cases") else {}
        check("new（案件の登録と台帳の作成）",
              code == 0 and case.get("id") == "N-0001" and case.get("status") == "対応中"
              and case.get("problem") == "ファイルが消えたように見える"
              and data.get("version") == "0.1.0",
              "exit=%d, 状態=%s, 版=%s" % (code, case.get("status"), data.get("version")))

        code, out, _ = run_cli("new", "--id", "N-0001", "--title", "重複",
                               "--problem", "重複", "--unknown", "重複")
        check("new（同じIDは拒否）", code == 1 and "NG" in out, "exit=%d" % code)

        code, out, _ = run_cli("place", "N-0001", "--name", "この機械のフォルダ", "--kind", "保存場所")
        run_cli("place", "N-0001", "--name", "クラウドの控え", "--kind", "控え")
        case = load_ledger()["cases"][0]
        check("place（確認場所の登録）",
              code == 0 and len(case["places"]) == 2
              and case["places"][0]["kind"] == "保存場所" and case["places"][0]["result"] is None,
              "件数=%d" % len(case["places"]))

        code, out, _ = run_cli("place", "N-0001", "--name", "変な種類", "--kind", "不明")
        check("place（種類の決めを守る）", code == 1 and "NG" in out, "exit=%d" % code)

        code, out, _ = run_cli("fact", "N-0001", "--text", "根拠なしの事実", "--place", "1")
        case = load_ledger()["cases"][0]
        check("fact（未確認の場所は根拠にできない）",
              code == 1 and "NG" in out and len(case["facts"]) == 0,
              "exit=%d, 事実件数=%d" % (code, len(case["facts"])))

        code, out, _ = run_cli("result", "N-0001", "--place", "9", "--status", "あった")
        check("result（無い場所への結果は拒否）", code == 1 and "NG" in out, "exit=%d" % code)

        code, out, _ = run_cli("result", "N-0001", "--place", "1", "--status", "なかった",
                               "--note", "フォルダ全体を検索して無し")
        case = load_ledger()["cases"][0]
        res = case["places"][0].get("result") or {}
        check("result（確認結果の記録）",
              code == 0 and res.get("status") == "なかった" and "検索" in res.get("note", ""),
              "結果=%s" % res.get("status"))

        code, out, _ = run_cli("result", "N-0001", "--place", "クラウドの控え", "--status", "あった",
                               "--note", "全件照合で存在を確認")
        case = load_ledger()["cases"][0]
        check("result（場所は名前でも指定できる）",
              code == 0 and case["places"][1]["result"]["status"] == "あった",
              "結果=%s" % case["places"][1]["result"]["status"])

        code, out, _ = run_cli("fact", "N-0001", "--text", "対象は控えに全量残っている", "--place", "2")
        case = load_ledger()["cases"][0]
        fact = case["facts"][0] if case["facts"] else {}
        check("fact（確認済みの場所を根拠に記録）",
              code == 0 and fact.get("place_n") == 2
              and fact.get("place_name") == "クラウドの控え"
              and fact.get("place_result") == "あった",
              "根拠の場所=%s" % fact.get("place_n"))

        code, out, _ = run_cli("guess", "N-0001", "--text", "たぶん他の控えにもある")
        case = load_ledger()["cases"][0]
        check("guess（見立ては分けて記録）",
              code == 0 and len(case["guesses"]) == 1 and len(case["facts"]) == 1,
              "見立て=%d件, 事実=%d件" % (len(case["guesses"]), len(case["facts"])))

        report_path = os.path.join(tmp, "report.md")
        code, out, _ = run_cli("report", "N-0001", "--out", report_path)
        text = open(report_path, encoding="utf-8").read() if os.path.exists(report_path) else ""
        check("report（案件記録の形：確認結果・事実・見立て・決着）",
              code == 0 and "## 確認の結果（総当たり）" in text
              and "## 事実として言えること" in text
              and "（見立て）たぶん他の控えにもある" in text
              and "クラウドの控え" in text and "（まだ決着していません）" in text,
              "節の有無と根拠表記を確認")

        code, out, _ = run_cli("resolve", "N-0001", "--outcome", "未解決", "--reason", "理由だけ")
        check("resolve（未解決は次の手が必須）", code == 1 and "NG" in out, "exit=%d" % code)

        code, out, _ = run_cli("resolve", "N-0001", "--outcome", "解決",
                               "--reason", "控えに全量残っている事を実物で確認した")
        case = load_ledger()["cases"][0]
        check("resolve（決着の記録）",
              code == 0 and case.get("status") == "解決"
              and case["resolution"]["outcome"] == "解決",
              "状態=%s" % case.get("status"))

        code, out, _ = run_cli("check")
        check("check（点検：異常0件）", code == 0 and "異常0件" in out, "exit=%d" % code)

        code, out, _ = run_cli("list")
        check("list（一覧表示）", code == 0 and "N-0001" in out and "確認済み 2件" in out,
              "表示=%s" % out[:60])

        # 根拠の無い事実を台帳へ直接混ぜた場合に、check が異常として拾う事
        data = load_ledger()
        data["cases"][0]["facts"].append(
            {"text": "混ぜ込んだ事実", "place_n": 99, "place_name": "?", "place_result": "あった", "recorded": "2026-12-06"})
        with open(ledger, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        code, out, _ = run_cli("check")
        check("check（根拠の無い事実を検出）", code == 1 and "異常" in out, "exit=%d" % code)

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
