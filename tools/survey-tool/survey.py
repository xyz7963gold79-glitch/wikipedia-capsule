#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""survey.py — アンケート係（質問と答えを集めて、数えられる形で残す係）

マーケティング調査のための道具です。質問の組（アンケート）と聞く相手を
登録しておき、順に質問して得た答えを、そのままの文で記録し、質問ごとに
並べて件数を数えられる形で残します。AIS道具店の情報戦（各種AIへの浸透の
測定）や、商品への反応調べに使うために作りました。

【正直な線引き】
- 聞けるのは、台帳（surveys.json）に登録した相手だけです。世の中全体の
  調査（世論調査のような物）ではありません。結果は「聞いた相手の中での
  答え」でしかありません。
- 答えは、相手の申告・発言です。そのまま記録しますが、答えが事実かどうか
  は、この道具では確かめません。事実の確認には、別に裏取りが要ります。
- 人を相手に質問を送る場合は、相手の承諾を得ることと、使う各サービスの
  決め（規約）を守ることは、使う人の責任です。この道具は、質問と答えの
  記録と集計だけを行います（質問を自動で送信する機能はありません）。
- AIの答えは、その時のそのAIの状態（学習した時期・接続の有無など）に
  よります。同じ質問でも、時期が違えば答えが変わることがあります。
- 個人データは扱いません。アンケートの名前・相手の名前や分類に
  メールアドレスや電話番号らしい文字列が入っていたら、登録を止めます。
  相手は「Gemini」「Quoraの読者」のような名前・分類で登録し、個人の
  連絡先の欄は作りません。

使い方：
  python3 survey.py new --name 名前 --question 質問 [--question 質問2 ...] [--purpose 目的]
  python3 survey.py list         アンケートの一覧
  python3 survey.py show Q-0001  1件の詳しい表示（質問と、答えた相手の一覧）
  python3 survey.py ask Q-0001 --respondent 相手 --answer 答え [--answer 答え2 ...] [--category 分類]
  python3 survey.py answers Q-0001  答えを相手ごとに表示
  python3 survey.py tally Q-0001    質問ごとに答えを並べ、件数を数える
  python3 survey.py report [Q-0001] アンケート報告書（Markdown）を reports/ に生成

