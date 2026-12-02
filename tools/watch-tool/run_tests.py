#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_tests.py — 見張り係の動作テスト

本体（watch.py）のコピーを作業フォルダに置き、試験用の相手ファイルと
試験用台帳（--data で切り替え）に対して add／watch／list／show／report を
実行して確かめます。正本の台帳（watch.json）と、見本の対象の実物
（鍵と接続の台帳、ソフトウェアパソコンの部品表）には一切触りません。
最後に、それらのチェックサムが前後で変わっていない事を確認します。

実行：python3 run_tests.py
結果：全項目 PASS で終了コード 0、1つでも FAIL があれば 1。
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS" if cond else "FAIL") + "：" + name + (("（" + detail + "）") if (detail and not cond) else ""))


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def main():
    # 正本（このフォルダの台帳見本と、見本の対象の実物）のチェックサムを控える
    real_files = [
        os.path.join(HERE, "watch.json"),
        os.path.expanduser("~/workspace/key-ledger/keys.json"),
        os.path.expanduser("~/workspace/ai-pc/manifest.json"),
    ]
    real_before = {p: sha256(p) for p in real_files if os.path.exists(p)}

    tmp = tempfile.mkdtemp(prefix="watch-test-")
    try:
        tool = os.path.join(tmp, "watch.py")
        shutil.copy(os.path.join(HERE, "watch.py"), tool)
        data = os.path.join(tmp, "data", "watch.json")
        os.makedirs(os.path.dirname(data))

        one = os.path.join(tmp, "targets", "one.txt")
        folder = os.path.join(tmp, "targets", "dir")
        write_text(one, "one\n")
        write_text(os.path.join(folder, "a.txt"), "A\n")
        write_text(os.path.join(folder, "b.txt"), "B\n")

        def run(*argv):
            r = subprocess.run([sys.executable, tool, "--data", data] + list(argv),
                               capture_output=True, text=True)
            return r.returncode, (r.stdout or "") + (r.stderr or "")

        # --- 登録まわり
        rc, out = run("add", "--name", "試験ファイル", "--path", one, "--category", "試験")
        check("add：ファイル対象を登録できる", rc == 0 and "W-0001" in out, out)
        rc, out = run("add", "--name", "試験フォルダ", "--path", folder, "--category", "試験")
        check("add：フォルダ対象を登録できる", rc == 0 and "W-0002" in out, out)
        rc, out = run("add", "--name", "二重登録", "--path", one)
        check("add：同じ相手の二重登録を止める", rc == 1 and "すでに" in out, out)
        rc, out = run("add", "--name", "無い相手", "--path", os.path.join(tmp, "targets", "none.txt"))
        check("add：実在しない相手を止める", rc == 1 and "見当たりません" in out, out)
        rc, out = run("add", "--name", "連絡先は test@example.com です", "--path", one)
        check("番人：名前にメールアドレスらしい文字列があると止める", rc == 1 and "個人データ" in out, out)
        rc, out = run("add", "--name", "電話の件", "--path", one, "--category", "連絡先 090-1234-5678")
        check("番人：分類に電話番号らしい文字列があると止める", rc == 1 and "個人データ" in out, out)

        # --- 一覧
        rc, out = run("list")
        check("list：登録した2件が出て、基準はまだと分かる", rc == 0 and "2件" in out and "基準はまだ" in out, out)

        # --- 初回の見張り（基準の記録）
        rc, out = run("watch")
        check("watch：初回は基準として記録する", rc == 0 and out.count("基準として記録しました（") == 2, out)
        rc, out = run("watch")
        check("watch：変化が無ければ、変わった所はありません", rc == 0 and out.count("変わった所はありませんでした") == 2 and "変わった所：0件" in out, out)

        # --- 内容の変更
        write_text(one, "one changed\n")
        rc, out = run("watch")
        check("watch：内容の変更を検出する", rc == 0 and "【変わった】one.txt" in out and "内容が変わりました" in out, out)
        rc, out = run("watch")
        check("watch：検出した変化は一度だけ出る（基準が進む）", rc == 0 and "【変わった】" not in out, out)

        # --- 更新日時だけの変更
        a_path = os.path.join(folder, "a.txt")
        st = os.stat(a_path)
        os.utime(a_path, (st.st_atime, st.st_mtime + 7200))
        rc, out = run("watch")
        check("watch：更新日時だけの変更も、中身は同じと添えて出す", rc == 0 and "【変わった】a.txt" in out and "中身は同じ" in out, out)

        # --- 消失と新規
        os.remove(os.path.join(folder, "b.txt"))
        rc, out = run("watch")
        check("watch：フォルダ内の消失を検出する", rc == 0 and "【消えた】b.txt" in out, out)
        write_text(os.path.join(folder, "c.txt"), "C\n")
        rc, out = run("watch")
        check("watch：フォルダ内の新規を検出する", rc == 0 and "【新しい】c.txt" in out, out)

        # --- 詳細表示
        rc, out = run("show", "W-0002")
        check("show：1件の詳細（基準の中身つき）が出る", rc == 0 and "試験フォルダ" in out and "a.txt" in out, out)
        rc, out = run("show", "W-9999")
        check("show：無い番号はエラーになる", rc == 1 and "登録されていません" in out, out)

        # --- 報告書
        rc, out = run("report")
        reports = os.path.join(tmp, "data", "reports")
        made = [n for n in os.listdir(reports) if n.startswith("見張り報告書-")] if os.path.isdir(reports) else []
        body = ""
        if made:
            with open(os.path.join(reports, made[0]), encoding="utf-8") as f:
                body = f.read()
        check("report：報告書が reports/ に作られ、中身が入っている", rc == 0 and len(made) == 1 and "見張り報告書" in body and "W-0001" in body, out)

        # --- 相手そのものの消失
        os.remove(one)
        rc, out = run("watch")
        check("watch：相手そのものの消失を出す", rc == 0 and "相手そのものが見当たりません" in out and "【消えた】one.txt" in out, out)

        # --- 番号の単調増加（失敗した登録は番号を使わない）
        rc, out = run("add", "--name", "追加の対象", "--path", a_path)
        check("add：番号は単調増加（W-0003）", rc == 0 and "W-0003" in out, out)

        # --- 正本が汚れていない事
        real_after = {p: sha256(p) for p in real_files if os.path.exists(p)}
        check("正本の台帳見本と対象の実物が汚れていない", real_before == real_after,
              f"before={real_before} after={real_after}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(1 for _, ok in RESULTS if ok)
    print()
    print(f"合計 {len(RESULTS)} 件中 {passed} 件 PASS")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
