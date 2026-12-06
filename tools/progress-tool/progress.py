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
  steps     手順の並び（各手順に title／done／completed_date／claim／history）
            claim は手順の占有（worker／until_epoch／until_text／claimed_at、
            占有が無ければ None）、history は占有・解放・引き継ぎ・完了の履歴
  created   作成日（YYYY-MM-DD）
  status    状態（進行中／完了）
  memo      分類メモ

版 0.2.0 から、手順を「段階（係）」として扱い、手順ごとに担当（ワーカー）の
占有（claim、期限つき）を記録できるようになりました。占有の期限が切れた
手順は、他の担当が引き継げます。占有の判定（他の担当が占有中は取れない、
期限切れは取れる）は、同梱の ais_pipeline.py（Pipeline）の仕組みを使います。
旧版（0.1.0）の台帳は、claim／history が無い手順もそのまま読めます。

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
  python3 progress.py flow J-0001
  python3 progress.py claim J-0001 2 --worker 担当名 [--ttl-minutes 分]
  python3 progress.py release J-0001 2 [--worker 担当名]
  python3 progress.py handoff [--worker 新しい担当名] [J-0001 手順番号]

台帳ファイルは、このスクリプトと同じ場所の jobs.json です。
初回に自動で作ります。--data で別のファイルを指定できます（試験用）。
"""
import argparse
import json
import os
import re
import sys
import time
from datetime import date, datetime

# 同梱の共通基盤（段階パイプライン／占有リース）。販売パッケージは
# 単体で動く形が決めのため、progress.py と同じフォルダに置いて import する。
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ais_pipeline import Pipeline  # noqa: E402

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
VERSION = "0.2.0"
ALLOWED_KEYS = {"id", "title", "assignee", "due", "priority", "steps",
                "created", "status", "memo"}
ALLOWED_STEP_KEYS = {"title", "done", "completed_date", "claim", "history"}
ALLOWED_CLAIM_KEYS = {"worker", "until_epoch", "until_text", "claimed_at"}
ALLOWED_HISTORY_KEYS = {"action", "worker", "at", "note"}
DEFAULT_CLAIM_TTL_MINUTES = 60  # 占有の期限の既定（Pipeline の既定＝1時間と同じ）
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
    return {"name": "仕事の台帳（進行係）", "version": VERSION, "jobs": []}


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


# ---------- 手順の段階・占有（ais_pipeline.Pipeline の考え方） ----------

def now_text():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def claim_expired(step, now_epoch=None):
    """手順の占有が期限切れかどうか。占有が無ければ False。"""
    claim = step.get("claim")
    if not claim:
        return False
    now_epoch = time.time() if now_epoch is None else now_epoch
    return float(claim.get("until_epoch", 0)) <= now_epoch


def step_stage(step, now_epoch=None):
    """手順の段階表示：完了／占有中／期限切れ（引き継ぎ可）／未着手。"""
    if step.get("done"):
        return "完了"
    claim = step.get("claim")
    if claim:
        if claim_expired(step, now_epoch):
            return "期限切れ（引き継ぎ可）"
        return "占有中"
    return "未着手"


def add_history(step, action, worker="", note=""):
    step.setdefault("history", []).append(
        {"action": action, "worker": worker, "at": now_text(), "note": note})


def _step_pipeline(step):
    """1手順分の占有判定を ais_pipeline.Pipeline に任せるための受け渡し。

    Pipeline は「仕事1件＝現在の段階1つ」の形なので、手順1つを
    段階 "step" にいる1件として渡し、claim／release の判定結果だけを
    台帳（jobs.json）の手順へ書き戻す。Pipeline の保存先は使わない
    （保存は進行係の save_jobs が担う）ため、save は空に差し替える。
    """
    pipe = Pipeline.__new__(Pipeline)
    pipe.path = DATA_PATH
    pipe.stages = ["step"]
    pipe.claim_ttl = {}
    pipe.save = lambda: None
    claim = step.get("claim")
    pipe_claim = None
    if claim:
        pipe_claim = {"worker": claim.get("worker", ""),
                      "until": float(claim.get("until_epoch", 0))}
    key = "step"
    pipe.state = {key: {"stage": "step", "claim": pipe_claim,
                        "history": list(step.get("history", [])),
                        "updated": ""}}
    return pipe, key


def _write_back_claim(step, pipe, key):
    """Pipeline 側の占有を、手順の claim（台帳の形）へ書き戻す。"""
    pipe_claim = pipe.state[key].get("claim")
    if not pipe_claim:
        step["claim"] = None
        return
    until = float(pipe_claim.get("until", 0))
    step["claim"] = {
        "worker": pipe_claim.get("worker", ""),
        "until_epoch": until,
        "until_text": datetime.fromtimestamp(until).strftime("%Y-%m-%d %H:%M:%S"),
        "claimed_at": now_text(),
    }


def try_claim_step(step, worker, ttl_minutes):
    """Pipeline の決めで手順を占有する。取れたら True。"""
    pipe, key = _step_pipeline(step)
    ok = pipe.claim(key, "step", worker, ttl=ttl_minutes * 60)
    if ok:
        _write_back_claim(step, pipe, key)
    return ok


def try_release_step(step, worker=None):
    """Pipeline の決めで手順の占有を解放する。解放できたら True。

    worker を指定した場合、占有者本人でなければ解放しない。
    """
    claim = step.get("claim")
    if not claim:
        return False
    if worker and claim.get("worker") != worker:
        return False
    pipe, key = _step_pipeline(step)
    pipe.release(key, worker)
    _write_back_claim(step, pipe, key)
    return step.get("claim") is None


def expired_claims(jobs, now_epoch=None):
    """期限切れの占有の一覧。(job, 手順番号, step) の並びで返す。"""
    now_epoch = time.time() if now_epoch is None else now_epoch
    out = []
    for job in jobs:
        if job.get("status") == "完了":
            continue
        for i, step in enumerate(job.get("steps", []), 1):
            if step.get("done"):
                continue
            if step.get("claim") and claim_expired(step, now_epoch):
                out.append((job, i, step))
    return out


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
            claim = s.get("claim")
            claim_text = ""
            if claim and not s.get("done"):
                claim_text = (f"｜占有：{claim.get('worker', '')}"
                              f"（{claim.get('until_text', '')}まで）")
            lines.append(f"    手順{i}：[{mark}] {s.get('title', '')}{day}{claim_text}")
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
        "steps": [{"title": s, "done": False, "completed_date": "",
                   "claim": None, "history": []} for s in steps],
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
        add_history(step, "undo", note="手順の完了を取り消し")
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
    if step.get("claim"):
        add_history(step, "complete",
                    worker=step["claim"].get("worker", ""),
                    note="手順の完了に伴い占有を解放")
        step["claim"] = None
    else:
        add_history(step, "complete", note="手順を完了")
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


def _find_job_step(jobs, job_id, step_no):
    """仕事と手順を引く。無ければエラーを表示して (None, None) を返す。"""
    job = find_job(jobs, job_id)
    if job is None:
        print(f"エラー：仕事 {job_id} が台帳にありません。")
        return None, None
    steps = job.get("steps", [])
    if not 1 <= step_no <= len(steps):
        print(f"エラー：{job['id']} の手順は {len(steps)} 件です。1〜{len(steps)} で指定してください。")
        return None, None
    return job, steps[step_no - 1]


def cmd_flow(args):
    jobs = load_jobs()
    job = find_job(jobs, args.job_id)
    if job is None:
        print(f"エラー：仕事 {args.job_id} が台帳にありません。")
        return 1
    print(fmt_job(job, today()))
    now_epoch = time.time()
    for i, step in enumerate(job.get("steps", []), 1):
        stage = step_stage(step, now_epoch)
        line = f"  手順{i}：[{stage}] {step.get('title', '')}"
        if step.get("done") and step.get("completed_date"):
            line += f"（完了日 {step['completed_date']}）"
        claim = step.get("claim")
        if claim and not step.get("done"):
            line += (f"｜占有：{claim.get('worker', '')}"
                     f"（{claim.get('claimed_at', '')} から "
                     f"{claim.get('until_text', '')} まで）")
        print(line)
        for h in step.get("history", []):
            note = f"｜{h['note']}" if h.get("note") else ""
            worker = f"｜担当：{h['worker']}" if h.get("worker") else ""
            print(f"      履歴：{h.get('at', '')}｜{h.get('action', '')}{worker}{note}")
    return 0


def cmd_claim(args):
    if not args.worker.strip():
        print("エラー：担当（--worker）が空です。部署名・AI名・役割名を書いてください。")
        return 1
    if not check_text("担当", args.worker):
        return 1
    if args.ttl_minutes <= 0:
        print("エラー：--ttl-minutes は1以上の分で指定してください。")
        return 1
    jobs = load_jobs()
    job, step = _find_job_step(jobs, args.job_id, args.step_no)
    if job is None:
        return 1
    if job.get("status") == "完了":
        print(f"エラー：{job['id']} は、すでに仕事全体が完了になっています。")
        return 1
    if step.get("done"):
        print(f"エラー：{job['id']} の手順{args.step_no}「{step.get('title', '')}」は、すでに完了です。")
        return 1
    worker = args.worker.strip()
    previous = (step.get("claim") or {}).get("worker", "")
    was_expired = bool(step.get("claim")) and claim_expired(step)
    if not try_claim_step(step, worker, args.ttl_minutes):
        claim = step.get("claim") or {}
        print(f"エラー：{job['id']} の手順{args.step_no}「{step.get('title', '')}」は、"
              f"{claim.get('worker', '')} が占有中です（{claim.get('until_text', '')}まで）。")
        print("期限が切れるまで待つか、期限切れ後に handoff で引き継いでください。")
        return 1
    if was_expired and previous and previous != worker:
        add_history(step, "handoff", worker=worker,
                    note=f"期限切れの占有を {previous} から引き継ぎ")
    else:
        add_history(step, "claim", worker=worker,
                    note=f"占有（{args.ttl_minutes}分）")
    save_jobs(jobs)
    claim = step["claim"]
    print(f"占有しました：{job['id']} の手順{args.step_no}「{step.get('title', '')}」"
          f"／担当：{claim['worker']}／{claim['until_text']}まで")
    return 0


def cmd_release(args):
    if args.worker and not check_text("担当", args.worker):
        return 1
    jobs = load_jobs()
    job, step = _find_job_step(jobs, args.job_id, args.step_no)
    if job is None:
        return 1
    if not step.get("claim"):
        print(f"エラー：{job['id']} の手順{args.step_no}「{step.get('title', '')}」は、占有されていません。")
        return 1
    owner = step["claim"].get("worker", "")
    worker = (args.worker or "").strip()
    if not try_release_step(step, worker or None):
        print(f"エラー：占有者（{owner}）本人でなければ解放できません。--worker に占有者を指定してください。")
        return 1
    add_history(step, "release", worker=worker or owner, note="占有を解放")
    save_jobs(jobs)
    print(f"解放しました：{job['id']} の手順{args.step_no}「{step.get('title', '')}」（占有者：{owner}）")
    return 0


def cmd_handoff(args):
    jobs = load_jobs()
    # 引き継ぎの実行形：handoff J-0001 2 --worker 新しい担当名
    if args.job_id:
        if args.step_no is None:
            print("エラー：引き継ぐ手順の番号を指定してください（例：handoff J-0001 2 --worker 担当名）。")
            return 1
        if not args.worker or not args.worker.strip():
            print("エラー：引き継ぐ担当（--worker）を指定してください。")
            return 1
        if not check_text("担当", args.worker):
            return 1
        job, step = _find_job_step(jobs, args.job_id, args.step_no)
        if job is None:
            return 1
        if step.get("done"):
            print(f"エラー：{job['id']} の手順{args.step_no}は、すでに完了です。")
            return 1
        if not step.get("claim"):
            print(f"エラー：{job['id']} の手順{args.step_no}は、占有されていません。引き継ぎではなく claim を使ってください。")
            return 1
        if not claim_expired(step):
            claim = step["claim"]
            print(f"エラー：{job['id']} の手順{args.step_no}は、まだ占有の期限が切れていません"
                  f"（{claim.get('worker', '')} が {claim.get('until_text', '')} まで占有中）。")
            return 1
        previous = step["claim"].get("worker", "")
        worker = args.worker.strip()
        ttl = args.ttl_minutes or DEFAULT_CLAIM_TTL_MINUTES
        if not try_claim_step(step, worker, ttl):
            print("エラー：引き継げませんでした。")
            return 1
        add_history(step, "handoff", worker=worker,
                    note=f"期限切れの占有を {previous} から引き継ぎ")
        save_jobs(jobs)
        print(f"引き継ぎました：{job['id']} の手順{args.step_no}「{step.get('title', '')}」"
              f"／{previous} → {worker}／{step['claim']['until_text']}まで")
        return 0
    # 一覧形：期限切れの占有（引き継げる手順）を全仕事から表示する
    expired = expired_claims(jobs)
    if not expired:
        print("引き継げる手順はありません（期限切れの占有はありません）。")
        return 0
    print(f"期限切れの占有（引き継げる手順）：{len(expired)}件")
    for job, step_no, step in expired:
        claim = step["claim"]
        print(f"  {job.get('id', '')}｜{job.get('title', '')}｜手順{step_no}：{step.get('title', '')}"
              f"｜占有者：{claim.get('worker', '')}｜期限 {claim.get('until_text', '')}（期限切れ）")
    print("引き継ぐ時は：python3 progress.py handoff 仕事番号 手順番号 --worker 新しい担当名")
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

    pf = sub.add_parser("flow", help="手順ごとの段階・占有・履歴を表示する")
    pf.add_argument("job_id", help="仕事の番号（J-0001 など）")
    pf.set_defaults(func=cmd_flow)

    pclaim = sub.add_parser("claim", help="手順を担当が占有する（期限つき）")
    pclaim.add_argument("job_id", help="仕事の番号（J-0001 など）")
    pclaim.add_argument("step_no", type=int, help="手順の番号（1から）")
    pclaim.add_argument("--worker", required=True, help="占有する担当（部署名・AI名・役割名だけ）")
    pclaim.add_argument("--ttl-minutes", type=int, default=DEFAULT_CLAIM_TTL_MINUTES,
                        help="占有の期限（分。既定：60）")
    pclaim.set_defaults(func=cmd_claim)

    prel = sub.add_parser("release", help="手順の占有を解放する")
    prel.add_argument("job_id", help="仕事の番号（J-0001 など）")
    prel.add_argument("step_no", type=int, help="手順の番号（1から）")
    prel.add_argument("--worker", default="", help="占有者（指定した場合は本人の時だけ解放）")
    prel.set_defaults(func=cmd_release)

    phand = sub.add_parser("handoff", help="期限切れの占有の引き継ぎ一覧／引き継ぎの実行")
    phand.add_argument("job_id", nargs="?", default=None, help="仕事の番号（省略時は一覧）")
    phand.add_argument("step_no", nargs="?", type=int, default=None, help="手順の番号（1から）")
    phand.add_argument("--worker", default="", help="引き継ぐ担当（部署名・AI名・役割名だけ）")
    phand.add_argument("--ttl-minutes", type=int, default=None,
                       help="引き継ぎ後の占有の期限（分。既定：60）")
    phand.set_defaults(func=cmd_handoff)

    args = p.parse_args()
    DATA_PATH = args.data
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
