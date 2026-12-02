#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""recovery.py — 復旧係（止まった所から再開するための記録係）

長い仕事が途中で止まっても、最初からやり直さず「止まった所」から
再開できるようにする道具です。仕事ごとに目的と手順を台帳に持ち、
各手順の状態（未着手／実行中／完了／保留）と、止まった時の状況を
書く「再開メモ」を記録します。再開する時は、resume 命令で
「目的・完了した手順・止まった所・次の一手」を1枚の形で表示します。

進行係との違い：進行係は「期限と進み具合の見張り」です。
復旧係は期限を持ちません。「どこまでやったか、どこで止まったか、
次に何をするか」の記録と、再開の指示に特化した道具です。

【正直な線引き】
- これは、作業を自動で再開する仕組みではありません。
  再開するのは人やAIです。この道具は「どこまでやったか」の記録です。
- 記録していない手順は、復旧できません。止まる前に記録する事が前提です。
- 外部の状態（メールを送信済みか、公開済みか等）は、この道具の記録だけでは
  分かりません。再開の前に、記録と実物を突き合わせて確かめてください。
- 知らせる機能（通知）はありません。動かした時に表示するだけです。

【設計の鉄則：個人データは扱いません】
記録する項目は、次のものだけです。
  id        仕事の番号（R-0001 のように自動で付ける）
  title     題名
  purpose   目的（何のための仕事か）
  steps     手順の並び（各手順に title／state／completed_date／
              hold_reason／resume_memo）
  created   作成日（YYYY-MM-DD）
  status    状態（進行中／完了）
  memo      分類メモ

個人名・住所・メールアドレス・電話番号などの項目は作りません。
題名・目的・手順・分類メモ・再開メモ・保留の理由に、メールアドレスや
電話番号らしい文字列が入っていたら、登録を止めます。

使い方：
  python3 recovery.py new --title 題名 --purpose 目的 --steps "手順1,手順2" [--memo 分類メモ]
  python3 recovery.py start R-0001 [手順番号] [--memo 再開メモ]
  python3 recovery.py done R-0001 [手順番号] [--date 完了日] [--memo 再開メモ]
  python3 recovery.py hold R-0001 [手順番号] --reason 保留の理由 [--memo 再開メモ]
  python3 recovery.py memo R-0001 手順番号 --text 再開メモ
  python3 recovery.py resume R-0001
  python3 recovery.py status [R-0001]
  python3 recovery.py report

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
REPORT_DIR = os.path.join(BASE, "reports")

STEP_STATES = ["未着手", "実行中", "完了", "保留"]
STATUSES = ["進行中", "完了"]
ALLOWED_KEYS = {"id", "title", "purpose", "steps", "created", "status", "memo"}
ALLOWED_STEP_KEYS = {"title", "state", "completed_date", "hold_reason", "resume_memo"}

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
    """題名・目的・手順・メモ類に個人データらしい文字列があれば止める。"""
    if text and (EMAIL_RE.search(text) or looks_like_phone(text)):
        print(f"エラー：{label}に、メールアドレスや電話番号らしい文字列が含まれています。")
        print("この台帳では個人データを記録しません。題名・目的・メモには、連絡先を書かないでください。")
        return False
    return True


def empty_data():
    return {"name": "仕事の台帳（復旧係）", "version": "0.1.0", "jobs": []}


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
        m = re.match(r"R-(\d+)$", str(job.get("id", "")))
        if m:
            n = max(n, int(m.group(1)))
    return f"R-{n + 1:04d}"


def find_job(jobs, job_id):
    for job in jobs:
        if job.get("id") == job_id:
            return job
    return None


def progress_ratio(job):
    steps = job.get("steps", [])
    if not steps:
        return 0.0
    done = sum(1 for s in steps if s.get("state") == "完了")
    return done / len(steps)


def progress_percent(job):
    return int(round(progress_ratio(job) * 100))


def first_unfinished(job):
    """最初の未完了手順を (番号, 手順) で返す。無ければ (None, None)。"""
    for i, s in enumerate(job.get("steps", []), 1):
        if s.get("state") != "完了":
            return i, s
    return None, None


def running_step(job):
    """実行中の手順を (番号, 手順) で返す。無ければ (None, None)。"""
    for i, s in enumerate(job.get("steps", []), 1):
        if s.get("state") == "実行中":
            return i, s
    return None, None


