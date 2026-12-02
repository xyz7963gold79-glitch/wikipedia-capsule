#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""deadline.py — 期限係（期限日と周期の台帳）

期限日と周期（毎週・毎月・毎年など）を台帳に持ち、「あと何日か」を
近い順に表示する係です。AIエージェントが、鍵の期限・契約のリセット・
提出期限などを見落とさないための道具です。

【他の係との区別】
- 進行係：日々の仕事（期限と手順）のペースメーカー
- 目標係：大きな目標（目的と節目）の見張り
- 期限係（この道具）：期限日と周期そのものの台帳。単発の期限と、
  繰り返す周期を、同じ台帳で持つ

【正直な線引き】
- 知らせる機能（通知）はありません。
  この道具を動かした時に表示するだけです。
- 登録していない期限は、出てきません。この道具に書いた分だけです。
- 周期の計算は、暦どおりの単純計算です。
  祝日・営業日は考えません。
- 期限を守るのは人やAIです。
  この道具は、見落としを減らす手伝いだけをします。

【設計の鉄則：個人データは扱いません】
記録する項目は、次のものだけです。
  id             期限の番号（K-0001 のように自動で付ける）
  name           名前
  due            期限日（YYYY-MM-DD）
  cycle          周期（なし／毎日／毎週／毎月／毎年）
  warn_days      警告日数（何日前から「近い」と出すか）
  category       分類（任意）
  created        作成日（YYYY-MM-DD）
  status         状態（有効／完了）
  completed_date 完了日（YYYY-MM-DD、単発の期限を完了にした時）
  last_done      最後に done した日（YYYY-MM-DD、周期つきの時）

個人名・住所・メールアドレス・電話番号などの項目は作りません。
名前・分類に、メールアドレスや電話番号らしい文字列が入っていたら、
登録を止めます。

使い方：
  python3 deadline.py add --name 名前 --due 期限日 [--cycle 周期] [--warn-days 日数] [--category 分類]
  python3 deadline.py due
  python3 deadline.py list
  python3 deadline.py show K-0001
  python3 deadline.py done K-0001
  python3 deadline.py report

台帳ファイルは、このスクリプトと同じ場所の deadlines.json です。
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
DEFAULT_DATA = os.path.join(BASE, "deadlines.json")
DATA_PATH = DEFAULT_DATA
TODAY_OVERRIDE = None

CYCLES = ["なし", "毎日", "毎週", "毎月", "毎年"]
STATUSES = ["有効", "完了"]
DEFAULT_WARN_DAYS = 7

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
    """名前・分類に個人データらしい文字列があれば止める。"""
    if text and (EMAIL_RE.search(text) or looks_like_phone(text)):
        print(f"エラー：{label}に、メールアドレスや電話番号らしい文字列が含まれています。")
        print("この台帳では個人データを記録しません。名前は、文章で書いてください。")
        return False
    return True


def empty_data():
    return {"name": "期限の台帳（期限係）", "version": "0.1.0", "deadlines": []}


