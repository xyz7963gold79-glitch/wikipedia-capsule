#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""promise.py — 約束係（AIがした約束の台帳）

AIエージェントが人（マスター）にした約束を台帳に残し、果たしたか
どうかを管理する係です。セッションが変わると、会話の文脈は圧縮
されたり切れたりして、約束は薄れてしまいます。この道具は、約束を
会話の中ではなく台帳の形で残し、新しいセッションでも「何を約束
したか」「まだ果たしていない約束は何か」を見られるようにします。

【正直な線引き】
- 約束を自動で果たす仕組みではありません。
  記録し、状態を表示する係です。約束を果たすのは、AI自身です。
- 記録していない約束は残りません。この道具に書いた分だけです。
- 相手へ知らせる機能（通知）はありません。
  動かした時に表示するだけです。
- 果たした・果たせなかったの判定は、記録する側（AIと人）が行います。
  この道具が、果たされたかどうかを自動で確かめる事はできません。

【設計の鉄則：個人データは扱いません】
記録する項目は、次のものだけです。
  id            約束の番号（P-0001 のように自動で付ける）
  text          約束の内容
  partner       相手（役割や呼び名で書く）
  condition     果たす条件
  due           期限（YYYY-MM-DD、任意）
  created       作成日（YYYY-MM-DD）
  status        状態（継続中／果たした／果たせなかった）
  done_date     果たした日（YYYY-MM-DD）
  done_memo     果たした時の一言メモ
  broken_date   果たせなかった日（YYYY-MM-DD）
  broken_reason 果たせなかった理由
  memo          分類メモ

住所・メールアドレス・電話番号などの項目は作りません。
各項目に、メールアドレスや電話番号らしい文字列が入っていたら、
登録を止めます。

使い方：
  python3 promise.py make --text 約束の内容 --partner 相手 --condition 果たす条件 [--due 期限] [--memo 分類メモ]
  python3 promise.py list
  python3 promise.py show P-0001
  python3 promise.py done P-0001 [--date 果たした日] [--memo 一言メモ]
  python3 promise.py broken P-0001 --reason 理由 [--date 日付]
  python3 promise.py pending
  python3 promise.py report

台帳ファイルは、このスクリプトと同じ場所の promises.json です。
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
DEFAULT_DATA = os.path.join(BASE, "promises.json")
DATA_PATH = DEFAULT_DATA

STATUSES = ["継続中", "果たした", "果たせなかった"]
ALLOWED_KEYS = {"id", "text", "partner", "condition", "due", "created",
                "status", "done_date", "done_memo", "broken_date",
                "broken_reason", "memo"}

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
    """各項目に個人データらしい文字列があれば止める。"""
    if text and (EMAIL_RE.search(text) or looks_like_phone(text)):
        print(f"エラー：{label}に、メールアドレスや電話番号らしい文字列が含まれています。")
        print("この台帳では個人データを記録しません。内容は、文章で書いてください。")
        return False
    return True


def empty_data():
    return {"name": "約束の台帳（約束係）", "version": "0.1.0", "promises": []}


