#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""budget.py — 予算係（使える量の残り見張り）

AIエージェントや小さな組織が使う「予算」——トークン量、金額、
回数など——の総量・使用済み・残りを台帳に持ち、危ない所で
先に知らせる道具です。予算ごとに警告の線（使用率％）を持ち、
使用を記録するたびに、残りと使用率を表示します。

【正直な線引き】
- これは、使用量を自動で測る道具ではありません。
  use で記録した分だけが、使用済みとして数えられます。
  記録し忘れた使用は、台帳には出ません。
- 各AIサービスや支払いの、実際の残量と自動で一致するわけでは
  ありません。あくまで、この台帳に記録した数字の集計です。
- 警告の線は目安です。線を越えたら表示しますが、使い切りを
  防ぐ保証はありません。止めるかどうかは、人とAI達の判断です。
- 知らせる機能（通知）はありません。動かした時に表示するだけです。
- リセット日は表示のためだけのものです。リセット日が来ても、
  使用済みは自動でゼロにはなりません。新しい周期は、新しい
  予算として set してください。

【設計の鉄則：個人データは扱いません】
記録する項目は、次のものだけです。
  id          予算の番号（B-0001 のように自動で付ける）
  name        予算の名前
  total       総量（数値）
  unit        単位（トークン／円／回数など、自由な文字列）
  warn        警告の線（使用率％の並び。既定は 70 と 90）
  reset_date  リセット日（YYYY-MM-DD、任意）
  created     作成日（YYYY-MM-DD）
  memo        分類メモ
  history     使用の記録（各記録に date／amount／memo）

個人名・住所・メールアドレス・電話番号などの項目は作りません。
名前・分類メモ・使用メモに、メールアドレスや電話番号らしい
文字列が入っていたら、登録を止めます。

使い方：
  python3 budget.py set --name 名前 --total 総量 --unit 単位 [--warn "70,90"] [--reset リセット日] [--memo 分類メモ]
  python3 budget.py use B-0001 --amount 量 [--memo 使用メモ] [--date 日付]
  python3 budget.py status
  python3 budget.py show B-0001
  python3 budget.py report

台帳ファイルは、このスクリプトと同じ場所の budget.json です。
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
DEFAULT_DATA = os.path.join(BASE, "budget.json")
DATA_PATH = DEFAULT_DATA

DEFAULT_WARN = [70, 90]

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
    """名前・メモに個人データらしい文字列があれば止める。"""
    if text and (EMAIL_RE.search(text) or looks_like_phone(text)):
        print(f"エラー：{label}に、メールアドレスや電話番号らしい文字列が含まれています。")
        print("この台帳では個人データを記録しません。内容は、文章で書いてください。")
        return False
    return True


def fmt_num(value):
    """数値を見やすい形にする（整数は整数らしく、小数は小数点以下2桁まで）。"""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return str(value)
    if v == int(v):
        return f"{int(v):,}"
    return f"{v:,.2f}".rstrip("0").rstrip(".")


def parse_number(value, label):
    """数値として読む。読めなければ None を返す。"""
    try:
        return float(value)
    except (TypeError, ValueError):
        print(f"エラー：{label}は数値で書いてください（受け取った値：{value}）。")
        return None


def empty_data():
    return {"name": "予算の台帳（予算係）", "version": "0.1.0", "budgets": []}


