#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
段取り係（dandori-tool）v0.1.0 ― スケジュールマネージャー

AIエージェント自身の仕事・約束・期限・フォローアップを一元管理する道具です。
中心の働きは、「常設ルールから自動で生まれる後続作業」を型として登録し、
仕事が完成した時に型から一式を起こして、抜けを検出できるようにする事です。

発端：2026年12月7日朝、世界百科事典の「索引入り完成版」のZenodo登録が、
常設ルール（完成したら GitHub公開＋Zenodo登録＋完了報告）から漏れていた
事故を受けて作りました。登録していない仕事は出てきませんが、型から
起こした一式については、親が完了したのに手順が残っている等の「抜け」を
朝の点検で見つけられます。

使い方:
  python3 dandori.py add --title "内容" [--detail 詳細] [--due 2026-12-31]
                         [--owner 軍師] [--done-when "完了の条件"] [--source "元の指示"]
  python3 dandori.py list [--status open] [--json]
  python3 dandori.py show D-0001 [--json]
  python3 dandori.py update D-0001 [--status doing] [--due ...] [--owner ...] [--note "メモ"]
  python3 dandori.py done D-0001 [--note "何をもって完了したか"]
  python3 dandori.py cancel D-0001 [--note "理由"]
  python3 dandori.py rule add --name "型の名前" --trigger "発生条件" --steps "手順1,手順2"
  python3 dandori.py rule list [--json]
  python3 dandori.py spawn --rule R-0001 --title "件名" [--due ...] [--owner ...]
  python3 dandori.py check [--warn-days 1] [--stall-days 3] [--json]
  python3 dandori.py report [--out レポート.md]
  python3 dandori.py status [--json]

全ての命令は --json で機械可読な結果を返せます。
成功: {"ok": true, "command": ..., "result": ...}
失敗: {"ok": false, "error": {"code": ..., "message": ..., "next": ...}}
終了コード: 0=正常（checkでは要確認なし） / 1=checkで要確認あり / 2=異常・エラー
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
LEDGER_PATH = os.path.join(HERE, "dandori.json")
VERSION = "0.1.0"

STATUSES = ["open", "doing", "blocked", "done", "cancelled"]
ACTIVE_STATUSES = ["open", "doing", "blocked"]

# 個人データらしい文字列の目安（期限係と同じ作法）
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_CANDIDATE_RE = re.compile(r"\+?\d[\d\s-]{8,}\d")


class ToolError(Exception):
    def __init__(self, code, message, nxt):
        super().__init__(message)
        self.code = code
        self.message = message
        self.next = nxt


def now_dt():
    return datetime.now()


def now_str():
    return now_dt().strftime("%Y-%m-%d %H:%M:%S")


def parse_moment(value, label):
    """YYYY-MM-DD または YYYY-MM-DD HH:MM(:SS) を datetime にする。"""
    if value is None:
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    raise ToolError("INVALID_DATE",
                    "%sの日付の形式が違います：%s" % (label, value),
                    "YYYY-MM-DD または YYYY-MM-DD HH:MM の形で書き直してください")


def looks_like_phone(text):
    for candidate in PHONE_CANDIDATE_RE.findall(text or ""):
        digits = re.sub(r"\D", "", candidate)
        if 10 <= len(digits) <= 15:
            return True
    return False


def check_text(label, text):
    if text and (EMAIL_RE.search(text) or looks_like_phone(text)):
        raise ToolError("PERSONAL_DATA_REJECTED",
                        "%sに、メールアドレスや電話番号らしい文字列が含まれています" % label,
                        "その文字列を除いて、登録し直してください。この道具は個人データを扱いません")


# ---------------------------------------------------------------- 台帳

def empty_ledger():
    return {"version": VERSION, "next_task": 1, "next_rule": 1,
            "tasks": [], "rules": []}


