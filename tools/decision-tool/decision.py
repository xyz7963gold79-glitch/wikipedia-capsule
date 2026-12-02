#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""decision.py — 決定係（決めた事と、その理由の台帳）

「誰が・いつ・何を決めたか、その理由」を台帳に残す係です。
決まった事を蒸し返して、同じ相談を繰り返す無駄を無くし、
後から「なぜそう決めたか」を辿れるようにします。

【他の係との区別】
- 会議係：打ち合わせの記録（議題・決まった事・宿題）
- 決定係：決まった事そのものの台帳。理由と、置き換えの歴史を残す

【正直な線引き】
- 決定を自動で集める機能はありません。
  会話や会議を勝手に読み取ることはせず、書いた分だけが残ります。
- 決定を覆す時は、上書きで消しません。新しい決定として記録し、
  古い決定は「置き換え済み」として、新しい決定への参照つきで残ります。
- この台帳は記録であり、決定の正しさを保証する物ではありません。
  決めた内容が正しいかどうかは、人とAI達が確かめる事です。

【設計の鉄則：個人データは扱いません】
記録する項目は、次のものだけです。
  id            決定の番号（D-0001 のように自動で付ける）
  decision      決めた事
  decider       決めた人
  reason        理由
  category      分類（任意）
  date          決めた日（YYYY-MM-DD、登録時に自動で付く）
  status        状態（有効／置き換え済み）
  supersedes    この決定が置き換えた、古い決定の番号（無ければ空）
  superseded_by この決定を置き換えた、新しい決定の番号（無ければ空）

住所・メールアドレス・電話番号などの項目は作りません。
各項目に、メールアドレスや電話番号らしい文字列が入っていたら、
登録を止めます。

使い方：
  python3 decision.py add --decision 決めた事 --decider 決めた人 --reason 理由 [--category 分類] [--date 決めた日]
  python3 decision.py list
  python3 decision.py show D-0001
  python3 decision.py search 語
  python3 decision.py supersede D-0001 --decision 新しい決めた事 --reason 理由 [--decider 決めた人] [--category 分類]
  python3 decision.py report

台帳ファイルは、このスクリプトと同じ場所の decisions.json です。
初回に自動で作ります。--data で別のファイルを指定できます（試験用）。
報告書は、このスクリプトと同じ場所の reports/ に書きます。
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
DEFAULT_DATA = os.path.join(BASE, "decisions.json")
REPORT_DIR = os.path.join(BASE, "reports")
DATA_PATH = DEFAULT_DATA

STATUSES = ["有効", "置き換え済み"]
ALLOWED_KEYS = {"id", "decision", "decider", "reason", "category",
                "date", "status", "supersedes", "superseded_by"}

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
        print("この台帳では個人データを記録しません。文章で書いてください。")
        return False
    return True


def empty_data():
    return {"name": "決定の台帳（決定係）", "version": "0.1.0", "decisions": []}


