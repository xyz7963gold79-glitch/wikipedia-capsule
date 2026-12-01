#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
jimu.py - 事務員ボット「jimu-tool」v0.1

岡崎幸雄の受託事業の事務（記帳・領収書発行）を担うコマンドラインツール。
Python標準ライブラリのみで動作する。

サブコマンド:
  receipt  領収書を発行する（連番採番、HTML生成、領収書台帳へ記録、二重発行チェック）
  entry    仕訳台帳へ1件追記し、当月の合計を表示する
  report   仕訳台帳の月別集計と、領収書の発行件数・合計金額を表示する

データファイル（このスクリプトと同じフォルダに自動作成）:
  receipts.csv  領収書台帳（番号,日付,宛名,金額,但し書き,ファイル名）
  ledger.csv    仕訳台帳（日付,勘定科目,摘要,入金,出金）
  receipts/     発行した領収書HTMLの保存フォルダ

注意: 本物の会計帳簿（会計帳簿・財務諸表.md）には触らない。
月末の締めで、Claudeがこの台帳から帳簿へ転記する運用。
"""

import argparse
import csv
import os
import sys
from datetime import date

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RECEIPTS_CSV = os.path.join(BASE_DIR, "receipts.csv")
LEDGER_CSV = os.path.join(BASE_DIR, "ledger.csv")
RECEIPTS_DIR = os.path.join(BASE_DIR, "receipts")

RECEIPTS_HEADER = ["番号", "日付", "宛名", "金額", "但し書き", "ファイル名"]
LEDGER_HEADER = ["日付", "勘定科目", "摘要", "入金", "出金"]

ISSUER = "岡崎幸雄"


def ensure_files():
    """データファイルと領収書フォルダを、無ければ作成する。"""
    os.makedirs(RECEIPTS_DIR, exist_ok=True)
    if not os.path.exists(RECEIPTS_CSV):
        with open(RECEIPTS_CSV, "w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerow(RECEIPTS_HEADER)
    if not os.path.exists(LEDGER_CSV):
        with open(LEDGER_CSV, "w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerow(LEDGER_HEADER)


def read_rows(path):
    with open(path, "r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def fmt_money(n):
    return f"{int(n):,}"


def fmt_date_jp(iso_date):
    """'2026-12-01' -> '2026年12月1日'"""
    y, m, d = iso_date.split("-")
    return f"{int(y)}年{int(m)}月{int(d)}日"


def esc(s):
    return (
        str(s)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


RECEIPT_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8">
<title>領収書 No.{number}</title>
<style>
  body {{ font-family: "Hiragino Kaku Gothic ProN", "Yu Gothic", sans-serif; background:#f2f2f2; margin:0; padding:24px; }}
  .sheet {{ background:#fff; max-width:720px; margin:0 auto; padding:40px 48px; box-shadow:0 1px 6px rgba(0,0,0,.15); }}
  h1 {{ text-align:center; font-size:28px; letter-spacing:.6em; margin:0 0 24px; font-weight:600; }}
  .row {{ display:flex; justify-content:space-between; align-items:flex-end; margin-bottom:14px; }}
  .meta {{ font-size:13px; color:#333; }}
  .to {{ font-size:20px; border-bottom:2px solid #333; padding:6px 4px; min-height:34px; }}
  .amount {{ margin:26px 0 6px; border:2px solid #333; text-align:center; padding:16px 8px; font-size:30px; font-weight:700; }}
  .tax-note {{ text-align:right; font-size:12px; color:#555; margin-bottom:18px; }}
  .desc {{ font-size:15px; margin:14px 0; }}
  .issuer {{ margin-top:36px; text-align:right; font-size:15px; line-height:1.9; }}
  .stamp {{ display:inline-block; border:1px solid #bbb; color:#bbb; width:76px; height:76px; line-height:76px; text-align:center; font-size:12px; vertical-align:top; margin-left:16px; }}
  .note {{ margin-top:28px; font-size:11px; color:#777; border-top:1px dashed #ccc; padding-top:10px; line-height:1.7; }}
  @media print {{ body{{background:#fff;padding:0}} .sheet{{box-shadow:none}} }}
</style>
</head>
<body>
<div class="sheet">
  <h1>領収書</h1>
  <div class="row">
    <div class="meta">No. {number}</div>
    <div class="meta">発行日：{date_jp}</div>
  </div>
  <div class="to">{to}　様</div>
  <div class="amount">￥{amount}―</div>
  <div class="tax-note">（税込金額）</div>
  <div class="desc">但し、{desc}</div>
  <div class="desc">上記、正に領収いたしました。</div>
  <div class="issuer">
    発行者：{issuer}<span class="stamp">印</span>
  </div>
  <div class="note">
    電子データ（PDF）で渡す場合は収入印紙は不要です。紙で渡す場合、金額が5万円以上だと収入印紙が必要になります。この領収書はインボイス（適格請求書）ではありません。
  </div>
</div>
</body>
</html>
"""


