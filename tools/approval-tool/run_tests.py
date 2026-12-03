#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
承認係（approval-tool）v0.2.0 の自動テスト。
テストは道具のコピーを一時フォルダに置いて行う。
正本の approval.json は汚さない（前後でチェックサムを照合する）。

  python3 run_tests.py
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
ORIGINAL_DATA = os.path.join(HERE, "approval.json")

results = []


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s ― %s" % ("PASS" if cond else "FAIL", name, evidence))


def file_hash(path):
    if not os.path.exists(path):
        return None
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def main():
    before = file_hash(ORIGINAL_DATA)

    tmp = tempfile.mkdtemp(prefix="approval_test_")
    try:
        tool = os.path.join(tmp, "approval.py")
        shutil.copy(os.path.join(HERE, "approval.py"), tool)
        data = os.path.join(tmp, "approval.json")

        def run(*argv):
            return subprocess.run(
                [sys.executable, tool, "--data", data] + list(argv),
                capture_output=True, text=True, encoding="utf-8")

        today = date.today()
        soon = (today + timedelta(days=2)).isoformat()
        later = (today + timedelta(days=10)).isoformat()

        # 1. 登録（期限あり・遅い方を先に入れる）
        r = run("add", "--title", "保守プランの値段の確認", "--kind", "値段",
                "--point", "月額の値段を決める確認です", "--impact", "決めないと出品文が古いままになります",
                "--due", later)
        check("登録1が成功する", r.returncode == 0 and "A-0001" in r.stdout, r.stdout.strip().split("\n")[0])

        # 2. 登録（期限が近い方）
        r = run("add", "--title", "外部への送信の可否", "--kind", "送信",
                "--point", "送る前に代表の確認が要る文面です\n宛先は場の中だけです",
                "--impact", "送らないと先方への返事が遅れます", "--due", soon)
        check("登録2が成功する", r.returncode == 0 and "A-0002" in r.stdout, r.stdout.strip().split("\n")[0])

        # 3. 登録（期限なし）
        r = run("add", "--title", "新しい出品の公開", "--kind", "公開",
                "--point", "公開前の最終確認です", "--impact", "公開しないと店に並びません")
        check("登録3（期限なし）が成功する", r.returncode == 0 and "A-0003" in r.stdout, r.stdout.strip().split("\n")[0])

        # 4. 一覧が期限の近い順（A-0002 → A-0001 → A-0003）
        r = run("list")
        lines = [ln for ln in r.stdout.split("\n") if ln.startswith("- ")]
        order = [ln.split(" ")[1] for ln in lines]
        check("一覧が期限の近い順に並ぶ", order == ["A-0002", "A-0001", "A-0003"], "順番=%s" % order)
        check("一覧に種別の数が出る", "値段 1件" in r.stdout and "送信 1件" in r.stdout and "公開 1件" in r.stdout,
              [ln for ln in r.stdout.split("\n") if ln.startswith("種別")][:1])

        # 5. 不正な種別を止める
        r = run("add", "--title", "x", "--kind", "雑多", "--point", "y", "--impact", "z")
        check("不正な種別を止める", r.returncode != 0 and "種別" in r.stderr, r.stderr.strip())

        # 6. 要点4行を止める
        r = run("add", "--title", "x", "--kind", "その他", "--point", "1\n2\n3\n4", "--impact", "z")
        check("要点4行を止める", r.returncode != 0 and "3行以内" in r.stderr, r.stderr.strip())

        # 7. メールアドレス入りの件名を止める
        r = run("add", "--title", "連絡は taro@example.com まで", "--kind", "その他",
                "--point", "y", "--impact", "z")
        check("メールアドレス入りの登録を止める", r.returncode != 0 and "メールアドレス" in r.stderr, r.stderr.strip())

        # 8. 電話番号らしい文字列を止める
        r = run("add", "--title", "x", "--kind", "その他", "--point", "電話は090-1234-5678です", "--impact", "z")
        check("電話番号らしい登録を止める", r.returncode != 0 and "電話番号" in r.stderr, r.stderr.strip())

        # 9. 期限の形が違う物を止める
        r = run("add", "--title", "x", "--kind", "その他", "--point", "y", "--impact", "z", "--due", "12/10")
        check("期限の形が違う物を止める", r.returncode != 0 and "YYYY-MM-DD" in r.stderr, r.stderr.strip())

        # 10. 保留の記録
        r = run("decide", "A-0001", "--result", "保留", "--memo", "資料待ち")
        check("保留を記録できる", r.returncode == 0 and "保留" in r.stdout, r.stdout.strip().split("\n")[0])
        with open(data, encoding="utf-8") as f:
            saved = json.load(f)
        it1 = [i for i in saved["items"] if i["id"] == "A-0001"][0]
        check("保留の状態と記録が台帳に残る",
              it1["status"] == "保留" and len(it1["history"]) == 1 and it1["history"][0]["result"] == "保留"
              and "at" in it1["history"][0], json.dumps(it1["history"], ensure_ascii=False))

        # 11. 保留から承認へ進められる
        r = run("decide", "A-0001", "--result", "承認")
        check("保留から承認を記録できる", r.returncode == 0, r.stdout.strip().split("\n")[0])

        # 12. 決まった物への再決定を止める
        r = run("decide", "A-0001", "--result", "却下")
        check("決定済みへの再決定を止める", r.returncode != 0 and "既に" in r.stderr, r.stderr.strip())

        # 13. 却下の記録
        r = run("decide", "A-0003", "--result", "却下", "--memo", "今回は見送り")
        check("却下を記録できる", r.returncode == 0, r.stdout.strip().split("\n")[0])

        # 14. show に決定の記録が出る
        r = run("show", "A-0001")
        check("show に決定の記録が出る", "承認" in r.stdout and "保留" in r.stdout and "決定の記録" in r.stdout,
              [ln.strip() for ln in r.stdout.split("\n") if "承認" in ln or "保留" in ln][:3])

        # 15. morning に残りの承認待ちだけが出る
        r = run("morning")
        check("morning に承認待ちの残りが出る", "A-0002" in r.stdout and "A-0001" not in r.stdout
              and "A-0003" not in r.stdout and "合計 1件" in r.stdout,
              [ln for ln in r.stdout.split("\n") if ln.startswith("- ") or "合計" in ln])

        # 16. 存在しない番号を止める
        r = run("show", "A-9999")
        check("存在しない番号を止める", r.returncode != 0, r.stderr.strip())

        # 17. 承認その物の代行機能が無い事（help にボタンを押す等の命令が無い）
        r = run("--help")
        check("承認代行の命令が無い", r.returncode == 0 and "press" not in r.stdout and "送信する" not in r.stdout,
              "命令は add/list/show/decide/morning/delegate-*/act-* のみ")

        # ===== 第2版：委任の台帳と行為の記録 =====
        start = (today - timedelta(days=1)).isoformat()
        end = (today + timedelta(days=30)).isoformat()
        past_start = (today - timedelta(days=20)).isoformat()
        past_end = (today - timedelta(days=1)).isoformat()

        # 18. 委任の登録（金額の上限あり）
        r = run("delegate-add", "--to", "営業本部", "--what", "定型の宣伝文の確認",
                "--target", "Facebookページの週次投稿", "--amount", "50000",
                "--from", start, "--until", end)
        check("委任の登録（上限あり）が成功する", r.returncode == 0 and "D-0001" in r.stdout,
              r.stdout.strip().split("\n")[0])

        # 19. 委任の登録（金額の上限なし）
        r = run("delegate-add", "--to", "秘書室", "--what", "資料の取りまとめ",
                "--target", "朝のまとめの材料", "--from", start, "--until", end)
        check("委任の登録（上限なし）が成功する", r.returncode == 0 and "D-0002" in r.stdout
              and "金額の上限なし" in r.stdout, r.stdout.strip().split("\n")[0])

        # 20. 委任の登録（期間が過ぎた物＝登録はでき、失効と出る）
        r = run("delegate-add", "--to", "総務本部", "--what", "申し送りの整理",
                "--target", "総務の台帳", "--from", past_start, "--until", past_end)
        check("期間が過ぎた委任も登録できる", r.returncode == 0 and "D-0003" in r.stdout
              and "失効" in r.stdout, r.stdout.strip().split("\n")[0])

        # 21. 委任の一覧：有効な委任だけを数え、失効を表示する
        r = run("delegate-list")
        check("委任の一覧に有効な委任の数が出る", "有効 2件" in r.stdout,
              [ln for ln in r.stdout.split("\n") if ln.startswith("委任")][:1])
        check("失効した委任に失効と出る", "D-0003" in r.stdout and "［失効］" in r.stdout,
              [ln.strip() for ln in r.stdout.split("\n") if "D-0003" in ln][:1])

        # 22. 期間の前後が逆の委任を止める
        r = run("delegate-add", "--to", "x", "--what", "y", "--target", "z",
                "--from", end, "--until", start)
        check("期間の前後が逆の委任を止める", r.returncode != 0 and "開始日" in r.stderr, r.stderr.strip())

        # 23. 委任先にメールアドレスらしい文字列が入ったら止める
        r = run("delegate-add", "--to", "taro@example.com", "--what", "y", "--target", "z",
                "--from", start, "--until", end)
        check("メールアドレス入りの委任を止める", r.returncode != 0 and "メールアドレス" in r.stderr,
              r.stderr.strip())

        # 24. 委任に基づく行為の記録（有効な委任）
        r = run("act-add", "--delegate", "D-0001", "--what", "週次投稿の文面を確認した")
        check("行為の記録が成功する", r.returncode == 0 and "R-0001" in r.stdout,
              r.stdout.strip().split("\n")[0])
        with open(data, encoding="utf-8") as f:
            saved = json.load(f)
        act1 = [a for a in saved["acts"] if a["id"] == "R-0001"][0]
        check("行為が委任の番号と結びついて台帳に残る",
              act1["delegate"] == "D-0001" and act1["date"] == today.isoformat(),
              json.dumps(act1, ensure_ascii=False))

        # 25. 失効した委任への行為の記録を止める（期間外）
        r = run("act-add", "--delegate", "D-0003", "--what", "申し送りを整理した")
        check("期間外の行為の記録を止める", r.returncode != 0 and "期間" in r.stderr, r.stderr.strip())

        # 26. 存在しない委任への行為の記録を止める
        r = run("act-add", "--delegate", "D-9999", "--what", "x")
        check("存在しない委任への記録を止める", r.returncode != 0 and "委任はありません" in r.stderr,
              r.stderr.strip())

        # 27. 行為の一覧（委任で絞る）
        r = run("act-list", "--delegate", "D-0001")
        check("行為の一覧を委任で絞れる", "R-0001" in r.stdout and "1件" in r.stdout,
              [ln for ln in r.stdout.split("\n") if "R-0001" in ln or "記録" in ln][:2])

        # 28. delegate-show に行為の記録が出る
        r = run("delegate-show", "D-0001")
        check("delegate-show に行為の記録が出る", "委任に基づく行為の記録：1件" in r.stdout
              and "R-0001" in r.stdout and "有効" in r.stdout,
              [ln.strip() for ln in r.stdout.split("\n") if "R-0001" in ln or "状態" in ln][:2])

        # 29. morning に有効な委任と失効の数が一緒に出る
        r = run("morning")
        check("morning に有効な委任が出る", "有効な委任：2件" in r.stdout and "D-0001" in r.stdout
              and "D-0003" not in r.stdout,
              [ln for ln in r.stdout.split("\n") if "委任" in ln][:4])
        check("morning に失効した委任の数が出る", "失効した委任：1件" in r.stdout,
              [ln for ln in r.stdout.split("\n") if "失効" in ln][:1])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    after = file_hash(ORIGINAL_DATA)
    check("正本の台帳を汚していない", before == after, "チェックサム一致" if before == after else "不一致")

    passed = sum(1 for _, ok in results if ok)
    print("\n合計 %d件中 %d件 合格" % (len(results), passed))
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
