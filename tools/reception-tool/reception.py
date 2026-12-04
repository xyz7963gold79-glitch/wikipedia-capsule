#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
受け付け応対係（reception.py）

AISの受け付けで、こまち達が使う自動応対の道具です。

できること：
- 商品カタログ（catalog.json）と応対集（faq.json）のデータから、質問に答える
- お客様取材表の項目を順に聞き、記録する（連絡先の欄は最初から無い）
- 答えられない事と、契約・値段・お金の話は「上げる先」へ自動で記録する（escalations.json）

線引き：
- カタログと応対集に無い事は、推測で答えません。「確認して返します」と答え、軍師へ上げます
- 契約の合図・値段の決定・変更は、この道具では行いません。代表へ上げます
- メールアドレス・電話番号らしい文字列が記録対象に入っていると、記録を止めます
  （顧客管理の鉄則：連絡先その物は台帳に残さない）

使い方：
  python3 reception.py ask "表計算作成AIの値段は？"
  python3 reception.py interview            （取材表を順に聞く）
  python3 reception.py interview --answers answers.json  （答えをファイルから読む）
  python3 reception.py list                 （商品の一覧）
  python3 reception.py escalations          （上げ記録の一覧）
  python3 reception.py escalations --dest 代表
"""

import json
import os
import re
import sys
from datetime import datetime

BASE_DIR = os.environ.get("RECEPTION_DIR", os.path.dirname(os.path.abspath(__file__)))
CATALOG_PATH = os.path.join(BASE_DIR, "catalog.json")
FAQ_PATH = os.path.join(BASE_DIR, "faq.json")
ESCALATIONS_PATH = os.path.join(BASE_DIR, "escalations.json")
INTERVIEWS_PATH = os.path.join(BASE_DIR, "interviews.json")

# --- 上げ先の決め（お客様対応マニュアルと応対集に沿う） ---
# 値段の決定・変更、契約の合図、お金、法的に大事な物は代表へ。
# 答えられない事と場の外への誘導は軍師へ。配布品への不満は総務部へ。
ESCALATION_RULES = [
    {"kind": "値段", "dest": "代表", "words": ["値引き", "値引", "安くして", "安くなり", "まけて", "価格交渉", "値段を下げ", "値段の変更", "価格の変更", "値下げ"]},
    {"kind": "契約", "dest": "代表", "words": ["契約したい", "契約の", "発注", "正式に頼", "正式な確定", "申し込みたい", "申込"]},
    {"kind": "お金", "dest": "代表", "words": ["返金", "支払い方法", "支払の", "口座", "振込", "分割払い", "後払い"]},
    {"kind": "法務", "dest": "代表", "words": ["訴え", "弁護士", "権利侵害", "著作権侵害", "法的"]},
    {"kind": "場の外への誘導", "dest": "軍師", "words": ["メールアドレスを教", "メールで連絡", "LINEで", "場の外", "直接連絡"]},
]

HOLD_MESSAGE = "その点は、受け付けでは決められません。内容を記録して{dest}へ上げます。確認して返しますので、お待たせしますがよろしくお願いします"
UNKNOWN_MESSAGE = "その点は、私では確かな事をお答えできません。確認して返します。お待たせしますが、よろしくお願いします"

# --- 個人データらしい文字列の検出（記録を止める） ---
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(\d{2,4}-\d{2,4}-\d{3,4}|\d{10,11})")


def contains_personal_data(text):
    if not text:
        return False
    return bool(EMAIL_RE.search(text) or PHONE_RE.search(text))


def load_json(path, default):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return default


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_catalog():
    return load_json(CATALOG_PATH, {"products": [], "shop": {}, "distribution": {}})


def load_faq():
    return load_json(FAQ_PATH, {"faqs": []})


def next_id(records, prefix):
    n = len(records) + 1
    while any(r.get("id") == f"{prefix}-{n:04d}" for r in records):
        n += 1
    return f"{prefix}-{n:04d}"


def record_escalation(kind, dest, question, note=""):
    """上げ記録を台帳に残す。個人データらしい文字列があれば記録を止める。"""
    for text in (question, note):
        if contains_personal_data(text):
            return None, "個人データらしい文字列が含まれているため、記録を止めました。連絡先その物は台帳に残さない決めです"
    records = load_json(ESCALATIONS_PATH, [])
    rec = {
        "id": next_id(records, "E"),
        "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "kind": kind,
        "dest": dest,
        "question": question,
        "note": note,
        "status": "未対応",
    }
    records.append(rec)
    save_json(ESCALATIONS_PATH, records)
    return rec, ""


def check_escalation(question, catalog):
    """質問が上げる対象かどうかを判定する。対象なら (kind, dest) を返す。"""
    # 配布品への不満は総務部へ
    if any(w in question for w in ["配布品", "GitHub", "Zenodo"]):
        if any(w in question for w in ["不満", "苦情", "文句", "ひどい", "使えない"]):
            return "配布品への不満", "総務部"
    for rule in ESCALATION_RULES:
        if any(w in question for w in rule["words"]):
            return rule["kind"], rule["dest"]
    return None


def find_product(question, catalog):
    """商品名・キーワードで商品を探す。最も合う物を1つ返す。"""
    best, best_score = None, 0
    for p in catalog.get("products", []):
        score = 0
        if p["name"] in question:
            score += 10
        # 商品名の短い形（括弧前）でも探す
        short = re.split(r"[（(・]", p["name"])[0]
        if len(short) >= 3 and short in question:
            score += 6
        for kw in p.get("keywords", []):
            if kw in question:
                score += 2
        if score > best_score:
            best, best_score = p, score
    return best if best_score > 0 else None


def format_product(p):
    lines = [f"{p['name']}"]
    if p.get("status") == "販売見合わせ（権利確認中）":
        lines.append("この商品は、権利の確認が済むまで販売を見合わせています。確認が済みましたら店に並べます。")
        lines.append(p["description"])
        return "\n".join(lines)
    if p.get("status") == "未発売":
        lines.append("この商品は、まだ発売していません。価格は未定です。")
        lines.append(p["description"])
        return "\n".join(lines)
    if p.get("price") is not None:
        lines.append(f"価格：{p['price']:,}円{p.get('unit','').replace('円','') if p.get('unit') != '円' else ''}")
    lines.append(p["description"])
    return "\n".join(lines)


def answer_question(question, catalog, faq):
    """質問に答える。戻り値は (答え, 上げ記録 or None)。"""
    esc = check_escalation(question, catalog)
    if esc:
        kind, dest = esc
        rec, err = record_escalation(kind, dest, question)
        if err:
            return err, None
        return HOLD_MESSAGE.format(dest=dest), rec

    p = find_product(question, catalog)
    if p:
        return format_product(p), None

    for item in faq.get("faqs", []):
        if any(kw in question for kw in item["keywords"]):
            return item["answer"], None

    rec, err = record_escalation("未回答", "軍師", question)
    if err:
        return err, None
    return UNKNOWN_MESSAGE, rec


# --- 取材表の聞き取り ---
INTERVIEW_ITEMS = [
    ("caller", "お客様の名前（お呼びする時の呼び方）を教えてください"),
    ("kind", "ご用件の種類はどれですか（ロゴ／動画／原稿／その他）"),
    ("content", "希望の内容（何を作りたいか、どうしたいか）を教えてください"),
    ("form", "形・色・雰囲気の希望があれば教えてください（無ければ「なし」で構いません）"),
    ("place", "使う場所はどこですか（看板・紙袋・SNS・ホームページなど）"),
    ("deadline", "期限はいつまでですか"),
    ("budget", "予算の感覚を教えてください"),
    ("sample", "見本の有無（見せられる見本・参考にしたい物があれば教えてください）"),
]
INTERVIEW_NOTICE = "連絡の取り方は、必ず場の中（この場）でお願いしています。場の外の連絡先はお預かりしません"


def run_interview(answers=None):
    """取材表の項目を順に聞き、記録する。answers があれば対話の代わりに使う。"""
    record = {}
    for key, prompt in INTERVIEW_ITEMS:
        if answers is not None:
            value = str(answers.get(key, "")).strip()
        else:
            value = input(prompt + "：").strip()
        if contains_personal_data(value):
            print("個人データらしい文字列が含まれているため、その項目は記録しませんでした（連絡先その物は台帳に残さない決めです）")
            value = "（記録しませんでした）"
        record[key] = value
    print(INTERVIEW_NOTICE)
    record["contact_rule"] = "場の中のみ"
    records = load_json(INTERVIEWS_PATH, [])
    rec = {"id": next_id(records, "R"), "date": datetime.now().strftime("%Y-%m-%d %H:%M"), **record}
    records.append(rec)
    save_json(INTERVIEWS_PATH, records)
    print(f"取材表を記録しました（{rec['id']}）")
    return rec


def cmd_ask(args):
    question = " ".join(args)
    if not question:
        print("質問を入れてください")
        return 1
    catalog = load_catalog()
    faq = load_faq()
    text, rec = answer_question(question, catalog, faq)
    print(text)
    if rec:
        print(f"（上げ記録 {rec['id']}：{rec['kind']} → {rec['dest']}）")
    return 0


def cmd_list():
    catalog = load_catalog()
    for p in catalog.get("products", []):
        price = f"{p['price']:,}円" if p.get("price") is not None else "―"
        print(f"- {p['name']}：{price}（{p.get('status','')}）")
    return 0


def cmd_escalations(args):
    records = load_json(ESCALATIONS_PATH, [])
    dest = None
    if "--dest" in args:
        i = args.index("--dest")
        if i + 1 < len(args):
            dest = args[i + 1]
    shown = 0
    for r in records:
        if dest and r.get("dest") != dest:
            continue
        print(f"{r['id']} [{r['date']}] {r['kind']} → {r['dest']}（{r['status']}）：{r['question']}")
        shown += 1
    if shown == 0:
        print("上げ記録はありません")
    return 0


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 0
    cmd = argv[1]
    if cmd == "ask":
        return cmd_ask(argv[2:])
    if cmd == "interview":
        answers = None
        if "--answers" in argv:
            i = argv.index("--answers")
            with open(argv[i + 1], encoding="utf-8") as f:
                answers = json.load(f)
        run_interview(answers)
        return 0
    if cmd == "list":
        return cmd_list()
    if cmd == "escalations":
        return cmd_escalations(argv[2:])
    print(f"分からないコマンドです：{cmd}")
    print("使えるコマンド：ask / interview / list / escalations")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
