#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""meeting.py — 会議係（打ち合わせの記録と宿題の追跡）

打ち合わせ（会議）のたびに「何を決めたか」「誰が何をいつまでにやるか」を
台帳に残し、宿題の残りと期限切れを見張る道具です。

【正直な線引き】
- 記録係です。会議を自動で開いたり、人を呼んだりはしません。
- 宿題の完了は申告ベースです（やったという知らせを受けて、人が記録します）。
- 知らせる機能（通知）はありません。動かした時に表示するだけです。

【設計の鉄則：個人データは扱いません】
記録する項目は、次のものだけです。
  id           会議の番号（M-0001 のように自動で付ける）
  date         会議の日付（YYYY-MM-DD）
  title        題名
  participants 参加（部署名・役割名だけ）
  agenda       議題
  decisions    決まった事の並び
  actions      宿題の並び（各宿題に title／assignee／due／status／completed_date）
  created      作成日（YYYY-MM-DD）

個人名・住所・メールアドレス・電話番号などの項目は作りません。
参加者や担当は、部署名・役割名だけを書きます。
題名・議題・決まった事・宿題に、メールアドレスや電話番号らしい
文字列が入っていたら、登録を止めます。

使い方：
  python3 meeting.py add --date 日付 --title 題名 --participants "代表,軍師" --agenda 議題 --decisions "決まった事1;決まった事2" --actions "内容|担当|期限;内容|担当|期限"
  python3 meeting.py list
  python3 meeting.py show M-0001
  python3 meeting.py actions
  python3 meeting.py done M-0001 1 [--date 完了日]
  python3 meeting.py check

宿題の書き方（--actions の中）：
  内容|担当|期限            未完了の宿題
  内容|担当|期限|完了       完了済みの宿題（完了日は会議の日付になります）
  内容|担当|期限|完了|完了日 完了日を指定する場合

台帳ファイルは、このスクリプトと同じ場所の meetings.json です。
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
DEFAULT_DATA = os.path.join(BASE, "meetings.json")
DATA_PATH = DEFAULT_DATA

ACTION_STATUSES = ["未完了", "完了"]
NEAR_DAYS = 3   # 期限までこの日数以内なら「近い」とみなす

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
    """題名・議題・決まった事・宿題などに個人データらしい文字列があれば止める。"""
    if text and (EMAIL_RE.search(text) or looks_like_phone(text)):
        print(f"エラー：{label}に、メールアドレスや電話番号らしい文字列が含まれています。")
        print("この台帳では個人データを記録しません。参加者・担当は部署名・役割名だけを書いてください。")
        return False
    return True


def empty_data():
    return {"name": "会議の台帳（会議係）", "version": "0.1.0", "meetings": []}