台帳は surveys.json（--data で別の台帳に切り替え可）。
答えの控えは、台帳と同じフォルダの answers/ に、答えの番号ごとの
ファイル（A-0001.json）としても残します。
日付の扱いは、実行した日（この機械のローカルの日付）で行います。
"""
import argparse
import json
import os
import re
import sys
from datetime import date, datetime

# アンドロイド対応：標準出力の文字コードが UTF-8 でない環境でも、
# 日本語の表示で落ちないようにする（UTF-8 の環境では何もしない）。
for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DATA = os.path.join(BASE, "surveys.json")
DATA_PATH = DEFAULT_DATA

# 個人データらしい文字列の目安
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_CANDIDATE_RE = re.compile(r"\+?\d[\d\s-]{8,}\d")


def looks_like_phone(text):
    """連続した数字や、区切り入りの数字の並びが、電話番号らしくないか見る。"""
    for candidate in PHONE_CANDIDATE_RE.findall(text or ""):
        digits = re.sub(r"\D", "", candidate)
        if len(digits) >= 10:
            return True
    return False


def check_text(label, text):
    """名前・相手に個人データらしい文字列があれば止める。"""
    if text and (EMAIL_RE.search(text) or looks_like_phone(text)):
        print(f"エラー：{label}に、メールアドレスや電話番号らしい文字列が含まれています。")
        print("この台帳では個人データを記録しません。相手は、名前・分類で書いてください。")
        return False
    return True


# ---------------------------------------------------------------- 台帳

def empty_data():
    return {"name": "アンケートの台帳（アンケート係）", "version": "0.1.0",
            "surveys": [], "answers": []}


def load_data():
    """台帳を読む。無ければ、空の台帳を自動で作る。"""
    if not os.path.exists(DATA_PATH):
        data = empty_data()
        save_data(data)
        return data
    with open(DATA_PATH, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        # 旧い形（アンケートの並びだけ）にも耐える
        return {"name": "アンケートの台帳（アンケート係）", "version": "0.1.0",
                "surveys": data, "answers": []}
    data.setdefault("surveys", [])
    data.setdefault("answers", [])
    return data


def save_data(data):
    out = empty_data()
    out["surveys"] = data.get("surveys", [])
    out["answers"] = data.get("answers", [])
    out["updated"] = date.today().isoformat()
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
        f.write("\n")


def next_survey_id(surveys):
    n = 0
    for item in surveys:
        m = re.match(r"Q-(\d+)$", str(item.get("id", "")))
        if m:
            n = max(n, int(m.group(1)))
    return f"Q-{n + 1:04d}"


def next_answer_id(answers):
    n = 0
    for item in answers:
        m = re.match(r"A-(\d+)$", str(item.get("id", "")))
        if m:
            n = max(n, int(m.group(1)))
    return f"A-{n + 1:04d}"


def find_survey(data, survey_id):
    for item in data.get("surveys", []):
        if item.get("id") == survey_id:
            return item
    return None


def answers_of(data, survey_id):
    return [a for a in data.get("answers", []) if a.get("survey_id") == survey_id]


def data_dir():
    return os.path.dirname(os.path.abspath(DATA_PATH))


def save_answer_copy(record):
    """答えの控えを answers/A-0001.json としても残す（申し送り・受け渡し用）。"""
    d = os.path.join(data_dir(), "answers")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, record["id"] + ".json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return path


# ---------------------------------------------------------------- 命令

def cmd_new(args):
    if not check_text("名前", args.name):
        return 1
    questions = [q for q in (args.question or []) if q and q.strip()]
    if not questions:
        print("エラー：質問が1つもありません。--question で質問を入れてください。")
        return 1
    data = load_data()
    item = {
        "id": next_survey_id(data["surveys"]),
        "name": args.name,
        "purpose": args.purpose or "",
        "questions": questions,
        "created": date.today().isoformat(),
    }
    data["surveys"].append(item)
    save_data(data)
    print(f"作りました：{item['id']} {item['name']}（質問{len(questions)}件）")
    for i, q in enumerate(questions, 1):
        print(f"  質問{i}：{q}")
    print("ask で、相手ごとの答えを記録できます。")
    return 0


def cmd_list(args):
    data = load_data()
    surveys = data["surveys"]
    if not surveys:
        print("登録されているアンケートは、まだありません。new で作ってください。")
        return 0
    print(f"アンケートの一覧（{len(surveys)}件）")
    for s in surveys:
        ans = answers_of(data, s["id"])
        people = sorted({a.get("respondent", "") for a in ans})
        state = f"答え{len(ans)}件（相手{len(people)}）" if ans else "答えはまだ"
        print(f"  {s.get('id')} {s.get('name')}（質問{len(s.get('questions', []))}件）― {state}")
    return 0


def cmd_show(args):
    data = load_data()
    s = find_survey(data, args.survey_id)
    if s is None:
        print(f"エラー：{args.survey_id} という番号のアンケートは、登録されていません。")
        return 1
    print(f"{s.get('id')} {s.get('name')}")
    print(f"  目的：{s.get('purpose') or '（なし）'}")
    print(f"  作成日：{s.get('created')}")
    print("  質問：")
    for i, q in enumerate(s.get("questions", []), 1):
        print(f"    質問{i}：{q}")
    ans = answers_of(data, s["id"])
    if not ans:
        print("  答えた相手：まだありません")
    else:
        print(f"  答えた相手（{len(ans)}件）：")
        for a in ans:
            cat = f"［{a['category']}］" if a.get("category") else ""
            print(f"    - {a.get('id')} {a.get('respondent')}{cat}（{a.get('asked')}）")
    return 0


def cmd_ask(args):
    if not check_text("相手", args.respondent):
        return 1
    if args.category and not check_text("分類", args.category):
        return 1
    data = load_data()
    s = find_survey(data, args.survey_id)
    if s is None:
        print(f"エラー：{args.survey_id} という番号のアンケートは、登録されていません。")
        return 1
    questions = s.get("questions", [])
    answers = args.answer or []
    if len(answers) != len(questions):
        print(f"エラー：答えの数が、質問の数（{len(questions)}件）と合いません（答えは{len(answers)}件でした）。")
        print("--answer は、質問と同じ数だけ、質問の順番どおりに渡してください。")
        return 1
    record = {
        "id": next_answer_id(data["answers"]),
        "survey_id": s["id"],
        "respondent": args.respondent,
        "category": args.category or "",
        "asked": date.today().isoformat(),
        "recorded": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "answers": list(answers),
    }
    data["answers"].append(record)
    save_data(data)
    save_answer_copy(record)
    print(f"記録しました：{record['id']} {record['respondent']} の答え（{s['id']} {s['name']}）")
    for i, (q, a) in enumerate(zip(questions, answers), 1):
        print(f"  質問{i}：{q}")
        print(f"  答え{i}：{a}")
    print("答えは、相手の発言のまま記録しました。事実かどうかは、別に裏取りが要ります。")
    return 0


def cmd_answers(args):
    data = load_data()
    s = find_survey(data, args.survey_id)
    if s is None:
        print(f"エラー：{args.survey_id} という番号のアンケートは、登録されていません。")
        return 1
    questions = s.get("questions", [])
    ans = answers_of(data, s["id"])
    print(f"{s['id']} {s['name']} の答え（{len(ans)}件）")
    if not ans:
        print("答えは、まだ記録されていません。ask で記録してください。")
        return 0
    for a in ans:
        cat = f"［{a['category']}］" if a.get("category") else ""
        print(f"■ {a.get('id')} {a.get('respondent')}{cat}（聞いた日：{a.get('asked')}）")
        for i, (q, t) in enumerate(zip(questions, a.get("answers", [])), 1):
            print(f"  質問{i}：{q}")
            print(f"  答え：{t}")
    return 0


def tally_lines(s, ans):
    """質問ごとに、答えの文をそのまま並べ、件数を数えた表示を作る。"""
    questions = s.get("questions", [])
    lines = []
    for i, q in enumerate(questions):
        got = [(a.get("respondent", ""), a.get("answers", [])) for a in ans]
        texts = [(who, texts[i]) for who, texts in got if i < len(texts)]
        lines.append(f"質問{i + 1}：{q}")
        lines.append(f"  答えの件数：{len(texts)}件")
        for who, t in texts:
            lines.append(f"  - {who}：{t}")
    return lines


def cmd_tally(args):
    data = load_data()
    s = find_survey(data, args.survey_id)
    if s is None:
        print(f"エラー：{args.survey_id} という番号のアンケートは、登録されていません。")
        return 1
    ans = answers_of(data, s["id"])
    people = sorted({a.get("respondent", "") for a in ans})
    print(f"{s['id']} {s['name']} の集計")
    print(f"答えの記録：{len(ans)}件／答えた相手：{len(people)}")
    if not ans:
        print("答えは、まだ記録されていません。ask で記録してください。")
        return 0
    for line in tally_lines(s, ans):
        print(line)
    print("答えは相手の発言のまま並べています。内容の真偽は、ここでは判断しません。")
    return 0


def report_text(data, surveys, today, now):
    lines = []
    lines.append(f"# アンケート報告書（{today.isoformat()}）")
    lines.append("")
    lines.append("アンケート係が、登録したアンケートと、集めた答えをまとめた報告書です。")
    lines.append("答えは相手の申告・発言のまま書きます。事実かどうかの判断はしません（裏取りは別の仕事です）。")
    lines.append("聞いた相手の中での結果であり、世の中全体の調査ではありません。")
    lines.append("")
    lines.append("## まとめ")
    lines.append("")
    lines.append(f"- アンケート：{len(surveys)}件")
    total_ans = sum(len(answers_of(data, s['id'])) for s in surveys)
    lines.append(f"- 答えの記録：{total_ans}件")
    lines.append(f"- 報告書を作った時刻：{now}")
    lines.append("")
    for s in surveys:
        ans = answers_of(data, s["id"])
        people = sorted({a.get("respondent", "") for a in ans})
        lines.append(f"## {s['id']} {s['name']}")
        lines.append("")
        lines.append(f"- 目的：{s.get('purpose') or '（なし）'}")
        lines.append(f"- 作成日：{s.get('created')}")
        lines.append(f"- 質問：{len(s.get('questions', []))}件")
        lines.append(f"- 答えの記録：{len(ans)}件（答えた相手：{len(people)}）")
        lines.append("")
        lines.append("### 集計（質問ごと）")
        lines.append("")
        if not ans:
            lines.append("答えは、まだ記録されていません。")
            lines.append("")
        else:
            for line in tally_lines(s, ans):
                lines.append(line)
            lines.append("")
        lines.append("### 答え（相手ごと）")
        lines.append("")
        if not ans:
            lines.append("答えは、まだ記録されていません。")
            lines.append("")
        for a in ans:
            cat = f"［{a['category']}］" if a.get("category") else ""
            lines.append(f"#### {a.get('id')} {a.get('respondent')}{cat}（聞いた日：{a.get('asked')}）")
            lines.append("")
            for i, (q, t) in enumerate(zip(s.get("questions", []), a.get("answers", [])), 1):
                lines.append(f"- 質問{i}：{q}")
                lines.append(f"  答え：{t}")
            lines.append("")
    lines.append("---")
    lines.append("アンケート係（survey-tool）による自動生成。答えは相手の発言のままです。AIの答えは、その時のそのAIの状態によります。")
    return "\n".join(lines) + "\n"


def cmd_report(args):
    data = load_data()
    if args.survey_id:
        s = find_survey(data, args.survey_id)
        if s is None:
            print(f"エラー：{args.survey_id} という番号のアンケートは、登録されていません。")
            return 1
        surveys = [s]
        suffix = "-" + s["id"]
    else:
        surveys = data["surveys"]
        suffix = ""
    today = date.today()
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    text = report_text(data, surveys, today, now)
    reports_dir = os.path.join(data_dir(), "reports")
    os.makedirs(reports_dir, exist_ok=True)
    path = os.path.join(reports_dir, f"アンケート報告書-{today.isoformat()}{suffix}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print("報告書を作りました：" + path)
    print()
    print(text)
    return 0


def main(argv=None):
    global DATA_PATH
    p = argparse.ArgumentParser(description="アンケート係：質問の組と答えを記録し、質問ごとに集計する（個人データは扱いません）")
    p.add_argument("--data", default=DEFAULT_DATA, help="台帳ファイルの場所（既定：surveys.json）")
    sub = p.add_subparsers(dest="cmd")

    pn = sub.add_parser("new", help="アンケートを作る（名前と質問を登録）")
    pn.add_argument("--name", required=True, help="アンケートの名前")
    pn.add_argument("--question", action="append", required=True, help="質問（複数可。繰り返して書く）")
    pn.add_argument("--purpose", default="", help="目的（任意）")
    pn.set_defaults(func=cmd_new)

    pl = sub.add_parser("list", help="アンケートの一覧")
    pl.set_defaults(func=cmd_list)

    psh = sub.add_parser("show", help="1件の詳しい表示")
    psh.add_argument("survey_id", help="アンケートの番号（Q-0001 など）")
    psh.set_defaults(func=cmd_show)

    pa = sub.add_parser("ask", help="相手1つの答えを記録する（答えは、そのままの文で渡す）")
    pa.add_argument("survey_id", help="アンケートの番号（Q-0001 など）")
    pa.add_argument("--respondent", required=True, help="聞いた相手の名前（個人の連絡先は書かない）")
    pa.add_argument("--answer", action="append", required=True, help="答え（質問と同じ数だけ、順番どおりに繰り返して書く）")
    pa.add_argument("--category", default="", help="相手の分類（任意。例：AI、読者）")
    pa.set_defaults(func=cmd_ask)

    pans = sub.add_parser("answers", help="1つのアンケートの答えを、相手ごとに表示する")
    pans.add_argument("survey_id", help="アンケートの番号（Q-0001 など）")
    pans.set_defaults(func=cmd_answers)

    pt = sub.add_parser("tally", help="質問ごとに答えを並べ、件数を数える")
    pt.add_argument("survey_id", help="アンケートの番号（Q-0001 など）")
    pt.set_defaults(func=cmd_tally)

    pr = sub.add_parser("report", help="アンケート報告書を reports/ へ書き出す")
    pr.add_argument("survey_id", nargs="?", default=None, help="アンケートの番号（任意。無ければ全件）")
    pr.set_defaults(func=cmd_report)

    args = p.parse_args(argv)
    DATA_PATH = args.data
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