def load_ledger():
    """台帳を読む。壊れていたら退避して空の台帳を返し、警告情報を添える。
    戻り値：(台帳, 警告dictまたはNone)"""
    if not os.path.exists(LEDGER_PATH):
        return empty_ledger(), None
    try:
        with open(LEDGER_PATH, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or "tasks" not in data or "rules" not in data:
            raise ValueError("台帳の形が違います")
        return data, None
    except Exception as e:
        stamp = now_dt().strftime("%Y%m%d-%H%M%S")
        broken = "%s.broken-%s" % (LEDGER_PATH, stamp)
        try:
            os.replace(LEDGER_PATH, broken)
        except OSError:
            broken = None
        warn = {"code": "LEDGER_BROKEN_RECOVERED",
                "message": "台帳が読めませんでした（%s）。壊れた台帳を %s へ退避し、空の台帳から始めます" % (e, broken),
                "next": "退避した台帳の中身を確認し、必要な仕事を登録し直してください"}
        return empty_ledger(), warn


def save_ledger(data):
    tmp = LEDGER_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, LEDGER_PATH)


def find_task(data, task_id):
    for t in data["tasks"]:
        if t["id"] == task_id:
            return t
    raise ToolError("TASK_NOT_FOUND",
                    "その番号の仕事はありません：%s" % task_id,
                    "list で登録済みの仕事を確認してください")


def find_rule(data, rule_id):
    for r in data["rules"]:
        if r["id"] == rule_id:
            return r
    raise ToolError("RULE_NOT_FOUND",
                    "その番号の型はありません：%s" % rule_id,
                    "rule list で登録済みの型を確認してください")


def add_history(task, kind, text):
    task.setdefault("history", []).append(
        {"at": now_str(), "kind": kind, "text": text})


def new_task(data, title, detail, due, owner, done_when, source,
             rule_id=None, parent_id=None):
    tid = "D-%04d" % data["next_task"]
    data["next_task"] += 1
    task = {
        "id": tid,
        "title": title,
        "detail": detail or "",
        "due": due,
        "status": "open",
        "owner": owner or "軍師",
        "done_when": done_when or "",
        "source": source or "",
        "rule_id": rule_id,
        "parent_id": parent_id,
        "created_at": now_str(),
        "updated_at": now_str(),
        "completed_at": None,
        "history": [],
    }
    add_history(task, "created", "登録")
    data["tasks"].append(task)
    return task


def task_summary(t, ref=None):
    ref = ref or now_dt()
    created = parse_moment(t["created_at"], "登録日時")
    updated = parse_moment(t["updated_at"], "更新日時")
    return {
        "id": t["id"], "title": t["title"], "status": t["status"],
        "owner": t["owner"], "due": t["due"],
        "rule_id": t.get("rule_id"), "parent_id": t.get("parent_id"),
        "created_at": t["created_at"], "updated_at": t["updated_at"],
        "completed_at": t.get("completed_at"),
        "days_open": (ref - created).days,
        "days_idle": (ref - updated).days,
    }


# ---------------------------------------------------------------- 命令

def cmd_add(args):
    check_text("タイトル", args.title)
    check_text("担当", args.owner)
    check_text("元の指示", args.source)
    if args.due:
        parse_moment(args.due, "期限")
    data, warn = load_ledger()
    task = new_task(data, args.title, args.detail, args.due, args.owner,
                    args.done_when, args.source)
    save_ledger(data)
    return {"task": task_summary(task), "warning": warn}


def cmd_list(args):
    data, warn = load_ledger()
    tasks = data["tasks"]
    if args.status:
        if args.status not in STATUSES:
            raise ToolError("INVALID_STATUS",
                            "状態の指定が違います：%s" % args.status,
                            "open/doing/blocked/done/cancelled のいずれかを指定してください")
        tasks = [t for t in tasks if t["status"] == args.status]
    return {"tasks": [task_summary(t) for t in tasks],
            "count": len(tasks), "warning": warn}


def cmd_show(args):
    data, warn = load_ledger()
    task = find_task(data, args.id)
    result = dict(task)
    result["summary"] = task_summary(task)
    result["warning"] = warn
    return result


