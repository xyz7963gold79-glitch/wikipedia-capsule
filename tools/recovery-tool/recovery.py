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
  python3 recovery.py run R-0001 [--budget-min 時間予算（分）] [--target 対象パス ...]
  python3 recovery.py proof R-0001 --target 対象パス [--target 対象パス ...]
  python3 recovery.py verify R-0001 [--target 対象パス ...]

【v0.2.0 の追加：時間予算つき処理と内容証明】
共通基盤 ais_pipeline.py（同じフォルダに同梱）を使います。

- run（時間予算つきチャンク処理）：未完了の手順を順に処理し、各手順を
  完了として台帳へ記録していきます。--budget-min で時間予算（分）を
  付けると、予算が尽きた時点で、状態を台帳に残したままきれいに止まります。
  その時の終了コードは 75 です。これは「予算切れで止まった。
  再実行で続きから」という約束の番号です。同じ run を再実行すれば、
  未処理の手順から再開します（完了済みの手順は処理し直しません）。
  保留中の手順は run では処理しません（理由の確認が先です）。
  なお run が進めるのは台帳の記録です。各手順の実際の作業
  （ファイルの作成・送信など）は、従来どおり人やAIが外で行ってください。
- proof／verify（内容証明）：復旧の対象（ファイルやフォルダ）について、
  件数・合計バイト数・Merkleルートの証明を台帳へ記録し（proof）、
  復旧後に同じ物差しで照合して「中身が元どおりか」を確かめます（verify）。
  合否はこの3点だけで決めます。ファイル全体のハッシュは参考として
  記録するだけで、合否には使いません（ais_pipeline.py の決めを引き継ぎ）。

台帳ファイルは、このスクリプトと同じ場所の jobs.json です。
初回に自動で作ります。--data で別のファイルを指定できます（試験用）。
旧い台帳（証明の記録が無い仕事）も、そのまま読めます（後方互換）。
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

# 共通基盤（同じフォルダに同梱した ais_pipeline.py）を使う。
# 時間予算つき処理（Budget / run_chunked／終了コード75）と、
# 内容証明（content_proof / verify_proof）の出どころです。
sys.path.insert(0, BASE)
from ais_pipeline import EXIT_BUDGET, Budget, content_proof, run_chunked, verify_proof

VERSION = "0.2.0"
DEFAULT_DATA = os.path.join(BASE, "jobs.json")
DATA_PATH = DEFAULT_DATA
REPORT_DIR = os.path.join(BASE, "reports")

STEP_STATES = ["未着手", "実行中", "完了", "保留"]
STATUSES = ["進行中", "完了"]
ALLOWED_KEYS = {"id", "title", "purpose", "steps", "created", "status", "memo",
                "proof", "last_verify"}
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
    return {"name": "仕事の台帳（復旧係）", "version": VERSION, "jobs": []}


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


# ---------- 内容証明の助け ----------

def collect_files(targets):
    """対象パス（ファイル／フォルダ）の並びを、ファイルの並びへ広げる。

    フォルダは中身を再帰的に、名前順で広げます。
    戻り値は (ファイルの並び, エラー文)。エラーがあれば並びは None。
    """
    files = []
    for t in targets:
        if os.path.isfile(t):
            files.append(t)
        elif os.path.isdir(t):
            for root, dirs, names in os.walk(t):
                dirs.sort()
                for name in sorted(names):
                    files.append(os.path.join(root, name))
        else:
            return None, f"エラー：対象が見つかりません：{t}"
    if not files:
        return None, "エラー：対象にファイルが1つもありません。"
    return files, None


def fmt_proof(proof):
    root = str(proof.get("merkle_root", ""))
    return (f"件数 {proof.get('count')}／合計 {proof.get('total_bytes')} バイト"
            f"／Merkleルート {root[:16]}…（記録日 {proof.get('recorded', '')}）")


