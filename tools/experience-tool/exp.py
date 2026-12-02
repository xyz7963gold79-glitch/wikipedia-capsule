#!/usr/bin/env python3
"""経験係（experience-tool）の道具。

経験を記録し、そこから経験則（「〜の時は〜する」という形の決め）を
取り出し、点検して採用し、AI達とシステムへの反映文を書き出すための道具です。

回す循環は、この4段です。
  1. 経験の記録（add）……いつ・何が起きて・どう対応して・結果はどうで・教訓は何か
  2. 経験則の候補出し（propose）……同じ種類の経験がたまったら、候補としてまとめる
  3. 点検と採用（submit → adopt／defer）……採用の判断は軍師（Muse）の点検制
  4. 反映の書き出し（export）……採用済みの則を、申し送り文（Markdown）として書き出す

正直な線引き：
- これは、AIの頭脳そのものが自動で賢くなる仕組みではありません。
  経験を貯めて則にし、点検して反映する、人の組織の成長と同じ形です。
- この道具が、AI達の性格や決めを勝手に書き換えることはありません。
  export が書き出すのは申し送り文の下書きで、ai-creator のモジュールや
  AGENTS.md へ移すかどうかは、軍師と本人が決めます。

台帳は、この道具と同じフォルダに置きます。
  experiences.json …… 経験の台帳
  rules.json ……… 経験則の台帳（候補→点検待ち→採用／見送り）
"""

import argparse
import json
import os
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

HERE = os.path.dirname(os.path.abspath(__file__))
EXP_FILE = os.path.join(HERE, "experiences.json")
RULE_FILE = os.path.join(HERE, "rules.json")
DEFAULT_EXPORT = os.path.join(HERE, "adopted-rules.md")

STATUSES = ["候補", "点検待ち", "採用", "見送り"]
RESULTS = ["成功", "失敗", "その他"]


def today():
    return date.today().isoformat()


def load_items(path, key):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return data.get(key, [])


def save_items(path, key, items, meta):
    data = dict(meta)
    data[key] = items
    data["updated"] = today()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def load_experiences():
    return load_items(EXP_FILE, "experiences")


def save_experiences(items):
    save_items(EXP_FILE, "experiences", items,
               {"name": "経験の台帳（経験係）", "version": "0.1.0"})


def load_rules():
    return load_items(RULE_FILE, "rules")


def save_rules(items):
    save_items(RULE_FILE, "rules", items,
               {"name": "経験則の台帳（経験係）", "version": "0.1.0"})


def next_id(items, prefix):
    n = 0
    for it in items:
        i = str(it.get("id", ""))
        if i.startswith(prefix + "-"):
            try:
                n = max(n, int(i.split("-", 1)[1]))
            except ValueError:
                pass
    return f"{prefix}-{n + 1:03d}"


def find(items, item_id):
    for it in items:
        if it.get("id") == item_id:
            return it
    return None


# ---------- 経験の記録 ----------

def cmd_add(args):
    exps = load_experiences()
    exp = {
        "id": next_id(exps, "exp"),
        "date": args.date or today(),
        "category": args.category,
        "event": args.event,
        "action": args.action,
        "result": args.result,
        "lesson": args.lesson,
        "source": args.source or "",
    }
    exps.append(exp)
    save_experiences(exps)
    print(f"記録しました：{exp['id']}（{exp['date']}／{exp['category']}／結果：{exp['result']}）")
    print(f"  起きた事：{exp['event']}")
    print(f"  教訓：{exp['lesson']}")
    return 0


def cmd_list(args):
    exps = load_experiences()
    if args.category:
        exps = [e for e in exps if e.get("category") == args.category]
    if not exps:
        print("経験の記録は、まだありません。")
        return 0
    for e in exps:
        print(f"{e['id']}　{e.get('date', '')}　[{e.get('category', '')}]　結果：{e.get('result', '')}")
        print(f"    起きた事：{e.get('event', '')}")
        print(f"    対応：{e.get('action', '')}")
        print(f"    教訓：{e.get('lesson', '')}")
        if e.get("source"):
            print(f"    出典：{e['source']}")
    print(f"合計：{len(exps)}件")
    return 0


def cmd_search(args):
    kw = args.keyword
    hit_e = [e for e in load_experiences()
             if kw in json.dumps(e, ensure_ascii=False)]
    hit_r = [r for r in load_rules()
             if kw in json.dumps(r, ensure_ascii=False)]
    print(f"検索「{kw}」：経験 {len(hit_e)}件／経験則 {len(hit_r)}件")
    for e in hit_e:
        print(f"[経験] {e['id']}（{e.get('category', '')}）{e.get('lesson', '')}")
    for r in hit_r:
        print(f"[経験則] {r['id']}（{r.get('status', '')}）{r.get('text', '') or r.get('draft', '')}")
    return 0


