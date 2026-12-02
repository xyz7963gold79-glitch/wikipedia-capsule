#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""goals.py — 目標係（大きな目標と節目の見張り）

大きな目標と、その節目（マイルストーン）を台帳に持ち、「目標まで
あとどれくらいか」「節目が止まっていないか」を見る道具です。
日々の仕事を見る進行係に対し、こちらは月単位・年単位の大きな
目標を見る係です。目標には「なぜやるか（目的）」を必ず書きます。

【進行係との区別】
- 進行係：日々の仕事（期限と手順）のペースメーカー
- 目標係：大きな目標（目的と節目）の見張り

【正直な線引き】
- 目標を自動で達成する仕組みではありません。
  記録し、進み具合と止まっている節目を表示する係です。
- 知らせる機能（通知）はありません。動かした時に表示するだけです。
- 進み具合は、節目の割合による単純な目安です。
  目標の重さは測れません。

【設計の鉄則：個人データは扱いません】
記録する項目は、次のものだけです。
  id          目標の番号（T-0001 のように自動で付ける）
  title       題名
  purpose     目的（なぜやるか）
  due         期限（YYYY-MM-DD）
  milestones  節目の並び（各節目に title／done／completed_date）
  created     作成日（YYYY-MM-DD）
  status      状態（挑戦中／達成／見送り）
  memo        分類メモ

個人名・住所・メールアドレス・電話番号などの項目は作りません。
題名・目的・節目・分類メモに、メールアドレスや電話番号らしい
文字列が入っていたら、登録を止めます。

使い方：
  python3 goals.py add --title 題名 --purpose 目的 --due 期限 --milestones "節目1,節目2" [--memo 分類メモ]
  python3 goals.py step T-0001 1 [--date 完了日] [--undo]
  python3 goals.py list
  python3 goals.py check
  python3 goals.py done T-0001
  python3 goals.py drop T-0001

台帳ファイルは、このスクリプトと同じ場所の goals.json です。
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
DEFAULT_DATA = os.path.join(BASE, "goals.json")
DATA_PATH = DEFAULT_DATA

STATUSES = ["挑戦中", "達成", "見送り"]
ALLOWED_KEYS = {"id", "title", "purpose", "due", "milestones",
                "created", "status", "memo"}
ALLOWED_MILESTONE_KEYS = {"title", "done", "completed_date"}
NEAR_DAYS = 30   # 期限までこの日数以内で、進み具合が半分未満なら警告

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
    """題名・目的・節目・メモに個人データらしい文字列があれば止める。"""
    if text and (EMAIL_RE.search(text) or looks_like_phone(text)):
        print(f"エラー：{label}に、メールアドレスや電話番号らしい文字列が含まれています。")
        print("この台帳では個人データを記録しません。目的は、文章で書いてください。")
        return False
    return True


def empty_data():
    return {"name": "目標の台帳（目標係）", "version": "0.1.0", "goals": []}