def pick_step(job, step_no, prefer_running=False):
    """手順番号の指定を解決する。

    指定があればその手順。無ければ、prefer_running の時は実行中の手順、
    それも無ければ最初の未完了手順を返す。(番号, 手順, エラー文) の形。
    """
    steps = job.get("steps", [])
    if step_no is not None:
        if not 1 <= step_no <= len(steps):
            return None, None, f"エラー：{job['id']} の手順は {len(steps)} 件です。1〜{len(steps)} で指定してください。"
        return step_no, steps[step_no - 1], None
    if prefer_running:
        no, step = running_step(job)
        if step is not None:
            return no, step, None
    no, step = first_unfinished(job)
    if step is None:
        return None, None, f"エラー：{job['id']} の手順は、全て完了しています。"
    return no, step, None


def fmt_job(job, show_steps=False):
    steps = job.get("steps", [])
    done = sum(1 for s in steps if s.get("state") == "完了")
    line = (f"{job.get('id', '')}｜{job.get('title', '')}"
            f"｜進み具合 {progress_percent(job)}%（手順 {done}/{len(steps)}）"
            f"｜状態：{job.get('status', '')}")
    no, stopped = first_unfinished(job)
    if stopped is not None and job.get("status") != "完了":
        line += f"｜止まった所：手順{no}「{stopped.get('title', '')}」（{stopped.get('state', '')}）"
    if job.get("memo"):
        line += f"｜メモ：{job['memo']}"
    lines = [line]
    if show_steps:
        for i, s in enumerate(steps, 1):
            day = f"（{s['completed_date']}）" if s.get("completed_date") else ""
            lines.append(f"    手順{i}：[{s.get('state', '')}] {s.get('title', '')}{day}")
            if s.get("state") == "保留" and s.get("hold_reason"):
                lines.append(f"        保留の理由：{s['hold_reason']}")
            if s.get("resume_memo"):
                lines.append(f"        再開メモ：{s['resume_memo']}")
    return "\n".join(lines)


def resume_sheet(job):
    """再開表示の1枚。再開する人やAIが、そのまま読める形にする。"""
    steps = job.get("steps", [])
    lines = []
    lines.append("=" * 60)
    lines.append(f"再開の指示書：{job.get('id', '')}／{job.get('title', '')}")
    lines.append("=" * 60)
    lines.append(f"目的：{job.get('purpose', '')}")
    lines.append(f"進み具合：{progress_percent(job)}%（手順 {sum(1 for s in steps if s.get('state') == '完了')}/{len(steps)} 完了）")
    lines.append("")
    lines.append("■ 完了した手順")
    done_steps = [(i, s) for i, s in enumerate(steps, 1) if s.get("state") == "完了"]
    if done_steps:
        for i, s in done_steps:
            day = f"（{s['completed_date']}）" if s.get("completed_date") else ""
            lines.append(f"  手順{i}：{s.get('title', '')}{day}")
            if s.get("resume_memo"):
                lines.append(f"      再開メモ：{s['resume_memo']}")
    else:
        lines.append("  （まだありません）")
    lines.append("")
    no, stopped = first_unfinished(job)
    if stopped is None:
        lines.append("■ 止まった所")
        lines.append("  ありません。全ての手順が完了しています。")
        lines.append("")
        lines.append("■ 次の一手")
        lines.append("  この仕事は完了しています。新しい仕事は new で登録してください。")
    else:
        lines.append("■ 止まった所")
        lines.append(f"  手順{no}：{stopped.get('title', '')}（状態：{stopped.get('state', '')}）")
        if stopped.get("state") == "保留" and stopped.get("hold_reason"):
            lines.append(f"  保留の理由：{stopped['hold_reason']}")
        if stopped.get("resume_memo"):
            lines.append(f"  再開メモ：{stopped['resume_memo']}")
        held = [(i, s) for i, s in enumerate(steps, 1)
                if s.get("state") == "保留" and i != no]
        if held:
            lines.append("")
            lines.append("■ 他の保留中の手順")
            for i, s in held:
                lines.append(f"  手順{i}：{s.get('title', '')}｜理由：{s.get('hold_reason', '')}")
        lines.append("")
        lines.append("■ 次の一手")
        if stopped.get("state") == "保留":
            lines.append("  まず保留の理由を確認してください。解消していれば start で再開できます。")
            lines.append(f"  python3 recovery.py start {job.get('id', '')} {no}")
        else:
            lines.append(f"  手順{no}「{stopped.get('title', '')}」から再開してください。")
            lines.append(f"  進んだら：python3 recovery.py done {job.get('id', '')} {no}")
    lines.append("")
    lines.append("※ 外部の状態（送信済み・公開済み等）は、記録と実物を突き合わせて")
    lines.append("  確かめてから再開してください。この道具は自動では再開しません。")
    return "\n".join(lines)


