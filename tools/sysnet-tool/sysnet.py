#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
システムネットワーク管理係（sysnet-tool）v0.1.0

答えが分からず止まった問題（難問・奇問）を、裁く（切り分け、確かめ、
決着をつける）ための係です。「何でも屋」の仕事の型を一般化しました。

仕事の型：
  1. 問題の登録（何が起きているか・何が分からないか）
  2. 関係する場所・記録の総当たり確認（保存場所、控え、記録、台帳）
  3. 事実と見立ての切り分け
  4. 決着（解決／未解決の理由と次の手）
  5. 記録

決め：
- 事実（fact）は、確認結果を記録済みの場所（place）を根拠として
  指定しなければ記録できません。未確認の場所を根拠にした事実や、
  根拠の無い事実は登録できません。
- 見立て（guess）は、見立てとして分けて記録します。事実と混ぜません。
- 未解決で決着する時は、次の手（next）を必ず記録します。
- 台帳（sysnet.json）に記録するのは、問題・分からない事・確認場所・
  確認結果・事実・見立て・決着だけです。個人名・連絡先などの
  個人データの項目は、道具の中に最初から存在しません。

使い方：
  python3 sysnet.py [--ledger 台帳.json] new --id N-0001 --title 題 --problem "何が起きているか" --unknown "何が分からないか"
  python3 sysnet.py place N-0001 --name "場所の名前" --kind 保存場所 [--note 補足]
  python3 sysnet.py result N-0001 --place 1 --status あった [--note "根拠・確認内容"]
  python3 sysnet.py fact N-0001 --text "事実" --place 1
  python3 sysnet.py guess N-0001 --text "見立て"
  python3 sysnet.py resolve N-0001 --outcome 解決 --reason "理由" [--next "次の手"]
  python3 sysnet.py report N-0001 [--out 記録.md]
  python3 sysnet.py list
  python3 sysnet.py check