def load_budgets():
    """台帳を読む。無ければ、空の台帳を自動で作る。"""
    if not os.path.exists(DATA_PATH):
        data = empty_data()
        save_budgets(data["budgets"])
        return []
    with open(DATA_PATH, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return data
    return data.get("budgets", [])


def save_budgets(budgets):
    data = empty_data()
    data["budgets"] = budgets
    data["updated"] = today().isoformat()
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def next_id(budgets):
    n = 0
    for budget in budgets:
        m = re.match(r"B-(\d+)$", str(budget.get("id", "")))
        if m:
            n = max(n, int(m.group(1)))
    return f"B-{n + 1:04d}"


def find_budget(budgets, budget_id):
    for budget in budgets:
        if budget.get("id") == budget_id:
            return budget
    return None


def used_amount(budget):
    return sum(float(h.get("amount", 0)) for h in budget.get("history", []))


def remaining_amount(budget):
    return float(budget.get("total", 0)) - used_amount(budget)


def usage_percent(budget):
    total = float(budget.get("total", 0))
    if total <= 0:
        return 0.0
    return used_amount(budget) / total * 100.0


def warning_state(budget):
    """使用率と警告の線から、状態の言葉を返す。"""
    pct = usage_percent(budget)
    if pct >= 100:
        return "超過"
    lines = sorted(budget.get("warn", DEFAULT_WARN))
    if len(lines) >= 2 and pct >= lines[-1]:
        return f"警告（{fmt_num(lines[-1])}%の線を越えています）"
    if lines and pct >= lines[0]:
        return f"注意（{fmt_num(lines[0])}%の線を越えています）"
    return "順調"


def reset_text(budget, current=None):
    """リセット日までの表示。リセット日が無ければ空文字。"""
    reset = budget.get("reset_date") or ""
    if not reset:
        return ""
    current = current or today()
    rest = (date.fromisoformat(reset) - current).days
    if rest < 0:
        return f"リセット日 {reset}（{-rest}日過ぎています。使用済みは自動でゼロにはなりません）"
    if rest == 0:
        return f"リセット日 {reset}（今日です。使用済みは自動でゼロにはなりません）"
    return f"リセット日 {reset}（あと{rest}日）"


def fmt_budget(budget, current=None):
    current = current or today()
    unit = budget.get("unit", "")
    line = (f"{budget.get('id', '')}｜{budget.get('name', '')}"
            f"｜総量 {fmt_num(budget.get('total', 0))}{unit}"
            f"｜使用済み {fmt_num(used_amount(budget))}{unit}"
            f"｜残り {fmt_num(remaining_amount(budget))}{unit}"
            f"｜使用率 {usage_percent(budget):.1f}%"
            f"｜状態：{warning_state(budget)}")
    rt = reset_text(budget, current)
    if rt:
        line += f"｜{rt}"
    if budget.get("memo"):
        line += f"｜メモ：{budget['memo']}"
    return line


# ---------- 命令 ----------

def cmd_set(args):
    if not args.name.strip():
        print("エラー：名前が空です。")
        return 1
    if not args.unit.strip():
        print("エラー：単位が空です。トークン／円／回数など、単位を書いてください。")
        return 1
    total = parse_number(args.total, "総量")
    if total is None:
        return 1
    if total <= 0:
        print("エラー：総量は 0 より大きい数値で書いてください。")
        return 1
    warn = list(DEFAULT_WARN)
    if args.warn:
        parts = [p.strip() for p in args.warn.split(",") if p.strip()]
        parsed = []
        for p in parts:
            v = parse_number(p, "警告の線")
            if v is None:
                return 1
            if not 0 < v < 100:
                print(f"エラー：警告の線は 0 より大きく 100 未満の％で書いてください（受け取った値：{p}）。")
                return 1
            parsed.append(v)
        if not parsed:
            print("エラー：警告の線が空です。")
            return 1
        warn = sorted(parsed)
    if args.reset and parse_day(args.reset, "リセット日") is None:
        return 1
    for label, text in (("名前", args.name), ("単位", args.unit),
                        ("分類メモ", args.memo or "")):
        if not check_text(label, text):
            return 1
    budgets = load_budgets()
    budget = {
        "id": next_id(budgets),
        "name": args.name.strip(),
        "total": int(total) if total == int(total) else total,
        "unit": args.unit.strip(),
        "warn": [int(w) if w == int(w) else w for w in warn],
        "reset_date": args.reset or "",
        "created": today().isoformat(),
        "memo": (args.memo or "").strip(),
        "history": [],
    }
    budgets.append(budget)
    save_budgets(budgets)
    warn_text = "、".join(f"{fmt_num(w)}%" for w in warn)
    print(f"登録しました：{budget['id']}／{budget['name']}／総量 {fmt_num(budget['total'])}{budget['unit']}／警告の線 {warn_text}")
    if budget["reset_date"]:
        print(f"  {reset_text(budget)}")
    return 0


def cmd_use(args):
    amount = parse_number(args.amount, "使用量")
    if amount is None:
        return 1
    if amount <= 0:
        print("エラー：使用量は 0 より大きい数値で書いてください。")
        return 1
    if not check_text("使用メモ", args.memo or ""):
        return 1
    used_day = today()
    if args.date:
        used_day = parse_day(args.date, "使用日")
        if used_day is None:
            return 1
    budgets = load_budgets()
    budget = find_budget(budgets, args.budget_id)
    if budget is None:
        print(f"エラー：予算 {args.budget_id} が台帳にありません。")
        return 1
    budget.setdefault("history", []).append({
        "date": used_day.isoformat(),
        "amount": int(amount) if amount == int(amount) else amount,
        "memo": (args.memo or "").strip(),
    })
    save_budgets(budgets)
    unit = budget.get("unit", "")
    print(f"記録しました：{budget['id']}／{budget['name']} に {fmt_num(amount)}{unit}（{used_day.isoformat()}）")
    print(f"  使用済み {fmt_num(used_amount(budget))}{unit}／残り {fmt_num(remaining_amount(budget))}{unit}／使用率 {usage_percent(budget):.1f}%／状態：{warning_state(budget)}")
    return 0


def cmd_status(args):
    budgets = load_budgets()
    if not budgets:
        print("予算の記録は、まだありません。")
        return 0
    current = today()
    ordered = sorted(budgets, key=lambda b: b.get("id", ""))
    for budget in ordered:
        print(fmt_budget(budget, current))
    print(f"合計：{len(budgets)}件")
    return 0


def cmd_show(args):
    budgets = load_budgets()
    budget = find_budget(budgets, args.budget_id)
    if budget is None:
        print(f"エラー：予算 {args.budget_id} が台帳にありません。")
        return 1
    unit = budget.get("unit", "")
    print(fmt_budget(budget))
    warn_text = "、".join(f"{fmt_num(w)}%" for w in budget.get("warn", DEFAULT_WARN))
    print(f"  警告の線：{warn_text}｜作成日：{budget.get('created', '')}")
    history = budget.get("history", [])
    if not history:
        print("  使用の記録は、まだありません。")
        return 0
    print(f"  使用の記録：{len(history)}件")
    for h in history:
        memo = f"｜{h['memo']}" if h.get("memo") else ""
        print(f"    {h.get('date', '')}｜{fmt_num(h.get('amount', 0))}{unit}{memo}")
    return 0


def cmd_report(args):
    budgets = load_budgets()
    current = today()
    report_dir = os.path.join(os.path.dirname(os.path.abspath(DATA_PATH)), "reports")
    os.makedirs(report_dir, exist_ok=True)
    path = os.path.join(report_dir, f"予算報告書-{current.isoformat()}.md")
    lines = []
    lines.append(f"# 予算報告書（{current.isoformat()}）")
    lines.append("")
    lines.append("予算係の台帳から作った報告書です。数字は、台帳に記録した分だけの集計です。")
    lines.append("各サービスの実際の残量と、自動で一致するわけではありません。")
    lines.append("")
    if not budgets:
        lines.append("予算の記録は、まだありません。")
    for budget in sorted(budgets, key=lambda b: b.get("id", "")):
        unit = budget.get("unit", "")
        lines.append(f"## {budget.get('id', '')}｜{budget.get('name', '')}")
        lines.append("")
        lines.append(f"- 総量：{fmt_num(budget.get('total', 0))}{unit}")
        lines.append(f"- 使用済み：{fmt_num(used_amount(budget))}{unit}")
        lines.append(f"- 残り：{fmt_num(remaining_amount(budget))}{unit}")
        lines.append(f"- 使用率：{usage_percent(budget):.1f}%")
        lines.append(f"- 状態：{warning_state(budget)}")
        rt = reset_text(budget, current)
        if rt:
            lines.append(f"- {rt}")
        history = budget.get("history", [])
        lines.append(f"- 使用の記録：{len(history)}件")
        for h in history:
            memo = f"（{h['memo']}）" if h.get("memo") else ""
            lines.append(f"  - {h.get('date', '')}：{fmt_num(h.get('amount', 0))}{unit}{memo}")
        lines.append("")
    lines.append("※警告の線は目安です。使い切りを防ぐ保証はありません。")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"報告書を書きました：{path}")
    return 0


