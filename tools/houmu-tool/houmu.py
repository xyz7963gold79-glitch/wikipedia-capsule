#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""houmu.py — 法務資料係（契約と文書の台帳）

契約の名前・相手・結んだ日・期限・文書の置き場所を台帳に残し、
近い期限を拾い、文書の所在を1枚にまとめる係です。
AIエージェントや小さな事業の経営者が、「どの契約が・いつまでで・
文書がどこにあるか」を見落とさないための道具です。

【他の係との区別】
- 期限係：期限日と周期そのものの台帳（鍵・提出期限など何でも）
- 法務資料係（この道具）：契約に絞った台帳。相手・結んだ日・
  文書の置き場所までを、契約1件ごとに持つ

【正直な線引き ― 強く明記します】
- 契約の解釈・有利不利の判断・法務の助言は、一切しません。
  それは弁護士の仕事です。この道具は、台帳（名前・相手・日付・
  置き場所）と、期限の拾い出しと、所在の記録だけを行います。
- 文書の中身は読みません。記録するのは「置き場所」だけです。
- 期限は、登録された日付から暦どおりに数えるだけです。
  契約上の正確な期限（起算日・営業日換算・特約など）を
  保証するものではありません。正確な期限は、契約書そのものと
  専門家の確認で確かめてください。
- 知らせる機能（通知）はありません。
  この道具を動かした時に表示するだけです。
- 登録していない契約は、出てきません。この道具に書いた分だけです。

【設計の鉄則：個人データは扱いません】
記録する項目は、次のものだけです。
  id        契約の番号（H-0001 のように自動で付ける）
  name      契約の名前
  partner   相手（会社名・サービス名・役割名で書く）
  signed    結んだ日（YYYY-MM-DD、任意）
  due       期限（YYYY-MM-DD、任意）
  cycle     周期（なし／毎日／毎週／毎月／毎年。更新型の契約用）
  warn_days 警告日数（何日前から「近い」と出すか）
  location  文書の置き場所（フォルダやファイルの場所）
  category  分類（任意）
  memo      メモ（任意）
  created   作成日（YYYY-MM-DD）

個人の住所・メールアドレス・電話番号などの項目は作りません。
名前・相手・分類・メモに、メールアドレスや電話番号らしい文字列が
入っていたら、登録を止めます。相手は、会社名や役割名で書いてください。

使い方：
  python3 houmu.py add --name 名前 --partner 相手 [--signed 結んだ日]
      [--due 期限] [--cycle 周期] [--warn-days 日数]
      [--location 置き場所] [--category 分類] [--memo メモ]
  python3 houmu.py list
  python3 houmu.py show H-0001
  python3 houmu.py due
  python3 houmu.py index
  python3 houmu.py report