def load_promises():
    """台帳を読む。無ければ、空の台帳を自動で作る。"""
    if not os.path.exists(DATA_PATH):
        data = empty_data()
        save_promises(data["promises"])
        return []
    with open(DATA_PATH, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return data
    return data.get("promises", [])


def save_promises(promises):
    data = empty_data()
    data["promises"] = promises
    data["updated"] = today().isoformat()
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def next_id(promises):
    n = 0
    for promise in promises:
        m = re.match(r"P-(\d+)$", str(promise.get("id", "")))
        if m:
            n = max(n, int(m.group(1)))
    return f"P-{n + 1:04d}"


def find_promise(promises, promise_id):
    for promise in promises:
        if promise.get("id") == promise_id:
            return promise
    return None


def fmt_promise(promise, detail=False):
    status = promise.get("status", "")
    line = (f"{promise.get('id', '')}｜{promise.get('text', '')}"
            f"｜相手：{promise.get('partner', '')}"
            f"｜条件：{promise.get('condition', '')}"
            f"｜状態：{status}")
    if promise.get("due"):
        line += f"｜期限 {promise['due']}"
    if status == "果たした":
        line += f"｜果たした日 {promise.get('done_date', '')}"
        if promise.get("done_memo"):
            line += f"｜メモ：{promise['done_memo']}"
    if status == "果たせなかった":
        line += f"｜記録日 {promise.get('broken_date', '')}"
        if promise.get("broken_reason"):
            line += f"｜理由：{promise['broken_reason']}"
    if promise.get("memo"):
        line += f"｜分類：{promise['memo']}"
    lines = [line]
    if detail:
        lines.append(f"    作成日：{promise.get('created', '')}")
    return "\n".join(lines)


# ---------- 命令 ----------

def cmd_make(args):
    if not args.text.strip():
        print("エラー：約束の内容が空です。")
        return 1
    if not args.partner.strip():
        print("エラー：相手が空です。誰との約束かを書いてください。")
        return 1
    if not args.condition.strip():
        print("エラー：果たす条件が空です。いつ・どうなったら果たすのかを書いてください。")
        return 1
    if args.due and parse_day(args.due, "期限") is None:
        return 1
    for label, text in (("約束の内容", args.text), ("相手", args.partner),
                        ("果たす条件", args.condition),
                        ("果たした時の一言メモ", ""),
                        ("分類メモ", args.memo or "")):
        if not check_text(label, text):
            return 1
    promises = load_promises()
    promise = {
        "id": next_id(promises),
        "text": args.text.strip(),
        "partner": args.partner.strip(),
        "condition": args.condition.strip(),
        "due": args.due or "",
        "created": today().isoformat(),
        "status": "継続中",
        "done_date": "",
        "done_memo": "",
        "broken_date": "",
        "broken_reason": "",
        "memo": (args.memo or "").strip(),
    }
    promises.append(promise)
    save_promises(promises)
    print(f"登録しました：{promise['id']}／{promise['text']}／相手：{promise['partner']}／条件：{promise['condition']}")
    return 0


def cmd_list(args):
    promises = load_promises()
    if not promises:
        print("約束の記録は、まだありません。")
        return 0
    ordered = sorted(promises, key=lambda p: p.get("id", ""))
    for promise in ordered:
        print(fmt_promise(promise))
    print(f"合計：{len(promises)}件")
    return 0


def cmd_show(args):
    promises = load_promises()
    promise = find_promise(promises, args.promise_id)
    if promise is None:
        print(f"エラー：約束 {args.promise_id} が台帳にありません。")
        return 1
    print(fmt_promise(promise, detail=True))
    return 0


def cmd_done(args):
    promises = load_promises()
    promise = find_promise(promises, args.promise_id)
    if promise is None:
        print(f"エラー：約束 {args.promise_id} が台帳にありません。")
        return 1
    if promise.get("status") != "継続中":
        print(f"エラー：{promise['id']} は、すでに「{promise.get('status')}」になっています。")
        return 1
    if not check_text("果たした時の一言メモ", args.memo or ""):
        return 1
    done_day = today()
    if args.date:
        done_day = parse_day(args.date, "果たした日")
        if done_day is None:
            return 1
    promise["status"] = "果たした"
    promise["done_date"] = done_day.isoformat()
    promise["done_memo"] = (args.memo or "").strip()
    save_promises(promises)
    print(f"果たした記録を付けました：{promise['id']}／{promise['text']}（{promise['done_date']}）")
    return 0


def cmd_broken(args):
    promises = load_promises()
    promise = find_promise(promises, args.promise_id)
    if promise is None:
        print(f"エラー：約束 {args.promise_id} が台帳にありません。")
        return 1
    if promise.get("status") != "継続中":
        print(f"エラー：{promise['id']} は、すでに「{promise.get('status')}」になっています。")
        return 1
    if not args.reason.strip():
        print("エラー：理由が空です。果たせなかった理由を書いてください。")
        return 1
    if not check_text("果たせなかった理由", args.reason):
        return 1
    broken_day = today()
    if args.date:
        broken_day = parse_day(args.date, "日付")
        if broken_day is None:
            return 1
    promise["status"] = "果たせなかった"
    promise["broken_date"] = broken_day.isoformat()
    promise["broken_reason"] = args.reason.strip()
    save_promises(promises)
    print(f"果たせなかった記録を付けました：{promise['id']}／{promise['text']}（理由：{promise['broken_reason']}）")
    return 0


def cmd_pending(args):
    promises = load_promises()
    pending = [p for p in promises if p.get("status") == "継続中"]
    if not pending:
        print("未達の約束は、ありません。")
        return 0
    print(f"未達の約束：{len(pending)}件")
    for promise in sorted(pending, key=lambda p: p.get("id", "")):
        print(fmt_promise(promise))
    return 0


def cmd_report(args):
    promises = load_promises()
    report_dir = os.path.join(BASE, "reports")
    os.makedirs(report_dir, exist_ok=True)
    day = today().isoformat()
    path = os.path.join(report_dir, f"約束の報告書-{day}.md")
    counts = {s: sum(1 for p in promises if p.get("status") == s) for s in STATUSES}
    lines = [
        f"# 約束の報告書（{day}）",
        "",
        f"約束の合計：{len(promises)}件"
        f"（継続中 {counts['継続中']}件／果たした {counts['果たした']}件"
        f"／果たせなかった {counts['果たせなかった']}件）",
        "",
    ]
    for status in STATUSES:
        group = [p for p in promises if p.get("status") == status]
        lines.append(f"## {status}（{len(group)}件）")
        lines.append("")
        if group:
            for promise in sorted(group, key=lambda p: p.get("id", "")):
                lines.append(f"- {fmt_promise(promise)}")
        else:
            lines.append("- （なし）")
        lines.append("")
    lines.append("※この報告書は、台帳の記録をそのまま写した物です。"
                 "果たした・果たせなかったの判定は、記録する側が行っています。")
    lines.append("")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"報告書を書きました：{path}")
    return 0