# ---------- 命令 ----------

def cmd_new(args):
    steps = [s.strip() for s in args.steps.split(",") if s.strip()]
    if not args.title.strip():
        print("エラー：題名が空です。")
        return 1
    if not args.purpose.strip():
        print("エラー：目的が空です。何のための仕事かを書いてください（再開の時に目的を見失わないためです）。")
        return 1
    if not steps:
        print("エラー：手順がありません。--steps に、カンマ区切りで1つ以上書いてください。")
        return 1
    for label, text in (("題名", args.title), ("目的", args.purpose),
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
        "purpose": args.purpose.strip(),
        "steps": [{"title": s, "state": "未着手", "completed_date": "",
                   "hold_reason": "", "resume_memo": ""} for s in steps],
        "created": today().isoformat(),
        "status": "進行中",
        "memo": (args.memo or "").strip(),
    }
    jobs.append(job)
    save_jobs(jobs)
    print(f"登録しました：{job['id']}／{job['title']}")
    print(f"  目的：{job['purpose']}")
    print(f"  手順：{'／'.join(steps)}")
    return 0


def cmd_start(args):
    if args.memo and not check_text("再開メモ", args.memo):
        return 1
    jobs = load_jobs()
    job = find_job(jobs, args.job_id)
    if job is None:
        print(f"エラー：仕事 {args.job_id} が台帳にありません。")
        return 1
    if job.get("status") == "完了":
        print(f"エラー：{job['id']} は、すでに仕事全体が完了になっています。")
        return 1
    no, step, err = pick_step(job, args.step_no)
    if err:
        print(err)
        return 1
    if step.get("state") == "完了":
        print(f"エラー：{job['id']} の手順{no}「{step.get('title', '')}」は、すでに完了です。")
        return 1
    if step.get("state") == "実行中":
        print(f"エラー：{job['id']} の手順{no}「{step.get('title', '')}」は、すでに実行中です。")
        return 1
    was_hold = step.get("state") == "保留"
    step["state"] = "実行中"
    if was_hold:
        step["hold_reason"] = ""
    if args.memo:
        step["resume_memo"] = args.memo.strip()
    save_jobs(jobs)
    print(f"実行中にしました：{job['id']} の手順{no}「{step.get('title', '')}」" + ("（保留から再開）" if was_hold else ""))
    print(f"  進み具合：{progress_percent(job)}%")
    return 0


def cmd_done(args):
    if args.memo and not check_text("再開メモ", args.memo):
        return 1
    jobs = load_jobs()
    job = find_job(jobs, args.job_id)
    if job is None:
        print(f"エラー：仕事 {args.job_id} が台帳にありません。")
        return 1
    if job.get("status") == "完了":
        print(f"エラー：{job['id']} は、すでに仕事全体が完了になっています。")
        return 1
    no, step, err = pick_step(job, args.step_no, prefer_running=True)
    if err:
        print(err)
        return 1
    if step.get("state") == "完了":
        print(f"エラー：{job['id']} の手順{no}「{step.get('title', '')}」は、すでに完了です（{step.get('completed_date', '')}）。")
        return 1
    done_day = today()
    if args.date:
        done_day = parse_day(args.date, "完了日")
        if done_day is None:
            return 1
    step["state"] = "完了"
    step["completed_date"] = done_day.isoformat()
    step["hold_reason"] = ""
    if args.memo:
        step["resume_memo"] = args.memo.strip()
    steps = job.get("steps", [])
    all_done = all(s.get("state") == "完了" for s in steps)
    if all_done:
        job["status"] = "完了"
    save_jobs(jobs)
    print(f"手順を完了にしました：{job['id']} の手順{no}「{step.get('title', '')}」（完了日 {step['completed_date']}）")
    print(f"  進み具合：{progress_percent(job)}%（手順 {sum(1 for s in steps if s.get('state') == '完了')}/{len(steps)}）")
    if all_done:
        print(f"  全ての手順が完了しました。{job['id']} は「完了」です。お疲れさまでした。")
    else:
        nno, nxt = first_unfinished(job)
        print(f"  次の手順：手順{nno}「{nxt.get('title', '')}」（状態：{nxt.get('state', '')}）")
    return 0


