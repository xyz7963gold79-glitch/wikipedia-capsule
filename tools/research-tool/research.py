#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
リサーチ係（research-tool）v0.1.0

調査の仕事の型を一般化した道具です。AISリサーチ部「しらべ」の進め方
（調査対象の整理 → 出典のある情報源の確認 → 事実と推測の区別 →
出典つき調査記録の作成）を、誰でも・どのAIでも同じ形で進められる
ようにしたものです。

決め：
- 事実（fact）は、必ず出典（source）を付けて記録します。出典の無い
  事実は登録できません。
- 推測（guess）は、推測として分けて記録します。事実と混ぜません。
- 調査記録（report）は、しらべの調査報告書の形（結論（事実）／
  調査対象の整理／事実と推測の線引き／出典一覧）で出力します。
- 台帳（research.json）に記録するのは、調査の対象・出典・事実・
  推測だけです。個人名・連絡先などの個人データの項目は、道具の中に
  最初から存在しません。

使い方：
  python3 research.py [--ledger 台帳.json] new --id R-0001 --title 題 --question 問い
  python3 research.py scope R-0001 --item "調べる範囲・場所"
  python3 research.py source R-0001 --location URLまたはパス --title 出典名 [--note 確認した内容] [--checked 2026-12-06]
  python3 research.py fact R-0001 --text "事実" --source 1
  python3 research.py guess R-0001 --text "推測"
  python3 research.py done R-0001
  python3 research.py report R-0001 [--out 記録.md]
  python3 research.py list
  python3 research.py check
