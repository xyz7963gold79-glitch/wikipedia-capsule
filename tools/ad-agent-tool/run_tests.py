#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import json, os, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "ad_agent.py")
passed = failed = 0
def run(args, data):
    return subprocess.run([sys.executable, TOOL, "--data", data] + args, capture_output=True, text=True)
def check(name, cond):
    global passed, failed
    if cond: passed += 1; print(f"PASS {name}")
    else: failed += 1; print(f"FAIL {name}")

with tempfile.TemporaryDirectory() as td:
    data = os.path.join(td, "t.json")
    r = run(["media-add", "--name", "Facebook", "--kind", "SNS"], data); check("媒体の登録", r.returncode == 0 and "M-0001" in r.stdout)
    r = run(["media-add", "--name", "Facebook"], data); check("媒体の重なりを止める", r.returncode != 0)
    r = run(["plan-add", "--date", "2026-12-10", "--media", "Facebook", "--topic", "商品A"], data); check("予定の登録", r.returncode == 0 and "P-0001" in r.stdout)
    r = run(["plan-add", "--date", "2026-12-11", "--media", "Facebook", "--topic", "商品B"], data); check("間隔3日未満を止める", "登録しませんでした" in r.stdout)
    r = run(["plan-add", "--date", "2026-12-11", "--media", "Facebook", "--topic", "商品B", "--force"], data); check("--forceで注意つき登録", r.returncode == 0 and "間隔の注意つき" in r.stdout)
    r = run(["plan-add", "--date", "2026-12-20", "--media", "未登録媒体", "--topic", "x"], data); check("未登録媒体を止める", r.returncode != 0)
    r = run(["record-add", "--date", "2026-12-10", "--media", "Facebook", "--topic", "商品A", "--reactions", "5", "--inquiries", "1"], data); check("実施の記録", r.returncode == 0 and "R-0001" in r.stdout)
    r = run(["plan-add", "--date", "2026-12-12", "--media", "Facebook", "--topic", "商品C"], data); check("実施との間隔も見る", "登録しませんでした" in r.stdout)
    r = run(["copy-add", "--title", "紹介文", "--media", "Facebook", "--body", "本文です"], data); check("宣伝文の保管", r.returncode == 0 and "C-0001" in r.stdout)
    r = run(["copy-use", "--id", "C-0001", "--date", "2026-12-10", "--media", "Facebook"], data); check("使い回しの記録", r.returncode == 0 and "通算 1 回" in r.stdout)
    r = run(["copy-add", "--title", "悪い文", "--body", "連絡は test@example.com まで"], data); check("個人データらしい文字列を止める", r.returncode != 0)
    r = run(["plan-done", "--id", "P-0001"], data); check("予定の実施済み化", r.returncode == 0 and "実施済み" in r.stdout)
    r = run(["summary"], data); check("集計の表示", r.returncode == 0 and "Facebook" in r.stdout and "次の実施可能日" in r.stdout)
    r = run(["media-list"], data); check("媒体一覧と次の実施可能日", r.returncode == 0 and "2026-12-14" in r.stdout)
    d = json.load(open(data, encoding="utf-8"))
    check("台帳の件数", len(d["media"]) == 1 and len(d["plans"]) == 2 and len(d["records"]) == 1 and len(d["copies"]) == 1)

# 見本台帳の確認（正本は壊さない：読み取りのみ）
sample = os.path.join(HERE, "ad_agent.json")
d = json.load(open(sample, encoding="utf-8"))
check("見本台帳：媒体8件", len(d["media"]) == 8)
check("見本台帳：予定17件・実施5件", len(d["plans"]) == 17 and len(d["records"]) == 5)
r = subprocess.run([sys.executable, TOOL, "summary"], capture_output=True, text=True)
check("見本台帳で集計が動く", r.returncode == 0 and "ブルーウィング8" in r.stdout)

print(f"\n合計：{passed} PASS／{failed} FAIL")
sys.exit(1 if failed else 0)