def load_decisions():
    """台帳を読む。無ければ、空の台帳を自動で作る。"""
    if not os.path.exists(DATA_PATH):
        data = empty_data()
        save_decisions(data["decisions"])
        return []
    with open(DATA_PATH, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return data
    return data.get("decisions", [])


def save_decisions(decisions):
    data = empty_data()
    data["decisions"] = decisions
    data["updated"] = today().isoformat()
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def next_id(decisions):
    n = 0
    for d in decisions:
        m = re.match(r"D-(\d+)$", str(d.get("id", "")))
        if m:
            n = max(n, int(m.group(1)))
    return f"D-{n + 1:04d}"


def find_decision(decisions, decision_id):
    for d in decisions:
        if d.get("id") == decision_id:
            return d
    return None


def fmt_decision(d, detail=False):
    line = (f"{d.get('id', '')}｜{d.get('decision', '')}"
            f"｜決めた人：{d.get('decider', '')}"
            f"｜{d.get('date', '')}"
            f"｜状態：{d.get('status', '')}")
    if d.get("category"):
        line += f"｜分類：{d['category']}"
    if d.get("superseded_by"):
        line += f"｜→ {d['superseded_by']} に置き換え済み"
    if d.get("supersedes"):
        line += f"｜← {d['supersedes']} を置き換えた決定"
    lines = [line]
    if detail:
        lines.append(f"    理由：{d.get('reason', '')}")
    else:
        lines.append(f"    理由：{d.get('reason', '')}")
    return "\n".join(lines)


# ---------- 命令 ----------

def cmd_add(args):
    if not args.decision.strip():
        print("エラー：決めた事が空です。")
        return 1
    if not args.decider.strip():
        print("エラー：決めた人が空です。")
        return 1
    if not args.reason.strip():
        print("エラー：理由が空です。決定には「なぜそう決めたか（理由）」を必ず書いてください。")
        return 1
    decided_day = today()
    if args.date:
        decided_day = parse_day(args.date, "決めた日")
        if decided_day is None:
            return 1
    for label, text in (("決めた事", args.decision), ("決めた人", args.decider),
                        ("理由", args.reason), ("分類", args.category or "")):
        if not check_text(label, text):
            return 1
    decisions = load_decisions()
    d = {
        "id": next_id(decisions),
        "decision": args.decision.strip(),
        "decider": args.decider.strip(),
        "reason": args.reason.strip(),
        "category": (args.category or "").strip(),
        "date": decided_day.isoformat(),
        "status": "有効",
        "supersedes": "",
        "superseded_by": "",
    }
    decisions.append(d)
    save_decisions(decisions)
    print(f"登録しました：{d['id']}／{d['decision']}／決めた人：{d['decider']}／{d['date']}")
    print(f"  理由：{d['reason']}")
    return 0


def cmd_list(args):
    decisions = load_decisions()
    if not decisions:
        print("決定の記録は、まだありません。")
        return 0
    ordered = sorted(decisions, key=lambda d: d.get("id", ""))
    for d in ordered:
        print(fmt_decision(d))
    active = sum(1 for d in decisions if d.get("status") == "有効")
    print(f"合計：{len(decisions)}件（有効 {active}件／置き換え済み {len(decisions) - active}件）")
    return 0


def cmd_show(args):
    decisions = load_decisions()
    d = find_decision(decisions, args.decision_id)
    if d is None:
        print(f"エラー：決定 {args.decision_id} が台帳にありません。")
        return 1
    print(fmt_decision(d, detail=True))
    return 0


def cmd_search(args):
    decisions = load_decisions()
    word = args.word
    hits = []
    for d in decisions:
        haystack = " ".join([str(d.get("decision", "")), str(d.get("decider", "")),
                             str(d.get("reason", "")), str(d.get("category", ""))])
        if word in haystack:
            hits.append(d)
    if not hits:
        print(f"「{word}」に当たる決定は、ありません。")
        return 0
    for d in sorted(hits, key=lambda x: x.get("id", "")):
        print(fmt_decision(d))
    print(f"見つかりました：{len(hits)}件")
    return 0


def cmd_supersede(args):
    if not args.decision.strip():
        print("エラー：新しい決めた事が空です。")
        return 1
    if not args.reason.strip():
        print("エラー：理由が空です。置き換えの理由を必ず書いてください。")
        return 1
    decisions = load_decisions()
    old = find_decision(decisions, args.decision_id)
    if old is None:
        print(f"エラー：決定 {args.decision_id} が台帳にありません。")
        return 1
    if old.get("status") == "置き換え済み":
        print(f"エラー：{old['id']} は、すでに {old.get('superseded_by', '')} に置き換え済みです。")
        print("置き換える場合は、最新の決定（置き換え先）を指定してください。")
        return 1
    decider = (args.decider or "").strip() or old.get("decider", "")
    category = (args.category or "").strip() or old.get("category", "")
    decided_day = today()
    if args.date:
        decided_day = parse_day(args.date, "決めた日")
        if decided_day is None:
            return 1
    for label, text in (("新しい決めた事", args.decision), ("決めた人", decider),
                        ("理由", args.reason), ("分類", category)):
        if not check_text(label, text):
            return 1
    new = {
        "id": next_id(decisions),
        "decision": args.decision.strip(),
        "decider": decider,
        "reason": args.reason.strip(),
        "category": category,
        "date": decided_day.isoformat(),
        "status": "有効",
        "supersedes": old["id"],
        "superseded_by": "",
    }
    decisions.append(new)
    old["status"] = "置き換え済み"
    old["superseded_by"] = new["id"]
    save_decisions(decisions)
    print(f"置き換えました：{old['id']}「{old.get('decision', '')}」は「置き換え済み」になりました（記録は残ります）")
    print(f"新しい決定：{new['id']}／{new['decision']}／決めた人：{new['decider']}／{new['date']}")
    print(f"  理由：{new['reason']}")
    return 0


def cmd_report(args):
    decisions = load_decisions()
    os.makedirs(REPORT_DIR, exist_ok=True)
    day = today().isoformat()
    path = os.path.join(REPORT_DIR, f"決定報告書-{day}.md")
    active = [d for d in decisions if d.get("status") == "有効"]
    replaced = [d for d in decisions if d.get("status") == "置き換え済み"]
    lines = []
    lines.append(f"# 決定報告書（{day}）")
    lines.append("")
    lines.append(f"決定の総数：{len(decisions)}件（有効 {len(active)}件／置き換え済み {len(replaced)}件）")
    lines.append("")
    if not decisions:
        lines.append("決定の記録は、まだありません。")
    for d in sorted(decisions, key=lambda x: x.get("id", "")):
        lines.append(f"## {d.get('id', '')}｜{d.get('decision', '')}")
        lines.append("")
        lines.append(f"- 決めた人：{d.get('decider', '')}")
        lines.append(f"- 決めた日：{d.get('date', '')}")
        lines.append(f"- 理由：{d.get('reason', '')}")
        lines.append(f"- 状態：{d.get('status', '')}")
        if d.get("category"):
            lines.append(f"- 分類：{d['category']}")
        if d.get("supersedes"):
            lines.append(f"- 置き換えた決定：{d['supersedes']}")
        if d.get("superseded_by"):
            lines.append(f"- 置き換え先：{d['superseded_by']}")
        lines.append("")
    lines.append("※ この報告書は記録の写しです。台帳は記録であり、")
    lines.append("  決定の正しさを保証する物ではありません。")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"報告書を書きました：{path}")
    return 0