"""
import argparse
import json
import os
import sys
from datetime import date, datetime

VERSION = "0.1.0"
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_LEDGER = os.path.join(HERE, "research.json")
STATUSES = ("調査中", "完了")


def today():
    return date.today().isoformat()


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def empty_ledger():
    return {
        "name": "リサーチ係（調査の台帳）",
        "version": VERSION,
        "created": today(),
        "note": "調査の対象・出典・事実・推測だけを記録する。個人データの項目は無い。",
        "cases": [],
    }


def load_ledger(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return empty_ledger()


def save_ledger(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def find_case(data, case_id):
    for c in data.get("cases", []):
        if c.get("id") == case_id:
            return c
    return None


def touch(case, action):
    case["updated"] = today()
    case.setdefault("history", []).append({"at": now(), "action": action})


def cmd_new(args, path):
    data = load_ledger(path)
    if find_case(data, args.id):
        print("NG：同じIDの調査が既にあります（%s）" % args.id)
        return 1
    case = {
        "id": args.id,
        "title": args.title,
        "question": args.question,
        "status": "調査中",
        "created": today(),
        "updated": today(),
        "scope": [],
        "sources": [],
        "facts": [],
        "guesses": [],
        "history": [{"at": now(), "action": "調査を開始"}],
    }
    data["cases"].append(case)
    save_ledger(path, data)
    print("OK：調査を開始しました（%s：%s）" % (args.id, args.title))
    return 0


def cmd_scope(args, path):
    data = load_ledger(path)
    case = find_case(data, args.id)
    if case is None:
        print("NG：調査が見つかりません（%s）" % args.id)
        return 1
    case["scope"].append(args.item)
    touch(case, "調査対象の整理を追加")
    save_ledger(path, data)
    print("OK：調査対象の整理に %d 件目を追加しました" % len(case["scope"]))
    return 0


def cmd_source(args, path):
    data = load_ledger(path)
    case = find_case(data, args.id)
    if case is None:
        print("NG：調査が見つかりません（%s）" % args.id)
        return 1
    n = len(case["sources"]) + 1
    case["sources"].append({
        "n": n,
        "location": args.location,
        "title": args.title,
        "note": args.note or "",
        "checked": args.checked or today(),
    })
    touch(case, "出典を登録（%d件目）" % n)
    save_ledger(path, data)
    print("OK：出典 %d を登録しました（%s）" % (n, args.location))
    return 0


def resolve_source(case, ref):
    """--source の指定（番号または場所の文字列）から出典を引く。"""
    if ref is None:
        return None
    try:
        n = int(ref)
        for s in case["sources"]:
            if s.get("n") == n:
                return s
        return None
    except (TypeError, ValueError):
        pass
    for s in case["sources"]:
        if s.get("location") == ref:
            return s
    return None


def cmd_fact(args, path):
    data = load_ledger(path)
    case = find_case(data, args.id)
    if case is None:
        print("NG：調査が見つかりません（%s）" % args.id)
        return 1
    src = resolve_source(case, args.source)
    if src is None:
        print("NG：事実には出典が必要です。先に source で出典を登録し、--source にその番号を指定してください")
        return 1
    case["facts"].append({
        "text": args.text,
        "source_n": src["n"],
        "source_location": src["location"],
        "recorded": today(),
    })
    touch(case, "事実を記録（出典 %d）" % src["n"])
    save_ledger(path, data)
    print("OK：事実を記録しました（出典 %d：%s）" % (src["n"], src["location"]))
    return 0


def cmd_guess(args, path):
    data = load_ledger(path)
    case = find_case(data, args.id)
    if case is None:
        print("NG：調査が見つかりません（%s）" % args.id)
        return 1
    case["guesses"].append({"text": args.text, "recorded": today()})
    touch(case, "推測を記録（事実とは分けて記録）")
    save_ledger(path, data)
    print("OK：推測として記録しました（事実には混ぜていません）")
    return 0


def cmd_done(args, path):
    data = load_ledger(path)
    case = find_case(data, args.id)
    if case is None:
        print("NG：調査が見つかりません（%s）" % args.id)
        return 1
    case["status"] = "完了"
    touch(case, "調査を完了")
    save_ledger(path, data)
    print("OK：調査を完了にしました（%s）" % args.id)
    return 0


def render_report(case):
    lines = []
    lines.append("# 調査記録：%s" % case["title"])
    lines.append("")
    lines.append("調査の問い：%s" % case["question"])
    lines.append("")
    lines.append("状態：%s／作成：%s／最終更新：%s" % (case["status"], case["created"], case["updated"]))
    lines.append("")
    lines.append("## 結論（事実）")
    lines.append("")
    if case["facts"]:
        for f in case["facts"]:
            lines.append("- %s（出典：%s）" % (f["text"], f["source_location"]))
    else:
        lines.append("- （まだ事実は記録されていません）")
    lines.append("")
    lines.append("## 調査対象の整理")
    lines.append("")
    if case["scope"]:
        for i, item in enumerate(case["scope"], 1):
            lines.append("%d. %s" % (i, item))
    else:
        lines.append("- （未記入）")
    lines.append("")
    lines.append("## 事実と推測の線引き")
    lines.append("")
    lines.append("### 事実として言えること")
    lines.append("")
    lines.append("- 出典つきで記録した事実は %d 件です（上記「結論（事実）」のとおり）。" % len(case["facts"]))
    lines.append("")
    lines.append("### 推測・未確認（事実ではありません）")
    lines.append("")
    if case["guesses"]:
        for g in case["guesses"]:
            lines.append("- （推測）%s" % g["text"])
    else:
        lines.append("- （推測の記録はありません）")
    lines.append("")
    lines.append("## 出典")
    lines.append("")
    if case["sources"]:
        for s in case["sources"]:
            note = ("――%s" % s["note"]) if s.get("note") else ""
            lines.append("%d. %s（%s）%s／確認日：%s" % (s["n"], s["title"], s["location"], note, s["checked"]))
    else:
        lines.append("- （出典はまだ登録されていません）")
    lines.append("")
    lines.append("---")
    lines.append("この記録はリサーチ係で作成しました。事実には出典を付け、推測は推測と明記して分ける決めです。")
    lines.append("")
    return "\n".join(lines)


def cmd_report(args, path):
    data = load_ledger(path)
    case = find_case(data, args.id)
    if case is None:
        print("NG：調査が見つかりません（%s）" % args.id)
        return 1
    text = render_report(case)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print("OK：調査記録を書きました（%s）" % args.out)
    else:
        print(text)
    return 0


def cmd_list(args, path):
    data = load_ledger(path)
    cases = data.get("cases", [])
    if not cases:
        print("台帳は空です")
        return 0
    for c in cases:
        print("%s [%s] %s（出典 %d件／事実 %d件／推測 %d件）" % (
            c["id"], c["status"], c["title"],
            len(c.get("sources", [])), len(c.get("facts", [])), len(c.get("guesses", []))))
    return 0


def cmd_check(args, path):
    data = load_ledger(path)
    cases = data.get("cases", [])
    problems = []
    for c in cases:
        src_ns = {s.get("n") for s in c.get("sources", [])}
        for f in c.get("facts", []):
            if f.get("source_n") not in src_ns:
                problems.append("%s：出典の無い事実があります（%s）" % (c["id"], f.get("text", "")[:40]))
    active = [c["id"] for c in cases if c.get("status") == "調査中"]
    print("調査の件数：%d件（調査中 %d件：%s）" % (len(cases), len(active), "・".join(active) if active else "なし"))
    if problems:
        for p in problems:
            print("異常：%s" % p)
        return 1
    print("点検：異常0件（全ての事実に出典が付いています）")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="リサーチ係 v%s" % VERSION)
    parser.add_argument("--ledger", default=DEFAULT_LEDGER, help="台帳ファイルの場所")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("new", help="調査を開始する")
    p.add_argument("--id", required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--question", required=True)
    p.set_defaults(func=cmd_new)

    p = sub.add_parser("scope", help="調査対象の整理を追加する")
    p.add_argument("id")
    p.add_argument("--item", required=True)
    p.set_defaults(func=cmd_scope)

    p = sub.add_parser("source", help="出典を登録する")
    p.add_argument("id")
    p.add_argument("--location", required=True, help="出典の場所（URLまたはファイルのパス）")
    p.add_argument("--title", required=True)
    p.add_argument("--note", default="")
    p.add_argument("--checked", default="")
    p.set_defaults(func=cmd_source)

    p = sub.add_parser("fact", help="事実を記録する（出典が必須）")
    p.add_argument("id")
    p.add_argument("--text", required=True)
    p.add_argument("--source", required=True, help="出典の番号または場所")
    p.set_defaults(func=cmd_fact)

    p = sub.add_parser("guess", help="推測を記録する（事実とは分けて記録）")
    p.add_argument("id")
    p.add_argument("--text", required=True)
    p.set_defaults(func=cmd_guess)

    p = sub.add_parser("done", help="調査を完了にする")
    p.add_argument("id")
    p.set_defaults(func=cmd_done)

    p = sub.add_parser("report", help="調査記録を出力する")
    p.add_argument("id")
    p.add_argument("--out", default="")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("list", help="台帳の一覧を表示する")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("check", help="台帳の点検（出典の無い事実が無いか）")
    p.set_defaults(func=cmd_check)

    args = parser.parse_args(argv)
    return args.func(args, args.ledger)


if __name__ == "__main__":
    sys.exit(main())