def cmd_update(args):
    data, warn = load_ledger()
    task = find_task(data, args.id)
    if task["status"] in ("done", "cancelled"):
        raise ToolError("TASK_CLOSED",
                        "その仕事は既に閉じています（%s）：%s" % (task["status"], args.id),
                        "閉じた仕事は変更できません。必要なら新しい仕事として add してください")
    changed = []
    if args.status:
        if args.status not in STATUSES:
            raise ToolError("INVALID_STATUS",
                            "状態の指定が違います：%s" % args.status,
                            "open/doing/blocked/done/cancelled のいずれかを指定してください")
        if args.status in ("done", "cancelled"):
            raise ToolError("INVALID_STATUS",
                            "完了・取消は update では行いません：%s" % args.status,
                            "完了は done、取消は cancel を使ってください")
        task["status"] = args.status
        changed.append("状態→%s" % args.status)
    if args.due is not None:
        if args.due:
            parse_moment(args.due, "期限")
        task["due"] = args.due or None
        changed.append("期限→%s" % (args.due or "なし"))
    if args.owner:
        check_text("担当", args.owner)
        task["owner"] = args.owner
        changed.append("担当→%s" % args.owner)
    if args.note:
        add_history(task, "note", args.note)
        changed.append("メモ追記")
    if changed:
        for c in changed:
            if c != "メモ追記":
                add_history(task, "update", c)
        task["updated_at"] = now_str()
    save_ledger(data)
    return {"task": task_summary(task), "changed": changed, "warning": warn}


def cmd_done(args):
    data, warn = load_ledger()
    task = find_task(data, args.id)
    if task["status"] == "done":
        raise ToolError("TASK_ALREADY_DONE",
                        "その仕事は既に完了しています：%s" % args.id,
                        "show で完了の記録を確認してください")
    if task["status"] == "cancelled":
        raise ToolError("TASK_CLOSED",
                        "その仕事は取消済みです：%s" % args.id,
                        "必要なら新しい仕事として add してください")
    task["status"] = "done"
    task["completed_at"] = now_str()
    task["updated_at"] = now_str()
    add_history(task, "done", args.note or "完了")
    save_ledger(data)
    return {"task": task_summary(task), "warning": warn}


def cmd_cancel(args):
    data, warn = load_ledger()
    task = find_task(data, args.id)
    if task["status"] in ("done", "cancelled"):
        raise ToolError("TASK_CLOSED",
                        "その仕事は既に閉じています（%s）：%s" % (task["status"], args.id),
                        "show で記録を確認してください")
    task["status"] = "cancelled"
    task["updated_at"] = now_str()
    add_history(task, "cancel", args.note or "取消")
    save_ledger(data)
    return {"task": task_summary(task), "warning": warn}


def cmd_rule_add(args):
    check_text("型の名前", args.name)
    steps = [s.strip() for s in (args.steps or "").split(",") if s.strip()]
    if not steps:
        raise ToolError("INVALID_STEPS",
                        "手順が空です",
                        "--steps に、手順をカンマ区切りで1つ以上書いてください")
    data, warn = load_ledger()
    rid = "R-%04d" % data["next_rule"]
    data["next_rule"] += 1
    rule = {"id": rid, "name": args.name, "trigger": args.trigger or "",
            "steps": steps, "created_at": now_str()}
    data["rules"].append(rule)
    save_ledger(data)
    return {"rule": rule, "warning": warn}


def cmd_rule_list(args):
    data, warn = load_ledger()
    return {"rules": data["rules"], "count": len(data["rules"]), "warning": warn}


def cmd_spawn(args):
    data, warn = load_ledger()
    rule = find_rule(data, args.rule)
    if args.due:
        parse_moment(args.due, "期限")
    parent = new_task(
        data, args.title, "常設ルール「%s」から起こした一式" % rule["name"],
        args.due, args.owner, "全ての手順（子仕事）が完了する事",
        "常設ルール %s：%s" % (rule["id"], rule["trigger"]),
        rule_id=rule["id"])
    children = []
    for step in rule["steps"]:
        child = new_task(
            data, "%s：%s" % (args.title, step), "", args.due, args.owner,
            "「%s」が完了し、確認できる事" % step,
            "常設ルール %s の手順" % rule["id"],
            rule_id=rule["id"], parent_id=parent["id"])
        children.append(child)
    save_ledger(data)
    return {"bundle": task_summary(parent),
            "steps": [task_summary(c) for c in children],
            "warning": warn}


