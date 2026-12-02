#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""zeimu.py — 税務資料係（税理士へ渡す材料を揃える、記録の整理係）

領収書や支払いの記録を台帳に残し、月ごと・分類ごとに集計して、
「税理士へ渡す材料」の形にまとめる道具です。小さな事業の経営者や
AIエージェントが、日々の記録を税理士へ渡せる形に整えるために
使います。

【正直な線引き】
- 税額の計算・申告書の作成・税務の助言はしません。それは
  税理士の仕事です。この道具が行うのは、記録の整理と集計と、
  材料のまとめだけです。
- 分類は、使う人が付けた物をそのまま使います。分類の正しさ
  （この支払いはこの分類でよいか）の判断はしません。
- 金額は、台帳に登録された物を集計するだけです。記録そのものの
  正しさ（金額の間違い、記録の漏れ）は保証しません。
- 知らせる機能（通知）はありません。動かした時に表示し、
  報告書と材料を残すだけです。

【設計の鉄則：個人データは扱いません】
記録する項目は、次のものだけです。
  id        記録の番号（Z-0001 のように自動で付ける）
  date      日付（YYYY-MM-DD）
  category  分類（使う人が付けた言葉をそのまま使う）
  amount    金額（円。数値）
  payee     支払先の名前（店やサービスの名前）
  memo      メモ

住所・メールアドレス・電話番号などの項目は作りません。
支払先・メモ・分類に、メールアドレスや電話番号らしい文字列が
入っていたら、登録を止めます。

使い方：
  python3 zeimu.py add --date 日付 --category 分類 --amount 金額 [--payee 支払先] [--memo メモ]
  python3 zeimu.py list [--month YYYY-MM] [--category 分類]
  python3 zeimu.py total [--month YYYY-MM]
  python3 zeimu.py pack --month YYYY-MM
  python3 zeimu.py report

