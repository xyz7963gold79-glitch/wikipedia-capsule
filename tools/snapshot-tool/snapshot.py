#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""snapshot.py — スナップショット係（構造化スナップショットの保存と自動復元）

長期タスクが複数のセッションにまたがると、途中停止やセッションの
切り替えのたびに、文脈や中間状態が散逸し、再開時に前回の意図を
見失いがちです。この道具は、作業状態を「構造化スナップショット」
として1つのまとまりに保存し、次回の呼び出しで自動復元できるように
する、要約係と復旧係の統合発展形です。

保存できる物（スナップショットの構成）：
  context     文脈。要約係のチェックポイントと「同じ項目・同じ名前」
              （date／title／purpose／position／decisions／pending／
              next／caution／created）で持ちます。
  job         手順の状態。復旧係の仕事と「同じ項目・同じ名前」
              （title／purpose／steps［title／state／completed_date／
              hold_reason／resume_memo］／status／memo）で持ちます。
  variables   作業中の変数・中間状態（JSONで書ける物）。
  code_history コード変更履歴（file／kind／summary／at／sha256）。
  api_log     APIレスポンスの記録（name／method／endpoint／status／
              structure［応答の構造］／summary／at）。
  artifacts   成果物ファイルの内容証明（件数・合計バイト数・
              Merkleルート。ais_pipeline の物差しを引き継ぎます）。
              ファイルその物はコピーしません。

【互換性の約束】
- 要約係の台帳（checkpoints.json）から取り込めます（import-summary）。
- 復旧係の台帳（jobs.json）から取り込めます（import-recovery）。
- 復元（load）の時に --export-summary／--export-recovery を付けると、
  それぞれの台帳へ「新しい番号で」書き戻せます。項目名と形は元の
  台帳と完全一致です（普及版→販売版で台帳が完全互換だった仕様を、
  この道具でも守ります）。
- 復旧係への書き戻しが、復旧係のプラグイン相当の連携です。

【保存の形】
- スナップショット本体は、JSON-LD風の構造化JSON（@context／@type
  付き）を gzip 圧縮して、1件1ファイル（SN-0001.json.gz）で保存します。
- 本体には改ざん検出用の checksum（SHA-256）が付きます。読み込みの
  時に必ず照合し、合わなければ止まります。
- 台帳 snapshots.json は、既存の係と同じ包み（name／version／並び）
  で、スナップショットの一覧だけを持ちます。

【正直な線引き】
- 残るのは、この道具に渡して保存した分だけです。会話や作業を勝手に
  読み取る事はしません（自動取り込み機能はありません）。
- 「自動復元」は、保存した状態を読み戻して再開用の形に整え、必要なら
  要約係・復旧係の台帳へ書き戻す所までです。外部の実状態（送信済み・
  公開済み等）は記録と別に、実物で確かめてください。
- 成果物は証明（件数・バイト数・Merkleルート）で参照します。ファイル
  その物の複製は作りません。元ファイルが消えれば、復元できるのは
  「どういう状態だったか」の記録だけです。
- RESTサーバ（snapshot_server.py）は、v0.2.0から簡易トークン認証
  つきです。既定では認証が必須で、鍵が無いと起動しません。認証なし
  は明示した場合だけです。簡易認証は鍵の照合だけで、通信その物は
  暗号化されません。

【設計の鉄則：個人データは扱いません】
題名・目的・現在地・決まった事・手順・メモ・変更の要約・APIの要約・
変数の文字列に、メールアドレスや電話番号らしい文字列が入っていたら、
登録を止めます（要約係・復旧係と同じ物差し）。

使い方（CLI）：
  python3 snapshot.py save --title 題名 --purpose 目的 --position 現在地 \
      --decisions "決まった事1;決まった事2" --pending "未完了1" \
      --next 次の一手 --var key=value --code "file.py|edit|要約" \
      --api "名前|GET|/path|200|要約" --artifact 成果物パス
  python3 snapshot.py save --from-checkpoint checkpoints.json --from-job jobs.json
  python3 snapshot.py load SN-0001 [--export-summary 台帳] [--export-recovery 台帳]
  python3 snapshot.py list / show SN-0001 / verify SN-0001
  python3 snapshot.py import-summary --file checkpoints.json [--id S-0001]
  python3 snapshot.py import-recovery --file jobs.json --id R-0001

ライブラリとしても使えます：
  from snapshot import SnapshotStore
  store = SnapshotStore("store")
  snap_id = store.save({"title": ..., "purpose": ..., ...})
  pack = store.restore(snap_id)   # 再開用の形（辞書）