# ---------- 経験則 ----------

def cmd_propose(args):
    exps = load_experiences()
    rules = load_rules()
    covered = set()
    for r in rules:
        if r.get("status") in ("候補", "点検待ち", "採用"):
            covered.update(r.get("based_on", []))
    by_cat = {}
    for e in exps:
        by_cat.setdefault(e.get("category", ""), []).append(e)
    made = 0
    for cat in sorted(by_cat):
        fresh = [e for e in by_cat[cat] if e["id"] not in covered]
        if len(fresh) < args.min:
            continue
        draft = "／".join(e.get("lesson", "") for e in fresh)
        rule = {
            "id": next_id(rules, "rule"),
            "category": cat,
            "text": "",
            "draft": draft,
            "status": "候補",
            "based_on": [e["id"] for e in fresh],
            "created": today(),
            "updated": today(),
            "note": "propose による候補出し。下書き（draft）は根拠の経験の教訓をつないだもの。本文（text）は点検の時に軍師が整える",
        }
        rules.append(rule)
        made += 1
        print(f"候補を作りました：{rule['id']}（種類：{cat}／根拠の経験：{', '.join(rule['based_on'])}）")
        print(f"  下書き：{draft}")
    if made == 0:
        print(f"新しい候補はありません（同じ種類で、まだ則になっていない経験が{args.min}件以上たまると候補になります）。")
    else:
        save_rules(rules)
        print(f"合計：{made}件の候補を作りました。次は set-text で本文を整え、submit で点検待ちにしてください。")
    return 0


def cmd_rules(args):
    rules = load_rules()
    if args.status:
        rules = [r for r in rules if r.get("status") == args.status]
    if not rules:
        print("経験則は、まだありません。")
        return 0
    for r in rules:
        print(f"{r['id']}　[{r.get('status', '')}]　種類：{r.get('category', '')}")
        print(f"    則：{r.get('text', '') or '（本文は未記入）'}")
        if r.get("draft"):
            print(f"    下書き：{r['draft']}")
        print(f"    根拠の経験：{', '.join(r.get('based_on', []))}")
        if r.get("note"):
            print(f"    備考：{r['note']}")
    print(f"合計：{len(rules)}件")
    return 0


def cmd_rule_add(args):
    exps = load_experiences()
    based = [s.strip() for s in (args.based_on or "").split(",") if s.strip()]
    for b in based:
        if find(exps, b) is None:
            print(f"根拠の経験 {b} が台帳にありません。先に add で記録してください。")
            return 1
    rules = load_rules()
    rule = {
        "id": next_id(rules, "rule"),
        "category": args.category or "",
        "text": args.text,
        "draft": "",
        "status": "候補",
        "based_on": based,
        "created": today(),
        "updated": today(),
        "note": args.note or "",
    }
    rules.append(rule)
    save_rules(rules)
    print(f"経験則を候補として登録しました：{rule['id']}")
    print(f"  則：{rule['text']}")
    print(f"  根拠の経験：{', '.join(based) if based else '（なし）'}")
    return 0


def cmd_set_text(args):
    rules = load_rules()
    rule = find(rules, args.rule_id)
    if rule is None:
        print(f"経験則 {args.rule_id} が台帳にありません。")
        return 1
    rule["text"] = " ".join(args.text)
    rule["updated"] = today()
    save_rules(rules)
    print(f"{rule['id']} の本文を整えました：{rule['text']}")
    return 0


def _move(args, from_status, to_status, verb):
    rules = load_rules()
    rule = find(rules, args.rule_id)
    if rule is None:
        print(f"経験則 {args.rule_id} が台帳にありません。")
        return 1
    if rule.get("status") not in from_status:
        print(f"{rule['id']} は今「{rule.get('status')}」です。「{'／'.join(from_status)}」の時だけ{verb}できます。")
        return 1
    if to_status == "採用" and not rule.get("text"):
        print(f"{rule['id']} は本文（text）が未記入です。先に set-text で本文を整えてください。")
        return 1
    rule["status"] = to_status
    rule["updated"] = today()
    if getattr(args, "note", None):
        rule["note"] = args.note
    save_rules(rules)
    print(f"{rule['id']} を「{to_status}」にしました。")
    return 0


def cmd_submit(args):
    return _move(args, ["候補"], "点検待ち", "点検待ちに")


def cmd_adopt(args):
    return _move(args, ["点検待ち"], "採用", "採用")


def cmd_defer(args):
    return _move(args, ["候補", "点検待ち"], "見送り", "見送りに")