def main():
    global DATA_PATH
    p = argparse.ArgumentParser(description="決定係：決めた事と、その理由の台帳。置き換えの歴史も残す（個人データは扱いません）")
    p.add_argument("--data", default=DEFAULT_DATA, help="台帳ファイルの場所（既定：decisions.json）")
    sub = p.add_subparsers(dest="cmd")

    pa = sub.add_parser("add", help="決定を登録する")
    pa.add_argument("--decision", required=True, help="決めた事")
    pa.add_argument("--decider", required=True, help="決めた人")
    pa.add_argument("--reason", required=True, help="理由（なぜそう決めたか）")
    pa.add_argument("--category", default="", help="分類（任意）")
    pa.add_argument("--date", default="", help="決めた日 YYYY-MM-DD（既定：今日）")
    pa.set_defaults(func=cmd_add)

    pl = sub.add_parser("list", help="全決定の一覧（状態・置き換えの参照つき）")
    pl.set_defaults(func=cmd_list)

    psh = sub.add_parser("show", help="指定した決定の全文表示")
    psh.add_argument("decision_id", help="決定の番号（D-0001 など）")
    psh.set_defaults(func=cmd_show)

    pse = sub.add_parser("search", help="語で決定を探す（決めた事・決めた人・理由・分類が対象）")
    pse.add_argument("word", help="探す語")
    pse.set_defaults(func=cmd_search)

    psu = sub.add_parser("supersede", help="新しい決定で古い決定を置き換える（古い決定は消さずに残る）")
    psu.add_argument("decision_id", help="置き換える決定の番号（D-0001 など）")
    psu.add_argument("--decision", required=True, help="新しい決めた事")
    psu.add_argument("--reason", required=True, help="置き換えの理由")
    psu.add_argument("--decider", default="", help="決めた人（省略時は古い決定と同じ）")
    psu.add_argument("--category", default="", help="分類（省略時は古い決定と同じ）")
    psu.add_argument("--date", default="", help="決めた日 YYYY-MM-DD（既定：今日）")
    psu.set_defaults(func=cmd_supersede)

    prp = sub.add_parser("report", help="報告書を reports/ に出力する")
    prp.set_defaults(func=cmd_report)

    args = p.parse_args()
    DATA_PATH = args.data
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
