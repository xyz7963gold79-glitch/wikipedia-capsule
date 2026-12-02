#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
決定係 v0.1.0 の自動テスト。
テストは、decision.py のコピーとテスト用台帳で実施する。
正本の decisions.json は読み取りも含めて一切触らない（前後で照合する）。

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
SCRIPT_SRC = os.path.join(HERE, "decision.py")
REAL_DATA = os.path.join(HERE, "decisions.json")

results = []


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s ― %s" % ("PASS" if cond else "FAIL", name, evidence))


def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def main():
    real_hash_before = file_hash(REAL_DATA) if os.path.exists(REAL_DATA) else None

    tmp = tempfile.mkdtemp(prefix="decision-test-")
    script = os.path.join(tmp, "decision.py")
    shutil.copy(SCRIPT_SRC, script)
    data = os.path.join(tmp, "decisions-test.json")

    def run_cli(*args, use_data=True):
        cmd = [sys.executable, script]
        if use_data:
            cmd += ["--data", data]
        cmd += list(args)
        proc = subprocess.run(cmd, capture_output=True, text=True)
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()

    def load():
        with open(data, encoding="utf-8") as f:
            return json.load(f)["decisions"]

    # 1. add：決定を登録できる（番号は D-0001、日付は自動で今日）
    code, out, _ = run_cli("add", "--decision", "宣伝は自前発信で進める",
                           "--decider", "岡崎幸雄", "--reason", "費用をかけないため",
                           "--category", "宣伝")
    ds = load() if os.path.exists(data) else []
    from datetime import date
    check("add（決定の登録）",
          code == 0 and len(ds) == 1 and ds[0]["id"] == "D-0001"
          and ds[0]["status"] == "有効" and ds[0]["date"] == date.today().isoformat(),
          "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

    # 2. add：番号が単調増加する（D-0002）
    code, out, _ = run_cli("add", "--decision", "商品開発はAI向けを主軸にする",
                           "--decider", "岡崎幸雄", "--reason", "AIの困り事に応えるため")
    ds = load()
    check("add（番号の単調増加）",
          code == 0 and len(ds) == 2 and ds[1]["id"] == "D-0002",
          "exit=%d, 件数=%d, 2件目の番号=%s" % (code, len(ds), ds[1]["id"] if len(ds) > 1 else ""))

    # 3. 番人：メールアドレス入りの決めた事は登録を止める
    code, out, _ = run_cli("add", "--decision", "連絡は test@example.com へ",
                           "--decider", "岡崎幸雄", "--reason", "x")
    check("番人（メールアドレスを拒否）",
          code == 1 and "エラー" in out and len(load()) == 2,
          "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

    # 4. 番人：電話番号らしい文字列入りの理由は登録を止める
    code, out, _ = run_cli("add", "--decision", "題名", "--decider", "岡崎幸雄",
                           "--reason", "連絡先 090-1234-5678 の件")
    check("番人（電話番号らしい文字列を拒否）",
          code == 1 and "エラー" in out and len(load()) == 2,
          "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

    # 5. list：一覧に全件と状態が出る
    code, out, _ = run_cli("list")
    check("list（一覧表示）",
          code == 0 and "D-0001" in out and "D-0002" in out and "合計：2件" in out,
          "exit=%d, 出力末尾「%s」" % (code, out.splitlines()[-1] if out else ""))

    # 6. show：全文（理由つき）が出る／無い番号はエラー
    code, out, _ = run_cli("show", "D-0001")
    ok_show = code == 0 and "費用をかけないため" in out
    code2, out2, _ = run_cli("show", "D-9999")
    check("show（全文表示と異常系）",
          ok_show and code2 == 1 and "エラー" in out2,
          "show exit=%d, 無い番号 exit=%d" % (code, code2))

    # 7. search：語で当たる／当たらない
    code, out, _ = run_cli("search", "自前発信")
    ok_hit = code == 0 and "D-0001" in out and "見つかりました：1件" in out
    code2, out2, _ = run_cli("search", "存在しない語")
    check("search（検索）",
          ok_hit and code2 == 0 and "に当たる決定は、ありません" in out2,
          "当たる exit=%d, 当たらない出力「%s」" % (code, out2.splitlines()[0] if out2 else ""))

    # 8. supersede：古い決定は消えず「置き換え済み」で参照つきに残り、新しい決定ができる
    code, out, _ = run_cli("supersede", "D-0001", "--decision", "宣伝は自前発信を主とし、必要に応じて見直す",
                           "--reason", "媒体が増えたため")
    ds = load()
    old = next((d for d in ds if d["id"] == "D-0001"), None)
    new = next((d for d in ds if d["id"] == "D-0003"), None)
    check("supersede（置き換え）",
          code == 0 and len(ds) == 3 and old is not None and new is not None
          and old["status"] == "置き換え済み" and old["superseded_by"] == "D-0003"
          and new["status"] == "有効" and new["supersedes"] == "D-0001"
          and new["decider"] == "岡崎幸雄",
          "exit=%d, 件数=%d, 古い状態=%s, 参照=%s" % (
              code, len(ds), old["status"] if old else "", old["superseded_by"] if old else ""))

    # 9. supersede：置き換え済みの決定をもう一度置き換えようとするとエラー
    code, out, _ = run_cli("supersede", "D-0001", "--decision", "x", "--reason", "y")
    check("supersede（置き換え済みの再置き換えを拒否）",
          code == 1 and "エラー" in out and len(load()) == 3,
          "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

    # 10. supersede：無い番号はエラー
    code, out, _ = run_cli("supersede", "D-9999", "--decision", "x", "--reason", "y")
    check("supersede（無い番号を拒否）",
          code == 1 and "エラー" in out,
          "exit=%d, 出力「%s」" % (code, out.splitlines()[0] if out else ""))

    # 11. supersede：番人が新しい決定にも働く
    code, out, _ = run_cli("supersede", "D-0002", "--decision", "連絡は test@example.com へ",
                           "--reason", "y")
    check("supersede（番人が新しい決定にも働く）",
          code == 1 and "エラー" in out
          and next(d for d in load() if d["id"] == "D-0002")["status"] == "有効",
          "exit=%d, D-0002の状態は有効のまま" % code)

    # 12. report：報告書ファイルができる
    code, out, _ = run_cli("report")
    report_dir = os.path.join(tmp, "reports")
    files = os.listdir(report_dir) if os.path.isdir(report_dir) else []
    body = ""
    if files:
        with open(os.path.join(report_dir, files[0]), encoding="utf-8") as f:
            body = f.read()
    check("report（報告書の出力）",
          code == 0 and len(files) == 1 and "決定報告書" in files[0]
          and "D-0003" in body and "置き換え済み" in body,
          "exit=%d, ファイル=%s" % (code, files))

    # 13. 見本データ（正本 decisions.json）：2件とも有効で、形式が揃っている
    with open(REAL_DATA, encoding="utf-8") as f:
        sample = json.load(f)["decisions"]
    check("見本データ（正本の2件）",
          len(sample) == 2 and sample[0]["id"] == "D-0001" and sample[1]["id"] == "D-0002"
          and all(d["status"] == "有効" and d["date"] == "2026-12-02" for d in sample),
          "件数=%d, 番号=%s/%s" % (len(sample), sample[0]["id"], sample[1]["id"]))

    # 14. 正本 decisions.json が汚れていない
    real_hash_after = file_hash(REAL_DATA) if os.path.exists(REAL_DATA) else None
    check("正本 decisions.json の不変",
          real_hash_before is not None and real_hash_before == real_hash_after,
          "テスト前後でチェックサム一致" if real_hash_before == real_hash_after else "チェックサム不一致")

    shutil.rmtree(tmp, ignore_errors=True)
    passed = sum(1 for _, ok in results if ok)
    print()
    print("結果：%d/%d PASS" % (passed, len(results)))
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