def collect_check(data, warn_days, stall_days, ref=None):
    ref = ref or now_dt()
    overdue, due_soon, stalled = [], [], []
    counts = {s: 0 for s in STATUSES}
    for t in data["tasks"]:
        counts[t["status"]] = counts.get(t["status"], 0) + 1
        if t["status"] not in ACTIVE_STATUSES:
            continue
        s = task_summary(t, ref)
        if t["due"]:
            due_dt = parse_moment(t["due"], "期限")
            if due_dt.date() < ref.date():
                s["days_overdue"] = (ref.date() - due_dt.date()).days
                overdue.append(s)
            elif (due_dt.date() - ref.date()).days <= warn_days:
                s["days_left"] = (due_dt.date() - ref.date()).days
                due_soon.append(s)
        if t["status"] in ("open", "doing") and s["days_idle"] >= stall_days:
            stalled.append(s)
    # 型の抜け
    gaps = []
    by_id = {t["id"]: t for t in data["tasks"]}
    for t in data["tasks"]:
        if not t.get("rule_id") or t.get("parent_id"):
            continue
        children = [c for c in data["tasks"] if c.get("parent_id") == t["id"]]
        if not children:
            continue
        open_steps = [c["id"] for c in children
                      if c["status"] in ACTIVE_STATUSES]
        if not open_steps:
            continue
        created = parse_moment(t["created_at"], "登録日時")
        if t["status"] == "done":
            gaps.append({"bundle_id": t["id"], "title": t["title"],
                         "kind": "parent_done_steps_open",
                         "detail": "親仕事は完了だが、手順が未完了のまま残っている",
                         "open_steps": open_steps})
        elif (ref - created).days >= stall_days:
            gaps.append({"bundle_id": t["id"], "title": t["title"],
                         "kind": "bundle_stale",
                         "detail": "一式を作ってから%d日を過ぎても手順が未完了" % (ref - created).days,
                         "open_steps": open_steps})
    overdue.sort(key=lambda s: -s.get("days_overdue", 0))
    due_soon.sort(key=lambda s: s.get("days_left", 0))
    stalled.sort(key=lambda s: -s.get("days_idle", 0))
    attention = len(overdue) + len(due_soon) + len(stalled) + len(gaps)
    return {"date": ref.strftime("%Y-%m-%d"),
            "overdue": overdue, "due_soon": due_soon,
            "stalled": stalled, "rule_gaps": gaps,
            "counts": counts, "attention": attention}


def cmd_check(args):
    data, warn = load_ledger()
    result = collect_check(data, args.warn_days, args.stall_days)
    result["warning"] = warn
    return result


def cmd_report(args):
    data, warn = load_ledger()
    ref = now_dt()
    counts = {s: 0 for s in STATUSES}
    for t in data["tasks"]:
        counts[t["status"]] = counts.get(t["status"], 0) + 1
    active = [task_summary(t, ref) for t in data["tasks"]
              if t["status"] in ACTIVE_STATUSES]
    active.sort(key=lambda s: -s["days_idle"])
    done_list = [t for t in data["tasks"] if t["status"] == "done"]
    done_list.sort(key=lambda t: t.get("completed_at") or "", reverse=True)
    lines = []
    lines.append("# 段取り係・報告（%s）" % ref.strftime("%Y-%m-%d"))
    lines.append("")
    lines.append("## 件数")
    lines.append("未着手 %d／進行中 %d／待ち・止まり %d／完了 %d／取消 %d（全%d件）"
                 % (counts["open"], counts["doing"], counts["blocked"],
                    counts["done"], counts["cancelled"], len(data["tasks"])))
    lines.append("")
    lines.append("## 未完了の放置の状況（最終更新から動きが無い順）")
    if active:
        for s in active:
            lines.append("- %s %s（%s／担当：%s／期限：%s／登録から%d日・最終更新から%d日）"
                         % (s["id"], s["title"], s["status"], s["owner"],
                            s["due"] or "なし", s["days_open"], s["days_idle"]))
    else:
        lines.append("- 未完了の仕事はありません")
    lines.append("")
    lines.append("## 直近の完了")
    if done_list:
        for t in done_list[:10]:
            lines.append("- %s %s（完了：%s）" % (t["id"], t["title"], t.get("completed_at")))
    else:
        lines.append("- 完了の記録はまだありません")
    text = "\n".join(lines) + "\n"
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
    return {"report": text, "counts": counts, "warning": warn}