"""
import argparse
import json
import os
import sys
from datetime import date, datetime

VERSION = "0.1.0"
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_LEDGER = os.path.join(HERE, "sysnet.json")
CASE_STATUSES = ("対応中", "解決", "未解決")
PLACE_KINDS = ("保存場所", "控え", "記録", "台帳", "その他")
RESULT_STATUSES = ("あった", "なかった", "未確認")


def today():
    return date.today().isoformat()


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def empty_ledger():
    return {
        "name": "システムネットワーク管理係（問題の台帳）",
        "version": VERSION,
        "created": today(),
        "note": "問題・分からない事・確認場所・確認結果・事実・見立て・決着だけを記録する。個人データの項目は無い。",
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


def find_place(case, ref):
    """--place の指定（番号または場所の名前）から確認場所を引く。"""
    if ref is None:
        return None
    try:
        n = int(ref)
        for p in case["places"]:
            if p.get("n") == n:
                return p
        return None
    except (TypeError, ValueError):
        pass
    for p in case["places"]:
        if p.get("name") == ref:
            return p
    return None


def cmd_new(args, path):
    data = load_ledger(path)
    if find_case(data, args.id):
        print("NG：同じIDの案件が既にあります（%s）" % args.id)
        return 1
    case = {
        "id": args.id,
        "title": args.title,
        "problem": args.problem,
        "unknown": args.unknown,
        "status": "対応中",
        "created": today(),
        "updated": today(),
        "places": [],
        "facts": [],
        "guesses": [],
        "resolution": None,
        "history": [{"at": now(), "action": "案件を登録"}],
    }
    data["cases"].append(case)
    save_ledger(path, data)
    print("OK：案件を登録しました（%s：%s）" % (args.id, args.title))
    return 0


def cmd_place(args, path):
    data = load_ledger(path)
    case = find_case(data, args.id)
    if case is None:
        print("NG：案件が見つかりません（%s）" % args.id)
        return 1
    if args.kind not in PLACE_KINDS:
        print("NG：場所の種類は %s のいずれかです" % "・".join(PLACE_KINDS))
        return 1
    n = len(case["places"]) + 1
    case["places"].append({
        "n": n,
        "name": args.name,
        "kind": args.kind,
        "note": args.note or "",
        "result": None,
    })
    touch(case, "確認場所を登録（%d件目：%s）" % (n, args.name))
    save_ledger(path, data)
    print("OK：確認場所 %d を登録しました（%s）" % (n, args.name))
    return 0


def cmd_result(args, path):
    data = load_ledger(path)
    case = find_case(data, args.id)
    if case is None:
        print("NG：案件が見つかりません（%s）" % args.id)
        return 1
    place = find_place(case, args.place)
    if place is None:
        print("NG：確認場所が見つかりません。先に place で場所を登録してください")
        return 1
    if args.status not in RESULT_STATUSES:
        print("NG：確認結果は %s のいずれかです" % "・".join(RESULT_STATUSES))
        return 1
    place["result"] = {
        "status": args.status,
        "note": args.note or "",
        "checked": today(),
    }
    touch(case, "確認結果を記録（場所 %d：%s）" % (place["n"], args.status))
    save_ledger(path, data)
    print("OK：場所 %d（%s）の確認結果を「%s」で記録しました" % (place["n"], place["name"], args.status))
    return 0


def cmd_fact(args, path):
    data = load_ledger(path)
    case = find_case(data, args.id)
    if case is None:
        print("NG：案件が見つかりません（%s）" % args.id)
        return 1
    place = find_place(case, args.place)
    if place is None:
        print("NG：事実には、根拠となる確認場所が必要です。先に place で場所を登録し、result で確認結果を記録してください")
        return 1
    if not place.get("result") or place["result"].get("status") == "未確認":
        print("NG：場所 %d（%s）はまだ確認結果が確定していません。未確認の場所は事実の根拠にできません" % (place["n"], place["name"]))
        return 1
    case["facts"].append({
        "text": args.text,
        "place_n": place["n"],
        "place_name": place["name"],
        "place_result": place["result"]["status"],
        "recorded": today(),
    })
    touch(case, "事実を記録（根拠：場所 %d）" % place["n"])
    save_ledger(path, data)
    print("OK：事実を記録しました（根拠：場所 %d %s）" % (place["n"], place["name"]))
    return 0


def cmd_guess(args, path):
    data = load_ledger(path)
    case = find_case(data, args.id)
    if case is None:
        print("NG：案件が見つかりません（%s）" % args.id)
        return 1
    case["guesses"].append({"text": args.text, "recorded": today()})
    touch(case, "見立てを記録（事実とは分けて記録）")
    save_ledger(path, data)
    print("OK：見立てとして記録しました（事実には混ぜていません）")
    return 0


def cmd_resolve(args, path):
    data = load_ledger(path)
    case = find_case(data, args.id)
    if case is None:
        print("NG：案件が見つかりません（%s）" % args.id)
        return 1
    if args.outcome not in ("解決", "未解決"):
        print("NG：決着の結果は 解決・未解決 のいずれかです")
        return 1
    if args.outcome == "未解決" and not (args.next or "").strip():
        print("NG：未解決で決着する時は、次の手（--next）が必ず必要です")
        return 1
    case["resolution"] = {
        "outcome": args.outcome,
        "reason": args.reason,
        "next": args.next or "",
        "resolved": today(),
    }
    case["status"] = args.outcome
    touch(case, "決着（%s）" % args.outcome)
    save_ledger(path, data)
    print("OK：決着を記録しました（%s：%s）" % (args.id, args.outcome))
    return 0


def render_report(case):
    lines = []
    lines.append("# 案件記録：%s" % case["title"])
    lines.append("")
    lines.append("問題（何が起きているか）：%s" % case["problem"])
    lines.append("")
    lines.append("分からない事：%s" % case["unknown"])
    lines.append("")
    lines.append("状態：%s／作成：%s／最終更新：%s" % (case["status"], case["created"], case["updated"]))
    lines.append("")
    lines.append("## 確認の結果（総当たり）")
    lines.append("")
    if case["places"]:
        for p in case["places"]:
            r = p.get("result")
            if r:
                note = ("――%s" % r["note"]) if r.get("note") else ""
                lines.append("%d. %s（%s）：%s%s／確認日：%s" % (p["n"], p["name"], p["kind"], r["status"], note, r["checked"]))
            else:
                lines.append("%d. %s（%s）：まだ確認していません" % (p["n"], p["name"], p["kind"]))
    else:
        lines.append("- （確認場所はまだ登録されていません）")
    lines.append("")
    lines.append("## 事実として言えること")
    lines.append("")
    if case["facts"]:
        for f in case["facts"]:
            lines.append("- %s（根拠：場所 %d %s の確認結果「%s」）" % (f["text"], f["place_n"], f["place_name"], f["place_result"]))
    else:
        lines.append("- （まだ事実は記録されていません）")
    lines.append("")
    lines.append("## 見立て（事実ではありません）")
    lines.append("")
    if case["guesses"]:
        for g in case["guesses"]:
            lines.append("- （見立て）%s" % g["text"])
    else:
        lines.append("- （見立ての記録はありません）")
    lines.append("")
    lines.append("## 決着")
    lines.append("")
    res = case.get("resolution")
    if res:
        lines.append("- 結果：%s" % res["outcome"])
        lines.append("- 理由：%s" % res["reason"])
        if res.get("next"):
            lines.append("- 次の手：%s" % res["next"])
        lines.append("- 決着日：%s" % res["resolved"])
    else:
        lines.append("- （まだ決着していません）")
    lines.append("")
    lines.append("---")
    lines.append("この記録はシステムネットワーク管理係で作成しました。事実には確認済みの根拠を付け、見立ては見立てと明記して分ける決めです。")
    lines.append("")
    return "\n".join(lines)


def cmd_report(args, path):
    data = load_ledger(path)
    case = find_case(data, args.id)
    if case is None:
        print("NG：案件が見つかりません（%s）" % args.id)
        return 1
    text = render_report(case)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print("OK：案件記録を書きました（%s）" % args.out)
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
        checked = sum(1 for p in c.get("places", []) if p.get("result"))
        print("%s [%s] %s（場所 %d件・確認済み %d件／事実 %d件／見立て %d件）" % (
            c["id"], c["status"], c["title"],
            len(c.get("places", [])), checked,
            len(c.get("facts", [])), len(c.get("guesses", []))))
    return 0


def cmd_check(args, path):
    data = load_ledger(path)
    cases = data.get("cases", [])
    problems = []
    for c in cases:
        places = {p.get("n"): p for p in c.get("places", [])}
        for f in c.get("facts", []):
            p = places.get(f.get("place_n"))
            if p is None:
                problems.append("%s：根拠の場所が無い事実があります（%s）" % (c["id"], f.get("text", "")[:40]))
            elif not p.get("result") or p["result"].get("status") == "未確認":
                problems.append("%s：未確認の場所を根拠にした事実があります（%s）" % (c["id"], f.get("text", "")[:40]))
        res = c.get("resolution")
        if res and res.get("outcome") == "未解決" and not (res.get("next") or "").strip():
            problems.append("%s：未解決の決着に、次の手が記録されていません" % c["id"])
    active = [c["id"] for c in cases if c.get("status") == "対応中"]
    print("案件の件数：%d件（対応中 %d件：%s）" % (len(cases), len(active), "・".join(active) if active else "なし"))
    if problems:
        for p in problems:
            print("異常：%s" % p)
        return 1
    print("点検：異常0件（全ての事実に確認済みの根拠が付いています）")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="システムネットワーク管理係 v%s" % VERSION)
    parser.add_argument("--ledger", default=DEFAULT_LEDGER, help="台帳ファイルの場所")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("new", help="問題（案件）を登録する")
    p.add_argument("--id", required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--problem", required=True, help="何が起きているか")
    p.add_argument("--unknown", required=True, help="何が分からないか")
    p.set_defaults(func=cmd_new)

    p = sub.add_parser("place", help="確認する場所・記録を登録する")
    p.add_argument("id")
    p.add_argument("--name", required=True)
    p.add_argument("--kind", default="その他", help="保存場所・控え・記録・台帳・その他")
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_place)

    p = sub.add_parser("result", help="場所の確認結果を記録する")
    p.add_argument("id")
    p.add_argument("--place", required=True, help="場所の番号または名前")
    p.add_argument("--status", required=True, help="あった・なかった・未確認")
    p.add_argument("--note", default="", help="根拠・確認内容")
    p.set_defaults(func=cmd_result)

    p = sub.add_parser("fact", help="事実を記録する（確認済みの場所が根拠として必須）")
    p.add_argument("id")
    p.add_argument("--text", required=True)
    p.add_argument("--place", required=True, help="根拠となる場所の番号または名前")
    p.set_defaults(func=cmd_fact)

    p = sub.add_parser("guess", help="見立てを記録する（事実とは分けて記録）")
    p.add_argument("id")
    p.add_argument("--text", required=True)
    p.set_defaults(func=cmd_guess)

    p = sub.add_parser("resolve", help="決着を記録する")
    p.add_argument("id")
    p.add_argument("--outcome", required=True, help="解決・未解決")
    p.add_argument("--reason", required=True)
    p.add_argument("--next", default="", help="次の手（未解決の時は必須）")
    p.set_defaults(func=cmd_resolve)

    p = sub.add_parser("report", help="案件記録を出力する")
    p.add_argument("id")
    p.add_argument("--out", default="")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("list", help="台帳の一覧を表示する")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("check", help="台帳の点検（根拠の無い事実が無いか）")
    p.set_defaults(func=cmd_check)

    args = parser.parse_args(argv)
    return args.func(args, args.ledger)


if __name__ == "__main__":
    sys.exit(main())