台帳ファイルは、このスクリプトと同じ場所の contracts.json です。
初回に自動で作ります。--data で別のファイルを指定できます（試験用）。
--today で基準日を指定できます（試験用。既定は今日）。
"""
import argparse
import calendar
import json
import os
import re
import sys
from datetime import date, timedelta

# アンドロイド対応：標準出力の文字コードが UTF-8 でない環境でも、
# 日本語の表示で落ちないようにする（UTF-8 の環境では何もしない）。
for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DATA = os.path.join(BASE, "contracts.json")
DATA_PATH = DEFAULT_DATA
TODAY_OVERRIDE = None

CYCLES = ["なし", "毎日", "毎週", "毎月", "毎年"]
DEFAULT_WARN_DAYS = 30

# 個人データらしい文字列の目安
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_CANDIDATE_RE = re.compile(r"\+?\d[\d\s-]{8,}\d")


def today():
    return TODAY_OVERRIDE or date.today()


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
    """名前・相手・分類・メモに個人データらしい文字列があれば止める。"""
    if text and (EMAIL_RE.search(text) or looks_like_phone(text)):
        print(f"エラー：{label}に、メールアドレスや電話番号らしい文字列が含まれています。")
        print("この台帳では個人データを記録しません。相手は、会社名や役割名で書いてください。")
        return False
    return True


def empty_data():
    return {"name": "契約と文書の台帳（法務資料係）", "version": "0.1.0", "contracts": []}


def load_contracts():
    """台帳を読む。無ければ、空の台帳を自動で作る。"""
    if not os.path.exists(DATA_PATH):
        data = empty_data()
        save_contracts(data["contracts"])
        return []
    with open(DATA_PATH, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return data
    return data.get("contracts", [])


def save_contracts(contracts):
    data = empty_data()
    data["contracts"] = contracts
    data["updated"] = today().isoformat()
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def next_id(contracts):
    n = 0
    for item in contracts:
        m = re.match(r"H-(\d+)$", str(item.get("id", "")))
        if m:
            n = max(n, int(m.group(1)))
    return f"H-{n + 1:04d}"


def find_item(contracts, item_id):
    for item in contracts:
        if item.get("id") == item_id:
            return item
    return None


# ---------- 日付の計算 ----------

def advance_one(d, cycle):
    """日付を、周期で1回分だけ進める。"""
    if cycle == "毎日":
        return d + timedelta(days=1)
    if cycle == "毎週":
        return d + timedelta(days=7)
    if cycle == "毎月":
        year = d.year + (1 if d.month == 12 else 0)
        month = 1 if d.month == 12 else d.month + 1
        last = calendar.monthrange(year, month)[1]
        return date(year, month, min(d.day, last))
    if cycle == "毎年":
        try:
            return d.replace(year=d.year + 1)
        except ValueError:
            # 2月29日は、翌年は2月28日に丸める
            return d.replace(year=d.year + 1, day=28)
    return d


def effective_due(item, current):
    """表示に使う期限日。周期つきは、過ぎていたら直近の到来日まで進める。
    台帳の日付そのものは書き換えない（表示だけの計算）。"""
    if not item.get("due"):
        return None
    d = date.fromisoformat(item["due"])
    cycle = item.get("cycle", "なし")
    if cycle == "なし":
        return d
    while d < current:
        d = advance_one(d, cycle)
    return d


# ---------- 表示 ----------

def days_rest(item, current):
    eff = effective_due(item, current)
    if eff is None:
        return None
    return (eff - current).days


def rest_text(item, current):
    rest = days_rest(item, current)
    if rest is None:
        return "期限の登録なし"
    if rest < 0:
        return f"{-rest}日超過"
    if rest == 0:
        return "今日が期限"
    return f"あと{rest}日"


def mark_text(item, current):
    """状態の印。超過／近い／（印なし）。"""
    rest = days_rest(item, current)
    if rest is None:
        return ""
    if rest < 0:
        return "超過"
    if rest <= int(item.get("warn_days", DEFAULT_WARN_DAYS)):
        return "近い"
    return ""


def fmt_item(item, current):
    eff = effective_due(item, current)
    cycle = item.get("cycle", "なし")
    cycle_text = "単発" if cycle == "なし" else f"周期：{cycle}"
    mark = mark_text(item, current)
    mark_part = f"｜【{mark}】" if mark else ""
    if eff is None:
        due_part = "期限なし"
    else:
        due_part = f"期限 {eff.isoformat()}（{rest_text(item, current)}）"
    line = (f"{item.get('id', '')}｜{item.get('name', '')}"
            f"｜相手：{item.get('partner', '')}"
            f"｜{due_part}｜{cycle_text}{mark_part}")
    if item.get("category"):
        line += f"｜分類：{item['category']}"
    return line


# ---------- 命令 ----------

def cmd_add(args):
    if not args.name.strip():
        print("エラー：名前が空です。")
        return 1
    if not args.partner.strip():
        print("エラー：相手が空です。相手は、会社名や役割名で書いてください。")
        return 1
    if args.signed and parse_day(args.signed, "結んだ日") is None:
        return 1
    if args.due and parse_day(args.due, "期限") is None:
        return 1
    if args.cycle not in CYCLES:
        print(f"エラー：周期は {'／'.join(CYCLES)} のどれかで書いてください（受け取った値：{args.cycle}）。")
        return 1
    if args.cycle != "なし" and not args.due:
        print("エラー：周期を使う時は、期限（最初の到来日）も書いてください。")
        return 1
    if args.warn_days < 0:
        print("エラー：警告日数は、0以上の数で書いてください。")
        return 1
    for label, text in (("名前", args.name), ("相手", args.partner),
                        ("分類", args.category or ""), ("メモ", args.memo or "")):
        if not check_text(label, text):
            return 1
    contracts = load_contracts()
    item = {
        "id": next_id(contracts),
        "name": args.name.strip(),
        "partner": args.partner.strip(),
        "signed": args.signed or "",
        "due": args.due or "",
        "cycle": args.cycle,
        "warn_days": args.warn_days,
        "location": (args.location or "").strip(),
        "category": (args.category or "").strip(),
        "memo": (args.memo or "").strip(),
        "created": today().isoformat(),
    }
    contracts.append(item)
    save_contracts(contracts)
    due_text = item["due"] if item["due"] else "なし"
    cycle_text = "単発" if args.cycle == "なし" else f"周期：{args.cycle}"
    print(f"登録しました：{item['id']}／{item['name']}／相手：{item['partner']}／期限 {due_text}／{cycle_text}")
    return 0


def cmd_list(args):
    contracts = load_contracts()
    if not contracts:
        print("契約の記録は、まだありません。")
        return 0
    current = today()
    ordered = sorted(contracts, key=lambda c: c.get("id", ""))
    for item in ordered:
        print(fmt_item(item, current))
    print(f"合計：{len(contracts)}件")
    return 0


def cmd_show(args):
    contracts = load_contracts()
    item = find_item(contracts, args.item_id)
    if item is None:
        print(f"エラー：契約 {args.item_id} が台帳にありません。")
        return 1
    current = today()
    print(f"番号：{item.get('id', '')}")
    print(f"名前：{item.get('name', '')}")
    print(f"相手：{item.get('partner', '')}")
    print(f"結んだ日：{item.get('signed', '') or '（記録なし）'}")
    eff = effective_due(item, current)
    if eff is None:
        print("期限：（登録なし）")
    elif item.get("cycle", "なし") == "なし":
        print(f"期限：{eff.isoformat()}（{rest_text(item, current)}）")
    else:
        print(f"期限：{item.get('due', '')}（周期：{item['cycle']}／直近の到来日 {eff.isoformat()}・{rest_text(item, current)}）")
    print(f"警告日数：{item.get('warn_days', DEFAULT_WARN_DAYS)}日前から「近い」と出す")
    print(f"文書の置き場所：{item.get('location', '') or '（記録なし）'}")
    print(f"分類：{item.get('category', '') or '（なし）'}")
    if item.get("memo"):
        print(f"メモ：{item['memo']}")
    print(f"作成日：{item.get('created', '')}")
    mark = mark_text(item, current)
    if mark:
        print(f"印：【{mark}】")
    return 0


def cmd_due(args):
    contracts = load_contracts()
    current = today()
    picked = []
    for item in contracts:
        rest = days_rest(item, current)
        if rest is None:
            continue
        if rest < 0 or rest <= int(item.get("warn_days", DEFAULT_WARN_DAYS)):
            picked.append(item)
    if not picked:
        print(f"近い期限・過ぎた期限は、ありません（基準日 {current.isoformat()}）。")
        return 0
    picked.sort(key=lambda c: (effective_due(c, current), c.get("id", "")))
    print(f"近い期限・過ぎた期限（基準日 {current.isoformat()}）｜{len(picked)}件")
    for item in picked:
        print(fmt_item(item, current))
    return 0


def cmd_index(args):
    contracts = load_contracts()
    if not contracts:
        print("契約の記録は、まだありません。")
        return 0
    ordered = sorted(contracts, key=lambda c: c.get("id", ""))
    print("文書の所在の一覧")
    for item in ordered:
        location = item.get("location", "") or "（置き場所の記録なし）"
        print(f"{item.get('id', '')}｜{item.get('name', '')}｜{location}")
    print(f"合計：{len(contracts)}件")
    return 0


def cmd_report(args):
    contracts = load_contracts()
    current = today()
    ordered = sorted(contracts, key=lambda c: c.get("id", ""))
    near = []
    for item in contracts:
        rest = days_rest(item, current)
        if rest is not None and (rest < 0 or rest <= int(item.get("warn_days", DEFAULT_WARN_DAYS))):
            near.append(item)
    near.sort(key=lambda c: (effective_due(c, current), c.get("id", "")))
    lines = []
    lines.append(f"# 法務資料係 報告書（{current.isoformat()}）")
    lines.append("")
    lines.append(f"- 契約の記録：{len(contracts)}件")
    lines.append(f"- 近い・過ぎた期限：{len(near)}件")
    lines.append("")
    lines.append("## 近い期限・過ぎた期限")
    lines.append("")
    if near:
        for item in near:
            lines.append("- " + fmt_item(item, current))
    else:
        lines.append("- （近い・過ぎた期限はありません）")
    lines.append("")
    lines.append("## 契約の一覧")
    lines.append("")
    if ordered:
        for item in ordered:
            lines.append("- " + fmt_item(item, current))
    else:
        lines.append("- （契約の記録はありません）")
    lines.append("")
    lines.append("## 文書の所在")
    lines.append("")
    if ordered:
        for item in ordered:
            location = item.get("location", "") or "（置き場所の記録なし）"
            lines.append(f"- {item.get('id', '')}｜{item.get('name', '')}｜{location}")
    else:
        lines.append("- （契約の記録はありません）")
    lines.append("")
    lines.append("※この報告書は、法務資料係を動かした時点の台帳の写しです。通知はされません。")
    lines.append("※期限は、登録された日付から暦どおりに数えた目安です。契約上の正確な期限は、契約書そのもので確かめてください。")
    lines.append("※この道具は、契約の解釈や法務の助言はしません。")
    report_dir = os.path.join(BASE, "reports")
    os.makedirs(report_dir, exist_ok=True)
    path = os.path.join(report_dir, f"法務資料係・報告書-{current.isoformat()}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"報告書を書き出しました：{path}")
    return 0


def main():
    global DATA_PATH, TODAY_OVERRIDE
    p = argparse.ArgumentParser(description="法務資料係：契約と文書の台帳。期限を拾い、文書の所在をまとめる（解釈・助言はしません。個人データは扱いません）")
    p.add_argument("--data", default=DEFAULT_DATA, help="台帳ファイルの場所（既定：contracts.json）")
    p.add_argument("--today", default="", help="基準日 YYYY-MM-DD（試験用。既定：今日）")
    sub = p.add_subparsers(dest="cmd")

    pa = sub.add_parser("add", help="契約を登録する")
    pa.add_argument("--name", required=True, help="契約の名前")
    pa.add_argument("--partner", required=True, help="相手（会社名・サービス名・役割名）")
    pa.add_argument("--signed", default="", help="結んだ日 YYYY-MM-DD（任意）")
    pa.add_argument("--due", default="", help="期限 YYYY-MM-DD（任意）")
    pa.add_argument("--cycle", default="なし", help="周期（なし／毎日／毎週／毎月／毎年。既定：なし）")
    pa.add_argument("--warn-days", type=int, default=DEFAULT_WARN_DAYS, help="警告日数（何日前から「近い」と出すか。既定：30）")
    pa.add_argument("--location", default="", help="文書の置き場所（任意）")
    pa.add_argument("--category", default="", help="分類（任意）")
    pa.add_argument("--memo", default="", help="メモ（任意）")
    pa.set_defaults(func=cmd_add)

    pl = sub.add_parser("list", help="全契約の一覧")
    pl.set_defaults(func=cmd_list)

    psh = sub.add_parser("show", help="1件の詳細")
    psh.add_argument("item_id", help="契約の番号（H-0001 など）")
    psh.set_defaults(func=cmd_show)

    pd = sub.add_parser("due", help="近い期限と過ぎた期限の一覧")
    pd.set_defaults(func=cmd_due)

    pi = sub.add_parser("index", help="文書の所在の一覧（名前と置き場所）")
    pi.set_defaults(func=cmd_index)

    pr = sub.add_parser("report", help="報告書を reports/ へ書き出す")
    pr.set_defaults(func=cmd_report)

    args = p.parse_args()
    DATA_PATH = args.data
    if args.today:
        parsed = parse_day(args.today, "基準日")
        if parsed is None:
            return 1
        TODAY_OVERRIDE = parsed
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