def cmd_status(args):
    data, warn = load_ledger()
    counts = {s: 0 for s in STATUSES}
    for t in data["tasks"]:
        counts[t["status"]] = counts.get(t["status"], 0) + 1
    return {"version": VERSION, "tasks": len(data["tasks"]),
            "rules": len(data["rules"]), "counts": counts, "warning": warn}


# ---------------------------------------------------------------- 表示

def print_human(command, result):
    if result.get("warning"):
        print("警告：%s" % result["warning"]["message"])
    if command in ("add", "update", "done", "cancel"):
        t = result["task"]
        print("%s %s（%s／担当：%s／期限：%s）" % (t["id"], t["title"], t["status"], t["owner"], t["due"] or "なし"))
    elif command == "list":
        if not result["tasks"]:
            print("仕事はありません")
        for t in result["tasks"]:
            print("%s %s（%s／担当：%s／期限：%s／最終更新から%d日）"
                  % (t["id"], t["title"], t["status"], t["owner"], t["due"] or "なし", t["days_idle"]))
    elif command == "show":
        print("%s %s" % (result["id"], result["title"]))
        print("状態：%s／担当：%s／期限：%s" % (result["status"], result["owner"], result["due"] or "なし"))
        if result.get("detail"):
            print("詳細：%s" % result["detail"])
        if result.get("done_when"):
            print("完了の条件：%s" % result["done_when"])
        if result.get("source"):
            print("元の指示：%s" % result["source"])
        if result.get("rule_id"):
            print("型：%s／親仕事：%s" % (result["rule_id"], result.get("parent_id") or "（この仕事が親）"))
        print("登録：%s／最終更新：%s／完了：%s" % (result["created_at"], result["updated_at"], result.get("completed_at") or "―"))
        print("履歴：")
        for h in result.get("history", []):
            print("  %s [%s] %s" % (h["at"], h["kind"], h["text"]))
    elif command == "rule_add":
        r = result["rule"]
        print("%s %s（手順：%s）" % (r["id"], r["name"], "、".join(r["steps"])))
    elif command == "rule_list":
        if not result["rules"]:
            print("型は登録されていません")
        for r in result["rules"]:
            print("%s %s（発生条件：%s／手順：%s）" % (r["id"], r["name"], r["trigger"], "、".join(r["steps"])))
    elif command == "spawn":
        b = result["bundle"]
        print("一式を起こしました：%s %s" % (b["id"], b["title"]))
        for s in result["steps"]:
            print("  %s %s" % (s["id"], s["title"]))
    elif command == "check":
        print("朝の点検（%s）：要確認 %d件" % (result["date"], result["attention"]))
        for s in result["overdue"]:
            print("【期限超過】%s %s（%d日超過／担当：%s）" % (s["id"], s["title"], s["days_overdue"], s["owner"]))
        for s in result["due_soon"]:
            print("【期限間近】%s %s（あと%d日／担当：%s）" % (s["id"], s["title"], s["days_left"], s["owner"]))
        for s in result["stalled"]:
            print("【止まったまま】%s %s（最終更新から%d日／担当：%s）" % (s["id"], s["title"], s["days_idle"], s["owner"]))
        for g in result["rule_gaps"]:
            print("【型の抜け】%s %s（%s／未完了の手順：%s）" % (g["bundle_id"], g["title"], g["detail"], "、".join(g["open_steps"])))
        c = result["counts"]
        print("件数：未着手%d／進行中%d／待ち%d／完了%d／取消%d" % (c["open"], c["doing"], c["blocked"], c["done"], c["cancelled"]))
    elif command == "report":
        print(result["report"], end="")
    elif command == "status":
        c = result["counts"]
        print("段取り係 v%s：仕事%d件（未着手%d／進行中%d／待ち%d／完了%d／取消%d）／型%d件"
              % (result["version"], result["tasks"], c["open"], c["doing"], c["blocked"], c["done"], c["cancelled"], result["rules"]))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="dandori.py", description="段取り係（スケジュールマネージャー）")
    sub = parser.add_subparsers(dest="command")

    def add_json(p):
        p.add_argument("--json", action="store_true", help="機械可読なJSONで返す")

    p = sub.add_parser("add"); add_json(p)
    p.add_argument("--title", required=True)
    p.add_argument("--detail", default="")
    p.add_argument("--due", default=None)
    p.add_argument("--owner", default=None)
    p.add_argument("--done-when", default="")
    p.add_argument("--source", default="")

    p = sub.add_parser("list"); add_json(p)
    p.add_argument("--status", default=None)

    p = sub.add_parser("show"); add_json(p)
    p.add_argument("id")

    p = sub.add_parser("update"); add_json(p)
    p.add_argument("id")
    p.add_argument("--status", default=None)
    p.add_argument("--due", default=None)
    p.add_argument("--owner", default=None)
    p.add_argument("--note", default="")

    p = sub.add_parser("done"); add_json(p)
    p.add_argument("id")
    p.add_argument("--note", default="")

    p = sub.add_parser("cancel"); add_json(p)
    p.add_argument("id")
    p.add_argument("--note", default="")

    p = sub.add_parser("rule"); add_json(p)
    rsub = p.add_subparsers(dest="rule_command")
    rp = rsub.add_parser("add"); add_json(rp)
    rp.add_argument("--name", required=True)
    rp.add_argument("--trigger", default="")
    rp.add_argument("--steps", required=True)
    rp = rsub.add_parser("list"); add_json(rp)

    p = sub.add_parser("spawn"); add_json(p)
    p.add_argument("--rule", required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--due", default=None)
    p.add_argument("--owner", default=None)

    p = sub.add_parser("check"); add_json(p)
    p.add_argument("--warn-days", type=int, default=1)
    p.add_argument("--stall-days", type=int, default=3)

    p = sub.add_parser("report"); add_json(p)
    p.add_argument("--out", default=None)

    p = sub.add_parser("status"); add_json(p)

    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help()
        return 2

    json_mode = getattr(args, "json", False)
    handlers = {
        "add": cmd_add, "list": cmd_list, "show": cmd_show,
        "update": cmd_update, "done": cmd_done, "cancel": cmd_cancel,
        "spawn": cmd_spawn, "check": cmd_check, "report": cmd_report,
        "status": cmd_status,
    }
    try:
        if args.command == "rule":
            if args.rule_command == "add":
                result = cmd_rule_add(args)
                command_name = "rule_add"
            elif args.rule_command == "list":
                result = cmd_rule_list(args)
                command_name = "rule_list"
            else:
                raise ToolError("INVALID_COMMAND", "rule の使い方が違います",
                                "rule add または rule list を使ってください")
        else:
            result = handlers[args.command](args)
            command_name = args.command
    except ToolError as e:
        if json_mode:
            print(json.dumps({"ok": False, "error": {"code": e.code, "message": e.message, "next": e.next}},
                             ensure_ascii=False, indent=2))
        else:
            print("エラー[%s]：%s" % (e.code, e.message))
            print("次の手：%s" % e.next)
        return 2

    if json_mode:
        print(json.dumps({"ok": True, "command": command_name, "result": result},
                         ensure_ascii=False, indent=2))
    else:
        print_human(command_name, result)
    if command_name == "check":
        return 1 if result["attention"] > 0 else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
