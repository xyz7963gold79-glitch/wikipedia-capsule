#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""progress.py — 進行係（職場のペースメーカー）

仕事（案件・作業）ごとに期限と手順を台帳に持ち、今どの仕事が
どこまで進んでいるか、どれが遅れているか、今日はどれを進めるべきかを
表示する道具です。総務本部の期限管理を道具にした物、という位置づけです。

【正直な線引き】
- AIの頭脳が自動で仕事を進める仕組みではありません。
  進み具合を記録し、遅れを表示する係です。
- 知らせる機能（通知）はありません。動かした時に表示するだけです。
- ペース判定は、期限と手順の割合による単純な目安です。
  仕事の難しさは測れません。

【設計の鉄則：個人データは扱いません】
記録する項目は、次のものだけです。
  id        仕事の番号（J-0001 のように自動で付ける）
  title     題名
  assignee  担当（部署名・AI名・役割名だけ）
  due       期限（YYYY-MM-DD）
  priority  優先度（高／中／低）
  steps     手順の並び（各手順に title／done／completed_date）
  created   作成日（YYYY-MM-DD）
  status    状態（進行中／完了）
  memo      分類メモ

個人名・住所・メールアドレス・電話番号などの項目は作りません。
担当・題名・手順・分類メモに、メールアドレスや電話番号らしい
文字列が入っていたら、登録を止めます。

使い方：
  python3 progress.py add --title 題名 --assignee 担当 --due 期限 --priority 優先度 --steps "手順1,手順2" [--memo 分類メモ]
  python3 progress.py step J-0001 1 [--date 完了日] [--undo]
  python3 progress.py list
  python3 progress.py today
  python3 progress.py check
  python3 progress.py pace
  python3 progress.py done J-0001

台帳ファイルは、このスクリプトと同じ場所の jobs.json です。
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
DEFAULT_DATA = os.path.join(BASE, "jobs.json")
DATA_PATH = DEFAULT_DATA

PRIORITIES = ["高", "中", "低"]
PRIORITY_RANK = {"高": 0, "中": 1, "低": 2}
STATUSES = ["進行中", "完了"]
ALLOWED_KEYS = {"id", "title", "assignee", "due", "priority", "steps",
                "created", "status", "memo"}
ALLOWED_STEP_KEYS = {"title", "done", "completed_date"}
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
    """担当・題名・手順・メモに個人データらしい文字列があれば止める。"""
    if text and (EMAIL_RE.search(text) or looks_like_phone(text)):
        print(f"エラー：{label}に、メールアドレスや電話番号らしい文字列が含まれています。")
        print("この台帳では個人データを記録しません。担当は部署名・AI名・役割名だけを書いてください。")
        return False
    return True


def empty_data():
    return {"name": "仕事の台帳（進行係）", "version": "0.1.0", "jobs": []}