台帳と本体の置き場所は、既定ではこのスクリプトと同じ場所の store/ です。
--store で別の場所を指定できます（試験用）。
"""
import argparse
import gzip
import hashlib
import json
import os
import re
import sys
from datetime import date, datetime

# アンドロイド対応：標準出力の文字コードが UTF-8 でない環境でも、
# 日本語の表示で落ちないようにする（UTF-8 の環境では何もしない）。
for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
from ais_pipeline import content_proof, verify_proof

VERSION = "0.2.0"
FORMAT = "ais-snapshot"
CONTEXT_ID = "ais-snapshot/1.0"
SNAPSHOT_TYPE = "TaskSnapshot"
DEFAULT_STORE = os.path.join(BASE, "store")

# 要約係のチェックポイントの項目（互換の正本）
CHECKPOINT_KEYS = ["id", "date", "title", "purpose", "position",
                   "decisions", "pending", "next", "caution", "created"]
# 復旧係の仕事と手順の項目（互換の正本）
JOB_KEYS = ["id", "title", "purpose", "steps", "created", "status", "memo"]
STEP_KEYS = ["title", "state", "completed_date", "hold_reason", "resume_memo"]
STEP_STATES = ["未着手", "実行中", "完了", "保留"]

# 個人データらしい文字列の目安（要約係・復旧係と同じ）
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_CANDIDATE_RE = re.compile(r"\+?\d[\d\s-]{8,}\d")


def today():
    return date.today()


def now_iso():
    return datetime.now().isoformat(timespec="seconds")


def looks_like_phone(text):
    for candidate in PHONE_CANDIDATE_RE.findall(text or ""):
        digits = re.sub(r"\D", "", candidate)
        if len(digits) >= 10:
            return True
    return False


def check_text(label, text):
    """個人データらしい文字列があれば False を返す。"""
    if text and (EMAIL_RE.search(text) or looks_like_phone(text)):
        print(f"エラー：{label}に、メールアドレスや電話番号らしい文字列が含まれています。")
        print("この道具では個人データを記録しません。作業の内容だけを書いてください。")
        return False
    return True


def _check_value(label, value):
    """文字列・並び・辞書の中の文字列を再帰的に点検する。"""
    if isinstance(value, str):
        return check_text(label, value)
    if isinstance(value, list):
        return all(_check_value(label, v) for v in value)
    if isinstance(value, dict):
        return all(_check_value(label, v) for v in value.values())
    return True


def canonical_body(snap):
    """checksum の対象（checksum 自身を除いた本体）を決まった形に整える。"""
    body = {k: v for k, v in snap.items() if k != "checksum"}
    return json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")


def compute_checksum(snap):
    return hashlib.sha256(canonical_body(snap)).hexdigest()


# ---------- 要約係・復旧係との変換（互換の心臓部） ----------

def checkpoint_to_context(cp):
    """要約係のチェックポイントを、スナップショットの context へ写す。

    項目名と値はそのまま（完全互換）。欠けている項目は空で埋める。
    """
    ctx = {}
    for k in CHECKPOINT_KEYS:
        v = cp.get(k, "")
        if k in ("decisions", "pending"):
            v = list(v) if isinstance(v, list) else []
        ctx[k] = v
    return ctx


def context_to_checkpoint(ctx, new_id):
    """context を要約係のチェックポイントの形へ戻す（項目は完全一致）。"""
    cp = {}
    for k in CHECKPOINT_KEYS:
        if k == "id":
            cp[k] = new_id
        elif k in ("decisions", "pending"):
            cp[k] = list(ctx.get(k) or [])
        else:
            cp[k] = ctx.get(k, "") or ""
    return cp


def job_to_snapshot_job(job):
    """復旧係の仕事を、スナップショットの job へ写す（項目は完全互換）。"""
    out = {}
    for k in JOB_KEYS:
        if k == "steps":
            steps = []
            for s in job.get("steps", []) or []:
                step = {}
                for sk in STEP_KEYS:
                    step[sk] = s.get(sk, "") or ""
                steps.append(step)
            out[k] = steps
        else:
            out[k] = job.get(k, "") or ""
    return out


def snapshot_job_to_job(sjob, new_id):
    """job を復旧係の仕事の形へ戻す（項目は完全一致）。"""
    job = {}
    for k in JOB_KEYS:
        if k == "id":
            job[k] = new_id
        elif k == "steps":
            steps = []
            for s in sjob.get("steps", []) or []:
                step = {}
                for sk in STEP_KEYS:
                    step[sk] = s.get(sk, "") or ""
                steps.append(step)
            job[k] = steps
        else:
            job[k] = sjob.get(k, "") or ""
    return job


def read_summary_ledger(path):
    """要約係の台帳を読む（包みでも並びでも読める。要約係と同じ読み方）。"""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return data
    return data.get("checkpoints", [])


def read_recovery_ledger(path):
    """復旧係の台帳を読む（復旧係と同じ読み方）。"""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return data
    return data.get("jobs", [])


def _next_prefixed_id(items, prefix, pattern):
    n = 0
    for it in items:
        m = re.match(pattern, str(it.get("id", "")))
        if m:
            n = max(n, int(m.group(1)))
    return f"{prefix}-{n + 1:04d}"


def append_checkpoint(path, ctx):
    """context を要約係の台帳へ、新しい番号で書き戻す。戻り値は新しい番号。"""
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            data = {"name": "チェックポイントの台帳（要約係）",
                    "version": "0.1.0", "checkpoints": data}
    else:
        data = {"name": "チェックポイントの台帳（要約係）",
                "version": "0.1.0", "checkpoints": []}
    checkpoints = data.get("checkpoints", [])
    new_id = _next_prefixed_id(checkpoints, "S", r"S-(\d+)$")
    cp = context_to_checkpoint(ctx, new_id)
    checkpoints.append(cp)
    data["checkpoints"] = checkpoints
    data["updated"] = today().isoformat()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return new_id


def append_job(path, sjob):
    """job を復旧係の台帳へ、新しい番号で書き戻す。戻り値は新しい番号。"""
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            data = {"name": "仕事の台帳（復旧係）", "version": "0.2.0", "jobs": data}
    else:
        data = {"name": "仕事の台帳（復旧係）", "version": "0.2.0", "jobs": []}
    jobs = data.get("jobs", [])
    new_id = _next_prefixed_id(jobs, "R", r"R-(\d+)$")
    job = snapshot_job_to_job(sjob, new_id)
    jobs.append(job)
    data["jobs"] = jobs
    data["updated"] = today().isoformat()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return new_id


# ---------- スナップショットの組み立て ----------

def collect_files(targets):
    """対象パス（ファイル／フォルダ）をファイルの並びへ広げる（復旧係と同じ）。"""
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


def build_snapshot(spec):
    """仕様（辞書）からスナップショット本体（id と checksum は除く）を作る。

    spec の項目：
      title（必須）／purpose（必須）／date／position／decisions／pending／
      next／caution／context（要約係のチェックポイント形、そのまま使う）／
      job（復旧係の仕事形）／steps（手順の並びだけでも可）／
      variables（辞書）／code_history（並び）／api_log（並び）／
      artifacts（対象パスの並び）
    """
    title = (spec.get("title") or "").strip()
    purpose = (spec.get("purpose") or "").strip()

    # context：要約係互換の形に整える
    if spec.get("context"):
        ctx = checkpoint_to_context(spec["context"])
        if title:
            ctx["title"] = title
        if purpose:
            ctx["purpose"] = purpose
    else:
        ctx = {
            "id": "",
            "date": spec.get("date") or today().isoformat(),
            "title": title,
            "purpose": purpose,
            "position": (spec.get("position") or "").strip(),
            "decisions": list(spec.get("decisions") or []),
            "pending": list(spec.get("pending") or []),
            "next": (spec.get("next") or "").strip(),
            "caution": (spec.get("caution") or "").strip(),
            "created": today().isoformat(),
        }
    if not ctx["title"]:
        raise ValueError("題名が空です。")
    if not ctx["purpose"]:
        raise ValueError("目的が空です。何のための作業かを書いてください。")

    # job：復旧係互換の形に整える
    sjob = None
    if spec.get("job"):
        sjob = job_to_snapshot_job(spec["job"])
    elif spec.get("steps"):
        steps = []
        for s in spec["steps"]:
            if isinstance(s, str):
                steps.append({"title": s, "state": "未着手", "completed_date": "",
                              "hold_reason": "", "resume_memo": ""})
            else:
                step = {}
                for sk in STEP_KEYS:
                    step[sk] = s.get(sk, "") or ""
                if step["state"] not in STEP_STATES:
                    step["state"] = "未着手"
                steps.append(step)
        sjob = {"id": "", "title": ctx["title"], "purpose": ctx["purpose"],
                "steps": steps, "created": today().isoformat(),
                "status": "進行中", "memo": ""}

    # 個人データの点検（文字列の入る所はすべて）
    for label, value in (("題名", ctx["title"]), ("目的", ctx["purpose"]),
                         ("現在地", ctx["position"]), ("次の一手", ctx["next"]),
                         ("注意", ctx["caution"]),
                         ("決まった事", ctx["decisions"]), ("未完了", ctx["pending"])):
        if not _check_value(label, value):
            raise ValueError(f"{label}に個人データらしい文字列が含まれています。")
    if sjob:
        for label, value in (("仕事の題名", sjob["title"]), ("仕事の目的", sjob["purpose"]),
                             ("分類メモ", sjob["memo"])):
            if not _check_value(label, value):
                raise ValueError(f"{label}に個人データらしい文字列が含まれています。")
        for s in sjob["steps"]:
            for label, value in (("手順", s["title"]), ("保留の理由", s["hold_reason"]),
                                 ("再開メモ", s["resume_memo"])):
                if not _check_value(label, value):
                    raise ValueError(f"{label}に個人データらしい文字列が含まれています。")

    variables = spec.get("variables") or {}
    if not isinstance(variables, dict):
        raise ValueError("variables は辞書（キーと値の集まり）で書いてください。")
    if not _check_value("変数", variables):
        raise ValueError("変数に個人データらしい文字列が含まれています。")

    code_history = []
    for ch in spec.get("code_history") or []:
        entry = {"file": ch.get("file", ""), "kind": ch.get("kind", ""),
                 "summary": ch.get("summary", ""), "at": ch.get("at", "") or now_iso(),
                 "sha256": ch.get("sha256", "")}
        for label, value in (("変更履歴の要約", entry["summary"]),):
            if not _check_value(label, value):
                raise ValueError(f"{label}に個人データらしい文字列が含まれています。")
        code_history.append(entry)

    api_log = []
    for rec in spec.get("api_log") or []:
        entry = {"name": rec.get("name", ""), "method": rec.get("method", ""),
                 "endpoint": rec.get("endpoint", ""), "status": rec.get("status", ""),
                 "structure": rec.get("structure"),
                 "summary": rec.get("summary", ""), "at": rec.get("at", "") or now_iso()}
        if not _check_value("API記録の要約", entry["summary"]):
            raise ValueError("API記録の要約に個人データらしい文字列が含まれています。")
        api_log.append(entry)

    artifacts = None
    targets = spec.get("artifacts") or []
    if targets:
        files, err = collect_files(targets)
        if err:
            raise ValueError(err)
        proof = content_proof(files)
        artifacts = {"targets": list(targets), "files": files, "proof": proof}

    snap = {
        "@context": CONTEXT_ID,
        "@type": SNAPSHOT_TYPE,
        "format": FORMAT,
        "version": VERSION,
        "task": {"title": ctx["title"], "purpose": ctx["purpose"]},
        "created": now_iso(),
        "context": ctx,
        "job": sjob,
        "variables": variables,
        "code_history": code_history,
        "api_log": api_log,
        "artifacts": artifacts,
    }
    return snap


def resume_pack(snap, store=None):
    """スナップショットから「再開用の形」（自動復元の結果）を作る。

    新しいセッションのAIや人が、そのまま読んで続きから再開できる形。
    成果物の証明があれば、今の実物との照合結果も付ける。
    """
    ctx = snap.get("context") or {}
    sjob = snap.get("job")
    pack = {
        "snapshot_id": snap.get("id", ""),
        "created": snap.get("created", ""),
        "title": ctx.get("title", ""),
        "purpose": ctx.get("purpose", ""),
        "position": ctx.get("position", ""),
        "decisions": ctx.get("decisions", []),
        "pending": ctx.get("pending", []),
        "next": ctx.get("next", ""),
        "caution": ctx.get("caution", ""),
        "variables": snap.get("variables") or {},
        "code_history": snap.get("code_history") or [],
        "api_log": snap.get("api_log") or [],
        "job": None,
        "artifacts_verify": None,
    }
    if sjob:
        steps = sjob.get("steps", [])
        done = sum(1 for s in steps if s.get("state") == "完了")
        next_step = None
        for i, s in enumerate(steps, 1):
            if s.get("state") != "完了":
                next_step = {"no": i, "title": s.get("title", ""),
                             "state": s.get("state", ""),
                             "resume_memo": s.get("resume_memo", ""),
                             "hold_reason": s.get("hold_reason", "")}
                break
        pack["job"] = {
            "title": sjob.get("title", ""), "status": sjob.get("status", ""),
            "progress_percent": int(round(done / len(steps) * 100)) if steps else 0,
            "steps_done": done, "steps_total": len(steps),
            "steps": steps, "next_step": next_step,
        }
    art = snap.get("artifacts")
    if art and art.get("proof"):
        files = art.get("files") or []
        missing = [f for f in files if not os.path.isfile(f)]
        if missing:
            pack["artifacts_verify"] = {"ok": False,
                                        "diffs": [f"見つかりません：{f}" for f in missing]}
        else:
            ok, diffs = verify_proof(files, art["proof"])
            pack["artifacts_verify"] = {"ok": ok, "diffs": diffs}
    return pack


def fmt_resume_sheet(pack):
    """再開用の形を、人が読める1枚に整える（復旧係の指示書の流儀）。"""
    lines = []
    lines.append("=" * 60)
    lines.append(f"再開用の読み戻し：{pack.get('snapshot_id', '')}／{pack.get('title', '')}")
    lines.append("=" * 60)
    lines.append(f"目的：{pack.get('purpose', '')}")
    lines.append(f"現在地：{pack.get('position', '') or '（記録なし）'}")
    lines.append("決まった事：")
    if pack.get("decisions"):
        for d in pack["decisions"]:
            lines.append(f"- {d}")
    else:
        lines.append("- （記録なし）")
    lines.append("未完了：")
    if pack.get("pending"):
        for d in pack["pending"]:
            lines.append(f"- {d}")
    else:
        lines.append("- （なし）")
    job = pack.get("job")
    if job:
        lines.append(f"手順の進み具合：{job['progress_percent']}％"
                     f"（{job['steps_done']}/{job['steps_total']} 完了）")
        ns = job.get("next_step")
        if ns:
            lines.append(f"止まった所：手順{ns['no']}「{ns['title']}」（{ns['state']}）")
            if ns.get("resume_memo"):
                lines.append(f"再開メモ：{ns['resume_memo']}")
            if ns.get("hold_reason"):
                lines.append(f"保留の理由：{ns['hold_reason']}")
        else:
            lines.append("止まった所：ありません（全手順が完了しています）")
    if pack.get("variables"):
        lines.append(f"変数・中間状態：{len(pack['variables'])}件を復元しました")
    if pack.get("code_history"):
        lines.append(f"コード変更履歴：{len(pack['code_history'])}件")
    if pack.get("api_log"):
        lines.append(f"APIの記録：{len(pack['api_log'])}件")
    av = pack.get("artifacts_verify")
    if av is not None:
        if av.get("ok"):
            lines.append("成果物の照合：一致（記録した証明どおりです）")
        else:
            lines.append("成果物の照合：一致しません")
            for d in av.get("diffs", []):
                lines.append(f"  - {d}")
    lines.append(f"次の一手：{pack.get('next', '') or '（記録なし）'}")
    lines.append(f"注意：{pack.get('caution', '') or '（記録なし）'}")
    lines.append("※ 外部の状態（送信済み・公開済み等）は、記録と実物を突き合わせて")
    lines.append("  確かめてから再開してください。")
    return "\n".join(lines)


# ---------- 保存庫 ----------

class SnapshotStore:
    """スナップショットの保存庫（台帳＋gzip圧縮の本体ファイル）。"""

    def __init__(self, store_dir):
        self.dir = store_dir
        self.files_dir = os.path.join(store_dir, "files")
        self.ledger_path = os.path.join(store_dir, "snapshots.json")

    # 台帳
    def _empty_ledger(self):
        return {"name": "スナップショットの台帳（スナップショット係）",
                "version": VERSION, "snapshots": []}

    def load_ledger(self):
        if not os.path.exists(self.ledger_path):
            return self._empty_ledger()
        with open(self.ledger_path, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            led = self._empty_ledger()
            led["snapshots"] = data
            return led
        return data

    def save_ledger(self, ledger):
        os.makedirs(self.dir, exist_ok=True)
        ledger["updated"] = today().isoformat()
        tmp = self.ledger_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(ledger, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.rename(tmp, self.ledger_path)

    def entries(self):
        return self.load_ledger().get("snapshots", [])

    def _next_id(self, entries):
        n = 0
        for e in entries:
            m = re.match(r"SN-(\d+)$", str(e.get("id", "")))
            if m:
                n = max(n, int(m.group(1)))
        return f"SN-{n + 1:04d}"

    # 本体
    def _file_for(self, snap_id):
        return os.path.join(self.files_dir, f"{snap_id}.json.gz")

    def save(self, spec):
        """仕様からスナップショットを作って保存し、番号を返す。"""
        snap = build_snapshot(spec)
        ledger = self.load_ledger()
        entries = ledger.get("snapshots", [])
        snap_id = self._next_id(entries)
        snap["id"] = snap_id
        snap["checksum"] = compute_checksum(snap)
        os.makedirs(self.files_dir, exist_ok=True)
        raw = json.dumps(snap, ensure_ascii=False, indent=1).encode("utf-8")
        path = self._file_for(snap_id)
        tmp = path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(gzip.compress(raw, mtime=0))
        os.rename(tmp, path)
        entries.append({
            "id": snap_id,
            "title": snap["task"]["title"],
            "created": snap["created"],
            "file": os.path.basename(path),
            "raw_bytes": len(raw),
            "gz_bytes": os.path.getsize(path),
        })
        ledger["snapshots"] = entries
        self.save_ledger(ledger)
        return snap_id

    def load(self, snap_id):
        """スナップショットを読み、checksum を照合して返す。"""
        path = self._file_for(snap_id)
        if not os.path.exists(path):
            raise FileNotFoundError(f"スナップショット {snap_id} が保存庫にありません。")
        with open(path, "rb") as f:
            raw = gzip.decompress(f.read())
        snap = json.loads(raw.decode("utf-8"))
        if snap.get("checksum") != compute_checksum(snap):
            raise ValueError(f"スナップショット {snap_id} の checksum が一致しません"
                             "（中身が変わっている可能性があります）。")
        return snap

    def verify(self, snap_id):
        """checksum の照合だけを行う。(一致か, 説明) を返す。"""
        try:
            self.load(snap_id)
            return True, "checksum 一致"
        except FileNotFoundError as e:
            return False, str(e)
        except ValueError as e:
            return False, str(e)

    def restore(self, snap_id):
        """自動復元：再開用の形を返す（成果物の照合結果付き）。"""
        return resume_pack(self.load(snap_id), store=self)


# ---------- CLI ----------

def _split_list(text):
    return [d.strip() for d in (text or "").split(";") if d.strip()]


def _parse_kv(pairs):
    out = {}
    for pair in pairs or []:
        if "=" not in pair:
            raise ValueError(f"--var は key=value の形で書いてください（受け取った値：{pair}）")
        k, v = pair.split("=", 1)
        try:
            out[k.strip()] = json.loads(v)
        except Exception:
            out[k.strip()] = v
    return out


def _parse_code(items):
    out = []
    for item in items or []:
        parts = item.split("|")
        entry = {"file": parts[0].strip() if len(parts) > 0 else "",
                 "kind": parts[1].strip() if len(parts) > 1 else "",
                 "summary": parts[2].strip() if len(parts) > 2 else ""}
        if entry["file"] and os.path.isfile(entry["file"]):
            with open(entry["file"], "rb") as f:
                entry["sha256"] = hashlib.sha256(f.read()).hexdigest()
        out.append(entry)
    return out


def _parse_api(items):
    out = []
    for item in items or []:
        parts = item.split("|")
        out.append({"name": parts[0].strip() if len(parts) > 0 else "",
                    "method": parts[1].strip() if len(parts) > 1 else "",
                    "endpoint": parts[2].strip() if len(parts) > 2 else "",
                    "status": parts[3].strip() if len(parts) > 3 else "",
                    "summary": parts[4].strip() if len(parts) > 4 else ""})
    return out


def _load_json_file(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def spec_from_args(args):
    """CLIの引数から spec を組み立てる。"""
    spec = {}
    if getattr(args, "from_checkpoint", ""):
        path, _, want = args.from_checkpoint.partition(":")
        checkpoints = read_summary_ledger(path)
        cp = None
        if want:
            cp = next((c for c in checkpoints if c.get("id") == want), None)
            if cp is None:
                raise ValueError(f"チェックポイント {want} が {path} にありません。")
        else:
            if not checkpoints:
                raise ValueError(f"{path} にチェックポイントがありません。")
            cp = checkpoints[-1]
        spec["context"] = cp
    if getattr(args, "from_job", ""):
        path, _, want = args.from_job.partition(":")
        jobs = read_recovery_ledger(path)
        job = None
        if want:
            job = next((j for j in jobs if j.get("id") == want), None)
            if job is None:
                raise ValueError(f"仕事 {want} が {path} にありません。")
        else:
            if not jobs:
                raise ValueError(f"{path} に仕事がありません。")
            job = jobs[-1]
        spec["job"] = job
    if getattr(args, "title", ""):
        spec["title"] = args.title
    if getattr(args, "purpose", ""):
        spec["purpose"] = args.purpose
    if getattr(args, "position", ""):
        spec["position"] = args.position
    if getattr(args, "date", ""):
        spec["date"] = args.date
    if getattr(args, "decisions", ""):
        spec["decisions"] = _split_list(args.decisions)
    if getattr(args, "pending", ""):
        spec["pending"] = _split_list(args.pending)
    if getattr(args, "next", ""):
        spec["next"] = args.next
    if getattr(args, "caution", ""):
        spec["caution"] = args.caution
    if getattr(args, "steps", ""):
        spec["steps"] = [s.strip() for s in args.steps.split(",") if s.strip()]
    variables = _parse_kv(getattr(args, "var", []))
    if getattr(args, "variables_file", ""):
        variables.update(_load_json_file(args.variables_file))
    if variables:
        spec["variables"] = variables
    code = _parse_code(getattr(args, "code", []))
    if getattr(args, "code_file", ""):
        code += _load_json_file(args.code_file)
    if code:
        spec["code_history"] = code
    api = _parse_api(getattr(args, "api", []))
    if getattr(args, "api_file", ""):
        api += _load_json_file(args.api_file)
    if api:
        spec["api_log"] = api
    if getattr(args, "artifact", []):
        spec["artifacts"] = list(args.artifact)
    return spec


def cmd_save(args, store):
    try:
        spec = spec_from_args(args)
        snap_id = store.save(spec)
    except (ValueError, FileNotFoundError, KeyError) as e:
        print(f"エラー：{e}")
        return 1
    snap = store.load(snap_id)
    entry = next(e for e in store.entries() if e["id"] == snap_id)
    print(f"保存しました：{snap_id}／{snap['task']['title']}")
    print(f"  圧縮：{entry['raw_bytes']} バイト → {entry['gz_bytes']} バイト（gzip）")
    parts = []
    if snap.get("job"):
        steps = snap["job"].get("steps", [])
        done = sum(1 for s in steps if s.get("state") == "完了")
        parts.append(f"手順 {done}/{len(steps)} 完了")
    if snap.get("variables"):
        parts.append(f"変数 {len(snap['variables'])}件")
    if snap.get("code_history"):
        parts.append(f"変更履歴 {len(snap['code_history'])}件")
    if snap.get("api_log"):
        parts.append(f"API記録 {len(snap['api_log'])}件")
    if snap.get("artifacts"):
        parts.append(f"成果物の証明 {snap['artifacts']['proof']['count']}件分")
    if parts:
        print("  " + "／".join(parts))
    return 0


def cmd_load(args, store):
    try:
        snap = store.load(args.snapshot_id)
    except (FileNotFoundError, ValueError) as e:
        print(f"エラー：{e}")
        return 1
    pack = resume_pack(snap, store=store)
    exported = []
    if args.export_summary:
        new_id = append_checkpoint(args.export_summary, snap.get("context") or {})
        exported.append(f"要約係の台帳へ書き戻しました：{new_id}（{args.export_summary}）")
    if args.export_recovery:
        if not snap.get("job"):
            print("エラー：このスナップショットには手順の状態（job）が無いため、復旧係へは書き戻せません。")
            return 1
        new_id = append_job(args.export_recovery, snap["job"])
        exported.append(f"復旧係の台帳へ書き戻しました：{new_id}（{args.export_recovery}）")
    if args.json:
        out = dict(pack)
        out["exported"] = exported
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(fmt_resume_sheet(pack))
        for line in exported:
            print(line)
    return 0


def cmd_list(args, store):
    entries = store.entries()
    if not entries:
        print("スナップショットは、まだありません。")
        return 0
    for e in entries:
        print(f"{e.get('id', '')}｜{e.get('created', '')}｜{e.get('title', '')}"
              f"｜{e.get('gz_bytes', '')} バイト（圧縮）")
    print(f"合計：{len(entries)}件")
    return 0


def cmd_show(args, store):
    try:
        snap = store.load(args.snapshot_id)
    except (FileNotFoundError, ValueError) as e:
        print(f"エラー：{e}")
        return 1
    print(json.dumps(snap, ensure_ascii=False, indent=2))
    return 0


def cmd_verify(args, store):
    ok, msg = store.verify(args.snapshot_id)
    print(f"{args.snapshot_id}：{msg}")
    art = None
    if ok:
        snap = store.load(args.snapshot_id)
        art = (resume_pack(snap, store=store)).get("artifacts_verify")
        if art is not None:
            if art.get("ok"):
                print("成果物の照合：一致（記録した証明どおりです）")
            else:
                print("成果物の照合：一致しません")
                for d in art.get("diffs", []):
                    print(f"  - {d}")
                return 1
    return 0 if ok else 1


def cmd_import_summary(args, store):
    checkpoints = read_summary_ledger(args.file)
    if not checkpoints:
        print(f"エラー：{args.file} にチェックポイントがありません。")
        return 1
    cp = None
    if args.id:
        cp = next((c for c in checkpoints if c.get("id") == args.id), None)
        if cp is None:
            print(f"エラー：チェックポイント {args.id} がありません。")
            return 1
    else:
        cp = checkpoints[-1]
    try:
        snap_id = store.save({"context": cp})
    except ValueError as e:
        print(f"エラー：{e}")
        return 1
    print(f"要約係のチェックポイント {cp.get('id', '')} を取り込みました：{snap_id}")
    return 0


def cmd_import_recovery(args, store):
    jobs = read_recovery_ledger(args.file)
    if not jobs:
        print(f"エラー：{args.file} に仕事がありません。")
        return 1
    job = None
    if args.id:
        job = next((j for j in jobs if j.get("id") == args.id), None)
        if job is None:
            print(f"エラー：仕事 {args.id} がありません。")
            return 1
    else:
        job = jobs[-1]
    try:
        snap_id = store.save({"job": job, "title": job.get("title", ""),
                              "purpose": job.get("purpose", "")})
    except ValueError as e:
        print(f"エラー：{e}")
        return 1
    print(f"復旧係の仕事 {job.get('id', '')} を取り込みました：{snap_id}")
    return 0


def main():
    p = argparse.ArgumentParser(
        description="スナップショット係：構造化スナップショットの保存と自動復元（要約係・復旧係と台帳互換）")
    p.add_argument("--store", default=DEFAULT_STORE, help="保存庫の場所（既定：store/）")
    sub = p.add_subparsers(dest="cmd")

    ps = sub.add_parser("save", help="スナップショットを保存する")
    ps.add_argument("--title", default="", help="題名")
    ps.add_argument("--purpose", default="", help="目的（何のための作業か）")
    ps.add_argument("--position", default="", help="現在地（今どこまで進んでいるか）")
    ps.add_argument("--decisions", default="", help="決まった事（; 区切り）")
    ps.add_argument("--pending", default="", help="未完了（; 区切り）")
    ps.add_argument("--next", default="", help="次の一手")
    ps.add_argument("--caution", default="", help="注意")
    ps.add_argument("--date", default="", help="文脈の日付 YYYY-MM-DD（既定：今日）")
    ps.add_argument("--steps", default="", help="手順の並び（カンマ区切り。状態は未着手で作ります）")
    ps.add_argument("--from-checkpoint", default="", help="要約係の台帳ファイル[:S-番号] から文脈を取り込む")
    ps.add_argument("--from-job", default="", help="復旧係の台帳ファイル[:R-番号] から手順の状態を取り込む")
    ps.add_argument("--var", action="append", default=[], help="変数 key=value（複数可。値はJSONとして読めればその形、無理なら文字列）")
    ps.add_argument("--variables-file", default="", help="変数をまとめたJSONファイル")
    ps.add_argument("--code", action="append", default=[], help="コード変更履歴「ファイル|種類|要約」（複数可）")
    ps.add_argument("--code-file", default="", help="コード変更履歴をまとめたJSONファイル")
    ps.add_argument("--api", action="append", default=[], help="API記録「名前|メソッド|宛先|状態|要約」（複数可）")
    ps.add_argument("--api-file", default="", help="API記録をまとめたJSONファイル（structure を含められます）")
    ps.add_argument("--artifact", action="append", default=[], help="成果物の対象（ファイル／フォルダ。複数可。証明を付けて記録します）")
    ps.set_defaults(func=cmd_save)

    pl = sub.add_parser("load", help="スナップショットを復元する（再開用の形で表示。台帳への書き戻しも可）")
    pl.add_argument("snapshot_id", help="スナップショットの番号（SN-0001 など）")
    pl.add_argument("--json", action="store_true", help="再開用の形をJSONで表示する")
    pl.add_argument("--export-summary", default="", help="文脈を書き戻す要約係の台帳ファイル")
    pl.add_argument("--export-recovery", default="", help="手順の状態を書き戻す復旧係の台帳ファイル")
    pl.set_defaults(func=cmd_load)

    pli = sub.add_parser("list", help="スナップショットの一覧")
    pli.set_defaults(func=cmd_list)

    psh = sub.add_parser("show", help="スナップショットの全文（JSON）を表示")
    psh.add_argument("snapshot_id", help="スナップショットの番号")
    psh.set_defaults(func=cmd_show)

    pv = sub.add_parser("verify", help="checksum と成果物の証明を照合する")
    pv.add_argument("snapshot_id", help="スナップショットの番号")
    pv.set_defaults(func=cmd_verify)

    pis = sub.add_parser("import-summary", help="要約係の台帳から取り込む")
    pis.add_argument("--file", required=True, help="要約係の台帳ファイル（checkpoints.json）")
    pis.add_argument("--id", default="", help="チェックポイントの番号（省略すると最新）")
    pis.set_defaults(func=cmd_import_summary)

    pir = sub.add_parser("import-recovery", help="復旧係の台帳から取り込む")
    pir.add_argument("--file", required=True, help="復旧係の台帳ファイル（jobs.json）")
    pir.add_argument("--id", default="", help="仕事の番号（省略すると最新）")
    pir.set_defaults(func=cmd_import_recovery)

    args = p.parse_args()
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    store = SnapshotStore(args.store)
    return args.func(args, store)


if __name__ == "__main__":
    sys.exit(main())