# ---------- 反映の書き出し ----------

def cmd_export(args):
    exps = {e["id"]: e for e in load_experiences()}
    adopted = [r for r in load_rules() if r.get("status") == "採用"]
    out = args.out or DEFAULT_EXPORT
    lines = []
    lines.append("# 採用済み経験則の申し送り（経験係からの書き出し）")
    lines.append("")
    lines.append(f"書き出し日：{today()}／採用済みの経験則：{len(adopted)}件")
    lines.append("")
    lines.append("これは申し送り文の下書きです。ai-creator のモジュールや AGENTS.md へ")
    lines.append("移すかどうかは、軍師（Muse）と本人が決めます。経験係の道具が、")
    lines.append("AI達の性格や決めを勝手に書き換えることはありません。")
    lines.append("")
    if not adopted:
        lines.append("（採用済みの経験則は、まだありません）")
    for r in adopted:
        lines.append(f"## {r['id']}（種類：{r.get('category', '')}）")
        lines.append("")
        lines.append(r.get("text", ""))
        lines.append("")
        lines.append("根拠になった経験：")
        for bid in r.get("based_on", []):
            e = exps.get(bid)
            if e:
                lines.append(f"- {bid}（{e.get('date', '')}）：{e.get('event', '')} → 教訓：{e.get('lesson', '')}")
            else:
                lines.append(f"- {bid}（台帳に見当たらない）")
        lines.append("")
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"書き出しました：{out}（採用済みの経験則 {len(adopted)}件）")
    return 0


def main():
    p = argparse.ArgumentParser(description="経験係：経験を記録し、経験則を取り出して点検・採用し、反映文を書き出す道具")
    sub = p.add_subparsers(dest="cmd")

    pa = sub.add_parser("add", help="経験を記録する")
    pa.add_argument("--date", default="", help="日付（YYYY-MM-DD。省略時は今日）")
    pa.add_argument("--category", required=True, help="経験の種類")
    pa.add_argument("--event", required=True, help="何が起きたか")
    pa.add_argument("--action", required=True, help="どう対応したか")
    pa.add_argument("--result", required=True, choices=RESULTS, help="結果")
    pa.add_argument("--lesson", required=True, help="教訓")
    pa.add_argument("--source", default="", help="出典")
    pa.set_defaults(func=cmd_add)

    pl = sub.add_parser("list", help="経験の一覧")
    pl.add_argument("--category", default="", help="種類で絞る")
    pl.set_defaults(func=cmd_list)

    ps = sub.add_parser("search", help="経験と経験則を検索する")
    ps.add_argument("keyword")
    ps.set_defaults(func=cmd_search)

    pp = sub.add_parser("propose", help="経験則の候補を出す")
    pp.add_argument("--min", type=int, default=2, help="候補にする最低件数（既定：2）")
    pp.set_defaults(func=cmd_propose)

    pr = sub.add_parser("rules", help="経験則の一覧")
    pr.add_argument("--status", default="", choices=[""] + STATUSES, help="状態で絞る")
    pr.set_defaults(func=cmd_rules)

    pra = sub.add_parser("rule-add", help="経験則を候補として手で登録する")
    pra.add_argument("--text", required=True, help="則の本文（「〜の時は〜する」の形）")
    pra.add_argument("--category", default="", help="種類")
    pra.add_argument("--based-on", default="", help="根拠の経験のID（カンマ区切り）")
    pra.add_argument("--note", default="", help="備考")
    pra.set_defaults(func=cmd_rule_add)

    pst = sub.add_parser("set-text", help="経験則の本文を整える")
    pst.add_argument("rule_id")
    pst.add_argument("text", nargs="+")
    pst.set_defaults(func=cmd_set_text)

    psb = sub.add_parser("submit", help="候補を点検待ちにする")
    psb.add_argument("rule_id")
    psb.set_defaults(func=cmd_submit)

    pad = sub.add_parser("adopt", help="点検待ちを採用にする（軍師の点検を通った物だけ）")
    pad.add_argument("rule_id")
    pad.set_defaults(func=cmd_adopt)

    pdf = sub.add_parser("defer", help="候補／点検待ちを見送りにする")
    pdf.add_argument("rule_id")
    pdf.add_argument("--note", default="", help="見送りの理由")
    pdf.set_defaults(func=cmd_defer)

    pe = sub.add_parser("export", help="採用済みの経験則を申し送り文に書き出す")
    pe.add_argument("--out", default="", help="書き出し先（省略時は道具と同じフォルダの adopted-rules.md）")
    pe.set_defaults(func=cmd_export)

    args = p.parse_args()
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
