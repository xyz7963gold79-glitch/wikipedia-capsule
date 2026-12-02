#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""factcheck.py — 裏取り係（数字と事実の裏取りの記録係）

AIエージェントが口にする数字や事実について、「出典はどこか・
確かめたか・いつの情報か」を台帳に残す道具です。確かめていない
事を、確かめた事のように言わないための係です。

主張を登録すると、状態は「未確認」で始まります。裏取りをして
確かめたら「確認済み」にし、確認した日と確認の方法を記録します。
間違いだと分かったら「否定」にし、理由を付けて残します（記録は
消しません。何を間違えたかも、後で役に立つ記録です）。

【正直な線引き】
- 裏取り（事実の確認作業）そのものは、AIや人が行う物です。
  この道具は、その結果を記録する係です。自動で事実を確かめる
  仕組みではありません。
- 出典が書いてあっても、その出典自体が正しい保証はありません。
  出典の確かさは、出典ごとに自分で判断してください。
- 確認済みの事実も、時間が経てば古くなります（数字は変わります）。
  だから確認日を必ず記録し、表示にも必ず出します。使う時は、
  確認日が新しいかどうかを一緒に見てください。

【設計の鉄則：個人データは扱いません】
記録する項目は、次のものだけです。
  id            事実の番号（F-0001 のように自動で付ける）
  claim         主張（数字や事実の文）
  source        出典（どこから来た情報か）
  category      分類（任意）
  status        状態（未確認／確認済み／否定）
  registered    登録日（YYYY-MM-DD）
  verified_date 確認日（YYYY-MM-DD、確認済みの時だけ）
  verify_method 確認の方法（確認済みの時だけ）
  denied_date   否定した日（YYYY-MM-DD、否定の時だけ）
  deny_reason   否定の理由（否定の時だけ）

個人名・住所・メールアドレス・電話番号などの項目は作りません。
主張・出典・分類・確認の方法・否定の理由に、メールアドレスや
電話番号らしい文字列が入っていたら、登録を止めます。

使い方：
  python3 factcheck.py add --claim 主張 --source 出典 [--category 分類]
  python3 factcheck.py verify F-0001 --method 確認の方法 [--date 確認日]
  python3 factcheck.py deny F-0001 --reason 否定の理由 [--date 否定した日]
  python3 factcheck.py list
  python3 factcheck.py show F-0001
  python3 factcheck.py unchecked
  python3 factcheck.py search 語
  python3 factcheck.py report

台帳ファイルは、このスクリプトと同じ場所の facts.json です。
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
DEFAULT_DATA = os.path.join(BASE, "facts.json")
DATA_PATH = DEFAULT_DATA

STATUSES = ["未確認", "確認済み", "否定"]
ALLOWED_KEYS = {"id", "claim", "source", "category", "status", "registered",
                "verified_date", "verify_method", "denied_date", "deny_reason"}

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
        print("この台帳では個人データを記録しません。文章の形を変えて書いてください。")
        return False
    return True


def empty_data():
    return {"name": "事実の台帳（裏取り係）", "version": "0.1.0", "facts": []}