def load_goals():
    """台帳を読む。無ければ、空の台帳を自動で作る。"""
    if not os.path.exists(DATA_PATH):
        data = empty_data()
        save_goals(data["goals"])
        return []
    with open(DATA_PATH, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return data
    return data.get("goals", [])


def save_goals(goals):
    data = empty_data()
    data["goals"] = goals
    data["updated"] = today().isoformat()
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def next_id(goals):
    n = 0
    for goal in goals:
        m = re.match(r"T-(\d+)$", str(goal.get("id", "")))
        if m:
            n = max(n, int(m.group(1)))
    return f"T-{n + 1:04d}"


def find_goal(goals, goal_id):
    for goal in goals:
        if goal.get("id") == goal_id:
            return goal
    return None


def progress_ratio(goal):
    milestones = goal.get("milestones", [])
    if not milestones:
        return 0.0
    done = sum(1 for s in milestones if s.get("done"))
    return done / len(milestones)


def progress_percent(goal):
    return int(round(progress_ratio(goal) * 100))


def days_remaining(goal, current=None):
    current = current or today()
    return (date.fromisoformat(goal["due"]) - current).days


def fmt_goal(goal, current=None, show_milestones=False):
    current = current or today()
    rest = days_remaining(goal, current)
    status = goal.get("status", "")
    if status == "達成":
        rest_text = "達成"
    elif status == "見送り":
        rest_text = "見送り"
    elif rest < 0:
        rest_text = f"{-rest}日超過"
    elif rest == 0:
        rest_text = "今日が期限"
    else:
        rest_text = f"あと{rest}日"
    milestones = goal.get("milestones", [])
    done = sum(1 for s in milestones if s.get("done"))
    line = (f"{goal.get('id', '')}｜{goal.get('title', '')}｜目的：{goal.get('purpose', '')}"
            f"｜期限 {goal.get('due', '')}（{rest_text}）"
            f"｜進み具合 {progress_percent(goal)}%（節目 {done}/{len(milestones)}）"
            f"｜状態：{status}")
    if goal.get("memo"):
        line += f"｜メモ：{goal['memo']}"
    lines = [line]
    if show_milestones:
        for i, s in enumerate(milestones, 1):
            mark = "完了" if s.get("done") else "未完了"
            day = f"（{s['completed_date']}）" if s.get("completed_date") else ""
            lines.append(f"    節目{i}：[{mark}] {s.get('title', '')}{day}")
    return "\n".join(lines)


# ---------- 命令 ----------

def cmd_add(args):
    milestones = [s.strip() for s in args.milestones.split(",") if s.strip()]
    if not args.title.strip():
        print("エラー：題名が空です。")
        return 1
    if not args.purpose.strip():
        print("エラー：目的が空です。目標には「なぜやるか（目的）」を必ず書いてください。")
        return 1
    if not milestones:
        print("エラー：節目がありません。--milestones に、カンマ区切りで1つ以上書いてください。")
        return 1
    if parse_day(args.due, "期限") is None:
        return 1
    for label, text in (("題名", args.title), ("目的", args.purpose),
                        ("分類メモ", args.memo or "")):
        if not check_text(label, text):
            return 1
    for s in milestones:
        if not check_text("節目", s):
            return 1
    goals = load_goals()
    goal = {
        "id": next_id(goals),
        "title": args.title.strip(),
        "purpose": args.purpose.strip(),
        "due": args.due,
        "milestones": [{"title": s, "done": False, "completed_date": ""} for s in milestones],
        "created": today().isoformat(),
        "status": "挑戦中",
        "memo": (args.memo or "").strip(),
    }
    goals.append(goal)
    save_goals(goals)
    print(f"登録しました：{goal['id']}／{goal['title']}／目的：{goal['purpose']}／期限 {goal['due']}")
    print(f"  節目：{'／'.join(milestones)}")
    return 0


def cmd_step(args):
    goals = load_goals()
    goal = find_goal(goals, args.goal_id)
    if goal is None:
        print(f"エラー：目標 {args.goal_id} が台帳にありません。")
        return 1
    if goal.get("status") == "見送り":
        print(f"エラー：{goal['id']} は、見送りになっています。節目は変更できません。")
        return 1
    milestones = goal.get("milestones", [])
    if not 1 <= args.step_no <= len(milestones):
        print(f"エラー：{goal['id']} の節目は {len(milestones)} 件です。1〜{len(milestones)} で指定してください。")
        return 1
    step = milestones[args.step_no - 1]
    if args.undo:
        if not step.get("done"):
            print(f"エラー：{goal['id']} の節目{args.step_no}「{step.get('title', '')}」は、まだ完了になっていません。")
            return 1
        step["done"] = False
        step["completed_date"] = ""
        if goal.get("status") == "達成":
            goal["status"] = "挑戦中"
            print(f"  {goal['id']} の状態を「挑戦中」に戻しました。")
        save_goals(goals)
        print(f"取り消しました：{goal['id']} の節目{args.step_no}「{step.get('title', '')}」")
        return 0
    if goal.get("status") == "達成":
        print(f"エラー：{goal['id']} は、すでに達成になっています。節目を進める場合は、先に節目の取り消しで状態を戻してください。")
        return 1
    if step.get("done"):
        print(f"エラー：{goal['id']} の節目{args.step_no}「{step.get('title', '')}」は、すでに完了です（{step.get('completed_date', '')}）。")
        return 1
    done_day = today()
    if args.date:
        done_day = parse_day(args.date, "完了日")
        if done_day is None:
            return 1
    step["done"] = True
    step["completed_date"] = done_day.isoformat()
    save_goals(goals)
    print(f"節目を完了にしました：{goal['id']} の節目{args.step_no}「{step.get('title', '')}」（完了日 {step['completed_date']}）")
    print(f"  進み具合：{progress_percent(goal)}%（節目 {sum(1 for s in milestones if s.get('done'))}/{len(milestones)}）")
    return 0


def cmd_list(args):
    goals = load_goals()
    if not goals:
        print("目標の記録は、まだありません。")
        return 0
    current = today()
    ordered = sorted(goals, key=lambda g: (g.get("due", ""), g.get("id", "")))
    for goal in ordered:
        print(fmt_goal(goal, current, show_milestones=True))
    print(f"合計：{len(goals)}件")
    return 0


def collect_warnings(goals, current):
    warnings = []
    for goal in goals:
        if goal.get("status") != "挑戦中":
            continue
        rest = days_remaining(goal, current)
        if rest < 0:
            warnings.append((goal, f"期限を {-rest} 日過ぎています"))
        elif rest <= NEAR_DAYS and progress_ratio(goal) < 0.5:
            warnings.append((goal, f"期限まであと {rest} 日で、進み具合が半分未満です"))
        milestones = goal.get("milestones", [])
        if milestones and not any(s.get("done") for s in milestones):
            warnings.append((goal, "節目が1つも進んでいません"))
    return warnings


def cmd_check(args):
    goals = load_goals()
    current = today()
    warnings = collect_warnings(goals, current)
    if not warnings:
        print("異常なし：期限切れ・期限間近で進みが遅い・節目が止まっている目標はありません。")
        return 0
    print(f"警告：{len(warnings)}件")
    for goal, why in warnings:
        print(f"⚠ {goal.get('id', '')}｜{goal.get('title', '')}｜期限 {goal.get('due', '')}｜進み具合 {progress_percent(goal)}%｜{why}")
    return 0


def cmd_done(args):
    goals = load_goals()
    goal = find_goal(goals, args.goal_id)
    if goal is None:
        print(f"エラー：目標 {args.goal_id} が台帳にありません。")
        return 1
    if goal.get("status") == "達成":
        print(f"エラー：{goal['id']} は、すでに達成になっています。")
        return 1
    if goal.get("status") == "見送り":
        print(f"エラー：{goal['id']} は、見送りになっています。達成にはできません。")
        return 1
    goal["status"] = "達成"
    save_goals(goals)
    print(f"目標を達成にしました：{goal['id']}／{goal.get('title', '')}（進み具合 {progress_percent(goal)}%）")
    return 0


def cmd_drop(args):
    goals = load_goals()
    goal = find_goal(goals, args.goal_id)
    if goal is None:
        print(f"エラー：目標 {args.goal_id} が台帳にありません。")
        return 1
    if goal.get("status") == "見送り":
        print(f"エラー：{goal['id']} は、すでに見送りになっています。")
        return 1
    if goal.get("status") == "達成":
        print(f"エラー：{goal['id']} は、達成になっています。見送りにはできません。")
        return 1
    goal["status"] = "見送り"
    save_goals(goals)
    print(f"目標を見送りにしました：{goal['id']}／{goal.get('title', '')}（節目の記録は、そのまま残ります）")
    return 0


def main():
    global DATA_PATH
    p = argparse.ArgumentParser(description="目標係：大きな目標と節目の台帳。進み具合と止まっている節目を表示する（個人データは扱いません）")
    p.add_argument("--data", default=DEFAULT_DATA, help="台帳ファイルの場所（既定：goals.json）")
    sub = p.add_subparsers(dest="cmd")

    pa = sub.add_parser("add", help="目標を登録する")
    pa.add_argument("--title", required=True, help="題名")
    pa.add_argument("--purpose", required=True, help="目的（なぜやるか）")
    pa.add_argument("--due", required=True, help="期限 YYYY-MM-DD")
    pa.add_argument("--milestones", required=True, help="節目の並び（カンマ区切り）")
    pa.add_argument("--memo", default="", help="分類メモ")
    pa.set_defaults(func=cmd_add)

    ps = sub.add_parser("step", help="指定した節目を完了にする（--undo で取り消し）")
    ps.add_argument("goal_id", help="目標の番号（T-0001 など）")
    ps.add_argument("step_no", type=int, help="節目の番号（1から）")
    ps.add_argument("--date", default="", help="完了日 YYYY-MM-DD（既定：今日）")
    ps.add_argument("--undo", action="store_true", help="完了を取り消す")
    ps.set_defaults(func=cmd_step)

    pl = sub.add_parser("list", help="全目標の一覧（進み具合・期限・状態つき）")
    pl.set_defaults(func=cmd_list)

    pc = sub.add_parser("check", help="警告の表示（期限切れ／期限間近で進みが遅い／節目が止まっている）")
    pc.set_defaults(func=cmd_check)

    pd = sub.add_parser("done", help="目標を達成にする")
    pd.add_argument("goal_id", help="目標の番号（T-0001 など）")
    pd.set_defaults(func=cmd_done)

    px = sub.add_parser("drop", help="目標を見送りにする")
    px.add_argument("goal_id", help="目標の番号（T-0001 など）")
    px.set_defaults(func=cmd_drop)

    args = p.parse_args()
    DATA_PATH = args.data
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