def record_proof(job, targets):
    """対象の内容証明を作って仕事へ記録する。(証明, エラー文) を返す。"""
    files, err = collect_files(targets)
    if err:
        return None, err
    proof = content_proof(files)
    proof["targets"] = list(targets)
    proof["files"] = files
    proof["recorded"] = today().isoformat()
    job["proof"] = proof
    return proof, None


def verify_job_targets(job, targets):
    """記録済みの証明と、今の対象を照合する。(一致か, 違いの一覧, エラー文)。"""
    proof = job.get("proof")
    if not proof:
        return None, None, (f"エラー：{job['id']} には、内容証明の記録がまだありません。"
                            "先に proof で記録してください。")
    files, err = collect_files(targets)
    if err:
        return None, None, err
    ok, diffs = verify_proof(files, proof)
    job["last_verify"] = {"date": today().isoformat(), "ok": ok, "diffs": diffs}
    return ok, diffs, None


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
        if job.get("proof"):
            print(f"    内容証明：{fmt_proof(job['proof'])}")
            lv = job.get("last_verify") or {}
            if lv:
                print(f"    最後の照合：{lv.get('date', '')}｜"
                      + ("一致（元どおり）" if lv.get("ok") else "不一致"))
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
        if job.get("proof"):
            lines.append(f"- 内容証明：{fmt_proof(job['proof'])}")
            lv = job.get("last_verify") or {}
            if lv:
                lines.append(f"- 最後の照合：{lv.get('date', '')}｜"
                             + ("一致（元どおり）" if lv.get("ok") else "不一致"))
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


def cmd_proof(args):
    jobs = load_jobs()
    job = find_job(jobs, args.job_id)
    if job is None:
        print(f"エラー：仕事 {args.job_id} が台帳にありません。")
        return 1
    proof, err = record_proof(job, args.target)
    if err:
        print(err)
        return 1
    save_jobs(jobs)
    print(f"内容証明を記録しました：{job['id']}")
    print(f"  {fmt_proof(proof)}")
    print("  合否の物差しは件数・合計バイト数・Merkleルートです（ファイル全体のハッシュは参考記録で、合否には使いません）。")
    return 0


def cmd_verify(args):
    jobs = load_jobs()
    job = find_job(jobs, args.job_id)
    if job is None:
        print(f"エラー：仕事 {args.job_id} が台帳にありません。")
        return 1
    targets = args.target or (job.get("proof") or {}).get("targets") or []
    if not targets:
        print("エラー：照合する対象が指定されておらず、記録済みの対象もありません。--target で指定してください。")
        return 1
    ok, diffs, err = verify_job_targets(job, targets)
    if err:
        print(err)
        return 1
    save_jobs(jobs)
    if ok:
        print(f"照合の結果：一致しました。{job['id']} の対象は、記録した証明と中身が同じです（元どおりです）。")
        print(f"  {fmt_proof(job['proof'])}")
        return 0
    print(f"照合の結果：一致しませんでした。{job['id']} の対象は、記録した証明と中身が違います。")
    for d in diffs:
        print(f"  - {d}")
    return 1


