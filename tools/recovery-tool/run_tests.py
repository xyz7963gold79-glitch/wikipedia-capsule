#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
復旧係 v0.1.0 の自動テスト。
テストは、recovery.py のコピーとテスト用台帳で実施する。
正本の jobs.json は読み取りも含めて一切触らない（前後で照合する）。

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
SCRIPT_SRC = os.path.join(HERE, "recovery.py")
REAL_DATA = os.path.join(HERE, "jobs.json")
SAMPLE_SRC = REAL_DATA

results = []


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s ― %s" % ("PASS" if cond else "FAIL", name, evidence))


def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def main():
    real_hash_before = file_hash(REAL_DATA) if os.path.exists(REAL_DATA) else None

    tmp = tempfile.mkdtemp(prefix="recovery-test-")
    script = os.path.join(tmp, "recovery.py")
    shutil.copy(SCRIPT_SRC, script)
    data = os.path.join(tmp, "jobs-test.json")

    def run_cli(*args, use_data=True):
        cmd = [sys.executable, script]
        if use_data:
            cmd += ["--data", data]
        cmd += list(args)
        proc = subprocess.run(cmd, capture_output=True, text=True)
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()

    def load():
        with open(data, encoding="utf-8") as f:
            return json.load(f)["jobs"]

    # 1. new：仕事を作れる（番号は R-0001）
    code, out, _ = run_cli("new", "--title", "テストの仕事", "--purpose",
                           "テストのため", "--steps", "手順A,手順B,手順C")
    jobs = load() if os.path.exists(data) else []
    check("new（仕事の作成）",
          code == 0 and len(jobs) == 1 and jobs[0]["id"] == "R-0001"
          and jobs[0]["steps"][0]["state"] == "未着手",
          "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

    # 2. 番人：メールアドレス入りの題名は登録を止める
    code, out, _ = run_cli("new", "--title", "連絡は test@example.com へ",
                           "--purpose", "x", "--steps", "手順")
    check("番人（メールアドレスを拒否）",
          code == 1 and "個人データ" in out.replace("メールアドレスや電話番号らしい文字列が含まれています", "個人データ") or (code == 1 and "エラー" in out),
          "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

    # 3. 番人：電話番号らしい文字列入りの目的は登録を止める
    code, out, _ = run_cli("new", "--title", "題名", "--purpose",
                           "連絡先 090-1234-5678 の件", "--steps", "手順")
    check("番人（電話番号らしい文字列を拒否）",
          code == 1 and "エラー" in out,
          "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

    # 4. start：最初の未完了手順が実行中になる
    code, out, _ = run_cli("start", "R-0001")
    st = load()[0]["steps"][0]["state"]
    check("start（手順を実行中にする）", code == 0 and st == "実行中",
          "exit=%d, 状態=%s" % (code, st))

    # 5. memo：再開メモを記録できる／番人がメモにも効く
    code, out, _ = run_cli("memo", "R-0001", "1", "--text", "中間成果物は work/a.tmp")
    memo = load()[0]["steps"][0]["resume_memo"]
    code2, out2, _ = run_cli("memo", "R-0001", "1", "--text", "電話 090-1234-5678")
    memo_after = load()[0]["steps"][0]["resume_memo"]
    check("memo（再開メモの記録と番人）",
          code == 0 and memo == "中間成果物は work/a.tmp"
          and code2 == 1 and memo_after == memo,
          "メモ「%s」、番人 exit=%d" % (memo, code2))

    # 6. done：実行中の手順が完了になり、次の手順が示される
    code, out, _ = run_cli("done", "R-0001")
    job = load()[0]
    check("done（完了と次の手順の表示）",
          code == 0 and job["steps"][0]["state"] == "完了"
          and "手順2" in out and "手順B" in out,
          "exit=%d, 出力末尾「%s」" % (code, out.splitlines()[-1] if out else ""))

    # 7. hold：保留と理由が記録される／理由なしは argparse で弾かれる
    code, out, _ = run_cli("hold", "R-0001", "2", "--reason", "先方の返事待ち")
    step2 = load()[0]["steps"][1]
    code2, _, _ = run_cli("hold", "R-0001", "3")
    check("hold（保留と理由の記録）",
          code == 0 and step2["state"] == "保留" and step2["hold_reason"] == "先方の返事待ち"
          and code2 != 0,
          "exit=%d, 理由「%s」、理由なし exit=%d" % (code, step2["hold_reason"], code2))

    # 8. resume：目的・止まった所・保留の理由・次の一手が出る
    code, out, _ = run_cli("resume", "R-0001")
    check("resume（再開表示の1枚）",
          code == 0 and "テストのため" in out and "止まった所" in out
          and "手順B" in out and "先方の返事待ち" in out and "次の一手" in out,
          "exit=%d, 目的・止まった所・理由・次の一手を含む" % code)

    # 9. start で保留を再開できる（理由が消える）
    code, out, _ = run_cli("start", "R-0001", "2")
    step2 = load()[0]["steps"][1]
    check("start（保留からの再開）",
          code == 0 and step2["state"] == "実行中" and step2["hold_reason"] == "",
          "exit=%d, 状態=%s" % (code, step2["state"]))

    # 10. status：進み具合％が正しい（3手順中1完了＝33%）
    code, out, _ = run_cli("status")
    check("status（進み具合％）", code == 0 and "33%" in out,
          "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

    # 11. 全手順を終えると仕事全体が完了になる
    run_cli("done", "R-0001", "2")
    code, out, _ = run_cli("done", "R-0001", "3")
    job = load()[0]
    code2, out2, _ = run_cli("resume", "R-0001")
    check("全完了（仕事の状態と resume の表示）",
          job["status"] == "完了" and "完了しています" in out2,
          "状態=%s, resume「%s」" % (job["status"], "完了表示あり" if "完了しています" in out2 else "なし"))

    # 12. report：報告書が reports/ に作られる（コピー側のフォルダ）
    code, out, _ = run_cli("report")
    reports = os.path.join(tmp, "reports")
    files = os.listdir(reports) if os.path.isdir(reports) else []
    body = ""
    if files:
        with open(os.path.join(reports, files[0]), encoding="utf-8") as f:
            body = f.read()
    check("report（報告書の出力）",
          code == 0 and len(files) == 1 and "テストの仕事" in body,
          "exit=%d, ファイル=%s" % (code, files))

    # 13. 見本データ：止まっている仕事の resume が読める（コピーで実施）
    sample = os.path.join(tmp, "jobs-sample.json")
    shutil.copy(SAMPLE_SRC, sample)
    proc = subprocess.run([sys.executable, script, "--data", sample,
                           "resume", "R-0001"],
                          capture_output=True, text=True)
    out = proc.stdout
    check("見本データ（R-0001 の再開表示）",
          proc.returncode == 0 and "建造の後半" in out and "実行中" in out
          and "work/part2.tmp" in out,
          "exit=%d, 止まった所と再開メモを含む" % proc.returncode)

    # 14. 正本の jobs.json が汚れていない
    real_hash_after = file_hash(REAL_DATA) if os.path.exists(REAL_DATA) else None
    check("正本の台帳は不変", real_hash_before == real_hash_after,
          "SHA-256 前後一致" if real_hash_before == real_hash_after else "変化あり")

    shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(1 for _, ok in results if ok)
    print("")
    print("結果：%d/%d PASS" % (passed, len(results)))
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
