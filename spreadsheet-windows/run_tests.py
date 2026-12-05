#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_tests.py — 表計算作成AIの動作テスト

使い方: python3 run_tests.py
生成ファイルは一時フォルダに作るので、元のファイルは変わりません。
"""

import csv
import io
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import spreadsheet_ai as sa

# Windows のコンソール（cp1252 等）でも日本語を表示できるよう、
# 標準出力と標準エラーを UTF-8 に切り替える。出力先が無い場合は何もしない。
for _stream in (sys.stdout, sys.stderr):
    try:
        if _stream is not None:
            _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print("{} {} {}".format("PASS" if cond else "FAIL", name, detail))


def run_cli(args):
    return subprocess.run(
        [sys.executable, os.path.join(HERE, "spreadsheet_ai.py")] + args,
        capture_output=True, text=True, encoding="utf-8", errors="replace")


def read_csv(path):
    with open(path, encoding="utf-8-sig") as fh:
        return list(csv.reader(fh))


def write_json(tmp, name, obj):
    p = os.path.join(tmp, name)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False)
    return p


INVOICE = {
    "to": "株式会社みほん商事 御中", "date": "2026-12-04", "number": "INV-1",
    "from": "AIS",
    "items": [{"name": "相談料", "qty": 1, "price": 30000},
              {"name": "資料作成", "qty": 2, "price": 5000}],
    "tax_rate": 0.10,
}


def main():
    tmp = tempfile.mkdtemp(prefix="spreadsheet-ai-test-")

    # 1. 請求書シートの期待値（小計・税・合計）
    sheet = sa.build_bill(INVOICE, "invoice")
    check("請求書の小計", sheet["expect"]["subtotal"] == 40000)
    check("請求書の消費税", sheet["expect"]["tax"] == 4000)
    check("請求書の合計", sheet["expect"]["total"] == 44000)

    # 2. 消費税の切り捨て（小計999円・10% → 99円）
    odd = dict(INVOICE, items=[{"name": "x", "qty": 1, "price": 999}])
    s2 = sa.build_bill(odd, "invoice")
    check("消費税は円未満切り捨て", s2["expect"]["tax"] == 99 and s2["expect"]["total"] == 1098)

    # 3. 税率の変更（8%）
    r8 = dict(INVOICE, tax_rate=0.08)
    s3 = sa.build_bill(r8, "invoice")
    check("税率8%の消費税", s3["expect"]["tax"] == 3200)

    # 4. 見積書の題と有効期限
    est = dict(INVOICE, valid_until="2026-12-31")
    s4 = sa.build_bill(est, "estimate")
    flat = [c["v"] for row in s4["rows"] for c in row if c]
    check("見積書の題と有効期限", "見積書" in flat and "2026-12-31" in flat)

    # 5. 明細が空の請求書（合計0で作れる）
    s5 = sa.build_bill({"items": []}, "invoice")
    check("明細なし請求書は合計0", s5["expect"]["total"] == 0)

    # 6. 数量が文字列だとエラー
    try:
        sa.build_bill({"items": [{"name": "x", "qty": "2", "price": 100}]}, "invoice")
        check("数量の文字列はエラー", False)
    except sa.SpecError:
        check("数量の文字列はエラー", True)

    # 7. 台帳の残高計算
    led = sa.build_ledger({"opening": 10000, "entries": [
        {"date": "2026-12-01", "desc": "入金", "in": 5000, "out": 0},
        {"date": "2026-12-02", "desc": "出金", "in": 0, "out": 1200},
        {"date": "2026-12-03", "desc": "出金", "in": 0, "out": 800}]})
    check("台帳の最終残高", led["expect"]["balance"] == 13000)

    # 8. 集計表の合計
    sm = sa.build_summary({"rows": [
        {"item": "書籍", "qty": 3, "amount": 4500},
        {"item": "文具", "qty": 10, "amount": 2300}]})
    check("集計表の合計", sm["expect"]["total_amount"] == 6800 and sm["expect"]["total_qty"] == 13)

    # 9. カスタム表（積の列と合計行）
    spec = {"title": "売上表",
            "columns": [{"name": "品名", "type": "text"},
                        {"name": "数量", "type": "number"},
                        {"name": "単価", "type": "money"},
                        {"name": "金額", "type": "product", "of": [1, 2]}],
            "rows": [["りんご", 3, 100], ["みかん", 5, 80]],
            "total_row": True}
    cs = sa.build_custom(spec)
    check("カスタム表の金額列の合計", cs["expect"]["sum_col3"] == 700)

    # 10. カスタム表の行の要素数が合わないとエラー
    try:
        bad = dict(spec, rows=[["りんご", 3]])
        sa.build_custom(bad)
        check("カスタム表の要素数エラー", False)
    except sa.SpecError:
        check("カスタム表の要素数エラー", True)

    # 11. xlsx生成と数式の確認
    inv_json = write_json(tmp, "inv.json", INVOICE)
    xlsx_path = os.path.join(tmp, "inv.xlsx")
    r = run_cli(["make", "invoice", "--data", inv_json, "--out", xlsx_path])
    ok = r.returncode == 0 and os.path.exists(xlsx_path)
    check("xlsx生成（CLI）", ok, r.stderr.strip())
    if ok:
        from openpyxl import load_workbook
        ws = load_workbook(xlsx_path).active
        formulas = [c.value for row in ws.iter_rows() for c in row
                    if isinstance(c.value, str) and c.value.startswith("=")]
        check("xlsxに金額の積の数式", any("*" in f for f in formulas))
        check("xlsxに小計のSUM数式", any(f.startswith("=SUM") for f in formulas))
        check("xlsxに消費税のROUNDDOWN数式", any("ROUNDDOWN" in f for f in formulas))
        vals = [c.value for row in ws.iter_rows() for c in row]
        check("xlsxに宛名と品目", "株式会社みほん商事 御中" in vals and "相談料" in vals)

    # 12. CSV生成と数値の確認
    csv_path = os.path.join(tmp, "inv.csv")
    r = run_cli(["make", "invoice", "--data", inv_json, "--out", csv_path])
    ok = r.returncode == 0 and os.path.exists(csv_path)
    check("CSV生成（CLI）", ok, r.stderr.strip())
    if ok:
        rows = read_csv(csv_path)
        flat = [tok for row in rows for tok in row]
        check("CSVに小計・税・合計の数値", "40000" in flat and "4000" in flat and "44000" in flat)

    # 13. 台帳CSVの残高
    led_json = write_json(tmp, "led.json", {"opening": 10000, "entries": [
        {"date": "2026-12-01", "desc": "入金", "in": 5000, "out": 0},
        {"date": "2026-12-02", "desc": "出金", "in": 0, "out": 2000}]})
    led_csv = os.path.join(tmp, "led.csv")
    r = run_cli(["make", "ledger", "--data", led_json, "--out", led_csv])
    ok = r.returncode == 0
    if ok:
        rows = read_csv(led_csv)
        check("台帳CSVの最終残高13000", rows[-1][-1] == "13000")
    else:
        check("台帳CSVの最終残高13000", False, r.stderr.strip())

    # 14. 雛形（blank）の生成
    blank_path = os.path.join(tmp, "blank.xlsx")
    r = run_cli(["blank", "invoice", "--out", blank_path])
    check("雛形の生成", r.returncode == 0 and os.path.exists(blank_path), r.stderr.strip())

    # 15. checkコマンド（正しいCSVは合格）
    r = run_cli(["check", "--file", csv_path, "--template", "invoice", "--data", inv_json])
    check("checkコマンド合格", r.returncode == 0, r.stdout.strip() + r.stderr.strip())

    # 16. checkコマンド（書き換えたCSVは不合格）
    tampered = os.path.join(tmp, "tampered.csv")
    with open(csv_path, encoding="utf-8-sig") as fh:
        text = fh.read().replace("44000", "45000")
    with open(tampered, "w", encoding="utf-8") as fh:
        fh.write(text)
    r = run_cli(["check", "--file", tampered, "--template", "invoice", "--data", inv_json])
    check("checkコマンドで改変を検出", r.returncode == 1)

    # 17. 知らないテンプレートはエラー
    r = run_cli(["make", "unknown", "--data", inv_json, "--out", os.path.join(tmp, "x.csv")])
    check("知らないテンプレートはエラー", r.returncode == 2)

    # 18. データファイルが無いとエラー
    r = run_cli(["make", "invoice", "--data", os.path.join(tmp, "none.json"),
                 "--out", os.path.join(tmp, "x.csv")])
    check("データ無しはエラー", r.returncode == 2)

    # 19. 拡張子が違うとエラー
    r = run_cli(["make", "invoice", "--data", inv_json, "--out", os.path.join(tmp, "x.txt")])
    check("拡張子の誤りはエラー", r.returncode == 2)

    # 20. 見本データ5件が全て生成できる
    samples = os.path.join(HERE, "samples")
    allok = True
    for name, tmpl in (("invoice", "invoice"), ("estimate", "estimate"),
                       ("ledger", "ledger"), ("summary", "summary")):
        out = os.path.join(tmp, "sample_{}.csv".format(tmpl))
        r = run_cli(["make", tmpl, "--data", os.path.join(samples, name + ".json"), "--out", out])
        allok = allok and r.returncode == 0
    r = run_cli(["custom", "--spec", os.path.join(samples, "custom.json"),
                 "--out", os.path.join(tmp, "sample_custom.csv")])
    allok = allok and r.returncode == 0
    check("見本データ5件の生成", allok)

    # 21. templatesコマンド
    r = run_cli(["templates"])
    check("templatesコマンド", r.returncode == 0 and "invoice" in r.stdout)

    failed = [n for n, ok in RESULTS if not ok]
    print("")
    print("合計 {} 件 / 合格 {} 件 / 失敗 {} 件".format(len(RESULTS), len(RESULTS) - len(failed), len(failed)))
    if failed:
        print("失敗: {}".format("、".join(failed)))
        return 1
    print("全件合格")
    return 0


if __name__ == "__main__":
    sys.exit(main())
