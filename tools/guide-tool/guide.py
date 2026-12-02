#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""guide.py — 案内係（職場のガイダンス係）

「どこに何があるか」「この仕事はどうやるのか」「この場合の決め事は
何か」を聞くと、案内の台帳から該当する案内を探して出す道具です。
文書や手順が増えて、探すのに迷う職場のための案内係です。

【正直な線引き】
- 台帳にある案内しか出せません。無い物は「案内が見当たりません」と
  言います。AIが考えて答えを作る物ではありません（台帳の検索係です）。
- 案内の内容が正しいかは、元の文書で確かめる前提です。
  案内は入口であり、正本は各文書です。
- 個人データは扱いません。個人の連絡先は登録できない作りにしてあります。

【設計の鉄則：個人データは扱いません】
記録する項目は、次のものだけです。
  id        案内の番号（G-0001 のように自動で付ける）
  title     題名
  category  分類（手順／文書の場所／決め事／窓口）
  keywords  キーワードの並び
  body      案内の本文
  ref       参照先（ファイルや場所の名前）
  updated   更新日（YYYY-MM-DD）

個人名・住所・メールアドレス・電話番号などの項目は作りません。
窓口は、部署や役割の名前で案内します。題名・本文・キーワード・参照先に、
メールアドレスや電話番号らしい文字列が入っていたら、登録を止めます。

使い方：
  python3 guide.py add --title 題名 --category 分類 --keywords "語1,語2" --body 本文 [--ref 参照先] [--date 更新日]
  python3 guide.py search 探す言葉
  python3 guide.py show G-0001
  python3 guide.py list
  python3 guide.py categories

台帳ファイルは、このスクリプトと同じ場所の guides.json です。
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
DEFAULT_DATA = os.path.join(BASE, "guides.json")
DATA_PATH = DEFAULT_DATA

CATEGORIES = ["手順", "文書の場所", "決め事", "窓口"]
ALLOWED_KEYS = {"id", "title", "category", "keywords", "body", "ref", "updated"}

# 個人データらしい文字列の目安
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_CANDIDATE_RE = re.compile(r"\+?\d[\d\s-]{8,}\d")


def today():
    return date.today()


def parse_day(value, label):
    """YYYY-MM-DD を date にする。読めなければ None を返す。"""
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        print(f"エラー：{label}は YYYY-MM-DD の形で書いてください（受け取った値：{value}）。")
        return None


def looks_like_phone(text):
    """連続した数字や、区切り入りの数字の並びが、電話番号らしくないか見る。"""
    for candidate in PHONE_CANDIDATE_RE.findall(text or ""):
        digits = re.sub(r"\D", "", candidate)
        if len(digits) >= 10:
            return True
    return False


def check_text(label, text):
    """題名・本文・キーワード・参照先に個人データらしい文字列があれば止める。"""
    if text and (EMAIL_RE.search(text) or looks_like_phone(text)):
        print(f"エラー：{label}に、メールアドレスや電話番号らしい文字列が含まれています。")
        print("この台帳では個人データを記録しません。窓口は部署名・役割名で案内してください。")
        return False
    return True


def empty_data():
    return {"name": "案内の台帳（案内係）", "version": "0.1.0", "guides": []}