def main():
    global DATA_PATH
    p = argparse.ArgumentParser(description="約束係：AIがした約束の台帳。約束と、果たしたかどうかを記録する（個人データは扱いません）")
    p.add_argument("--data", default=DEFAULT_DATA, help="台帳ファイルの場所（既定：promises.json）")
    sub = p.add_subparsers(dest="cmd")

    pm = sub.add_parser("make", help="約束を登録する")
    pm.add_argument("--text", required=True, help="約束の内容")
    pm.add_argument("--partner", required=True, help="相手")
    pm.add_argument("--condition", required=True, help="果たす条件")
    pm.add_argument("--due", default="", help="期限 YYYY-MM-DD（任意）")
    pm.add_argument("--memo", default="", help="分類メモ")
    pm.set_defaults(func=cmd_make)

    pl = sub.add_parser("list", help="全約束の一覧（状態つき）")
    pl.set_defaults(func=cmd_list)

    psh = sub.add_parser("show", help="1件の約束を詳しく表示する")
    psh.add_argument("promise_id", help="約束の番号（P-0001 など）")
    psh.set_defaults(func=cmd_show)

    pd = sub.add_parser("done", help="約束を果たした記録を付ける")
    pd.add_argument("promise_id", help="約束の番号（P-0001 など）")
    pd.add_argument("--date", default="", help="果たした日 YYYY-MM-DD（既定：今日）")
    pd.add_argument("--memo", default="", help="一言メモ")
    pd.set_defaults(func=cmd_done)

    pb = sub.add_parser("broken", help="約束を果たせなかった記録を付ける（理由つき）")
    pb.add_argument("promise_id", help="約束の番号（P-0001 など）")
    pb.add_argument("--reason", required=True, help="果たせなかった理由")
    pb.add_argument("--date", default="", help="日付 YYYY-MM-DD（既定：今日）")
    pb.set_defaults(func=cmd_broken)

    pp = sub.add_parser("pending", help="未達（継続中）の約束の一覧")
    pp.set_defaults(func=cmd_pending)

    pr = sub.add_parser("report", help="報告書を reports/ へ書き出す")
    pr.set_defaults(func=cmd_report)

    args = p.parse_args()
    DATA_PATH = args.data
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