def main():
    global DATA_PATH
    p = argparse.ArgumentParser(description="予算係：総量・使用済み・残りの台帳。使用率と警告の線を表示する（個人データは扱いません）")
    p.add_argument("--data", default=DEFAULT_DATA, help="台帳ファイルの場所（既定：budget.json）")
    sub = p.add_subparsers(dest="cmd")

    pa = sub.add_parser("set", help="予算を作る")
    pa.add_argument("--name", required=True, help="予算の名前")
    pa.add_argument("--total", required=True, help="総量（数値）")
    pa.add_argument("--unit", required=True, help="単位（トークン／円／回数など）")
    pa.add_argument("--warn", default="", help="警告の線（％、カンマ区切り。既定：70,90）")
    pa.add_argument("--reset", default="", help="リセット日 YYYY-MM-DD（任意）")
    pa.add_argument("--memo", default="", help="分類メモ")
    pa.set_defaults(func=cmd_set)

    pu = sub.add_parser("use", help="使用を記録する")
    pu.add_argument("budget_id", help="予算の番号（B-0001 など）")
    pu.add_argument("--amount", required=True, help="使用量（数値）")
    pu.add_argument("--memo", default="", help="使用メモ")
    pu.add_argument("--date", default="", help="使用日 YYYY-MM-DD（既定：今日）")
    pu.set_defaults(func=cmd_use)

    pst = sub.add_parser("status", help="全予算の現況一覧（残り・使用率・状態・リセット日まで）")
    pst.set_defaults(func=cmd_status)

    psh = sub.add_parser("show", help="1件の内訳と使用の履歴")
    psh.add_argument("budget_id", help="予算の番号（B-0001 など）")
    psh.set_defaults(func=cmd_show)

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