def load_jobs():
    """台帳を読む。無ければ、空の台帳を自動で作る。"""
    if not os.path.exists(DATA_PATH):
        data = empty_data()
        save_jobs(data["jobs"])
        return []
    with open(DATA_PATH, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return data
    return data.get("jobs", [])


def save_jobs(jobs):
    data = empty_data()
    data["jobs"] = jobs
    data["updated"] = today().isoformat()
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def next_id(jobs):
    n = 0
    for job in jobs:
        m = re.match(r"J-(\d+)$", str(job.get("id", "")))
        if m:
            n = max(n, int(m.group(1)))
    return f"J-{n + 1:04d}"


def find_job(jobs, job_id):
    for job in jobs:
        if job.get("id") == job_id:
            return job
    return None


def progress_ratio(job):
    steps = job.get("steps", [])
    if not steps:
        return 0.0
    done = sum(1 for s in steps if s.get("done"))
    return done / len(steps)


def progress_percent(job):
    return int(round(progress_ratio(job) * 100))


def days_remaining(job, current=None):
    current = current or today()
    return (date.fromisoformat(job["due"]) - current).days


def pace_label(job, current=None):
    """ペース判定の単純な決め。

    期限切れは「遅れ」、期限3日以内で進み具合50%未満は「注意」、
    それ以外は「順調」。完了した仕事は「完了」と表示する。
    """
    if job.get("status") == "完了":
        return "完了"
    current = current or today()
    if days_remaining(job, current) < 0:
        return "遅れ"
    if days_remaining(job, current) <= NEAR_DAYS and progress_ratio(job) < 0.5:
        return "注意"
    return "順調"


def fmt_job(job, current=None, show_steps=False):
    current = current or today()
    rest = days_remaining(job, current)
    if job.get("status") == "完了":
        rest_text = "完了"
    elif rest < 0:
        rest_text = f"{-rest}日超過"
    elif rest == 0:
        rest_text = "今日が期限"
    else:
        rest_text = f"あと{rest}日"
    steps = job.get("steps", [])
    done = sum(1 for s in steps if s.get("done"))
    line = (f"{job.get('id', '')}｜{job.get('title', '')}｜担当：{job.get('assignee', '')}"
            f"｜期限 {job.get('due', '')}（{rest_text}）｜優先度：{job.get('priority', '')}"
            f"｜進み具合 {progress_percent(job)}%（手順 {done}/{len(steps)}）"
            f"｜状態：{job.get('status', '')}｜ペース：{pace_label(job, current)}")
    if job.get("memo"):
        line += f"｜メモ：{job['memo']}"
    lines = [line]
    if show_steps:
        for i, s in enumerate(steps, 1):
            mark = "完了" if s.get("done") else "未完了"
            day = f"（{s['completed_date']}）" if s.get("completed_date") else ""
            lines.append(f"    手順{i}：[{mark}] {s.get('title', '')}{day}")
    return "\n".join(lines)


# ---------- 命令 ----------

def cmd_add(args):
    steps = [s.strip() for s in args.steps.split(",") if s.strip()]
    if not args.title.strip():
        print("エラー：題名が空です。")
        return 1
    if not args.assignee.strip():
        print("エラー：担当が空です。部署名・AI名・役割名を書いてください。")
        return 1
    if not steps:
        print("エラー：手順がありません。--steps に、カンマ区切りで1つ以上書いてください。")
        return 1
    if parse_day(args.due, "期限") is None:
        return 1
    for label, text in (("題名", args.title), ("担当", args.assignee),
                        ("分類メモ", args.memo or "")):
        if not check_text(label, text):
            return 1
    for s in steps:
        if not check_text("手順", s):
            return 1
    jobs = load_jobs()
    job = {
        "id": next_id(jobs),
        "title": args.title.strip(),
        "assignee": args.assignee.strip(),
        "due": args.due,
        "priority": args.priority,
        "steps": [{"title": s, "done": False, "completed_date": ""} for s in steps],
        "created": today().isoformat(),
        "status": "進行中",
        "memo": (args.memo or "").strip(),
    }
    jobs.append(job)
    save_jobs(jobs)
    print(f"登録しました：{job['id']}／{job['title']}／担当：{job['assignee']}／期限 {job['due']}／優先度：{job['priority']}")
    print(f"  手順：{'／'.join(steps)}")
    return 0


def cmd_step(args):
    jobs = load_jobs()
    job = find_job(jobs, args.job_id)
    if job is None:
        print(f"エラー：仕事 {args.job_id} が台帳にありません。")
        return 1
    steps = job.get("steps", [])
    if not 1 <= args.step_no <= len(steps):
        print(f"エラー：{job['id']} の手順は {len(steps)} 件です。1〜{len(steps)} で指定してください。")
        return 1
    step = steps[args.step_no - 1]
    if args.undo:
        if not step.get("done"):
            print(f"エラー：{job['id']} の手順{args.step_no}「{step.get('title', '')}」は、まだ完了になっていません。")
            return 1
        step["done"] = False
        step["completed_date"] = ""
        if job.get("status") == "完了":
            job["status"] = "進行中"
            print(f"  {job['id']} の状態を「進行中」に戻しました。")
        save_jobs(jobs)
        print(f"取り消しました：{job['id']} の手順{args.step_no}「{step.get('title', '')}」")
        return 0
    if job.get("status") == "完了":
        print(f"エラー：{job['id']} は、すでに仕事全体が完了になっています。手順を進める場合は、先に手順の取り消しで状態を戻してください。")
        return 1
    if step.get("done"):
        print(f"エラー：{job['id']} の手順{args.step_no}「{step.get('title', '')}」は、すでに完了です（{step.get('completed_date', '')}）。")
        return 1
    done_day = today()
    if args.date:
        done_day = parse_day(args.date, "完了日")
        if done_day is None:
            return 1
    step["done"] = True
    step["completed_date"] = done_day.isoformat()
    save_jobs(jobs)
    print(f"手順を完了にしました：{job['id']} の手順{args.step_no}「{step.get('title', '')}」（完了日 {step['completed_date']}）")
    print(f"  進み具合：{progress_percent(job)}%（手順 {sum(1 for s in steps if s.get('done'))}/{len(steps)}）")
    return 0


def cmd_list(args):
    jobs = load_jobs()
    if not jobs:
        print("仕事の記録は、まだありません。")
        return 0
    current = today()
    ordered = sorted(jobs, key=lambda j: (j.get("due", ""), PRIORITY_RANK.get(j.get("priority"), 1), j.get("id", "")))
    for job in ordered:
        print(fmt_job(job, current, show_steps=True))
    print(f"合計：{len(jobs)}件")
    return 0


def cmd_today(args):
    jobs = [j for j in load_jobs() if j.get("status") != "完了"]
    if not jobs:
        print("進行中の仕事はありません。")
        return 0
    current = today()
    ordered = sorted(jobs, key=lambda j: (days_remaining(j, current),
                                           PRIORITY_RANK.get(j.get("priority"), 1),
                                           j.get("id", "")))
    print(f"今日（{current.isoformat()}）進めるべき物、優先順：")
    for i, job in enumerate(ordered, 1):
        print(f"{i}. {fmt_job(job, current)}")
    return 0


def collect_warnings(jobs, current):
    warnings = []
    for job in jobs:
        if job.get("status") == "完了":
            continue
        rest = days_remaining(job, current)
        if rest < 0:
            warnings.append((job, f"期限を {-rest} 日過ぎています"))
        elif rest <= NEAR_DAYS:
            warnings.append((job, f"期限まであと {rest} 日です"))
        steps = job.get("steps", [])
        if steps and not any(s.get("done") for s in steps):
            warnings.append((job, "手順が1つも進んでいません"))
    return warnings


def cmd_check(args):
    jobs = load_jobs()
    current = today()
    warnings = collect_warnings(jobs, current)
    if not warnings:
        print("異常なし：期限切れ・期限間近・手順が進んでいない仕事はありません。")
        return 0
    print(f"警告：{len(warnings)}件")
    for job, why in warnings:
        print(f"⚠ {job.get('id', '')}｜{job.get('title', '')}｜期限 {job.get('due', '')}｜進み具合 {progress_percent(job)}%｜{why}")
    return 0


def cmd_pace(args):
    jobs = load_jobs()
    current = today()
    total = len(jobs)
    completed = [j for j in jobs if j.get("status") == "完了"]
    active = [j for j in jobs if j.get("status") != "完了"]
    delayed = [j for j in active if pace_label(j, current) == "遅れ"]
    attention = [j for j in active if pace_label(j, current) == "注意"]
    print(f"仕事の総数：{total}件")
    print(f"完了：{len(completed)}件")
    print(f"進行中：{len(active)}件")
    if active:
        avg = sum(progress_ratio(j) for j in active) / len(active) * 100
        print(f"進行中の平均の進み具合：{avg:.1f}%")
    else:
        print("進行中の平均の進み具合：―（進行中の仕事はありません）")
    print(f"遅れている物：{len(delayed)}件")
    print(f"注意の物：{len(attention)}件")
    for job in delayed:
        print(f"  遅れ：{job.get('id', '')}｜{job.get('title', '')}｜期限 {job.get('due', '')}｜進み具合 {progress_percent(job)}%")
    return 0


def cmd_done(args):
    jobs = load_jobs()
    job = find_job(jobs, args.job_id)
    if job is None:
        print(f"エラー：仕事 {args.job_id} が台帳にありません。")
        return 1
    if job.get("status") == "完了":
        print(f"エラー：{job['id']} は、すでに完了になっています。")
        return 1
    job["status"] = "完了"
    save_jobs(jobs)
    print(f"仕事を完了にしました：{job['id']}／{job.get('title', '')}（進み具合 {progress_percent(job)}%）")
    return 0


def main():
    global DATA_PATH
    p = argparse.ArgumentParser(description="進行係：仕事の期限と手順の台帳。進み具合と遅れを表示する（個人データは扱いません）")
    p.add_argument("--data", default=DEFAULT_DATA, help="台帳ファイルの場所（既定：jobs.json）")
    sub = p.add_subparsers(dest="cmd")

    pa = sub.add_parser("add", help="仕事を登録する")
    pa.add_argument("--title", required=True, help="題名")
    pa.add_argument("--assignee", required=True, help="担当（部署名・AI名・役割名だけ）")
    pa.add_argument("--due", required=True, help="期限 YYYY-MM-DD")
    pa.add_argument("--priority", required=True, choices=PRIORITIES, help="優先度")
    pa.add_argument("--steps", required=True, help="手順の並び（カンマ区切り）")
    pa.add_argument("--memo", default="", help="分類メモ")
    pa.set_defaults(func=cmd_add)

    ps = sub.add_parser("step", help="指定した手順を完了にする（--undo で取り消し）")
    ps.add_argument("job_id", help="仕事の番号（J-0001 など）")
    ps.add_argument("step_no", type=int, help="手順の番号（1から）")
    ps.add_argument("--date", default="", help="完了日 YYYY-MM-DD（既定：今日）")
    ps.add_argument("--undo", action="store_true", help="完了を取り消す")
    ps.set_defaults(func=cmd_step)

    pl = sub.add_parser("list", help="全仕事の一覧（進み具合・期限・状態つき）")
    pl.set_defaults(func=cmd_list)

    pt = sub.add_parser("today", help="今日進めるべき物を優先順に表示")
    pt.set_defaults(func=cmd_today)

    pc = sub.add_parser("check", help="警告の表示（期限切れ／期限間近／手順が進んでいない）")
    pc.set_defaults(func=cmd_check)

    pp = sub.add_parser("pace", help="全体の集計")
    pp.set_defaults(func=cmd_pace)

    pd = sub.add_parser("done", help="仕事全体を完了にする")
    pd.add_argument("job_id", help="仕事の番号（J-0001 など）")
    pd.set_defaults(func=cmd_done)

    args = p.parse_args()
    DATA_PATH = args.data
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