def cmd_hold(args):
    if not args.reason.strip():
        print("エラー：保留の理由が空です。--reason に理由を書いてください（再開の時に必要です）。")
        return 1
    if not check_text("保留の理由", args.reason):
        return 1
    if args.memo and not check_text("再開メモ", args.memo):
        return 1
    jobs = load_jobs()
    job = find_job(jobs, args.job_id)
    if job is None:
        print(f"エラー：仕事 {args.job_id} が台帳にありません。")
        return 1
    if job.get("status") == "完了":
        print(f"エラー：{job['id']} は、すでに仕事全体が完了になっています。")
        return 1
    no, step, err = pick_step(job, args.step_no, prefer_running=True)
    if err:
        print(err)
        return 1
    if step.get("state") == "完了":
        print(f"エラー：{job['id']} の手順{no}「{step.get('title', '')}」は、すでに完了です。保留にはできません。")
        return 1
    step["state"] = "保留"
    step["hold_reason"] = args.reason.strip()
    if args.memo:
        step["resume_memo"] = args.memo.strip()
    save_jobs(jobs)
    print(f"保留にしました：{job['id']} の手順{no}「{step.get('title', '')}」")
    print(f"  理由：{step['hold_reason']}")
    print(f"  再開する時は：python3 recovery.py resume {job['id']}")
    return 0


def cmd_memo(args):
    if not check_text("再開メモ", args.text):
        return 1
    jobs = load_jobs()
    job = find_job(jobs, args.job_id)
    if job is None:
        print(f"エラー：仕事 {args.job_id} が台帳にありません。")
        return 1
    no, step, err = pick_step(job, args.step_no)
    if err:
        print(err)
        return 1
    step["resume_memo"] = args.text.strip()
    save_jobs(jobs)
    print(f"再開メモを記録しました：{job['id']} の手順{no}「{step.get('title', '')}」")
    print(f"  {step['resume_memo']}")
    return 0


def cmd_resume(args):
    jobs = load_jobs()
    job = find_job(jobs, args.job_id)
    if job is None:
        print(f"エラー：仕事 {args.job_id} が台帳にありません。")
        return 1
    print(resume_sheet(job))
    return 0


def cmd_status(args):
    jobs = load_jobs()
    if args.job_id:
        job = find_job(jobs, args.job_id)
        if job is None:
            print(f"エラー：仕事 {args.job_id} が台帳にありません。")
            return 1
        print(f"目的：{job.get('purpose', '')}")
        print(fmt_job(job, show_steps=True))
        return 0
    if not jobs:
        print("仕事の記録は、まだありません。")
        return 0
    for job in jobs:
        print(fmt_job(job))
    print(f"合計：{len(jobs)}件")
    return 0


