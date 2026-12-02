#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_tests.py — 経営係の動作テスト

本体（keiei.py）のコピーを作業フォルダに置き、試験用の台帳と試験用の設定
（--data で切り替え）に対して report／status／sources を実行して確かめます。
正本の設定（keiei.json）と、見本の対象の実物（目標係・期限係・予算係の台帳）
には一切触りません。最後に、試験用台帳も含め、読み取り対象のチェックサムが
前後で変わっていない事（読み取り専門である事）を確認します。

実行：python3 run_tests.py
結果：全項目 PASS で終了コード 0、1つでも FAIL があれば 1。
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
RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS" if cond else "FAIL") + "：" + name + (("（" + detail + "）") if (detail and not cond) else ""))


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")


def write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def main():
    t = date.today()
    ym = t.strftime("%Y-%m")
    last_month_day = t.replace(day=1) - timedelta(days=1)

    # 正本（このフォルダの設定見本と、見本の対象の実物）のチェックサムを控える
    real_files = [
        os.path.join(HERE, "keiei.json"),
        os.path.expanduser("~/workspace/goal-tool/goals.json"),
        os.path.expanduser("~/workspace/deadline-tool/deadlines.json"),
        os.path.expanduser("~/workspace/budget-tool/budget.json"),
    ]
    real_before = {p: sha256(p) for p in real_files if os.path.exists(p)}

    tmp = tempfile.mkdtemp(prefix="keiei-test-")
    try:
        tool = os.path.join(tmp, "keiei.py")
        shutil.copy(os.path.join(HERE, "keiei.py"), tool)
        led = os.path.join(tmp, "ledgers")

        # --- 試験用台帳
        sales_path = os.path.join(led, "sales.json")
        write_json(sales_path, {
            "name": "売上の台帳（試験）",
            "monthly_goal": 50000,
            "sales": [
                {"date": t.isoformat(), "amount": 20000, "item": "試験の売上1"},
                {"date": t.isoformat(), "amount": 5000, "item": "試験の売上2"},
                {"date": last_month_day.isoformat(), "amount": 10000, "item": "先月の売上"},
                {"date": t.isoformat(), "item": "金額が無い記録"},
            ],
        })
        goals_path = os.path.join(led, "goals.json")
        write_json(goals_path, {
            "name": "目標の台帳（試験）",
            "goals": [
                {"id": "T-9001", "title": "試験の目標A", "status": "挑戦中", "due": "2027-01-31",
                 "milestones": [{"title": "一", "done": True}, {"title": "二", "done": False}]},
                {"id": "T-9002", "title": "試験の目標B", "status": "達成", "due": "2026-11-30",
                 "milestones": [{"title": "一", "done": True}]},
            ],
        })
        deadlines_path = os.path.join(led, "deadlines.json")
        write_json(deadlines_path, {
            "name": "期限の台帳（試験）",
            "deadlines": [
                {"id": "K-9001", "name": "過ぎた期限", "due": (t - timedelta(days=2)).isoformat(),
                 "status": "有効", "warn_days": 7},
                {"id": "K-9002", "name": "近い期限", "due": (t + timedelta(days=3)).isoformat(),
                 "status": "有効", "warn_days": 7},
                {"id": "K-9003", "name": "遠い期限", "due": (t + timedelta(days=60)).isoformat(),
                 "status": "有効", "warn_days": 7},
                {"id": "K-9004", "name": "完了した期限", "due": (t - timedelta(days=5)).isoformat(),
                 "status": "完了", "warn_days": 7},
            ],
        })
        budgets_path = os.path.join(led, "budgets.json")
        write_json(budgets_path, {
            "name": "予算の台帳（試験）",
            "budgets": [
                {"id": "B-9001", "name": "七割の予算", "total": 10000, "unit": "円", "warn": [70, 90],
                 "history": [{"date": t.isoformat(), "amount": 7500, "memo": "試験"}]},
                {"id": "B-9002", "name": "九割の予算", "total": 10000, "unit": "円", "warn": [70, 90],
                 "history": [{"date": t.isoformat(), "amount": 9500, "memo": "試験"}]},
                {"id": "B-9003", "name": "超過の予算", "total": 10000, "unit": "円", "warn": [70, 90],
                 "history": [{"date": t.isoformat(), "amount": 12000, "memo": "試験"}]},
                {"id": "B-9004", "name": "余裕の予算", "total": 10000, "unit": "円", "warn": [70, 90],
                 "history": [{"date": t.isoformat(), "amount": 1000, "memo": "試験"}]},
            ],
        })
        broken_path = os.path.join(led, "broken.json")
        write_text(broken_path, "{これは壊れたJSON")

        test_ledgers = [sales_path, goals_path, deadlines_path, budgets_path, broken_path]
        ledgers_before = {p: sha256(p) for p in test_ledgers}

        cfg_full = os.path.join(tmp, "cfg", "keiei.json")
        write_json(cfg_full, {
            "name": "経営の設定（試験・全種類）",
            "sources": [
                {"kind": "売上", "name": "売上の台帳（試験）", "path": sales_path},
                {"kind": "目標", "name": "目標の台帳（試験）", "path": goals_path},
                {"kind": "期限", "name": "期限の台帳（試験）", "path": deadlines_path},
                {"kind": "予算", "name": "予算の台帳（試験）", "path": budgets_path},
            ],
        })
        cfg_partial = os.path.join(tmp, "cfg2", "keiei.json")
        write_json(cfg_partial, {
            "name": "経営の設定（試験・目標だけ）",
            "sources": [
                {"kind": "目標", "name": "目標の台帳（試験）", "path": goals_path},
                {"kind": "期限", "name": "無い台帳（試験）", "path": os.path.join(led, "none.json")},
                {"kind": "予算", "name": "壊れた台帳（試験）", "path": broken_path},
            ],
        })

        def run(cfg, *argv):
            r = subprocess.run([sys.executable, tool, "--data", cfg] + list(argv),
                               capture_output=True, text=True)
            return r.returncode, (r.stdout or "") + (r.stderr or "")

        # --- sources
        rc, out = run(cfg_full, "sources")
        check("sources：登録した4種類が出る", rc == 0 and all(k in out for k in ("売上", "目標", "期限", "予算")), out)
        rc, out = run(cfg_partial, "sources")
        check("sources：登録が無い種類（売上）も分かる", rc == 0 and "登録が無い種類：売上" in out, out)

        # --- status
        rc, out = run(cfg_full, "status")
        check("status：各台帳の有無と件数が出る",
              rc == 0 and "あります（4件）" in out and "あります（2件）" in out and "あります（4件）" in out, out)
        rc, out = run(cfg_partial, "status")
        check("status：未登録は「まだありません」、欠けた台帳は「見当たりません」、壊れた台帳は「読めませんでした」",
              rc == 0 and "売上：まだありません" in out and "見当たりません" in out and "読めませんでした" in out, out)

        # --- report（全種類そろった設定）
        rc, out = run(cfg_full, "report")
        check("report：経営報告書が出る", rc == 0 and "経営報告書" in out and "正直な線引き" in out, out)
        check("report：売上の今月合計と目標との差が出る",
              "25,000円（2件）" in out and "-25,000円（あと25,000円）" in out, out)
        check("report：売上の月ごとの合計と、読めなかった記録の注記が出る",
              f"{last_month_day.strftime('%Y-%m')}：10,000円" in out and "数えなかった記録が1件" in out, out)
        check("report：目標の進み具合が出る", "進み具合 50%（節目 1/2）" in out and "目標 2件" in out, out)
        check("report：期限の近い・過ぎたが出て、完了した期限は数えない",
              "過ぎた期限：1件／近い期限：1件" in out and "K-9001" in out and "K-9002" in out
              and "K-9003" not in out and "K-9004" not in out, out)
        check("report：予算の残りと警告線の状態が出る",
              "残り 2,500円" in out and "70%の警告線を超えています（75%）" in out
              and "90%の警告線を超えています（95%）" in out and "上限に達しています" in out
              and "警告線（70%）には達していません（10%）" in out, out)
        reports = os.path.join(tmp, "cfg", "reports")
        made = [n for n in os.listdir(reports) if n.startswith("経営報告書-")] if os.path.isdir(reports) else []
        check("report：報告書ファイルが reports/ に作られる", len(made) == 1, str(made))

        # --- report（一部が無い設定）：正直な表示
        rc, out = run(cfg_partial, "report")
        check("report：登録が無い分野は「まだありません」と出る",
              rc == 0 and "まだありません（この種類の台帳は、設定に登録されていません）" in out, out)
        check("report：台帳が見当たらない分野は、その旨が出る",
              "まだありません（台帳が見当たりません" in out, out)
        check("report：台帳が読めない分野は、その旨が出る",
              "台帳を読めませんでした" in out, out)
        check("report：数字を作らない（無い分野に金額が出ない）",
              "## 売上" in out and "円" not in out.split("## 売上")[1].split("##")[0], out)

        # --- 異常系
        rc, out = run(os.path.join(tmp, "no-such.json"), "status")
        check("異常系：設定ファイルが無いとエラーで止まる", rc == 1 and "見当たりません" in out, out)
        rc, out = run(broken_path, "sources")
        check("異常系：設定ファイルが壊れているとエラーで止まる", rc == 1 and "読めませんでした" in out, out)

        # --- 読み取り専門の確認（対象ファイルが汚れていない事）
        ledgers_after = {p: sha256(p) for p in test_ledgers}
        check("読み取り専門：試験用台帳が書き換わっていない", ledgers_before == ledgers_after,
              f"before={ledgers_before} after={ledgers_after}")
        real_after = {p: sha256(p) for p in real_files if os.path.exists(p)}
        check("正本の設定見本と対象の実物が汚れていない", real_before == real_after,
              f"before={real_before} after={real_after}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(1 for _, ok in RESULTS if ok)
    print()
    print(f"合計 {len(RESULTS)} 件中 {passed} 件 PASS")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
