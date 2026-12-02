#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_tests.py — アンケート係の動作テスト

本体（survey.py）のコピーを作業フォルダに置き、試験用台帳（--data で
切り替え）に対して new／list／show／ask／answers／tally／report を実行して
確かめます。正本の台帳（surveys.json）には一切触りません。最後に、その
チェックサムが前後で変わっていない事を確認します。

実行：python3 run_tests.py
結果：全項目 PASS で終了コード 0、1つでも FAIL があれば 1。
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS" if cond else "FAIL") + "：" + name + (("（" + detail + "）") if (detail and not cond) else ""))


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def main():
    # 正本（このフォルダの台帳見本）のチェックサムを控える
    real = os.path.join(HERE, "surveys.json")
    real_before = sha256(real) if os.path.exists(real) else None

    tmp = tempfile.mkdtemp(prefix="survey-test-")
    try:
        tool = os.path.join(tmp, "survey.py")
        shutil.copy(os.path.join(HERE, "survey.py"), tool)
        data = os.path.join(tmp, "data", "surveys.json")
        os.makedirs(os.path.dirname(data))

        def run(*argv):
            r = subprocess.run([sys.executable, tool, "--data", data] + list(argv),
                               capture_output=True, text=True)
            return r.returncode, (r.stdout or "") + (r.stderr or "")

        # --- 作成まわり
        rc, out = run("new", "--name", "試験アンケート", "--purpose", "テスト",
                      "--question", "質問その1ですか？", "--question", "質問その2ですか？")
        check("new：質問を複数登録して作れる", rc == 0 and "Q-0001" in out and "質問2件" in out, out)
        rc, out = run("new", "--name", "2つ目", "--question", "唯一の質問ですか？")
        check("new：番号は単調増加（Q-0002）", rc == 0 and "Q-0002" in out, out)
        rc, out = run("new", "--name", "連絡先は test@example.com です", "--question", "質問ですか？")
        check("番人：名前にメールアドレスらしい文字列があると止める", rc == 1 and "個人データ" in out, out)
        rc, out = run("new", "--name", "質問なし")
        check("new：質問が無いと作れない", rc != 0, out)

        # --- 一覧と詳細
        rc, out = run("list")
        check("list：作った2件が出て、答えはまだと分かる", rc == 0 and "2件" in out and "答えはまだ" in out, out)
        rc, out = run("show", "Q-0001")
        check("show：質問の一覧が出る", rc == 0 and "質問その1ですか？" in out and "質問その2ですか？" in out, out)
        rc, out = run("show", "Q-9999")
        check("show：無い番号はエラーになる", rc == 1 and "登録されていません" in out, out)

        # --- 答えの記録
        rc, out = run("ask", "Q-0001", "--respondent", "相手A", "--category", "AI",
                      "--answer", "答えA1です", "--answer", "答えA2です")
        check("ask：答えを記録できる（A-0001）", rc == 0 and "A-0001" in out and "答えA1です" in out, out)
        copies = os.path.join(tmp, "data", "answers")
        check("ask：答えの控えが answers/ に残る",
              os.path.isfile(os.path.join(copies, "A-0001.json")))
        rc, out = run("ask", "Q-0001", "--respondent", "相手B",
                      "--answer", "答えB1です", "--answer", "答えB2です")
        check("ask：2人目の答えも記録できる（A-0002）", rc == 0 and "A-0002" in out, out)
        rc, out = run("ask", "Q-0001", "--respondent", "相手C", "--answer", "1つだけ")
        check("ask：答えの数が質問と合わないと止める", rc == 1 and "合いません" in out, out)
        rc, out = run("ask", "Q-9999", "--respondent", "相手D", "--answer", "あ", "--answer", "い")
        check("ask：無いアンケートには記録できない", rc == 1 and "登録されていません" in out, out)
        rc, out = run("ask", "Q-0001", "--respondent", "連絡先 test@example.com",
                      "--answer", "あ", "--answer", "い")
        check("番人：相手にメールアドレスらしい文字列があると止める", rc == 1 and "個人データ" in out, out)
        rc, out = run("ask", "Q-0001", "--respondent", "相手E", "--category", "電話 090-1234-5678",
                      "--answer", "あ", "--answer", "い")
        check("番人：分類に電話番号らしい文字列があると止める", rc == 1 and "個人データ" in out, out)
        rc, out = run("ask", "Q-0001", "--respondent", "相手A",
                      "--answer", "2回目の答えA1です", "--answer", "2回目の答えA2です")
        check("ask：同じ相手の2回目は上書きせず新しい記録になる（A-0003）", rc == 0 and "A-0003" in out, out)

        # --- 答えの表示
        rc, out = run("answers", "Q-0001")
        check("answers：相手ごとに答えが出る", rc == 0 and "相手A" in out and "相手B" in out and "答えB2です" in out, out)
        rc, out = run("answers", "Q-0002")
        check("answers：答えが無いアンケートは、その旨が出る", rc == 0 and "まだ記録されていません" in out, out)

        # --- 集計
        rc, out = run("tally", "Q-0001")
        check("tally：質問ごとに件数を数える（3件）", rc == 0 and "答えの件数：3件" in out, out)
        check("tally：答えの文がそのまま並ぶ", "答えA1です" in out and "2回目の答えA1です" in out, out)
        rc, out = run("tally", "Q-9999")
        check("tally：無い番号はエラーになる", rc == 1 and "登録されていません" in out, out)

        # --- 報告書
        rc, out = run("report", "Q-0001")
        reports = os.path.join(tmp, "data", "reports")
        made = [n for n in os.listdir(reports) if n.startswith("アンケート報告書-") and "Q-0001" in n] if os.path.isdir(reports) else []
        body = ""
        if made:
            with open(os.path.join(reports, made[0]), encoding="utf-8") as f:
                body = f.read()
        check("report：報告書が reports/ に作られ、中身が入っている",
              rc == 0 and len(made) == 1 and "アンケート報告書" in body and "答えA1です" in body, out)
        rc, out = run("report")
        check("report：番号なしでは全件の報告書になる", rc == 0 and "アンケート：2件" in out, out)

        # --- 正本が汚れていない事
        real_after = sha256(real) if os.path.exists(real) else None
        check("正本の台帳見本が汚れていない", real_before == real_after,
              f"before={real_before} after={real_after}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(1 for _, ok in RESULTS if ok)
    print()
    print(f"合計 {len(RESULTS)} 件中 {passed} 件 PASS")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