def cmd_report(args):
    jobs = load_jobs()
    os.makedirs(REPORT_DIR, exist_ok=True)
    day = today().isoformat()
    path = os.path.join(REPORT_DIR, f"復旧報告書-{day}.md")
    lines = []
    lines.append(f"# 復旧報告書（{day}）")
    lines.append("")
    lines.append(f"仕事の総数：{len(jobs)}件")
    lines.append("")
    if not jobs:
        lines.append("仕事の記録は、まだありません。")
    for job in jobs:
        steps = job.get("steps", [])
        done = sum(1 for s in steps if s.get("state") == "完了")
        lines.append(f"## {job.get('id', '')}｜{job.get('title', '')}")
        lines.append("")
        lines.append(f"- 目的：{job.get('purpose', '')}")
        lines.append(f"- 状態：{job.get('status', '')}｜進み具合 {progress_percent(job)}%（手順 {done}/{len(steps)}）")
        if job.get("memo"):
            lines.append(f"- 分類メモ：{job['memo']}")
        lines.append("")
        lines.append("| 手順 | 状態 | 完了日 | 保留の理由 | 再開メモ |")
        lines.append("|---|---|---|---|---|")
        for i, s in enumerate(steps, 1):
            lines.append(f"| {i}. {s.get('title', '')} | {s.get('state', '')} | "
                         f"{s.get('completed_date', '')} | {s.get('hold_reason', '')} | "
                         f"{s.get('resume_memo', '')} |")
        lines.append("")
        no, stopped = first_unfinished(job)
        if stopped is not None and job.get("status") != "完了":
            lines.append(f"止まった所：手順{no}「{stopped.get('title', '')}」（{stopped.get('state', '')}）")
            lines.append("")
    lines.append("※ この報告書は記録の写しです。外部の状態（送信済み・公開済み等）は、")
    lines.append("  記録と実物を突き合わせて確かめてください。")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"報告書を書きました：{path}")
    return 0


def main():
    global DATA_PATH
    p = argparse.ArgumentParser(description="復旧係：止まった所の記録と、再開の指示を表示する（個人データは扱いません）")
    p.add_argument("--data", default=DEFAULT_DATA, help="台帳ファイルの場所（既定：jobs.json）")
    sub = p.add_subparsers(dest="cmd")

    pn = sub.add_parser("new", help="仕事を作る（題名・目的・手順を登録）")
    pn.add_argument("--title", required=True, help="題名")
    pn.add_argument("--purpose", required=True, help="目的（何のための仕事か）")
    pn.add_argument("--steps", required=True, help="手順の並び（カンマ区切り）")
    pn.add_argument("--memo", default="", help="分類メモ")
    pn.set_defaults(func=cmd_new)

    pst = sub.add_parser("start", help="手順を実行中にする（番号を省略すると最初の未完了手順）")
    pst.add_argument("job_id", help="仕事の番号（R-0001 など）")
    pst.add_argument("step_no", nargs="?", type=int, help="手順の番号（1から。省略可）")
    pst.add_argument("--memo", default="", help="再開メモ（止まった時の状況・中間成果物の置き場所）")
    pst.set_defaults(func=cmd_start)

    pdn = sub.add_parser("done", help="手順を完了にし、次の手順を示す")
    pdn.add_argument("job_id", help="仕事の番号（R-0001 など）")
    pdn.add_argument("step_no", nargs="?", type=int, help="手順の番号（1から。省略すると実行中の手順）")
    pdn.add_argument("--date", default="", help="完了日 YYYY-MM-DD（既定：今日）")
    pdn.add_argument("--memo", default="", help="再開メモ（成果物の置き場所など）")
    pdn.set_defaults(func=cmd_done)

    ph = sub.add_parser("hold", help="手順を保留にし、理由を記録する")
    ph.add_argument("job_id", help="仕事の番号（R-0001 など）")
    ph.add_argument("step_no", nargs="?", type=int, help="手順の番号（1から。省略すると実行中の手順）")
    ph.add_argument("--reason", required=True, help="保留の理由")
    ph.add_argument("--memo", default="", help="再開メモ")
    ph.set_defaults(func=cmd_hold)

    pm = sub.add_parser("memo", help="手順に再開メモを記録する")
    pm.add_argument("job_id", help="仕事の番号（R-0001 など）")
    pm.add_argument("step_no", type=int, help="手順の番号（1から）")
    pm.add_argument("--text", required=True, help="再開メモの文章")
    pm.set_defaults(func=cmd_memo)

    pr = sub.add_parser("resume", help="再開用の表示（目的・完了した手順・止まった所・次の一手）")
    pr.add_argument("job_id", help="仕事の番号（R-0001 など）")
    pr.set_defaults(func=cmd_resume)

    ps = sub.add_parser("status", help="一覧と進み具合％（番号を指定すると詳細）")
    ps.add_argument("job_id", nargs="?", help="仕事の番号（省略すると全件の一覧）")
    ps.set_defaults(func=cmd_status)

    prp = sub.add_parser("report", help="報告書を reports/ に出力する")
    prp.set_defaults(func=cmd_report)

    args = p.parse_args()
    DATA_PATH = args.data
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