台帳ファイルは、このスクリプトと同じ場所の records.json です。
初回に自動で作ります。--data で別のファイルを指定できます（試験用）。
"""
import argparse
import json
import os
import re
import sys
from datetime import date

# アンドロイド対応：標準出力の文字コードが UTF-8 でない環境でも、
# 日本語の表示で落ちないようにする（UTF-8 の環境では何もしない）。
for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DATA = os.path.join(BASE, "records.json")
DATA_PATH = DEFAULT_DATA

# 個人データらしい文字列の目安
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_CANDIDATE_RE = re.compile(r"\+?\d[\d\s-]{8,}\d")
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def today():
    return date.today()


def parse_day(value, label):
    """YYYY-MM-DD を date にする。読めなければ None を返す。"""
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        print(f"エラー：{label}は YYYY-MM-DD の形で書いてください（受け取った値：{value}）。")
        return None


def parse_month(value, label):
    """YYYY-MM の形かどうかを見る。合わなければ None を返す。"""
    if value and MONTH_RE.match(value):
        return value
    print(f"エラー：{label}は YYYY-MM の形で書いてください（受け取った値：{value}）。")
    return None


def looks_like_phone(text):
    """連続した数字や、区切り入りの数字の並びが、電話番号らしくないか見る。"""
    for candidate in PHONE_CANDIDATE_RE.findall(text or ""):
        digits = re.sub(r"\D", "", candidate)
        if len(digits) >= 10:
            return True
    return False


def check_text(label, text):
    """支払先・メモなどに個人データらしい文字列があれば止める。"""
    if text and (EMAIL_RE.search(text) or looks_like_phone(text)):
        print(f"エラー：{label}に、メールアドレスや電話番号らしい文字列が含まれています。")
        print("この台帳では個人データを記録しません。内容は、文章で書いてください。")
        return False
    return True


def fmt_num(value):
    """数値を見やすい形にする（整数は整数らしく、小数は小数点以下2桁まで）。"""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return str(value)
    if v == int(v):
        return f"{int(v):,}"
    return f"{v:,.2f}".rstrip("0").rstrip(".")


def parse_number(value, label):
    """数値として読む。読めなければ None を返す。"""
    try:
        return float(value)
    except (TypeError, ValueError):
        print(f"エラー：{label}は数値で書いてください（受け取った値：{value}）。")
        return None


def empty_data():
    return {"name": "税務資料の台帳（税務資料係）", "version": "0.1.0", "records": []}


def load_records():
    """台帳を読む。無ければ、空の台帳を自動で作る。"""
    if not os.path.exists(DATA_PATH):
        data = empty_data()
        save_records(data["records"])
        return []
    with open(DATA_PATH, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return data
    return data.get("records", [])


def save_records(records):
    data = empty_data()
    data["records"] = records
    data["updated"] = today().isoformat()
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def next_id(records):
    n = 0
    for record in records:
        m = re.match(r"Z-(\d+)$", str(record.get("id", "")))
        if m:
            n = max(n, int(m.group(1)))
    return f"Z-{n + 1:04d}"


def month_of(record):
    return str(record.get("date", ""))[:7]


def sorted_records(records):
    return sorted(records, key=lambda r: (str(r.get("date", "")), str(r.get("id", ""))))


def sum_amount(records):
    return sum(float(r.get("amount", 0)) for r in records)


def group_sum(records, keyfunc):
    """キーごとに（合計, 件数）を集める。キーの並び順で返す。"""
    groups = {}
    for record in records:
        key = keyfunc(record)
        total, count = groups.get(key, (0.0, 0))
        groups[key] = (total + float(record.get("amount", 0)), count + 1)
    return [(key, groups[key][0], groups[key][1]) for key in sorted(groups)]


def fmt_record(record):
    line = (f"{record.get('id', '')}｜{record.get('date', '')}"
            f"｜{record.get('category', '')}"
            f"｜{fmt_num(record.get('amount', 0))}円")
    if record.get("payee"):
        line += f"｜支払先：{record['payee']}"
    if record.get("memo"):
        line += f"｜メモ：{record['memo']}"
    return line


# ---------- 命令 ----------

def cmd_add(args):
    day = parse_day(args.date, "日付")
    if day is None:
        return 1
    if not args.category.strip():
        print("エラー：分類が空です。")
        return 1
    amount = parse_number(args.amount, "金額")
    if amount is None:
        return 1
    if amount < 0:
        print("エラー：金額は 0 以上の数値で書いてください。")
        return 1
    for label, text in (("分類", args.category), ("支払先", args.payee or ""),
                        ("メモ", args.memo or "")):
        if not check_text(label, text):
            return 1
    records = load_records()
    record = {
        "id": next_id(records),
        "date": day.isoformat(),
        "category": args.category.strip(),
        "amount": int(amount) if amount == int(amount) else amount,
        "payee": (args.payee or "").strip(),
        "memo": (args.memo or "").strip(),
    }
    records.append(record)
    save_records(records)
    print(f"登録しました：{fmt_record(record)}")
    return 0


def cmd_list(args):
    if args.month and parse_month(args.month, "月") is None:
        return 1
    records = load_records()
    shown = records
    if args.month:
        shown = [r for r in shown if month_of(r) == args.month]
    if args.category:
        shown = [r for r in shown if r.get("category", "") == args.category]
    if not shown:
        print("条件に合う記録は、ありません。")
        return 0
    for record in sorted_records(shown):
        print(fmt_record(record))
    print(f"合計：{len(shown)}件／{fmt_num(sum_amount(shown))}円")
    return 0


def cmd_total(args):
    if args.month and parse_month(args.month, "月") is None:
        return 1
    records = load_records()
    if not records:
        print("記録は、まだありません。")
        return 0
    if args.month:
        target = [r for r in records if month_of(r) == args.month]
        if not target:
            print(f"{args.month} の記録は、ありません。")
            return 0
        print(f"{args.month} の分類ごとの合計：")
        for category, total, count in group_sum(target, lambda r: r.get("category", "")):
            print(f"  {category}：{fmt_num(total)}円（{count}件）")
        print(f"合計：{fmt_num(sum_amount(target))}円（{len(target)}件）")
        return 0
    print("月ごとの合計：")
    for month, total, count in group_sum(records, month_of):
        print(f"  {month}：{fmt_num(total)}円（{count}件）")
    print("分類ごとの合計：")
    for category, total, count in group_sum(records, lambda r: r.get("category", "")):
        print(f"  {category}：{fmt_num(total)}円（{count}件）")
    print(f"総合計：{fmt_num(sum_amount(records))}円（{len(records)}件）")
    return 0


def pack_lines(month, target):
    lines = []
    lines.append(f"# 税理士へ渡す材料（{month}）")
    lines.append("")
    lines.append("税務資料係の台帳から、この月の記録をまとめた材料です。")
    lines.append("この材料は、記録の整理と集計だけを行った物です。税額の計算や")
    lines.append("申告書の作成、税務の助言は含まれていません（税理士の仕事です）。")
    lines.append("")
    lines.append(f"- 件数：{len(target)}件")
    lines.append(f"- 合計：{fmt_num(sum_amount(target))}円")
    lines.append("")
    lines.append("## 分類ごとの内訳")
    lines.append("")
    for category, total, count in group_sum(target, lambda r: r.get("category", "")):
        lines.append(f"- {category}：{fmt_num(total)}円（{count}件）")
    lines.append("")
    lines.append("## 記録の一覧")
    lines.append("")
    for record in sorted_records(target):
        lines.append(f"- {fmt_record(record)}")
    lines.append("")
    lines.append("※金額は、台帳に登録された記録の集計です。記録の正しさは保証しません。")
    lines.append("※分類は、登録した人が付けた物をそのまま使っています。分類の正しさの判断はしていません。")
    return lines


def cmd_pack(args):
    if parse_month(args.month, "月") is None:
        return 1
    records = load_records()
    target = [r for r in records if month_of(r) == args.month]
    if not target:
        print(f"エラー：{args.month} の記録が台帳にありません。材料は作れません。")
        return 1
    report_dir = os.path.join(os.path.dirname(os.path.abspath(DATA_PATH)), "reports")
    os.makedirs(report_dir, exist_ok=True)
    path = os.path.join(report_dir, f"税理士へ渡す材料-{args.month}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(pack_lines(args.month, target)) + "\n")
    print(f"材料を書きました：{path}")
    print(f"  {args.month}／{len(target)}件／合計 {fmt_num(sum_amount(target))}円")
    return 0


def cmd_report(args):
    records = load_records()
    current = today()
    report_dir = os.path.join(os.path.dirname(os.path.abspath(DATA_PATH)), "reports")
    os.makedirs(report_dir, exist_ok=True)
    path = os.path.join(report_dir, f"税務資料報告書-{current.isoformat()}.md")
    lines = []
    lines.append(f"# 税務資料報告書（{current.isoformat()}）")
    lines.append("")
    lines.append("税務資料係の台帳から作った報告書です。数字は、台帳に登録した記録だけの集計です。")
    lines.append("税額の計算や税務の助言は含まれていません（税理士の仕事です）。")
    lines.append("")
    if not records:
        lines.append("記録は、まだありません。")
    else:
        lines.append(f"- 記録の件数：{len(records)}件")
        lines.append(f"- 総合計：{fmt_num(sum_amount(records))}円")
        lines.append("")
        lines.append("## 月ごとの合計")
        lines.append("")
        for month, total, count in group_sum(records, month_of):
            lines.append(f"- {month}：{fmt_num(total)}円（{count}件）")
        lines.append("")
        lines.append("## 分類ごとの合計")
        lines.append("")
        for category, total, count in group_sum(records, lambda r: r.get("category", "")):
            lines.append(f"- {category}：{fmt_num(total)}円（{count}件）")
        lines.append("")
        lines.append("## 記録の一覧")
        lines.append("")
        for record in sorted_records(records):
            lines.append(f"- {fmt_record(record)}")
        lines.append("")
    lines.append("※金額は、台帳に登録された記録の集計です。記録の正しさは保証しません。")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"報告書を書きました：{path}")
    return 0


def main():
    global DATA_PATH
    p = argparse.ArgumentParser(description="税務資料係：支払いの記録を台帳に残し、月ごと・分類ごとに集計して、税理士へ渡す材料にまとめる（税務の助言はしません。個人データは扱いません）")
    p.add_argument("--data", default=DEFAULT_DATA, help="台帳ファイルの場所（既定：records.json）")
    sub = p.add_subparsers(dest="cmd")

    pa = sub.add_parser("add", help="記録を1件登録する")
    pa.add_argument("--date", required=True, help="日付 YYYY-MM-DD")
    pa.add_argument("--category", required=True, help="分類（使う人が付けた言葉）")
    pa.add_argument("--amount", required=True, help="金額（円、0以上の数値）")
    pa.add_argument("--payee", default="", help="支払先の名前")
    pa.add_argument("--memo", default="", help="メモ")
    pa.set_defaults(func=cmd_add)

    pl = sub.add_parser("list", help="記録の一覧（月・分類で絞れる）")
    pl.add_argument("--month", default="", help="月 YYYY-MM で絞る")
    pl.add_argument("--category", default="", help="分類で絞る")
    pl.set_defaults(func=cmd_list)

    pt = sub.add_parser("total", help="月ごと・分類ごとの合計")
    pt.add_argument("--month", default="", help="月 YYYY-MM（その月の分類別内訳を出す）")
    pt.set_defaults(func=cmd_total)

    pp = sub.add_parser("pack", help="指定した月の材料を「税理士へ渡す材料」として reports/ にまとめる")
    pp.add_argument("--month", required=True, help="月 YYYY-MM")
    pp.set_defaults(func=cmd_pack)

    pr = sub.add_parser("report", help="台帳全体の報告書を reports/ に出力する")
    pr.set_defaults(func=cmd_report)

    args = p.parse_args()
    DATA_PATH = args.data
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