def cmd_run(args):
    """時間予算つきチャンク処理で、未完了手順の記録を順に進める。

    予算が尽きたら、状態を台帳に残して終了コード75で止まる
    （再実行で未処理分から再開できる、という約束）。
    --target があり、全手順が終わったら、記録済みの内容証明と照合する。
    """
    if args.budget_min is not None and args.budget_min < 0:
        print("エラー：--budget-min は0以上で指定してください。")
        return 1
    jobs = load_jobs()
    job = find_job(jobs, args.job_id)
    if job is None:
        print(f"エラー：仕事 {args.job_id} が台帳にありません。")
        return 1
    if job.get("status") == "完了":
        print(f"エラー：{job['id']} は、すでに仕事全体が完了になっています。")
        return 1

    targets = args.target or []
    if targets:
        files, err = collect_files(targets)
        if err:
            print(err)
            return 1
        if not job.get("proof"):
            proof, err = record_proof(job, targets)
            if err:
                print(err)
                return 1
            save_jobs(jobs)
            print(f"復旧前の内容証明を記録しました：{fmt_proof(proof)}")
        else:
            print(f"記録済みの内容証明を使います：{fmt_proof(job['proof'])}")

    steps = job.get("steps", [])
    held = [(i, s) for i, s in enumerate(steps, 1) if s.get("state") == "保留"]
    items = [(i, s) for i, s in enumerate(steps, 1)
             if s.get("state") != "完了" and s.get("state") != "保留"]
    if not items and not held:
        print(f"{job['id']} の手順は、全て完了しています。")
        return 0

    budget = Budget(minutes=args.budget_min) if args.budget_min is not None else Budget()

    def process(item):
        no, step = item
        step["state"] = "完了"
        step["completed_date"] = today().isoformat()
        step["hold_reason"] = ""
        save_jobs(jobs)  # 1件ごとに台帳へ残す（途中で止まっても壊れない）
        print(f"  処理しました：手順{no}「{step.get('title', '')}」")

    done_items, failed_items, rest = run_chunked(items, process, budget)

    if failed_items:
        for no, step in failed_items:
            print(f"  処理できませんでした：手順{no}「{step.get('title', '')}」（この1件だけ止めました）")

    if rest:
        save_jobs(jobs)
        print(f"時間予算が尽きました。{job['id']} はここで止まります"
              f"（処理 {len(done_items)} 件／残り {len(rest)} 件）。")
        print(f"  状態は台帳に残してあります。同じ命令を再実行すると、未処理の手順から再開します。")
        print(f"  終了コード {EXIT_BUDGET} は「予算切れで止まった。再実行で続きから」の約束です。")
        return EXIT_BUDGET

    if held:
        print(f"保留中の手順が {len(held)} 件あります。run では処理しません"
              "（理由を確認し、start で再開してください）。")
        for no, step in held:
            print(f"  手順{no}「{step.get('title', '')}」｜理由：{step.get('hold_reason', '')}")
        return 0

    job["status"] = "完了"
    save_jobs(jobs)
    print(f"全ての手順を処理しました。{job['id']} は「完了」です"
          f"（進み具合 {progress_percent(job)}%）。")

    if targets and job.get("proof"):
        ok, diffs, err = verify_job_targets(job, targets)
        if err:
            print(err)
            return 1
        save_jobs(jobs)
        if ok:
            print("復旧後の照合：一致しました。対象の中身は、記録した証明どおりです（元どおりです）。")
            return 0
        print("復旧後の照合：一致しませんでした。対象の中身が、記録した証明と違います。")
        for d in diffs:
            print(f"  - {d}")
        return 1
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

    prn = sub.add_parser("run", help="時間予算つきで未完了手順の記録を順に進める（予算切れは終了コード75＝再実行で続きから）")
    prn.add_argument("job_id", help="仕事の番号（R-0001 など）")
    prn.add_argument("--budget-min", type=float, default=None,
                     help="時間予算（分）。尽きたら状態を台帳に残して終了コード75で止まります（省略すると無制限）")
    prn.add_argument("--target", action="append", default=[],
                     help="復旧の対象（ファイル／フォルダ）。複数指定できます。証明が無ければ復旧前に記録し、全手順の完了後に照合します")
    prn.set_defaults(func=cmd_run)

    ppr = sub.add_parser("proof", help="対象の内容証明（件数・合計バイト数・Merkleルート）を台帳へ記録する")
    ppr.add_argument("job_id", help="仕事の番号（R-0001 など）")
    ppr.add_argument("--target", action="append", required=True,
                     help="対象（ファイル／フォルダ）。複数指定できます")
    ppr.set_defaults(func=cmd_proof)

    pvf = sub.add_parser("verify", help="対象が記録した内容証明と中身が同じか照合する")
    pvf.add_argument("job_id", help="仕事の番号（R-0001 など）")
    pvf.add_argument("--target", action="append", default=[],
                     help="対象（ファイル／フォルダ）。省略すると、証明を記録した時の対象を使います")
    pvf.set_defaults(func=cmd_verify)

    args = p.parse_args()
    DATA_PATH = args.data
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