def load_meetings():
    """台帳を読む。無ければ、空の台帳を自動で作る。"""
    if not os.path.exists(DATA_PATH):
        data = empty_data()
        save_meetings(data["meetings"])
        return []
    with open(DATA_PATH, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return data
    return data.get("meetings", [])


def save_meetings(meetings):
    data = empty_data()
    data["meetings"] = meetings
    data["updated"] = today().isoformat()
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def next_id(meetings):
    n = 0
    for meeting in meetings:
        m = re.match(r"M-(\d+)$", str(meeting.get("id", "")))
        if m:
            n = max(n, int(m.group(1)))
    return f"M-{n + 1:04d}"


def find_meeting(meetings, meeting_id):
    for meeting in meetings:
        if meeting.get("id") == meeting_id:
            return meeting
    return None


def remaining_actions(meeting):
    return [a for a in meeting.get("actions", []) if a.get("status") != "完了"]


def rest_text(due, current):
    rest = (date.fromisoformat(due) - current).days
    if rest < 0:
        return f"{-rest}日超過"
    if rest == 0:
        return "今日が期限"
    return f"あと{rest}日"


def fmt_meeting_line(meeting):
    actions = meeting.get("actions", [])
    rest = len(remaining_actions(meeting))
    participants = "・".join(meeting.get("participants", []))
    return (f"{meeting.get('id', '')}｜{meeting.get('date', '')}｜{meeting.get('title', '')}"
            f"｜参加：{participants}"
            f"｜決まった事 {len(meeting.get('decisions', []))}件"
            f"｜宿題 残り{rest}件（全{len(actions)}件）")


def fmt_action(action, current=None):
    current = current or today()
    if action.get("status") == "完了":
        day = f"（完了日 {action['completed_date']}）" if action.get("completed_date") else ""
        state = f"完了{day}"
        rest = ""
    else:
        state = "未完了"
        rest = f"（{rest_text(action.get('due', ''), current)}）"
    return (f"[{state}] {action.get('title', '')}｜担当：{action.get('assignee', '')}"
            f"｜期限 {action.get('due', '')}{rest}")


# ---------- 命令 ----------

def parse_actions(text, meeting_day):
    """--actions の文字列を宿題の並びにする。読めなければ None を返す。"""
    actions = []
    if not text:
        return actions
    for chunk in text.split(";"):
        chunk = chunk.strip()
        if not chunk:
            continue
        parts = [p.strip() for p in chunk.split("|")]
        if len(parts) < 3:
            print(f"エラー：宿題「{chunk}」の書き方が違います。「内容|担当|期限」の形で書いてください。")
            return None
        title, assignee, due = parts[0], parts[1], parts[2]
        status = "未完了"
        completed_date = ""
        if len(parts) >= 4 and parts[3]:
            if parts[3] not in ACTION_STATUSES:
                print(f"エラー：宿題「{title}」の状態は、未完了／完了 のどちらかで書いてください（受け取った値：{parts[3]}）。")
                return None
            status = parts[3]
        if status == "完了":
            if len(parts) >= 5 and parts[4]:
                if parse_day(parts[4], "完了日") is None:
                    return None
                completed_date = parts[4]
            else:
                completed_date = meeting_day.isoformat()
        if not title:
            print("エラー：宿題の内容が空です。")
            return None
        if not assignee:
            print(f"エラー：宿題「{title}」の担当が空です。部署名・役割名を書いてください。")
            return None
        if parse_day(due, "宿題の期限") is None:
            return None
        actions.append({"title": title, "assignee": assignee, "due": due,
                        "status": status, "completed_date": completed_date})
    return actions


def cmd_add(args):
    meeting_day = parse_day(args.date, "会議の日付")
    if meeting_day is None:
        return 1
    if not args.title.strip():
        print("エラー：題名が空です。")
        return 1
    participants = [p.strip() for p in args.participants.split(",") if p.strip()]
    if not participants:
        print("エラー：参加がありません。部署名・役割名を、カンマ区切りで書いてください。")
        return 1
    decisions = [d.strip() for d in (args.decisions or "").split(";") if d.strip()]
    actions = parse_actions(args.actions or "", meeting_day)
    if actions is None:
        return 1
    targets = [("題名", args.title), ("議題", args.agenda or "")]
    targets += [("参加", p) for p in participants]
    targets += [("決まった事", d) for d in decisions]
    for a in actions:
        targets.append(("宿題", a["title"]))
        targets.append(("宿題の担当", a["assignee"]))
    for label, text in targets:
        if not check_text(label, text):
            return 1
    meetings = load_meetings()
    meeting = {
        "id": next_id(meetings),
        "date": args.date,
        "title": args.title.strip(),
        "participants": participants,
        "agenda": (args.agenda or "").strip(),
        "decisions": decisions,
        "actions": actions,
        "created": today().isoformat(),
    }
    meetings.append(meeting)
    save_meetings(meetings)
    print(f"登録しました：{meeting['id']}／{meeting['date']}／{meeting['title']}")
    print(f"  参加：{'・'.join(participants)}")
    print(f"  決まった事：{len(decisions)}件／宿題：{len(actions)}件（未完了 {len(remaining_actions(meeting))}件）")
    return 0


def cmd_list(args):
    meetings = load_meetings()
    if not meetings:
        print("会議の記録は、まだありません。")
        return 0
    ordered = sorted(meetings, key=lambda m: (m.get("date", ""), m.get("id", "")))
    for meeting in ordered:
        print(fmt_meeting_line(meeting))
    print(f"合計：{len(meetings)}件")
    return 0


def cmd_show(args):
    meetings = load_meetings()
    meeting = find_meeting(meetings, args.meeting_id)
    if meeting is None:
        print(f"エラー：会議 {args.meeting_id} が台帳にありません。")
        return 1
    current = today()
    print(f"{meeting.get('id', '')}｜{meeting.get('date', '')}｜{meeting.get('title', '')}")
    print(f"参加：{'・'.join(meeting.get('participants', []))}")
    print(f"議題：{meeting.get('agenda', '') or '（記録なし）'}")
    print("決まった事：")
    decisions = meeting.get("decisions", [])
    if decisions:
        for i, d in enumerate(decisions, 1):
            print(f"  {i}. {d}")
    else:
        print("  （記録なし）")
    print("宿題：")
    actions = meeting.get("actions", [])
    if actions:
        for i, a in enumerate(actions, 1):
            print(f"  {i}. {fmt_action(a, current)}")
    else:
        print("  （なし）")
    return 0


def cmd_actions(args):
    meetings = load_meetings()
    current = today()
    rows = []
    for meeting in meetings:
        for a in meeting.get("actions", []):
            if a.get("status") != "完了":
                rows.append((a.get("due", ""), meeting, a))
    if not rows:
        print("未完了の宿題はありません。")
        return 0
    rows.sort(key=lambda r: (r[0], r[1].get("id", "")))
    print(f"未完了の宿題（{len(rows)}件、期限の近い順）：")
    for i, (due, meeting, a) in enumerate(rows, 1):
        print(f"{i}. {fmt_action(a, current)}｜会議：{meeting.get('id', '')}「{meeting.get('title', '')}」")
    return 0


def cmd_done(args):
    meetings = load_meetings()
    meeting = find_meeting(meetings, args.meeting_id)
    if meeting is None:
        print(f"エラー：会議 {args.meeting_id} が台帳にありません。")
        return 1
    actions = meeting.get("actions", [])
    if not 1 <= args.action_no <= len(actions):
        print(f"エラー：{meeting['id']} の宿題は {len(actions)} 件です。1〜{len(actions)} で指定してください。")
        return 1
    action = actions[args.action_no - 1]
    if action.get("status") == "完了":
        print(f"エラー：{meeting['id']} の宿題{args.action_no}「{action.get('title', '')}」は、すでに完了です（{action.get('completed_date', '')}）。")
        return 1
    done_day = today()
    if args.date:
        done_day = parse_day(args.date, "完了日")
        if done_day is None:
            return 1
    action["status"] = "完了"
    action["completed_date"] = done_day.isoformat()
    save_meetings(meetings)
    print(f"宿題を完了にしました：{meeting['id']} の宿題{args.action_no}「{action.get('title', '')}」（完了日 {action['completed_date']}）")
    print(f"  この会議の宿題の残り：{len(remaining_actions(meeting))}件")
    return 0


def collect_warnings(meetings, current):
    warnings = []
    for meeting in meetings:
        for i, a in enumerate(meeting.get("actions", []), 1):
            if a.get("status") == "完了":
                continue
            rest = (date.fromisoformat(a["due"]) - current).days
            if rest < 0:
                warnings.append((meeting, i, a, f"期限を {-rest} 日過ぎています"))
            elif rest <= NEAR_DAYS:
                warnings.append((meeting, i, a, f"期限まであと {rest} 日です"))
    return warnings


def cmd_check(args):
    meetings = load_meetings()
    current = today()
    warnings = collect_warnings(meetings, current)
    if not warnings:
        print("異常なし：期限切れ・期限間近の宿題はありません。")
        return 0
    print(f"警告：{len(warnings)}件")
    for meeting, no, a, why in warnings:
        print(f"⚠ {meeting.get('id', '')} の宿題{no}｜{a.get('title', '')}｜担当：{a.get('assignee', '')}｜期限 {a.get('due', '')}｜{why}")
    return 0


def main():
    global DATA_PATH
    p = argparse.ArgumentParser(description="会議係：打ち合わせの記録と、決まった事・宿題の追跡（個人データは扱いません）")
    p.add_argument("--data", default=DEFAULT_DATA, help="台帳ファイルの場所（既定：meetings.json）")
    sub = p.add_subparsers(dest="cmd")

    pa = sub.add_parser("add", help="会議の記録を登録する")
    pa.add_argument("--date", required=True, help="会議の日付 YYYY-MM-DD")
    pa.add_argument("--title", required=True, help="題名")
    pa.add_argument("--participants", required=True, help="参加（部署名・役割名だけ、カンマ区切り）")
    pa.add_argument("--agenda", default="", help="議題")
    pa.add_argument("--decisions", default="", help="決まった事（; 区切り）")
    pa.add_argument("--actions", default="", help="宿題（内容|担当|期限 を ; 区切り。完了分は |完了|完了日 を付けられる）")
    pa.set_defaults(func=cmd_add)

    pl = sub.add_parser("list", help="会議の一覧（日付順）")
    pl.set_defaults(func=cmd_list)

    psh = sub.add_parser("show", help="番号で会議の全文を表示")
    psh.add_argument("meeting_id", help="会議の番号（M-0001 など）")
    psh.set_defaults(func=cmd_show)

    pac = sub.add_parser("actions", help="未完了の宿題の一覧（期限の近い順）")
    pac.set_defaults(func=cmd_actions)

    pd = sub.add_parser("done", help="指定した会議の指定した宿題を完了にする")
    pd.add_argument("meeting_id", help="会議の番号（M-0001 など）")
    pd.add_argument("action_no", type=int, help="宿題の番号（1から）")
    pd.add_argument("--date", default="", help="完了日 YYYY-MM-DD（既定：今日）")
    pd.set_defaults(func=cmd_done)

    pc = sub.add_parser("check", help="警告の表示（期限切れ／期限間近の宿題）")
    pc.set_defaults(func=cmd_check)

    args = p.parse_args()
    DATA_PATH = args.data
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