def cmd_receipt(args):
    ensure_files()
    issue_date = args.date or date.today().isoformat()
    amount = int(args.amount)

    rows = read_rows(RECEIPTS_CSV)
    # 二重発行チェック（日付・宛名・金額・但し書きの組み合わせ）
    for r in rows:
        if (
            r["日付"] == issue_date
            and r["宛名"] == args.to
            and int(r["金額"]) == amount
            and r["但し書き"] == args.desc
        ):
            if not args.force:
                print(
                    "警告：同じ内容の領収書が既に発行されています"
                    f"（No.{r['番号']}、{r['日付']}、{r['宛名']}、"
                    f"{fmt_money(r['金額'])}円、{r['但し書き']}）。"
                )
                print("二重発行を防ぐため、発行を中止しました。")
                print("それでも発行する場合は --force を付けてください。")
                return 1
            print(f"注意：二重発行チェックに該当しましたが、--force のため発行します（既存 No.{r['番号']}）。")
            break

    # 次の連番（0001形式）
    numbers = [int(r["番号"]) for r in rows if r["番号"].isdigit()]
    next_no = (max(numbers) + 1) if numbers else 1
    number_str = f"{next_no:04d}"

    filename = f"receipt_{number_str}.html"
    filepath = os.path.join(RECEIPTS_DIR, filename)
    html = RECEIPT_HTML_TEMPLATE.format(
        number=number_str,
        date_jp=esc(fmt_date_jp(issue_date)),
        to=esc(args.to),
        amount=fmt_money(amount),
        desc=esc(args.desc),
        issuer=esc(ISSUER),
    )
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(html)

    with open(RECEIPTS_CSV, "a", encoding="utf-8", newline="") as f:
        csv.writer(f).writerow([number_str, issue_date, args.to, amount, args.desc, filename])

    print(f"領収書を発行しました：No.{number_str}")
    print(f"  日付　：{issue_date}")
    print(f"  宛名　：{args.to} 様")
    print(f"  金額　：{fmt_money(amount)}円（税込）")
    print(f"  但し書き：{args.desc}")
    print(f"  ファイル：receipts/{filename}")
    return 0


def month_totals(rows, ym):
    total_in = 0
    total_out = 0
    for r in rows:
        if r["日付"].startswith(ym):
            total_in += int(r["入金"] or 0)
            total_out += int(r["出金"] or 0)
    return total_in, total_out


def cmd_entry(args):
    ensure_files()
    entry_date = args.date or date.today().isoformat()
    amount_in = int(args.in_amount or 0)
    amount_out = int(args.out_amount or 0)

    with open(LEDGER_CSV, "a", encoding="utf-8", newline="") as f:
        csv.writer(f).writerow(
            [entry_date, args.account, args.summary, amount_in, amount_out]
        )

    ym = entry_date[:7]
    total_in, total_out = month_totals(read_rows(LEDGER_CSV), ym)
    print(f"仕訳を記録しました：{entry_date}／{args.account}／{args.summary}"
          f"／入金 {fmt_money(amount_in)}円／出金 {fmt_money(amount_out)}円")
    print(f"【{ym} の合計】入金 {fmt_money(total_in)}円／出金 {fmt_money(total_out)}円"
          f"／差引 {fmt_money(total_in - total_out)}円")
    return 0


def cmd_report(args):
    ensure_files()
    rows = read_rows(LEDGER_CSV)
    months = sorted({r["日付"][:7] for r in rows})
    print("=== 仕訳台帳 月別集計 ===")
    if not months:
        print("（記録はまだありません）")
    for ym in months:
        total_in, total_out = month_totals(rows, ym)
        print(f"{ym}：入金 {fmt_money(total_in)}円／出金 {fmt_money(total_out)}円"
              f"／差引 {fmt_money(total_in - total_out)}円")

    rrows = read_rows(RECEIPTS_CSV)
    total_amount = sum(int(r["金額"]) for r in rrows)
    print()
    print("=== 領収書 ===")
    print(f"発行済み：{len(rrows)}件／合計金額 {fmt_money(total_amount)}円")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="事務員ボット jimu-tool v0.1（記帳・領収書発行）"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_receipt = sub.add_parser("receipt", help="領収書を発行する")
    p_receipt.add_argument("--to", required=True, help="宛名")
    p_receipt.add_argument("--amount", required=True, type=int, help="金額（円・税込）")
    p_receipt.add_argument("--desc", required=True, help="但し書き")
    p_receipt.add_argument("--date", default=None, help="日付 YYYY-MM-DD（省略時は今日）")
    p_receipt.add_argument("--force", action="store_true",
                           help="二重発行チェックに該当しても発行する")
    p_receipt.set_defaults(func=cmd_receipt)

    p_entry = sub.add_parser("entry", help="仕訳台帳へ1件追記する")
    p_entry.add_argument("--date", default=None, help="日付 YYYY-MM-DD（省略時は今日）")
    p_entry.add_argument("--account", required=True, help="勘定科目")
    p_entry.add_argument("--summary", required=True, help="摘要")
    p_entry.add_argument("--in", dest="in_amount", type=int, default=0, help="入金額")
    p_entry.add_argument("--out", dest="out_amount", type=int, default=0, help="出金額")
    p_entry.set_defaults(func=cmd_entry)

    p_report = sub.add_parser("report", help="月別集計と領収書の集計を表示する")
    p_report.set_defaults(func=cmd_report)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