def load_guides():
    """台帳を読む。無ければ、空の台帳を自動で作る。"""
    if not os.path.exists(DATA_PATH):
        data = empty_data()
        save_guides(data["guides"])
        return []
    with open(DATA_PATH, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return data
    return data.get("guides", [])


def save_guides(guides):
    data = empty_data()
    data["guides"] = guides
    data["updated"] = today().isoformat()
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def next_id(guides):
    n = 0
    for g in guides:
        m = re.match(r"G-(\d+)$", str(g.get("id", "")))
        if m:
            n = max(n, int(m.group(1)))
    return f"G-{n + 1:04d}"


def find_guide(guides, guide_id):
    for g in guides:
        if g.get("id") == guide_id:
            return g
    return None


def fmt_line(g):
    kw = "、".join(g.get("keywords", []))
    line = f"{g.get('id', '')}｜{g.get('title', '')}｜分類：{g.get('category', '')}"
    if kw:
        line += f"｜キーワード：{kw}"
    return line


def fmt_full(g):
    lines = [f"{g.get('id', '')}｜{g.get('title', '')}",
             f"分類：{g.get('category', '')}"]
    kw = "、".join(g.get("keywords", []))
    if kw:
        lines.append(f"キーワード：{kw}")
    lines.append(f"更新日：{g.get('updated', '')}")
    lines.append("")
    lines.append(g.get("body", ""))
    if g.get("ref"):
        lines.append("")
        lines.append(f"参照先：{g['ref']}")
    return "\n".join(lines)


def match_score(g, terms):
    """探す言葉のうち、いくつが題名・キーワード・本文に部分一致するか数える。"""
    hay_title = g.get("title", "")
    hay_kw = " ".join(g.get("keywords", []))
    hay_body = g.get("body", "")
    hay_ref = g.get("ref", "")
    score = 0
    for t in terms:
        if t in hay_title or t in hay_kw or t in hay_body or t in hay_ref:
            score += 1
    return score


# ---------- 命令 ----------

def cmd_add(args):
    if not args.title.strip():
        print("エラー：題名が空です。")
        return 1
    if not args.body.strip():
        print("エラー：案内の本文が空です。")
        return 1
    keywords = [k.strip() for k in args.keywords.split(",") if k.strip()]
    updated = today()
    if args.date:
        updated = parse_day(args.date, "更新日")
        if updated is None:
            return 1
    for label, text in (("題名", args.title), ("案内の本文", args.body),
                        ("参照先", args.ref or "")):
        if not check_text(label, text):
            return 1
    for k in keywords:
        if not check_text("キーワード", k):
            return 1
    guides = load_guides()
    g = {
        "id": next_id(guides),
        "title": args.title.strip(),
        "category": args.category,
        "keywords": keywords,
        "body": args.body.strip(),
        "ref": (args.ref or "").strip(),
        "updated": updated.isoformat(),
    }
    guides.append(g)
    save_guides(guides)
    print(f"登録しました：{g['id']}／{g['title']}／分類：{g['category']}")
    if keywords:
        print(f"  キーワード：{'、'.join(keywords)}")
    return 0


def cmd_search(args):
    terms = [t for t in re.split(r"[\s　]+", args.query.strip()) if t]
    if not terms:
        print("エラー：探す言葉が空です。")
        return 1
    guides = load_guides()
    hits = []
    for g in guides:
        s = match_score(g, terms)
        if s > 0:
            hits.append((s, g))
    if not hits:
        print(f"案内が見当たりません：「{args.query}」に合う案内は、台帳にありません。")
        print("台帳にある案内しか出せません。言葉を変えるか、list で一覧をご覧ください。")
        return 0
    hits.sort(key=lambda x: (-x[0], x[1].get("id", "")))
    print(f"「{args.query}」の案内：{len(hits)}件")
    for _, g in hits:
        print(fmt_line(g))
        print(f"    {g.get('body', '')}")
        if g.get("ref"):
            print(f"    参照先：{g['ref']}")
    return 0


def cmd_show(args):
    guides = load_guides()
    g = find_guide(guides, args.guide_id)
    if g is None:
        print(f"エラー：案内 {args.guide_id} が台帳にありません。")
        return 1
    print(fmt_full(g))
    return 0


def cmd_list(args):
    guides = load_guides()
    if not guides:
        print("案内の記録は、まだありません。")
        return 0
    for cat in CATEGORIES:
        group = [g for g in guides if g.get("category") == cat]
        if not group:
            continue
        print(f"■ {cat}（{len(group)}件）")
        for g in sorted(group, key=lambda x: x.get("id", "")):
            print(f"  {fmt_line(g)}")
    others = [g for g in guides if g.get("category") not in CATEGORIES]
    if others:
        print(f"■ その他（{len(others)}件）")
        for g in sorted(others, key=lambda x: x.get("id", "")):
            print(f"  {fmt_line(g)}")
    print(f"合計：{len(guides)}件")
    return 0


def cmd_categories(args):
    guides = load_guides()
    print("分類の一覧：")
    for cat in CATEGORIES:
        n = sum(1 for g in guides if g.get("category") == cat)
        print(f"  {cat}：{n}件")
    print(f"合計：{len(guides)}件")
    return 0


def main():
    global DATA_PATH
    p = argparse.ArgumentParser(description="案内係：手順・文書の場所・決め事・窓口の案内の台帳。キーワードで探して出す（個人データは扱いません）")
    p.add_argument("--data", default=DEFAULT_DATA, help="台帳ファイルの場所（既定：guides.json）")
    sub = p.add_subparsers(dest="cmd")

    pa = sub.add_parser("add", help="案内を登録する")
    pa.add_argument("--title", required=True, help="題名")
    pa.add_argument("--category", required=True, choices=CATEGORIES, help="分類")
    pa.add_argument("--keywords", default="", help="キーワード（カンマ区切り）")
    pa.add_argument("--body", required=True, help="案内の本文")
    pa.add_argument("--ref", default="", help="参照先（ファイルや場所の名前）")
    pa.add_argument("--date", default="", help="更新日 YYYY-MM-DD（既定：今日）")
    pa.set_defaults(func=cmd_add)

    psearch = sub.add_parser("search", help="キーワードで案内を探す（題名・キーワード・本文から部分一致）")
    psearch.add_argument("query", help="探す言葉（空白で区切ると複数の言葉で探せます）")
    psearch.set_defaults(func=cmd_search)

    pshow = sub.add_parser("show", help="番号で案内の全文を表示する")
    pshow.add_argument("guide_id", help="案内の番号（G-0001 など）")
    pshow.set_defaults(func=cmd_show)

    pl = sub.add_parser("list", help="案内の一覧（分類ごと）")
    pl.set_defaults(func=cmd_list)

    pc = sub.add_parser("categories", help="分類の一覧と件数")
    pc.set_defaults(func=cmd_categories)

    args = p.parse_args()
    DATA_PATH = args.data
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