def load_facts():
    """台帳を読む。無ければ、空の台帳を自動で作る。"""
    if not os.path.exists(DATA_PATH):
        data = empty_data()
        save_facts(data["facts"])
        return []
    with open(DATA_PATH, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return data
    return data.get("facts", [])


def save_facts(facts):
    data = empty_data()
    data["facts"] = facts
    data["updated"] = today().isoformat()
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def next_id(facts):
    n = 0
    for fact in facts:
        m = re.match(r"F-(\d+)$", str(fact.get("id", "")))
        if m:
            n = max(n, int(m.group(1)))
    return f"F-{n + 1:04d}"


def find_fact(facts, fact_id):
    for fact in facts:
        if fact.get("id") == fact_id:
            return fact
    return None


def fmt_fact(fact, detail=False):
    status = fact.get("status", "")
    line = f"{fact.get('id', '')}｜{fact.get('claim', '')}｜出典：{fact.get('source', '')}｜状態：{status}"
    if status == "確認済み":
        line += f"（確認日 {fact.get('verified_date', '')}）"
    elif status == "否定":
        line += f"（否定した日 {fact.get('denied_date', '')}）"
    if fact.get("category"):
        line += f"｜分類：{fact['category']}"
    line += f"｜登録 {fact.get('registered', '')}"
    lines = [line]
    if detail:
        if fact.get("verify_method"):
            lines.append(f"    確認の方法：{fact['verify_method']}")
        if fact.get("deny_reason"):
            lines.append(f"    否定の理由：{fact['deny_reason']}")
    return "\n".join(lines)


# ---------- 命令 ----------

def cmd_add(args):
    if not args.claim.strip():
        print("エラー：主張が空です。")
        return 1
    if not args.source.strip():
        print("エラー：出典が空です。どこから来た情報かを必ず書いてください。")
        return 1
    for label, text in (("主張", args.claim), ("出典", args.source),
                        ("分類", args.category or "")):
        if not check_text(label, text):
            return 1
    facts = load_facts()
    fact = {
        "id": next_id(facts),
        "claim": args.claim.strip(),
        "source": args.source.strip(),
        "category": (args.category or "").strip(),
        "status": "未確認",
        "registered": today().isoformat(),
        "verified_date": "",
        "verify_method": "",
        "denied_date": "",
        "deny_reason": "",
    }
    facts.append(fact)
    save_facts(facts)
    print(f"登録しました：{fact['id']}／{fact['claim']}／出典：{fact['source']}（状態：未確認）")
    print("  裏取りをしたら、verify で確認済みにしてください。")
    return 0


def cmd_verify(args):
    if not args.method.strip():
        print("エラー：確認の方法が空です。どうやって確かめたかを書いてください。")
        return 1
    if not check_text("確認の方法", args.method):
        return 1
    day = today()
    if args.date:
        day = parse_day(args.date, "確認日")
        if day is None:
            return 1
    facts = load_facts()
    fact = find_fact(facts, args.fact_id)
    if fact is None:
        print(f"エラー：事実 {args.fact_id} が台帳にありません。")
        return 1
    if fact.get("status") == "確認済み":
        print(f"エラー：{fact['id']} は、すでに確認済みです（確認日 {fact.get('verified_date', '')}）。")
        return 1
    if fact.get("status") == "否定":
        print(f"エラー：{fact['id']} は、否定になっています。記録はそのまま残ります。新しい主張として add してください。")
        return 1
    fact["status"] = "確認済み"
    fact["verified_date"] = day.isoformat()
    fact["verify_method"] = args.method.strip()
    save_facts(facts)
    print(f"確認済みにしました：{fact['id']}／{fact['claim']}（確認日 {fact['verified_date']}／方法：{fact['verify_method']}）")
    return 0


def cmd_deny(args):
    if not args.reason.strip():
        print("エラー：否定の理由が空です。なぜ間違いだと分かったかを書いてください。")
        return 1
    if not check_text("否定の理由", args.reason):
        return 1
    day = today()
    if args.date:
        day = parse_day(args.date, "否定した日")
        if day is None:
            return 1
    facts = load_facts()
    fact = find_fact(facts, args.fact_id)
    if fact is None:
        print(f"エラー：事実 {args.fact_id} が台帳にありません。")
        return 1
    if fact.get("status") == "否定":
        print(f"エラー：{fact['id']} は、すでに否定になっています（否定した日 {fact.get('denied_date', '')}）。")
        return 1
    fact["status"] = "否定"
    fact["denied_date"] = day.isoformat()
    fact["deny_reason"] = args.reason.strip()
    save_facts(facts)
    print(f"否定にしました：{fact['id']}／{fact['claim']}（否定した日 {fact['denied_date']}／理由：{fact['deny_reason']}）")
    print("  記録は消さずに残ります。")
    return 0


def cmd_list(args):
    facts = load_facts()
    if not facts:
        print("事実の記録は、まだありません。")
        return 0
    for fact in sorted(facts, key=lambda f: f.get("id", "")):
        print(fmt_fact(fact))
    counts = {s: sum(1 for f in facts if f.get("status") == s) for s in STATUSES}
    print(f"合計：{len(facts)}件（未確認 {counts['未確認']}／確認済み {counts['確認済み']}／否定 {counts['否定']}）")
    return 0


def cmd_show(args):
    facts = load_facts()
    fact = find_fact(facts, args.fact_id)
    if fact is None:
        print(f"エラー：事実 {args.fact_id} が台帳にありません。")
        return 1
    print(fmt_fact(fact, detail=True))
    return 0


def cmd_unchecked(args):
    facts = load_facts()
    targets = [f for f in facts if f.get("status") == "未確認"]
    if not targets:
        print("未確認の記録はありません。全部、裏取りが済んでいるか、否定になっています。")
        return 0
    for fact in sorted(targets, key=lambda f: f.get("id", "")):
        print(fmt_fact(fact))
    print(f"未確認：{len(targets)}件")
    return 0


def cmd_search(args):
    facts = load_facts()
    word = args.word
    hits = [f for f in facts
            if word in f.get("claim", "") or word in f.get("source", "")
            or word in f.get("category", "") or word in f.get("verify_method", "")
            or word in f.get("deny_reason", "")]
    if not hits:
        print(f"「{word}」を含む記録はありません。")
        return 0
    for fact in sorted(hits, key=lambda f: f.get("id", "")):
        print(fmt_fact(fact, detail=True))
    print(f"検索結果：{len(hits)}件")
    return 0


def cmd_report(args):
    facts = load_facts()
    current = today()
    report_dir = os.path.join(os.path.dirname(os.path.abspath(DATA_PATH)), "reports")
    os.makedirs(report_dir, exist_ok=True)
    path = os.path.join(report_dir, f"裏取り報告書-{current.isoformat()}.md")
    lines = []
    lines.append(f"# 裏取り報告書（{current.isoformat()}）")
    lines.append("")
    lines.append("裏取り係の台帳から作った報告書です。記録は、裏取りの結果を残した分だけです。")
    lines.append("出典が書いてあっても、その出典自体が正しい保証はありません。")
    lines.append("確認済みの事実も、時間が経てば古くなります。確認日を一緒に見てください。")
    lines.append("")
    counts = {s: sum(1 for f in facts if f.get("status") == s) for s in STATUSES}
    lines.append(f"合計：{len(facts)}件（未確認 {counts['未確認']}／確認済み {counts['確認済み']}／否定 {counts['否定']}）")
    lines.append("")
    if not facts:
        lines.append("事実の記録は、まだありません。")
    for status in STATUSES:
        group = [f for f in sorted(facts, key=lambda f: f.get("id", "")) if f.get("status") == status]
        if not group:
            continue
        lines.append(f"## {status}（{len(group)}件）")
        lines.append("")
        for fact in group:
            lines.append(f"### {fact.get('id', '')}｜{fact.get('claim', '')}")
            lines.append("")
            lines.append(f"- 出典：{fact.get('source', '')}")
            if fact.get("category"):
                lines.append(f"- 分類：{fact['category']}")
            lines.append(f"- 登録日：{fact.get('registered', '')}")
            if status == "確認済み":
                lines.append(f"- 確認日：{fact.get('verified_date', '')}")
                lines.append(f"- 確認の方法：{fact.get('verify_method', '')}")
            if status == "否定":
                lines.append(f"- 否定した日：{fact.get('denied_date', '')}")
                lines.append(f"- 否定の理由：{fact.get('deny_reason', '')}")
            lines.append("")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"報告書を出力しました：{path}")
    return 0


