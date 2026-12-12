#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""月次締め係（kazoe-tool）。

事務部のかぞえ（会計担当）が担ってきた手順――帳簿の月次締めの点検と、
締め報告書の下書きづくり――を、そのまま部品にした道具です。

線引き:
- 記帳その物は事務員ボット（jimu-tool）の役目。この道具は「締めの点検」と
  「報告書の下書き」だけを行い、台帳その物は変更しません（読み取り専用）
- 税務の判断・申告はしません（税理士の仕事）。ここで出すのは機械的な
  点検結果と集計だけです
- 数字は台帳にある物だけを使い、無い数字は作りません

入力の台帳形式（事務員ボットの仕訳台帳と互換）:
  CSV: 日付,勘定科目,摘要,入金,出金
  JSON: [{"date": "...", "account": "...", "summary": "...",
          "in": 0, "out": 0}, ...] または {"entries": [...]}

使い方:
  python3 kazoe.py close --ledger ledger.csv --month 2026-11
  python3 kazoe.py close --ledger ledger.csv --month 2026-11 --out report.md
  python3 kazoe.py close --ledger ledger.csv --month 2026-11 --json
"""

import argparse
import csv
import io
import json
import os
import sys
from collections import OrderedDict
from datetime import datetime

for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

VERSION = "0.1.0"


def error_exit(msg):
    print(f"エラー: {msg}", file=sys.stderr)
    sys.exit(1)


def parse_amount(value):
    """金額を数値にする。空は0。数値化できなければ None。"""
    if value is None:
        return 0
    if isinstance(value, (int, float)):
        return value
    s = str(value).strip().replace(",", "").replace("円", "")
    if s == "":
        return 0
    try:
        return int(s)
    except ValueError:
        try:
            return float(s)
        except ValueError:
            return None


def load_ledger(path):
    """台帳を読み、共通形式の行リストにする。各行は dict:
    {date, account, summary, in, out, line}（line は元の行番号、1始まり）"""
    if not os.path.exists(path):
        error_exit(f"台帳ファイルが見つかりません: {path}")
    rows = []
    if path.lower().endswith(".json"):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except json.JSONDecodeError as e:
            error_exit(f"JSONの形式が壊れています: {path} ({e})")
        except OSError as e:
            error_exit(f"台帳ファイルを読めません: {path} ({e})")
        entries = data.get("entries", []) if isinstance(data, dict) else data
        if not isinstance(entries, list):
            error_exit("JSON台帳は、配列か {\"entries\": [...]} の形にしてください")
        for i, e in enumerate(entries):
            if not isinstance(e, dict):
                rows.append({"date": "", "account": "", "summary": "",
                             "in": None, "out": None, "line": i + 1,
                             "raw_ok": False})
                continue
            rows.append({
                "date": str(e.get("date", e.get("日付", ""))).strip(),
                "account": str(e.get("account", e.get("勘定科目", ""))).strip(),
                "summary": str(e.get("summary", e.get("摘要", ""))).strip(),
                "in": parse_amount(e.get("in", e.get("入金", 0))),
                "out": parse_amount(e.get("out", e.get("出金", 0))),
                "line": i + 1,
                "raw_ok": True,
            })
    else:
        try:
            with open(path, encoding="utf-8-sig", newline="") as f:
                text = f.read()
        except OSError as e:
            error_exit(f"台帳ファイルを読めません: {path} ({e})")
        reader = csv.DictReader(io.StringIO(text))
        if reader.fieldnames is None or "日付" not in reader.fieldnames:
            error_exit("CSV台帳の見出しは「日付,勘定科目,摘要,入金,出金」にしてください")
        for i, r in enumerate(reader):
            rows.append({
                "date": (r.get("日付") or "").strip(),
                "account": (r.get("勘定科目") or "").strip(),
                "summary": (r.get("摘要") or "").strip(),
                "in": parse_amount(r.get("入金")),
                "out": parse_amount(r.get("出金")),
                "line": i + 2,  # 見出しが1行目
                "raw_ok": True,
            })
    return rows


def valid_date(s):
    try:
        datetime.strptime(s, "%Y-%m-%d")
        return True
    except (ValueError, TypeError):
        return False


def close_month(rows, month):
    """対象月の締め点検を行う。結果を dict で返す。"""
    problems = []   # 直す所（締めの前に解消する物）
    warnings = []   # 注意（締めは出来るが申告する物）
    in_month = []
    out_of_month = 0
    seen = {}
    for r in rows:
        line = r["line"]
        if not r["raw_ok"]:
            problems.append(f"行{line}: 形式が壊れています（項目になっていません）")
            continue
        if not valid_date(r["date"]):
            problems.append(f"行{line}: 日付が読めません（{r['date'] or '空'}）")
            continue
        if r["in"] is None or r["out"] is None:
            problems.append(f"行{line}: 金額が数値になっていません")
            continue
        if r["account"] == "":
            problems.append(f"行{line}: 勘定科目が空です")
            continue
        if r["in"] < 0 or r["out"] < 0:
            problems.append(f"行{line}: 金額が負の値です")
            continue
        if r["in"] > 0 and r["out"] > 0:
            warnings.append(f"行{line}: 入金と出金の両方に金額があります（{r['date']} {r['account']}）")
        if r["in"] == 0 and r["out"] == 0:
            warnings.append(f"行{line}: 入金・出金とも0です（{r['date']} {r['account']}）")
        key = (r["date"], r["account"], r["summary"], r["in"], r["out"])
        if key in seen:
            warnings.append(
                f"行{line}: 行{seen[key]}と全く同じ内容です（重複の候補。"
                "本当に2件ある場合はそのままで構いません）")
        else:
            seen[key] = line
        if r["date"].startswith(month):
            in_month.append(r)
        else:
            out_of_month += 1

    accounts = OrderedDict()
    for r in in_month:
        a = accounts.setdefault(r["account"], {"in": 0, "out": 0, "count": 0})
        a["in"] += r["in"]
        a["out"] += r["out"]
        a["count"] += 1
    total_in = sum(a["in"] for a in accounts.values())
    total_out = sum(a["out"] for a in accounts.values())

    return {
        "month": month,
        "entry_count": len(in_month),
        "out_of_month_count": out_of_month,
        "accounts": [
            {"account": name, "in": a["in"], "out": a["out"],
             "balance": a["in"] - a["out"], "count": a["count"]}
            for name, a in accounts.items()
        ],
        "total_in": total_in,
        "total_out": total_out,
        "total_balance": total_in - total_out,
        "problems": problems,
        "warnings": warnings,
        "closable": len(problems) == 0,
    }


def fmt_money(n):
    if isinstance(n, float) and n == int(n):
        n = int(n)
    return f"{n:,}"


def render_report(res, ledger_path):
    lines = []
    y, m = res["month"].split("-")
    lines.append(f"# 月次締め報告書（下書き）― {y}年{int(m)}月")
    lines.append("")
    lines.append(f"台帳：{ledger_path}")
    lines.append(f"作成：月次締め係（kazoe-tool）v{VERSION}")
    lines.append("")
    lines.append("## 締めの判定（機械的な点検の結果）")
    lines.append("")
    if res["closable"]:
        lines.append("- **締められます**（形式の直し所はありません）")
    else:
        lines.append(f"- **まだ締められません**（直し所が{len(res['problems'])}件あります）")
    lines.append(f"- 注意の申告：{len(res['warnings'])}件")
    lines.append(f"- 対象月の件数：{res['entry_count']}件"
                 f"（対象月以外の行：{res['out_of_month_count']}件）")
    lines.append("")
    lines.append("## 科目別の集計")
    lines.append("")
    if res["accounts"]:
        lines.append("| 勘定科目 | 件数 | 入金 | 出金 | 差引 |")
        lines.append("|---|---|---|---|---|")
        for a in res["accounts"]:
            lines.append(f"| {a['account']} | {a['count']} | {fmt_money(a['in'])} | "
                         f"{fmt_money(a['out'])} | {fmt_money(a['balance'])} |")
        lines.append(f"| **合計** | **{res['entry_count']}** | **{fmt_money(res['total_in'])}** | "
                     f"**{fmt_money(res['total_out'])}** | **{fmt_money(res['total_balance'])}** |")
    else:
        lines.append("対象月の記録はありませんでした。")
    lines.append("")
    if res["problems"]:
        lines.append("## 直し所")
        lines.append("")
        for p in res["problems"]:
            lines.append(f"- {p}")
        lines.append("")
    if res["warnings"]:
        lines.append("## 注意の申告")
        lines.append("")
        for w in res["warnings"]:
            lines.append(f"- {w}")
        lines.append("")
    lines.append("## 注記")
    lines.append("")
    lines.append("- この報告書は下書きです。数字は台帳に記録された物だけを集計しており、無い数字は作っていません")
    lines.append("- 税務の判断・申告はこの道具の範囲外です（税理士の仕事）")
    lines.append("- 台帳その物は変更していません（読み取り専用）")
    lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="月次締め係：台帳の月次締め点検と報告書の下書き")
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("close", help="対象月の締め点検を行う")
    c.add_argument("--ledger", required=True, help="台帳ファイル（CSVまたはJSON）")
    c.add_argument("--month", required=True, help="対象月（YYYY-MM）")
    c.add_argument("--out", help="報告書（Markdown）の保存先")
    c.add_argument("--json", action="store_true", help="結果をJSONで出す")
    args = ap.parse_args()

    if args.cmd != "close":
        ap.print_help()
        return 1
    if len(args.month) != 7 or args.month[4] != "-":
        error_exit("対象月は YYYY-MM の形で指定してください（例：2026-11）")

    rows = load_ledger(args.ledger)
    res = close_month(rows, args.month)
    res["ledger"] = args.ledger

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        report = render_report(res, args.ledger)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as f:
                f.write(report)
            print(f"報告書を保存しました: {args.out}")
            print(f"判定: {'締められます' if res['closable'] else 'まだ締められません'}"
                  f"（直し所{len(res['problems'])}件／注意{len(res['warnings'])}件）")
        else:
            print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
