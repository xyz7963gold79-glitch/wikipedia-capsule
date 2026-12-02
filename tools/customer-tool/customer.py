#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""customer.py — 顧客台帳（顧客管理部・まねきの道具）

販売（BOOTH「AIS道具店」）と受託（ココナラ等）の仕事を、
注文番号で管理する台帳です。

【設計の鉄則：個人データは扱いません】
記録する項目は、次の6つだけです。
  order_id   注文番号（各プラットフォームの注文ID）
  product    商品・サービスの名前
  delivered  納品日（YYYY-MM-DD）
  support_end 無料保守の終了日（納品日＋30日を自動計算）
  status     状態（対応中／完了／保守契約中）
  memo       対応の分類メモ（分類と件名の種類だけ。文章の転記はしない）

氏名・住所・メールアドレス・電話番号などの項目は、
この道具には「最初から存在しません」。台帳ファイルにも作りません。
お客様との連絡は、各プラットフォームの仕組みの中で行います。

使い方：
  python3 customer.py add --order 注文番号 --product 商品名 --date 納品日 [--status 状態] [--memo 分類メモ]
  python3 customer.py list                全件の一覧
  python3 customer.py expiring            無料保守の終了が7日以内・過ぎた物の一覧
  python3 customer.py done --order 注文番号   状態を「完了」にする
  python3 customer.py check               台帳に決まった項目以外のキーが混ざっていないか点検

台帳ファイルは、このスクリプトと同じ場所の ledger.json です。
--data で別のファイルを指定できます（試験用）。
"""
import argparse
import json
import os
import re
import sys
from datetime import date, timedelta

# アンドロイド対応：標準出力の文字コードが UTF-8 でない環境でも、
# 日本語の表示で落ちないようにする（UTF-8 の環境では何もしない）。
for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DATA = os.path.join(BASE, "ledger.json")

# 記録してよい項目は、この6つだけ（ホワイトリスト）
ALLOWED_KEYS = {"order_id", "product", "delivered", "support_end", "status", "memo"}
STATUSES = ["対応中", "完了", "保守契約中"]
FREE_SUPPORT_DAYS = 30   # 保守フォロー方針：納品後30日は軽い不具合対応が無料
EXPIRING_DAYS = 7        # 終了が近いとみなす日数

# 分類メモに個人データらしい文字列が混ざっていないかの目安
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"\d{10,}")


def load(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path, rows):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)


def parse_day(s):
    return date.fromisoformat(s)


def check_memo(memo):
    """分類メモに、メールアドレスや電話番号らしい文字列があれば止める。"""
    if EMAIL_RE.search(memo) or PHONE_RE.search(memo):
        print("エラー：分類メモに、メールアドレスや電話番号らしい文字列が含まれています。")
        print("この台帳では個人データを記録しません。分類だけを書いてください（例：不具合対応／使い方の質問）。")
        sys.exit(1)


def cmd_add(args):
    rows = load(args.data)
    if any(r["order_id"] == args.order for r in rows):
        print(f"エラー：注文番号 {args.order} は、すでに登録があります（上書きはしません）。")
        sys.exit(1)
    delivered = parse_day(args.date)
    support_end = delivered + timedelta(days=FREE_SUPPORT_DAYS)
    if args.status not in STATUSES:
        print(f"エラー：状態は {'／'.join(STATUSES)} のいずれかにしてください。")
        sys.exit(1)
    if args.memo:
        check_memo(args.memo)
    row = {
        "order_id": args.order,
        "product": args.product,
        "delivered": delivered.isoformat(),
        "support_end": support_end.isoformat(),
        "status": args.status,
        "memo": args.memo or "",
    }
    rows.append(row)
    save(args.data, rows)
    print(f"登録しました：{row['order_id']}／{row['product']}／納品 {row['delivered']}／無料保守は {row['support_end']} まで")


def fmt_row(r, today=None):
    line = f"{r['order_id']}｜{r['product']}｜納品 {r['delivered']}｜無料保守 〜{r['support_end']}｜{r['status']}"
    if r.get("memo"):
        line += f"｜{r['memo']}"
    if today is not None and r["status"] != "完了":
        rest = (parse_day(r["support_end"]) - today).days
        if rest < 0:
            line += f"　⚠【終了済み（{-rest}日経過）】"
        elif rest <= EXPIRING_DAYS:
            line += f"　【あと{rest}日】"
    return line


def cmd_list(args):
    rows = load(args.data)
    if not rows:
        print("台帳は空です。")
        return
    today = date.today()
    for r in rows:
        print(fmt_row(r, today))


def cmd_expiring(args):
    rows = load(args.data)
    today = date.today()
    hits = []
    for r in rows:
        if r["status"] == "完了":
            continue
        rest = (parse_day(r["support_end"]) - today).days
        if rest <= EXPIRING_DAYS:
            hits.append((rest, r))
    if not hits:
        print(f"無料保守の終了が{EXPIRING_DAYS}日以内の注文はありません。")
        return
    for rest, r in sorted(hits):
        print(fmt_row(r, today))


def cmd_done(args):
    rows = load(args.data)
    for r in rows:
        if r["order_id"] == args.order:
            r["status"] = "完了"
            save(args.data, rows)
            print(f"状態を「完了」にしました：{args.order}")
            return
    print(f"エラー：注文番号 {args.order} が台帳にありません。")
    sys.exit(1)


def cmd_check(args):
    """台帳の各行に、決まった6項目以外のキーが混ざっていないか点検する。"""
    rows = load(args.data)
    bad = 0
    for r in rows:
        extra = set(r.keys()) - ALLOWED_KEYS
        if extra:
            bad += 1
            print(f"⚠ {r.get('order_id', '(番号なし)')}：決まった項目以外のキーがあります → {sorted(extra)}")
        for v in r.values():
            if isinstance(v, str) and (EMAIL_RE.search(v) or PHONE_RE.search(v)):
                bad += 1
                print(f"⚠ {r.get('order_id', '(番号なし)')}：個人データらしい文字列が含まれています")
                break
    if bad == 0:
        print(f"点検OK：{len(rows)}件すべて、決まった6項目だけです。個人データらしい項目・文字列は混ざっていません。")


def main():
    ap = argparse.ArgumentParser(description="顧客台帳（個人データは扱いません）")
    ap.add_argument("--data", default=DEFAULT_DATA, help="台帳ファイルの場所（既定：ledger.json）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("add", help="注文を登録する")
    p.add_argument("--order", required=True)
    p.add_argument("--product", required=True)
    p.add_argument("--date", required=True, help="納品日 YYYY-MM-DD")
    p.add_argument("--status", default="対応中")
    p.add_argument("--memo", default="", help="対応の分類メモ（分類だけ。文章の転記はしない）")
    p.set_defaults(func=cmd_add)

    p = sub.add_parser("list", help="全件の一覧")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("expiring", help="無料保守の終了が近い・過ぎた物の一覧")
    p.set_defaults(func=cmd_expiring)

    p = sub.add_parser("done", help="状態を完了にする")
    p.add_argument("--order", required=True)
    p.set_defaults(func=cmd_done)

    p = sub.add_parser("check", help="個人データらしい項目が混ざっていないか点検")
    p.set_defaults(func=cmd_check)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
