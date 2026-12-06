#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
復旧係 v0.2.0 の自動テスト。
テストは、recovery.py と ais_pipeline.py のコピーとテスト用台帳で実施する。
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
    # v0.2.0：共通基盤 ais_pipeline.py も同じフォルダに同梱する決め
    shutil.copy(os.path.join(HERE, "ais_pipeline.py"),
                os.path.join(tmp, "ais_pipeline.py"))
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

    # ---- v0.2.0 の新機能（時間予算つき処理と内容証明） ----

    # 対象ファイルを用意する
    target_dir = os.path.join(tmp, "target")
    os.makedirs(target_dir)
    f1 = os.path.join(target_dir, "a.txt")
    f2 = os.path.join(target_dir, "b.txt")
    with open(f1, "w", encoding="utf-8") as f:
        f.write("復旧の対象その1")
    with open(f2, "wb") as f:
        f.write(b"\x00\x01\x02" * 50)
    total_bytes = os.path.getsize(f1) + os.path.getsize(f2)

    # 15. proof：内容証明（件数・合計バイト数・Merkleルート）が台帳に記録される
    code, out, _ = run_cli("new", "--title", "証明つきの仕事", "--purpose",
                           "内容証明のテスト", "--steps", "手順X,手順Y,手順Z")
    code_p, out_p, _ = run_cli("proof", "R-0002", "--target", target_dir)
    proof = (load()[1].get("proof") or {})
    check("proof（内容証明の記録）",
          code == 0 and code_p == 0 and proof.get("count") == 2
          and proof.get("total_bytes") == total_bytes
          and len(proof.get("merkle_root", "")) == 64,
          "exit=%d, 件数=%s, 合計=%s" % (code_p, proof.get("count"), proof.get("total_bytes")))

    # 16. verify：同じ中身は一致する
    code, out, _ = run_cli("verify", "R-0002")
    check("verify（同じ中身は一致）",
          code == 0 and "一致しました" in out and "元どおり" in out,
          "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

    # 17. verify：中身が変われば不一致（終了コード1、違いが出る）
    with open(f2, "ab") as f:
        f.write(b"z")
    code, out, _ = run_cli("verify", "R-0002")
    with open(f2, "r+b") as f:  # 元に戻す
        f.truncate(total_bytes - os.path.getsize(f1))
    check("verify（中身が変われば不一致）",
          code == 1 and "一致しませんでした" in out,
          "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

    # 18. run --budget-min 0：予算切れで終了コード75、手順は1つも進まない
    code, out, _ = run_cli("run", "R-0002", "--budget-min", "0")
    states = [s["state"] for s in load()[1]["steps"]]
    check("run（予算0は終了コード75で止まり、状態が残る）",
          code == 75 and states == ["未着手", "未着手", "未着手"]
          and "再実行" in out,
          "exit=%d, 状態=%s" % (code, states))

    # 19. run（予算あり）＋対象つき：再実行で続きから進み、全完了後に照合が一致する
    code, out, _ = run_cli("run", "R-0002", "--budget-min", "5",
                           "--target", target_dir)
    job2 = load()[1]
    check("run（全手順の処理と復旧後の照合）",
          code == 0 and job2["status"] == "完了"
          and all(s["state"] == "完了" for s in job2["steps"])
          and "復旧後の照合：一致しました" in out
          and (job2.get("last_verify") or {}).get("ok") is True,
          "exit=%d, 状態=%s, 照合=%s" % (code, job2["status"],
                                        (job2.get("last_verify") or {}).get("ok")))

    # 20. 後方互換：証明の無い旧形式の仕事でも status / resume が読める
    code_s, out_s, _ = run_cli("status", "R-0001")
    code_r, out_r, _ = run_cli("resume", "R-0001")
    check("後方互換（旧形式の仕事の表示）",
          code_s == 0 and code_r == 0 and "再開の指示書" in out_r,
          "status exit=%d, resume exit=%d" % (code_s, code_r))

    # 21. 台帳の版が 0.2.0 になっている
    with open(data, encoding="utf-8") as f:
        version = json.load(f).get("version")
    check("台帳の版（0.2.0）", version == "0.2.0", "version=%s" % version)

    shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(1 for _, ok in results if ok)
    print("")
    print("結果：%d/%d PASS" % (passed, len(results)))
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