def main():
    global DATA_PATH
    p = argparse.ArgumentParser(description="裏取り係：数字と事実の、出典・確認の状態・確認日の台帳（個人データは扱いません）")
    p.add_argument("--data", default=DEFAULT_DATA, help="台帳ファイルの場所（既定：facts.json）")
    sub = p.add_subparsers(dest="cmd")

    pa = sub.add_parser("add", help="主張と出典を登録する（状態は未確認で始まる）")
    pa.add_argument("--claim", required=True, help="主張（数字や事実の文）")
    pa.add_argument("--source", required=True, help="出典（どこから来た情報か）")
    pa.add_argument("--category", default="", help="分類（任意）")
    pa.set_defaults(func=cmd_add)

    pv = sub.add_parser("verify", help="裏取りをして、確認済みにする（確認日と確認の方法を記録）")
    pv.add_argument("fact_id", help="事実の番号（F-0001 など）")
    pv.add_argument("--method", required=True, help="確認の方法")
    pv.add_argument("--date", default="", help="確認日 YYYY-MM-DD（既定：今日）")
    pv.set_defaults(func=cmd_verify)

    py = sub.add_parser("deny", help="間違いだと分かった主張を、理由つきで否定にする（記録は残る）")
    py.add_argument("fact_id", help="事実の番号（F-0001 など）")
    py.add_argument("--reason", required=True, help="否定の理由")
    py.add_argument("--date", default="", help="否定した日 YYYY-MM-DD（既定：今日）")
    py.set_defaults(func=cmd_deny)

    pl = sub.add_parser("list", help="全記録の一覧（状態・確認日つき）")
    pl.set_defaults(func=cmd_list)

    psh = sub.add_parser("show", help="1件の全文表示（確認の方法・否定の理由つき）")
    psh.add_argument("fact_id", help="事実の番号（F-0001 など）")
    psh.set_defaults(func=cmd_show)

    pu = sub.add_parser("unchecked", help="未確認の記録だけの一覧")
    pu.set_defaults(func=cmd_unchecked)

    pse = sub.add_parser("search", help="語で探す（主張・出典・分類・確認の方法・否定の理由）")
    pse.add_argument("word", help="探す語")
    pse.set_defaults(func=cmd_search)

    pr = sub.add_parser("report", help="文章の報告書を reports/ に出力する")
    pr.set_defaults(func=cmd_report)

    args = p.parse_args()
    DATA_PATH = args.data
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
