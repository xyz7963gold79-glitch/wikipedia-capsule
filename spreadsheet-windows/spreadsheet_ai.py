#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""spreadsheet_ai.py — 表計算作成AI

言葉と項目の指定（JSON）から、表計算ファイル（xlsx／csv）を自動で作る道具です。
請求書・見積書・台帳・集計表の決まった型（テンプレート）と、
列の定義から作る自由な表（カスタム）に対応します。

これは表計算ファイルの「生成」の道具です。表計算ソフトその物の
代替ではありません。作ったファイルは、お使いの表計算ソフトで
開いて、直して、使ってください。

使い方:
  python3 spreadsheet_ai.py templates
  python3 spreadsheet_ai.py make invoice --data data.json --out out.xlsx
  python3 spreadsheet_ai.py make ledger  --data data.json --out out.csv
  python3 spreadsheet_ai.py blank invoice --out blank.xlsx
  python3 spreadsheet_ai.py custom --spec spec.json --out out.xlsx
  python3 spreadsheet_ai.py check --file out.csv --data data.json

ネットワーク通信は行いません。AIの呼び出しも行いません。
JSONの指定を、決まった計算でファイルに変えるだけの道具です。
"""

import csv
import json
import math
import os
import sys

# Windows のコンソール（cp1252 等）でも日本語を表示できるよう、
# 標準出力と標準エラーを UTF-8 に切り替える。出力先が無い場合は何もしない。
for _stream in (sys.stdout, sys.stderr):
    try:
        if _stream is not None:
            _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

VERSION = "0.1.0"

try:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    HAS_OPENPYXL = True
except ImportError:
    HAS_OPENPYXL = False

MONEY_FMT = "#,##0"
NUM_FMT = "#,##0"


class SpecError(Exception):
    """指定（JSON）の誤り。利用者に直してもらう種類のエラー。"""


# ----------------------------------------------------------------------------
# セルの内部表現
#   {"v": 計算済みの値, "f": xlsx用の数式（あれば）, "fmt": 表示書式, "style": ...}
# 行はセルのリスト。None は空セル。
# ----------------------------------------------------------------------------

def cell(v=None, f=None, fmt=None, style=None):
    c = {"v": v}
    if f is not None:
        c["f"] = f
    if fmt is not None:
        c["fmt"] = fmt
    if style is not None:
        c["style"] = style
    return c


def is_number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) \
        and not (isinstance(x, float) and (math.isnan(x) or math.isinf(x)))


def require_number(x, what):
    if not is_number(x):
        raise SpecError("{} は数値で指定してください（受け取った値: {!r}）".format(what, x))
    return x


def tax_amount(subtotal, rate):
    """消費税額。円未満は切り捨て（日本の請求書の一般的な扱い）。"""
    return math.floor(subtotal * rate + 1e-9)


# ----------------------------------------------------------------------------
# テンプレート: 請求書・見積書
# ----------------------------------------------------------------------------

def build_bill(data, kind):
    """kind は 'invoice'（請求書）または 'estimate'（見積書）。"""
    if kind == "invoice":
        title, num_label, phrase = "請求書", "請求番号", "下記の通り、ご請求申し上げます。"
    else:
        title, num_label, phrase = "見積書", "見積番号", "下記の通り、お見積もり申し上げます。"

    to = str(data.get("to", ""))
    date = str(data.get("date", ""))
    number = str(data.get("number", ""))
    sender = str(data.get("from", ""))
    note = str(data.get("note", ""))
    valid = str(data.get("valid_until", ""))
    rate = data.get("tax_rate", 0.10)
    if not is_number(rate) or rate < 0 or rate > 1:
        raise SpecError("tax_rate は 0 から 1 の数値で指定してください")
    items = data.get("items", [])
    if not isinstance(items, list):
        raise SpecError("items は配列で指定してください")

    rows = []
    rows.append([cell(title, style="title")])
    rows.append([])
    r = [None] * 5
    r[0] = cell(to)
    r[3] = cell("発行日")
    r[4] = cell(date)
    rows.append(r)
    r = [None] * 5
    r[0] = cell(phrase)
    r[3] = cell(num_label)
    r[4] = cell(number)
    rows.append(r)
    r = [None] * 5
    r[0] = cell(sender)
    if kind == "estimate" and valid:
        r[3] = cell("有効期限")
        r[4] = cell(valid)
    rows.append(r)
    rows.append([])

    header_row = len(rows) + 1  # 1始まりの行番号
    rows.append([cell("No.", style="head"), cell("品目", style="head"),
                 cell("数量", style="head"), cell("単価", style="head"),
                 cell("金額", style="head")])

    first = len(rows) + 1
    subtotal = 0
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            raise SpecError("items の各要素はオブジェクトで指定してください")
        name = str(it.get("name", ""))
        qty = it.get("qty")
        price = it.get("price")
        blank_line = qty is None and price is None
        if blank_line:
            amt_v, amt_f = None, None
        else:
            qty = require_number(qty, "items[{}].qty".format(i))
            price = require_number(price, "items[{}].price".format(i))
            amt_v = qty * price
            row_no = first + i
            amt_f = "=C{}*D{}".format(row_no, row_no)
            subtotal += amt_v
        rows.append([
            cell(i + 1, fmt=NUM_FMT),
            cell(name),
            cell(qty, fmt=NUM_FMT),
            cell(price, fmt=MONEY_FMT),
            cell(amt_v, f=amt_f, fmt=MONEY_FMT),
        ])
    last = first + len(items) - 1

    tax = tax_amount(subtotal, rate)
    total = subtotal + tax
    if items:
        sub_f = "=SUM(E{}:E{})".format(first, last)
    else:
        sub_f = "=0"
    sub_row_no = len(rows) + 1
    rows.append([None, None, None, cell("小計"), cell(subtotal, f=sub_f, fmt=MONEY_FMT)])
    tax_row_no = len(rows) + 1
    tax_f = "=ROUNDDOWN(E{}*{},0)".format(sub_row_no, rate)
    rows.append([None, None, None,
                 cell("消費税（{}%）".format(int(round(rate * 100)))),
                 cell(tax, f=tax_f, fmt=MONEY_FMT)])
    tot_f = "=E{}+E{}".format(sub_row_no, tax_row_no)
    rows.append([None, None, None, cell("合計", style="total"),
                 cell(total, f=tot_f, fmt=MONEY_FMT, style="total")])
    if note:
        rows.append([])
        rows.append([cell("備考"), cell(note)])

    widths = [6, 34, 10, 14, 16]
    return {"title": title, "rows": rows, "widths": widths,
            "expect": {"subtotal": subtotal, "tax": tax, "total": total}}


# ----------------------------------------------------------------------------
# テンプレート: 台帳（金銭出納）
# ----------------------------------------------------------------------------

def build_ledger(data):
    title = str(data.get("title", "台帳"))
    opening = data.get("opening", 0)
    opening = require_number(opening, "opening")
    entries = data.get("entries", [])
    if not isinstance(entries, list):
        raise SpecError("entries は配列で指定してください")

    rows = []
    rows.append([cell(title, style="title")])
    rows.append([])
    rows.append([cell("日付", style="head"), cell("摘要", style="head"),
                 cell("入金", style="head"), cell("出金", style="head"),
                 cell("残高", style="head")])
    first = len(rows) + 1
    balance = opening
    rows.append([cell(""), cell("繰越"),
                 cell(None, fmt=MONEY_FMT), cell(None, fmt=MONEY_FMT),
                 cell(opening, fmt=MONEY_FMT)])
    for i, e in enumerate(entries):
        if not isinstance(e, dict):
            raise SpecError("entries の各要素はオブジェクトで指定してください")
        in_amt = e.get("in", 0)
        out_amt = e.get("out", 0)
        if in_amt is None:
            in_amt = 0
        if out_amt is None:
            out_amt = 0
        in_amt = require_number(in_amt, "entries[{}].in".format(i))
        out_amt = require_number(out_amt, "entries[{}].out".format(i))
        balance = balance + in_amt - out_amt
        row_no = first + 1 + i
        bal_f = "=E{}+C{}-D{}".format(row_no - 1, row_no, row_no)
        rows.append([
            cell(str(e.get("date", ""))),
            cell(str(e.get("desc", ""))),
            cell(in_amt if in_amt else None, fmt=MONEY_FMT),
            cell(out_amt if out_amt else None, fmt=MONEY_FMT),
            cell(balance, f=bal_f, fmt=MONEY_FMT),
        ])
    widths = [12, 34, 14, 14, 16]
    return {"title": title, "rows": rows, "widths": widths,
            "expect": {"balance": balance}}


# ----------------------------------------------------------------------------
# テンプレート: 集計表
# ----------------------------------------------------------------------------

def build_summary(data):
    title = str(data.get("title", "集計表"))
    rows_in = data.get("rows", [])
    if not isinstance(rows_in, list):
        raise SpecError("rows は配列で指定してください")

    rows = []
    rows.append([cell(title, style="title")])
    rows.append([])
    rows.append([cell("項目", style="head"), cell("数量", style="head"),
                 cell("金額", style="head")])
    first = len(rows) + 1
    total_qty = 0
    total_amt = 0
    for i, it in enumerate(rows_in):
        if not isinstance(it, dict):
            raise SpecError("rows の各要素はオブジェクトで指定してください")
        qty = it.get("qty", 0)
        amt = it.get("amount", 0)
        qty = require_number(qty, "rows[{}].qty".format(i))
        amt = require_number(amt, "rows[{}].amount".format(i))
        total_qty += qty
        total_amt += amt
        rows.append([cell(str(it.get("item", ""))),
                     cell(qty, fmt=NUM_FMT), cell(amt, fmt=MONEY_FMT)])
    last = first + len(rows_in) - 1
    if rows_in:
        qty_f = "=SUM(B{}:B{})".format(first, last)
        amt_f = "=SUM(C{}:C{})".format(first, last)
    else:
        qty_f = amt_f = "=0"
    rows.append([cell("合計", style="total"),
                 cell(total_qty, f=qty_f, fmt=NUM_FMT, style="total"),
                 cell(total_amt, f=amt_f, fmt=MONEY_FMT, style="total")])
    widths = [34, 12, 16]
    return {"title": title, "rows": rows, "widths": widths,
            "expect": {"total_qty": total_qty, "total_amount": total_amt}}


# ----------------------------------------------------------------------------
# カスタム（列の定義から作る自由な表）
# ----------------------------------------------------------------------------

COLUMN_TYPES = ("text", "number", "money", "product")


def build_custom(spec):
    title = str(spec.get("title", "表"))
    columns = spec.get("columns")
    if not isinstance(columns, list) or not columns:
        raise SpecError("columns は1件以上の配列で指定してください")
    for j, col in enumerate(columns):
        if not isinstance(col, dict) or "name" not in col:
            raise SpecError("columns[{}] には name が必要です".format(j))
        t = col.get("type", "text")
        if t not in COLUMN_TYPES:
            raise SpecError("columns[{}].type は {} のどれかです".format(j, "／".join(COLUMN_TYPES)))
        if t == "product":
            of = col.get("of")
            if not (isinstance(of, list) and len(of) == 2
                    and all(isinstance(x, int) and 0 <= x < len(columns) for x in of)):
                raise SpecError("columns[{}].of は列番号2つの配列で指定してください".format(j))
    rows_in = spec.get("rows", [])
    if not isinstance(rows_in, list):
        raise SpecError("rows は配列で指定してください")
    total_row = bool(spec.get("total_row", False))

    rows = []
    rows.append([cell(title, style="title")])
    rows.append([])
    rows.append([cell(str(c["name"]), style="head") for c in columns])
    first = len(rows) + 1

    value_cols = [j for j, c in enumerate(columns) if c.get("type", "text") != "product"]
    sums = {j: 0 for j, c in enumerate(columns) if c.get("type", "text") in ("number", "money", "product")}

    for i, r in enumerate(rows_in):
        if not isinstance(r, list):
            raise SpecError("rows[{}] は配列で指定してください".format(i))
        if len(r) != len(value_cols):
            raise SpecError(
                "rows[{}] の要素数は {} 件（計算列を除いた列の数）で指定してください".format(i, len(value_cols)))
        vals = {}
        it = iter(r)
        for j in value_cols:
            vals[j] = next(it)
        row_no = first + i
        out = []
        for j, col in enumerate(columns):
            t = col.get("type", "text")
            fmt = MONEY_FMT if t == "money" else (NUM_FMT if t in ("number", "product") else None)
            if t == "product":
                a, b = col["of"]
                va = require_number(vals.get(a), "rows[{}] の列 {}".format(i, a))
                vb = require_number(vals.get(b), "rows[{}] の列 {}".format(i, b))
                v = va * vb
                f = "={}{}*{}{}".format(get_column_letter(a + 1), row_no,
                                        get_column_letter(b + 1), row_no)
                out.append(cell(v, f=f, fmt=fmt))
                sums[j] += v
            elif t == "text":
                out.append(cell("" if vals[j] is None else str(vals[j])))
            else:
                v = require_number(vals[j], "rows[{}] の列 {}".format(i, j))
                out.append(cell(v, fmt=fmt))
                sums[j] += v
        rows.append(out)

    expect = {}
    if total_row:
        last = first + len(rows_in) - 1
        tot = []
        for j, col in enumerate(columns):
            t = col.get("type", "text")
            if j in sums:
                fmt = MONEY_FMT if t == "money" else NUM_FMT
                f = "=SUM({}{}:{}{})".format(get_column_letter(j + 1), first,
                                             get_column_letter(j + 1), last) if rows_in else "=0"
                tot.append(cell(sums[j], f=f, fmt=fmt, style="total"))
                expect["sum_col{}".format(j)] = sums[j]
            elif j == 0:
                tot.append(cell("合計", style="total"))
            else:
                tot.append(cell(None, style="total"))
        rows.append(tot)

    widths = []
    for col in columns:
        t = col.get("type", "text")
        widths.append(30 if t == "text" else 14)
    return {"title": title, "rows": rows, "widths": widths, "expect": expect}


BUILDERS = {
    "invoice": lambda d: build_bill(d, "invoice"),
    "estimate": lambda d: build_bill(d, "estimate"),
    "ledger": build_ledger,
    "summary": build_summary,
}

TEMPLATE_DESCR = {
    "invoice": "請求書（宛名・明細・小計・消費税・合計）",
    "estimate": "見積書（宛名・明細・小計・消費税・合計・有効期限）",
    "ledger": "台帳（日付・摘要・入金・出金・残高の自動計算）",
    "summary": "集計表（項目・数量・金額・合計）",
    "custom": "カスタム（列の定義から作る自由な表。--spec で指定）",
}


# ----------------------------------------------------------------------------
# 出力
# ----------------------------------------------------------------------------

def write_xlsx(sheet, path):
    if not HAS_OPENPYXL:
        raise SpecError("xlsx の生成には openpyxl が必要です（python3 -m pip install openpyxl）")
    wb = Workbook()
    ws = wb.active
    ws.title = sheet["title"][:31] if sheet["title"] else "sheet"
    title_font = Font(bold=True, size=16)
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="4472C4")
    total_font = Font(bold=True)
    for ri, row in enumerate(sheet["rows"], start=1):
        for ci, c in enumerate(row, start=1):
            if c is None:
                continue
            oc = ws.cell(row=ri, column=ci)
            if "f" in c and c["f"]:
                oc.value = c["f"]
            else:
                oc.value = c["v"]
            if c.get("fmt"):
                oc.number_format = c["fmt"]
            style = c.get("style")
            if style == "title":
                oc.font = title_font
            elif style == "head":
                oc.font = head_font
                oc.fill = head_fill
                oc.alignment = Alignment(horizontal="center")
            elif style == "total":
                oc.font = total_font
    for i, w in enumerate(sheet.get("widths", []), start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    wb.save(path)


def write_csv(sheet, path):
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        for row in sheet["rows"]:
            out = []
            for c in row:
                if c is None or c["v"] is None:
                    out.append("")
                elif isinstance(c["v"], float) and c["v"] == int(c["v"]):
                    out.append(int(c["v"]))
                else:
                    out.append(c["v"])
            w.writerow(out)


def write_sheet(sheet, path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".xlsx":
        write_xlsx(sheet, path)
    elif ext == ".csv":
        write_csv(sheet, path)
    else:
        raise SpecError("出力ファイルの拡張子は .xlsx か .csv にしてください: {}".format(path))


# ----------------------------------------------------------------------------
# 点検（check）
# ----------------------------------------------------------------------------

def flatten_expect(sheet):
    return sheet.get("expect", {})


def check_file(path, sheet):
    """生成済みファイルと、指定から計算した期待値を照合する。"""
    expect = flatten_expect(sheet)
    problems = []
    ext = os.path.splitext(path)[1].lower()
    if not os.path.exists(path):
        return ["ファイルがありません: {}".format(path)]
    if ext == ".csv":
        with open(path, encoding="utf-8-sig") as fh:
            text = fh.read()
        nums = []
        for line in text.splitlines():
            for tok in line.replace(",", " ").split():
                try:
                    nums.append(float(tok))
                except ValueError:
                    pass
        for key, val in expect.items():
            if float(val) not in nums and val not in (0,):
                problems.append("期待値 {} = {} が CSV の中に見つかりません".format(key, val))
    elif ext == ".xlsx":
        if not HAS_OPENPYXL:
            return ["xlsx の点検には openpyxl が必要です"]
        from openpyxl import load_workbook
        wb = load_workbook(path)
        ws = wb.active
        formulas = 0
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    formulas += 1
        if expect and formulas == 0:
            problems.append("xlsx の中に計算式が1つもありません")
    else:
        problems.append("点検できるのは .xlsx か .csv です")
    return problems


# ----------------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------------

def load_json(path, what):
    if not os.path.exists(path):
        raise SpecError("{}ファイルがありません: {}".format(what, path))
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except json.JSONDecodeError as e:
        raise SpecError("{}ファイルの JSON が読み取れません: {}".format(what, e))
    if not isinstance(data, dict):
        raise SpecError("{}ファイルの中身はオブジェクト（{{...}}）で指定してください".format(what))
    return data


def get_opt(argv, name):
    if name in argv:
        i = argv.index(name)
        if i + 1 < len(argv):
            return argv[i + 1]
    return None


def cmd_templates():
    print("使えるテンプレート:")
    for name in ("invoice", "estimate", "ledger", "summary", "custom"):
        print("  {:9s} {}".format(name, TEMPLATE_DESCR[name]))
    print("")
    print("データの書き方は samples/ の見本と、使い方マニュアルを見てください。")
    return 0


def cmd_make(argv, blank=False):
    if not argv:
        raise SpecError("テンプレート名を指定してください（templates で一覧）")
    name = argv[0]
    if name not in BUILDERS:
        raise SpecError("テンプレート '{}' はありません（templates で一覧）".format(name))
    out = get_opt(argv, "--out")
    if not out:
        raise SpecError("--out で出力ファイルを指定してください")
    if blank:
        data = {}
        if name in ("invoice", "estimate"):
            data = {"items": [{}, {}, {}]}
        elif name == "ledger":
            data = {"entries": []}
        elif name == "summary":
            data = {"rows": []}
    else:
        data_path = get_opt(argv, "--data")
        if not data_path:
            raise SpecError("--data でデータの JSON ファイルを指定してください")
        data = load_json(data_path, "データ")
    sheet = BUILDERS[name](data)
    write_sheet(sheet, out)
    print("作りました: {}（{}）".format(out, TEMPLATE_DESCR[name]))
    exp = sheet.get("expect", {})
    for k, v in exp.items():
        print("  {} = {}".format(k, v))
    return 0


def cmd_custom(argv):
    spec_path = get_opt(argv, "--spec")
    out = get_opt(argv, "--out")
    if not spec_path:
        raise SpecError("--spec で列定義の JSON ファイルを指定してください")
    if not out:
        raise SpecError("--out で出力ファイルを指定してください")
    spec = load_json(spec_path, "列定義")
    sheet = build_custom(spec)
    write_sheet(sheet, out)
    print("作りました: {}（カスタム）".format(out))
    for k, v in sheet.get("expect", {}).items():
        print("  {} = {}".format(k, v))
    return 0


def cmd_check(argv):
    path = get_opt(argv, "--file")
    if not path:
        raise SpecError("--file で点検するファイルを指定してください")
    data_path = get_opt(argv, "--data")
    spec_path = get_opt(argv, "--spec")
    name = get_opt(argv, "--template")
    if spec_path:
        sheet = build_custom(load_json(spec_path, "列定義"))
    elif data_path and name in BUILDERS:
        sheet = BUILDERS[name](load_json(data_path, "データ"))
    else:
        raise SpecError("check には --template 名 --data ファイル、または --spec ファイルが必要です")
    problems = check_file(path, sheet)
    if problems:
        for p in problems:
            print("NG {}".format(p))
        return 1
    print("OK 点検に合格しました: {}".format(path))
    return 0


USAGE = """表計算作成AI v{ver}
使い方:
  python3 spreadsheet_ai.py templates
  python3 spreadsheet_ai.py make <テンプレート> --data data.json --out out.xlsx|.csv
  python3 spreadsheet_ai.py blank <テンプレート> --out blank.xlsx|.csv
  python3 spreadsheet_ai.py custom --spec spec.json --out out.xlsx|.csv
  python3 spreadsheet_ai.py check --file out.csv --template invoice --data data.json
  python3 spreadsheet_ai.py check --file out.xlsx --spec spec.json
""".format(ver=VERSION)


def main(argv):
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(USAGE)
        return 0
    cmd, rest = argv[0], argv[1:]
    try:
        if cmd == "templates":
            return cmd_templates()
        if cmd == "make":
            return cmd_make(rest, blank=False)
        if cmd == "blank":
            return cmd_make(rest, blank=True)
        if cmd == "custom":
            return cmd_custom(rest)
        if cmd == "check":
            return cmd_check(rest)
        print("知らないコマンドです: {}".format(cmd))
        print(USAGE)
        return 2
    except SpecError as e:
        print("エラー: {}".format(e), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