def load_deadlines():
    """台帳を読む。無ければ、空の台帳を自動で作る。"""
    if not os.path.exists(DATA_PATH):
        data = empty_data()
        save_deadlines(data["deadlines"])
        return []
    with open(DATA_PATH, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return data
    return data.get("deadlines", [])


def save_deadlines(deadlines):
    data = empty_data()
    data["deadlines"] = deadlines
    data["updated"] = today().isoformat()
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def next_id(deadlines):
    n = 0
    for item in deadlines:
        m = re.match(r"K-(\d+)$", str(item.get("id", "")))
        if m:
            n = max(n, int(m.group(1)))
    return f"K-{n + 1:04d}"


def find_item(deadlines, item_id):
    for item in deadlines:
        if item.get("id") == item_id:
            return item
    return None


# ---------- 周期の計算 ----------

def advance_one(d, cycle):
    """期限日を、周期で1回分だけ進める。"""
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


def next_due(due_day, cycle, current):
    """done の時の次回の期限日。最低1回は進め、今日より後になるまで進める。"""
    nxt = advance_one(due_day, cycle)
    while nxt <= current:
        nxt = advance_one(nxt, cycle)
    return nxt


# ---------- 表示 ----------

def days_rest(item, current):
    return (date.fromisoformat(item["due"]) - current).days


def rest_text(item, current):
    rest = days_rest(item, current)
    if rest < 0:
        return f"{-rest}日超過"
    if rest == 0:
        return "今日が期限"
    return f"あと{rest}日"


def mark_text(item, current):
    """状態の印。超過／近い／（印なし）。"""
    if item.get("status") == "完了":
        return "完了"
    rest = days_rest(item, current)
    if rest < 0:
        return "超過"
    if rest <= int(item.get("warn_days", DEFAULT_WARN_DAYS)):
        return "近い"
    return ""


def fmt_item(item, current):
    cycle = item.get("cycle", "なし")
    cycle_text = "単発" if cycle == "なし" else f"周期：{cycle}"
    mark = mark_text(item, current)
    mark_part = f"｜【{mark}】" if mark else ""
    line = (f"{item.get('id', '')}｜{item.get('name', '')}"
            f"｜期限 {item.get('due', '')}（{rest_text(item, current)}）"
            f"｜{cycle_text}｜状態：{item.get('status', '')}{mark_part}")
    if item.get("category"):
        line += f"｜分類：{item['category']}"
    return line


# ---------- 命令 ----------

def cmd_add(args):
    if not args.name.strip():
        print("エラー：名前が空です。")
        return 1
    if parse_day(args.due, "期限日") is None:
        return 1
    if args.cycle not in CYCLES:
        print(f"エラー：周期は {'／'.join(CYCLES)} のどれかで書いてください（受け取った値：{args.cycle}）。")
        return 1
    if args.warn_days < 0:
        print("エラー：警告日数は、0以上の数で書いてください。")
        return 1
    for label, text in (("名前", args.name), ("分類", args.category or "")):
        if not check_text(label, text):
            return 1
    deadlines = load_deadlines()
    item = {
        "id": next_id(deadlines),
        "name": args.name.strip(),
        "due": args.due,
        "cycle": args.cycle,
        "warn_days": args.warn_days,
        "category": (args.category or "").strip(),
        "created": today().isoformat(),
        "status": "有効",
        "completed_date": "",
        "last_done": "",
    }
    deadlines.append(item)
    save_deadlines(deadlines)
    cycle_text = "単発" if args.cycle == "なし" else f"周期：{args.cycle}"
    print(f"登録しました：{item['id']}／{item['name']}／期限 {item['due']}／{cycle_text}／警告 {item['warn_days']}日前から")
    return 0


def cmd_due(args):
    deadlines = load_deadlines()
    current = today()
    active = [d for d in deadlines if d.get("status") == "有効"]
    if not active:
        print("有効な期限は、まだありません。")
        return 0
    active.sort(key=lambda d: (d.get("due", ""), d.get("id", "")))
    print(f"期限の一覧（近い順）｜基準日 {current.isoformat()}｜{len(active)}件")
    for item in active:
        print(fmt_item(item, current))
    return 0


def cmd_list(args):
    deadlines = load_deadlines()
    if not deadlines:
        print("期限の記録は、まだありません。")
        return 0
    current = today()
    ordered = sorted(deadlines, key=lambda d: (d.get("due", ""), d.get("id", "")))
    for item in ordered:
        print(fmt_item(item, current))
    print(f"合計：{len(deadlines)}件")
    return 0


def cmd_show(args):
    deadlines = load_deadlines()
    item = find_item(deadlines, args.item_id)
    if item is None:
        print(f"エラー：期限 {args.item_id} が台帳にありません。")
        return 1
    current = today()
    print(f"番号：{item.get('id', '')}")
    print(f"名前：{item.get('name', '')}")
    print(f"期限日：{item.get('due', '')}（{rest_text(item, current)}）")
    cycle = item.get("cycle", "なし")
    print(f"周期：{'単発（なし）' if cycle == 'なし' else cycle}")
    print(f"警告日数：{item.get('warn_days', DEFAULT_WARN_DAYS)}日前から「近い」と出す")
    print(f"分類：{item.get('category', '') or '（なし）'}")
    print(f"作成日：{item.get('created', '')}")
    print(f"状態：{item.get('status', '')}")
    if item.get("completed_date"):
        print(f"完了日：{item['completed_date']}")
    if item.get("last_done"):
        print(f"最後に done した日：{item['last_done']}")
    mark = mark_text(item, current)
    if mark:
        print(f"印：【{mark}】")
    return 0


def cmd_done(args):
    deadlines = load_deadlines()
    item = find_item(deadlines, args.item_id)
    if item is None:
        print(f"エラー：期限 {args.item_id} が台帳にありません。")
        return 1
    if item.get("status") == "完了":
        print(f"エラー：{item['id']} は、すでに完了になっています。")
        return 1
    current = today()
    cycle = item.get("cycle", "なし")
    if cycle == "なし":
        item["status"] = "完了"
        item["completed_date"] = current.isoformat()
        save_deadlines(deadlines)
        print(f"完了にしました：{item['id']}／{item['name']}（完了日 {item['completed_date']}）")
        return 0
    old_due = item["due"]
    nxt = next_due(date.fromisoformat(old_due), cycle, current)
    item["due"] = nxt.isoformat()
    item["last_done"] = current.isoformat()
    save_deadlines(deadlines)
    print(f"次回へ進めました：{item['id']}／{item['name']}／期限 {old_due} → {item['due']}（周期：{cycle}）")
    return 0


def cmd_report(args):
    deadlines = load_deadlines()
    current = today()
    active = [d for d in deadlines if d.get("status") == "有効"]
    active.sort(key=lambda d: (d.get("due", ""), d.get("id", "")))
    done_items = [d for d in deadlines if d.get("status") == "完了"]
    near = [d for d in active if mark_text(d, current) in ("近い", "超過")]
    lines = []
    lines.append(f"# 期限係 報告書（{current.isoformat()}）")
    lines.append("")
    lines.append(f"- 有効な期限：{len(active)}件")
    lines.append(f"- 完了した期限：{len(done_items)}件")
    lines.append(f"- 近い・超過の期限：{len(near)}件")
    lines.append("")
    lines.append("## 期限の一覧（近い順）")
    lines.append("")
    if active:
        for item in active:
            lines.append("- " + fmt_item(item, current))
    else:
        lines.append("- （有効な期限はありません）")
    lines.append("")
    lines.append("## 完了した期限")
    lines.append("")
    if done_items:
        for item in sorted(done_items, key=lambda d: d.get("id", "")):
            lines.append(f"- {item.get('id', '')}｜{item.get('name', '')}｜期限 {item.get('due', '')}｜完了日 {item.get('completed_date', '')}")
    else:
        lines.append("- （完了した期限はありません）")
    lines.append("")
    lines.append("※この報告書は、期限係を動かした時点の台帳の写しです。通知はされません。")
    report_dir = os.path.join(BASE, "reports")
    os.makedirs(report_dir, exist_ok=True)
    path = os.path.join(report_dir, f"期限係・報告書-{current.isoformat()}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"報告書を書き出しました：{path}")
    return 0


def main():
    global DATA_PATH, TODAY_OVERRIDE
    p = argparse.ArgumentParser(description="期限係：期限日と周期の台帳。あと何日かを近い順に表示する（個人データは扱いません）")
    p.add_argument("--data", default=DEFAULT_DATA, help="台帳ファイルの場所（既定：deadlines.json）")
    p.add_argument("--today", default="", help="基準日 YYYY-MM-DD（試験用。既定：今日）")
    sub = p.add_subparsers(dest="cmd")

    pa = sub.add_parser("add", help="期限を登録する")
    pa.add_argument("--name", required=True, help="名前")
    pa.add_argument("--due", required=True, help="期限日 YYYY-MM-DD")
    pa.add_argument("--cycle", default="なし", help="周期（なし／毎日／毎週／毎月／毎年。既定：なし）")
    pa.add_argument("--warn-days", type=int, default=DEFAULT_WARN_DAYS, help="警告日数（何日前から「近い」と出すか。既定：7）")
    pa.add_argument("--category", default="", help="分類（任意）")
    pa.set_defaults(func=cmd_add)

    pd = sub.add_parser("due", help="期限が近い順の一覧（あと○日／○日超過つき）")
    pd.set_defaults(func=cmd_due)

    pl = sub.add_parser("list", help="全期限の一覧（完了も含む）")
    pl.set_defaults(func=cmd_list)

    psh = sub.add_parser("show", help="1件の詳細")
    psh.add_argument("item_id", help="期限の番号（K-0001 など）")
    psh.set_defaults(func=cmd_show)

    pn = sub.add_parser("done", help="単発は完了に、周期つきは次回の期限へ進める")
    pn.add_argument("item_id", help="期限の番号（K-0001 など）")
    pn.set_defaults(func=cmd_done)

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
