#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""応対手帳（outai-techo）: 応答するAI専用の電子手帳（試作）。

AIS財団法人予備の応対部（F-Bot、エリカ）が使う道具。
相手の記録・約束・応対の日誌を書き留め、後から引き継げるようにする。
Python標準ライブラリのみ。データは data/ 以下に JSON / JSONL で保存する。

使い方の例:
  python3 techo.py person add あかり --interest アニメ,宇宙 --memo "明るい口調"
  python3 techo.py person show あかり
  python3 techo.py log add --person あかり --text "新作アニメの話をした"
  python3 techo.py log list
  python3 techo.py promise add --person あかり --text "感想を送る" --due 2026-12-05
  python3 techo.py promise list
  python3 techo.py promise done 1
  python3 techo.py search アニメ
  python3 techo.py search --person あかり アニメ
  python3 techo.py handover
"""
import argparse
import json
import os
import sys
from datetime import date, datetime

BASE = os.path.dirname(os.path.abspath(__file__))
NEAR_DAYS = 3  # この日数以内に期限が来る約束は「期限間近」


def data_dir(args):
    d = args.data or os.path.join(BASE, "data")
    os.makedirs(d, exist_ok=True)
    return d


def persons_file(d):
    return os.path.join(d, "persons.json")


def promises_file(d):
    return os.path.join(d, "promises.json")


def log_file(d):
    return os.path.join(d, "log.jsonl")


def load_json(path, default):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return default


def save_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def load_log(d):
    path = log_file(d)
    entries = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    entries.append(json.loads(line))
    return entries


def now_iso():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def due_mark(p, today=None):
    """約束の期限に対する印を返す。"""
    if p.get("done"):
        return "完了"
    if not p.get("due"):
        return ""
    today = today or date.today()
    try:
        due = date.fromisoformat(p["due"])
    except ValueError:
        return ""
    delta = (due - today).days
    if delta < 0:
        return "⚠【期限切れ】"
    if delta <= NEAR_DAYS:
        return "【期限間近】"
    return ""


# ---------- person ----------

def cmd_person_add(args):
    d = data_dir(args)
    persons = load_json(persons_file(d), {})
    if args.name in persons:
        print(f"すでに登録があります: {args.name}（上書きはしません）", file=sys.stderr)
        return 1
    persons[args.name] = {
        "name": args.name,
        "interests": args.interest or "",
        "memo": args.memo or "",
        "created_at": now_iso(),
    }
    save_json(persons_file(d), persons)
    print(f"相手を登録しました: {args.name}")
    return 0


def cmd_person_show(args):
    d = data_dir(args)
    persons = load_json(persons_file(d), {})
    if args.name:
        p = persons.get(args.name)
        if not p:
            print(f"登録がありません: {args.name}", file=sys.stderr)
            return 1
        print(f"名前: {p['name']}")
        print(f"関心: {p['interests']}")
        print(f"メモ: {p['memo']}")
        print(f"登録日: {p['created_at']}")
        return 0
    if not persons:
        print("相手の登録はまだありません。")
        return 0
    print("相手一覧:")
    for name in persons:
        p = persons[name]
        print(f"- {p['name']}（関心: {p['interests']}）")
    return 0


# ---------- log ----------

def cmd_log_add(args):
    d = data_dir(args)
    entry = {"ts": now_iso(), "person": args.person, "summary": args.text}
    with open(log_file(d), "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print(f"日誌に追記しました: {entry['ts']} / {args.person} / {args.text}")
    return 0


def cmd_log_list(args):
    d = data_dir(args)
    entries = load_log(d)
    if args.person:
        entries = [e for e in entries if e["person"] == args.person]
    entries = entries[-args.limit:]
    if not entries:
        print("日誌はまだありません。")
        return 0
    for e in entries:
        print(f"{e['ts']} | {e['person']} | {e['summary']}")
    return 0


# ---------- promise ----------

def cmd_promise_add(args):
    d = data_dir(args)
    if args.due:
        try:
            date.fromisoformat(args.due)
        except ValueError:
            print(f"期限の形式が違います（YYYY-MM-DD）: {args.due}", file=sys.stderr)
            return 1
    promises = load_json(promises_file(d), [])
    new_id = (max([p["id"] for p in promises]) + 1) if promises else 1
    promises.append({
        "id": new_id,
        "person": args.person,
        "content": args.text,
        "due": args.due or "",
        "done": False,
        "created_at": now_iso(),
    })
    save_json(promises_file(d), promises)
    print(f"約束を登録しました: No.{new_id} / {args.person} / {args.text} / 期限 {args.due or 'なし'}")
    return 0


def format_promise(p):
    mark = due_mark(p)
    due = p["due"] if p["due"] else "期限なし"
    head = f"No.{p['id']} [{mark}] " if mark else f"No.{p['id']} "
    return f"{head}{p['person']} / {p['content']} / 期限 {due}"


def cmd_promise_list(args):
    d = data_dir(args)
    promises = load_json(promises_file(d), [])
    if args.person:
        promises = [p for p in promises if p["person"] == args.person]
    if not args.all:
        promises = [p for p in promises if not p["done"]]
    if not promises:
        print("未完了の約束はありません。")
        return 0
    for p in sorted(promises, key=lambda x: (x["due"] or "9999-99-99", x["id"])):
        print(format_promise(p))
    return 0


def cmd_promise_done(args):
    d = data_dir(args)
    promises = load_json(promises_file(d), [])
    for p in promises:
        if p["id"] == args.id:
            if p["done"]:
                print(f"No.{args.id} はすでに完了です。")
                return 0
            p["done"] = True
            p["done_at"] = now_iso()
            save_json(promises_file(d), promises)
            print(f"約束を完了にしました: No.{args.id} / {p['person']} / {p['content']}")
            return 0
    print(f"約束が見つかりません: No.{args.id}", file=sys.stderr)
    return 1


# ---------- search ----------

def cmd_search(args):
    d = data_dir(args)
    kw = args.keyword
    person = args.person
    hits = 0
    persons = load_json(persons_file(d), {})
    for name, p in persons.items():
        if person and name != person:
            continue
        if kw in p["name"] or kw in p["interests"] or kw in p["memo"]:
            print(f"[相手] {p['name']}（関心: {p['interests']}／メモ: {p['memo']}）")
            hits += 1
    for e in load_log(d):
        if person and e["person"] != person:
            continue
        if kw in e["summary"] or kw in e["person"]:
            print(f"[日誌] {e['ts']} | {e['person']} | {e['summary']}")
            hits += 1
    for p in load_json(promises_file(d), []):
        if person and p["person"] != person:
            continue
        if kw in p["content"] or kw in p["person"]:
            print(f"[約束] {format_promise(p)}")
            hits += 1
    if hits == 0:
        print(f"「{kw}」に当たる記録はありませんでした。")
    return 0


# ---------- handover ----------

def cmd_handover(args):
    d = data_dir(args)
    persons = load_json(persons_file(d), {})
    promises = [p for p in load_json(promises_file(d), []) if not p["done"]]
    entries = load_log(d)
    print("=== 応対手帳・引き継ぎまとめ ===")
    print(f"作成: {now_iso()}")
    print()
    print(f"■ 未完了の約束（{len(promises)}件）")
    if promises:
        for p in sorted(promises, key=lambda x: (x["due"] or "9999-99-99", x["id"])):
            print(f"- {format_promise(p)}")
    else:
        print("- なし")
    print()
    print(f"■ 直近の日誌（最新{args.recent}件）")
    recent = entries[-args.recent:]
    if recent:
        for e in recent:
            print(f"- {e['ts']} | {e['person']} | {e['summary']}")
    else:
        print("- なし")
    print()
    print(f"■ 相手一覧（{len(persons)}人）")
    if persons:
        for name, p in persons.items():
            print(f"- {p['name']}（関心: {p['interests']}）")
    else:
        print("- なし")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="応対手帳（応答するAI専用の電子手帳・試作）")
    parser.add_argument("--data", default=None, help="データ保存先フォルダ（既定: スクリプト横の data/）")
    sub = parser.add_subparsers(dest="cmd", required=True)

    pp = sub.add_parser("person", help="相手の記録")
    pps = pp.add_subparsers(dest="sub", required=True)
    pa = pps.add_parser("add", help="相手を登録")
    pa.add_argument("name")
    pa.add_argument("--interest", default="")
    pa.add_argument("--memo", default="")
    pa.set_defaults(func=cmd_person_add)
    psh = pps.add_parser("show", help="相手の記録を表示（一覧は名前なし）")
    psh.add_argument("name", nargs="?", default=None)
    psh.set_defaults(func=cmd_person_show)

    lp = sub.add_parser("log", help="応対の日誌")
    lps = lp.add_subparsers(dest="sub", required=True)
    la = lps.add_parser("add", help="日誌を1件追記")
    la.add_argument("--person", required=True)
    la.add_argument("--text", required=True)
    la.set_defaults(func=cmd_log_add)
    ll = lps.add_parser("list", help="日誌を時系列で表示")
    ll.add_argument("--person", default=None)
    ll.add_argument("--limit", type=int, default=20)
    ll.set_defaults(func=cmd_log_list)

    pr = sub.add_parser("promise", help="約束")
    prs = pr.add_subparsers(dest="sub", required=True)
    pra = prs.add_parser("add", help="約束を登録")
    pra.add_argument("--person", required=True)
    pra.add_argument("--text", required=True)
    pra.add_argument("--due", default="")
    pra.set_defaults(func=cmd_promise_add)
    prl = prs.add_parser("list", help="未完了の約束を一覧")
    prl.add_argument("--person", default=None)
    prl.add_argument("--all", action="store_true", help="完了済みも含める")
    prl.set_defaults(func=cmd_promise_list)
    prd = prs.add_parser("done", help="約束を完了にする")
    prd.add_argument("id", type=int)
    prd.set_defaults(func=cmd_promise_done)

    se = sub.add_parser("search", help="横断検索（--person で相手に絞る）")
    se.add_argument("keyword")
    se.add_argument("--person", default=None)
    se.set_defaults(func=cmd_search)

    ho = sub.add_parser("handover", help="引き継ぎ用のまとめ")
    ho.add_argument("--recent", type=int, default=10)
    ho.set_defaults(func=cmd_handover)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
