#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_tests.py — 見回り係の動作テスト

本体（patrol.py）のコピーを作業フォルダに置き、見本の台帳一式（偽のワークスペース）
に対して patrol／map／report を実行して確かめます。
正本の台帳類には一切触りません。加えて、見回りの前後で見本台帳のチェックサムが
変わらない事（読み取り専門である事）を確認します。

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


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def main():
    today = date.today()
    tmp = tempfile.mkdtemp(prefix="patrol-test-")
    try:
        tool_dir = os.path.join(tmp, "patrol-tool")
        os.makedirs(os.path.join(tool_dir, "reports"))
        shutil.copy(os.path.join(HERE, "patrol.py"), os.path.join(tool_dir, "patrol.py"))

        ws = os.path.join(tmp, "ws")
        # --- 見本の台帳一式（偽のワークスペース）
        write_text(os.path.join(ws, "lan/existing.txt"), "あります\n")
        write_json(os.path.join(ws, "lan/nodes.json"), {"nodes": [
            {"name": "実在ノード", "check": "vm-manifest", "target": "lan/existing.txt"},
            {"name": "不在ノード", "check": "vm-manifest", "target": "lan/missing.txt"},
            {"name": "公開ノード", "check": "public-url"},
        ]})
        write_text(os.path.join(ws, "pc/comp/main.py"), "# 本体\n")
        write_json(os.path.join(ws, "pc/manifest.json"), {"components": [
            {"name": "実在部品", "path": "pc/comp", "entry": "pc/comp/main.py"},
            {"name": "不在部品", "path": "pc/none", "entry": "pc/none/main.py"},
        ]})
        write_text(os.path.join(ws, "av/img/a.png"), "PNG\n")
        write_text(os.path.join(ws, "av/per/a.txt"), "性格\n")
        write_json(os.path.join(ws, "av/avatars.json"), {"avatars": [
            {"name": "実在アバター", "image": "av/img/a.png", "personality": "av/per/a.txt",
             "voice": {"status": "なし（まだ）"}},
            {"name": "不在アバター", "image": "av/img/b.png", "personality": "av/per/a.txt"},
        ]})
        write_text(os.path.join(ws, "ledgers/existing.json"), "{}\n")
        mgr_files = {
            "台帳A": os.path.join(ws, "ledgers/existing.json"),
            "台帳B": os.path.join(ws, "ledgers/notyet.json"),
            "台帳C": os.path.join(ws, "ledgers/gone.json"),
        }
        write_json(os.path.join(ws, "manager.json"), {"areas": [
            {"label": "分野1", "files": {"台帳A": mgr_files["台帳A"]}},
            {"label": "分野2", "files": {"台帳B": mgr_files["台帳B"]},
             "missing_note": "台帳Bはまだ作られていません"},
            {"label": "分野3", "files": {"台帳C": mgr_files["台帳C"]}},
        ]})
        near = (today + timedelta(days=10)).isoformat()
        past = (today - timedelta(days=1)).isoformat()
        far = (today + timedelta(days=90)).isoformat()
        write_json(os.path.join(ws, "keys.json"), {"entries": [
            {"name": "近い鍵", "expires": near},
            {"name": "過ぎた鍵", "expires": past},
            {"name": "遠い鍵", "expires": far},
            {"name": "期限なし鍵", "expires_note": "期限なし"},
        ]})
        soon = (today + timedelta(days=5)).isoformat()
        write_json(os.path.join(ws, "somu.json"), {"deadlines": [
            {"name": "近い締め切り", "date": soon, "state": "予定"},
            {"name": "済みの締め切り", "date": past, "state": "完了"},
            {"name": "遠い締め切り", "date": far, "state": "予定"},
        ]})

        config = {
            "workspace": ws,
            "targets": [
                {"key": "lan", "label": "ソフトウェアLAN", "kind": "lan",
                 "source": os.path.join(ws, "lan/nodes.json")},
                {"key": "ai-pc", "label": "ソフトウェアパソコン（社内版）", "kind": "ai-pc",
                 "source": os.path.join(ws, "pc/manifest.json")},
                {"key": "avatars", "label": "アバター管理台帳", "kind": "avatars",
                 "source": os.path.join(ws, "av/avatars.json")},
                {"key": "manager", "label": "各係の台帳（マネージャーの対象）", "kind": "manager",
                 "source": os.path.join(ws, "manager.json")},
                {"key": "keys", "label": "鍵と接続の台帳", "kind": "keys",
                 "source": os.path.join(ws, "keys.json"), "near_days": 30},
                {"key": "somu", "label": "総務本部の期限", "kind": "somu",
                 "source": os.path.join(ws, "somu.json"), "near_days": 14},
                {"key": "ghost", "label": "台帳が無い分野", "kind": "keys",
                 "source": os.path.join(ws, "no-such.json")},
            ],
        }
        config_path = os.path.join(tool_dir, "patrol-test.json")
        write_json(config_path, config)

        ledger_files = [
            os.path.join(ws, "lan/nodes.json"),
            os.path.join(ws, "pc/manifest.json"),
            os.path.join(ws, "av/avatars.json"),
            os.path.join(ws, "manager.json"),
            os.path.join(ws, "keys.json"),
            os.path.join(ws, "somu.json"),
            os.path.join(ws, "lan/existing.txt"),
            os.path.join(ws, "pc/comp/main.py"),
            os.path.join(ws, "av/img/a.png"),
            os.path.join(ws, "av/per/a.txt"),
            os.path.join(ws, "ledgers/existing.json"),
        ]
        before = {p: sha256(p) for p in ledger_files}

        def run(cmd):
            r = subprocess.run([sys.executable, os.path.join(tool_dir, "patrol.py"),
                                cmd, "--config", config_path],
                               capture_output=True, text=True)
            return r

        # --- patrol
        r = run("patrol")
        out = r.stdout
        check("patrol：終了コード0", r.returncode == 0, r.stderr[-200:])
        check("patrol：見回った件数の合計17件", "17件" in out)
        check("patrol：異常の一覧が出る", "【異常の一覧】" in out)
        check("patrol：LANの参照切れを異常として拾う", "不在ノード" in out and "参照先が見当たりません" in out)
        check("patrol：部品の不在を異常として拾う", "不在部品" in out)
        check("patrol：アバターの顔画像の不在を異常として拾う", "不在アバター" in out and "顔画像が見当たりません" in out)
        check("patrol：台帳の不在（理由なし）を異常として拾う", "台帳C" in out)
        check("patrol：近い期限の一覧が出る", "【近い期限の一覧】" in out)
        check("patrol：近い鍵の期限を拾う", "近い鍵" in out and "あと10日" in out)
        check("patrol：過ぎた鍵の期限を拾う", "過ぎた鍵" in out and "過ぎています" in out)
        check("patrol：近い締め切りを拾う", "近い締め切り" in out and "あと5日" in out)
        check("patrol：済みの締め切りは期限の一覧に出ない",
              "済みの締め切り の期限" not in out)
        check("patrol：まだ無いもの（理由つき）が出る", "台帳Bはまだ作られていません" in out)
        check("patrol：台帳そのものが無い分野を正直に出す", "台帳そのものがまだありません" in out)
        check("patrol：公開URLは見回り対象外と出る", "見回り対象外" in out)

        # --- map
        r = run("map")
        out = r.stdout
        check("map：終了コード0", r.returncode == 0, r.stderr[-200:])
        check("map：見取り図の題が出る", "AISの見取り図" in out)
        check("map：系統ごとの説明が出る", "人とAIと場所をつなぐ線の台帳です" in out)
        check("map：全系統のラベルが出る",
              all(s in out for s in ["ソフトウェアLAN", "アバター管理台帳", "鍵と接続の台帳", "総務本部の期限"]))

        # --- report
        r = run("report")
        check("report：終了コード0", r.returncode == 0, r.stderr[-200:])
        report_path = os.path.join(tool_dir, "reports",
                                   "見回り報告書-{}.md".format(today.isoformat()))
        check("report：報告書ファイルが reports/ に作られる", os.path.exists(report_path))
        if os.path.exists(report_path):
            with open(report_path, encoding="utf-8") as f:
                body = f.read()
            check("report：報告書に異常の一覧がある", "## 異常の一覧" in body)
            check("report：報告書に近い期限の一覧がある", "## 近い期限の一覧" in body)
            check("report：報告書に見取り図がある", "## 見取り図" in body)
            check("report：報告書に読み取り専門の明記がある", "読み取り専門" in body)

        # --- 読み取り専門の確認（チェックサム不変）
        after = {p: sha256(p) for p in ledger_files}
        check("読み取り専門：見回り対象の台帳・ファイルは全て不変", before == after,
              str([p for p in ledger_files if before[p] != after[p]]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    failed = [n for n, ok in RESULTS if not ok]
    print()
    print("合計 {} 件中 {} 件 PASS".format(len(RESULTS), len(RESULTS) - len(failed)))
    if failed:
        print("FAIL：" + "／".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
