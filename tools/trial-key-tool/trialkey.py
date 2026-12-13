# -*- coding: utf-8 -*-
"""外部試用キー係（trial-key-tool）v0.2.0（自動ローテーション機能つき）

外部の相手先へ渡す「試用キー」の発行・照合・無効化・利用記録と、
連携キットの生成、配布台帳の管理を行う道具。

v0.2.0 は v0.1.0「外部試用キー係」の拡張版で、試用キーの自動
ローテーション（定期交代）を追加した物である。発行時に交代方針
（N日ごとの交代・交代後の旧キーの猶予時間）を付けられ、期限が
来たキーを rotate-due で一括交代できる。交代後、旧キーは猶予
時間内だけ照合を通し、猶予を過ぎると key_rotated で拒否する。
交代の履歴は rotation_log.jsonl に残す（キーの値・ハッシュは
残さない）。

汎用設計: 核の仕組み（相手先ごとの発行・ハッシュ台帳・期限／回数／
頻度上限・無効化・利用記録・キット生成・配布台帳）は対象に依らない。
対象のAPI・製品名・接続先・利用条件はプロファイル（設定）で差し替え、
AIS API向けは最初のプリセットとして同梱する。多目的な営業用途
（APIの試用、ソフトウェアのデモ版・試用ライセンス、提携先への
評価用サンプル配布の管理など）に使える。ただし汎用側でも、本物の
鍵・個人データ・有料の外部呼び出しには一切触れない。
対象は AIS API（https://ais-api.xyz7963gold79.workers.dev）の
読み取り専用・公開範囲だけ。本物のAPIキーや社内システムには
一切つながらない。

社内の仮キー係（vkey-tool）とは別系統:
- vkey-tool は社内利用前提で、本物の外部API（Gemini等）へ中継する。
- こちらは中継を一切しない。照合はローカル台帳に対してだけ行う。
  本番の Cloudflare Worker への組み込みは今回していない（README参照）。

設計条件:
- 相手先ごとに1キー（同じ持ち主の有効なキーがあれば追加発行しない）。
- 台帳には平文を保存しない（SHA-256ハッシュのみ）。
- 期限つき（発行時に日数指定・必須）、回数上限つき、頻度上限つき
  （1分あたりN回、直近60秒の滑走窓で数える）。
- いつでも無効化でき、無効化は次の照合から効く（照合のたびに
  台帳を読み直すため）。
- 利用記録（日時・キーID・対象エンドポイント・結果）を残す。
  鍵の値（平文・ハッシュ）は記録に残さない。
- 個人データは扱わない。持ち主名にメールアドレス・電話番号らしい
  文字列があれば登録を拒否する（vkey-tool と同じガード）。
- 有料の外部呼び出しはしない。ネットワーク通信は一切しない。

Python標準ライブラリのみ。

全ての命令は --json で機械可読なJSONを返す。
成功 {"ok": true, "command": ..., "result": ...}、
失敗 {"ok": false, "error": {"code", "message", "next"}}。
終了コード: 0=成功 / 1=操作の失敗（拒否など） / 2=道具その物の異常・指定の誤り
"""
import argparse
import hashlib
import json
import os
import re
import secrets
import sys
from datetime import datetime, timedelta

VERSION = "0.2.0"
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_LEDGER = os.path.join(HERE, "trialkeys.json")
DEFAULT_USAGE = os.path.join(HERE, "trial_usage.jsonl")
DEFAULT_DIST = os.path.join(HERE, "distributions.json")
DEFAULT_ROTATION_LOG = os.path.join(HERE, "rotation_log.jsonl")
DIST_STATES = ("未開始", "試用中", "終了", "評価済み")
KEY_PREFIX = "aistk_"
TARGET_API = "https://ais-api.xyz7963gold79.workers.dev"

# AIS API の読み取り専用・公開範囲（worker.js の GET 経路のうち、
# 鍵や社内向けの /key/* と /system/* を除いた物）。
# 試用キーが許可できるのはこの集合の中だけ。
PUBLIC_READ_ENDPOINTS = (
    "/",
    "/capsule",
    "/capsule/lookup",
    "/catalog",
    "/products",
    "/board",
    "/network",
)

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"0\d{9,10}|\d{3}-\d{4}-\d{4}")

# ---------------- 設定（プロファイル） ----------------
# 核の仕組みは汎用。対象のAPI・製品名・接続先・利用条件は
# プロファイルで差し替える。AIS API向けは最初のプリセット。
# config.json（このフォルダ）に profiles を書けば追加・上書きできる。

DEFAULT_CONFIG = os.path.join(HERE, "config.json")

BUILTIN_PROFILES = {
    "ais-api": {
        "product": "AIS API（蔵の窓口）",
        "target_api": TARGET_API,
        "endpoints": list(PUBLIC_READ_ENDPOINTS),
        "issuer": "AIS",
        "contact": "AIS道具店（BOOTH: ais-douguten.booth.pm）のメッセージ、または紹介文に記載の窓口",
        "terms": [
            "試用の範囲は、対象APIの読み取り専用・公開範囲だけです。書き込み・変更はできません。",
            "試用キーは相手先ごとに1つです。第三者への再配布・譲渡・貸与はできません。",
            "期限・回数上限・頻度上限のいずれかに達した時点で、試用は自動で止まります。",
            "不正の疑いがある場合、AISは予告なく試用キーを無効化できます。",
            "試用は無償の評価用です。継続利用は別途の案内によります。",
        ],
    },
}


def load_profiles(config_path=None):
    profiles = {k: dict(v) for k, v in BUILTIN_PROFILES.items()}
    default = "ais-api"
    path = config_path or DEFAULT_CONFIG
    if path and os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                cfg = json.load(f)
            for name, prof in (cfg.get("profiles") or {}).items():
                merged = dict(profiles.get(name, {}))
                merged.update(prof)
                profiles[name] = merged
            if cfg.get("default_profile"):
                default = cfg["default_profile"]
        except Exception:
            pass
    return profiles, default


def get_profile(name=None, config_path=None):
    profiles, default = load_profiles(config_path)
    pname = name or default
    prof = profiles.get(pname)
    if prof is None:
        raise TrialKeyError("unknown_profile",
                            f"そのプロファイルはありません: {pname}",
                            f"使えるプロファイル: {', '.join(sorted(profiles))}")
    prof = dict(prof)
    prof["name"] = pname
    prof["endpoints"] = [normalize_endpoint(e) for e in prof.get("endpoints") or []]
    return prof

RATE_WINDOW_SECONDS = 60


class TrialKeyError(Exception):
    def __init__(self, code, message, nxt, exit_code=2):
        super().__init__(message)
        self.code = code
        self.message = message
        self.next = nxt
        self.exit_code = exit_code


# ---------------- 時刻 ----------------

def now_dt():
    return datetime.now()


def fmt(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def now_str():
    return fmt(now_dt())


def parse_dt(s):
    if not s:
        return None
    for f in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, f)
        except ValueError:
            continue
    return None


# ---------------- 鍵とガード ----------------

def hash_key(key):
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def generate_key():
    return KEY_PREFIX + secrets.token_hex(16)


def guard_label(text, what="持ち主名"):
    """個人データらしい文字列は登録を止める（vkey-tool と同じ作法）。"""
    if not text or not str(text).strip():
        raise TrialKeyError("empty_label", f"{what}が空です", f"{what}を入れてください")
    t = str(text)
    if EMAIL_RE.search(t) or PHONE_RE.search(t):
        raise TrialKeyError(
            "personal_data_like",
            f"{what}に個人データらしい文字列が含まれています: {t}",
            "メールアドレス・電話番号は登録できません。会社名・団体名・用途名で指定してください")
    return t.strip()


def normalize_endpoint(endpoint):
    if not endpoint:
        return ""
    ep = str(endpoint).strip()
    if not ep.startswith("/"):
        ep = "/" + ep
    return ep.rstrip("/") or "/"


# ---------------- 台帳 ----------------

def empty_ledger():
    return {"keys": {}, "seq": 0}


def load_ledger(path):
    """台帳を読む。壊れていたら退避して空の台帳と警告を返す。"""
    warning = None
    if not os.path.exists(path):
        return empty_ledger(), warning
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or "keys" not in data:
            raise ValueError("台帳の形が違います")
        return data, warning
    except Exception:
        broken = path + ".broken-" + now_dt().strftime("%Y%m%d%H%M%S")
        try:
            os.rename(path, broken)
            warning = f"台帳が壊れていたため {broken} へ退避し、空の台帳から始めました"
        except OSError:
            warning = "台帳が壊れていました。空の台帳から始めました"
        return empty_ledger(), warning


def save_ledger(path, ledger):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(ledger, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def public_record(rec):
    """台帳の1件を、ハッシュを含まない形で返す。"""
    return {k: v for k, v in rec.items()
            if k not in ("hash", "recent_verify_ts")}


# ---------------- 発行 ----------------

def issue_key(ledger, holder, days, endpoints=None, max_calls=100,
              rate_per_minute=10, at=None, profile=None,
              rotate_days=None, grace_hours=24,
              _internal=False, _generation=1, _previous_id=None,
              _last_rotated_at=None):
    """試用キーを発行する。(記録, 平文) を返す。平文は台帳に残らない。

    days は必須（期限つきが設計条件）。endpoints を省略すると
    プロファイルの対象範囲の全てを許可する。profile を省略すると
    既定プロファイル（AIS APIプリセット）を使う。
    """
    if profile is None:
        profile = get_profile()
    allowed = profile["endpoints"]
    holder = guard_label(holder, "持ち主名")
    if days is None or int(days) <= 0:
        raise TrialKeyError("bad_days", "有効日数は1以上で指定してください",
                            "--days に正の数を指定してください（期限つきが必須です）")
    if max_calls is None or int(max_calls) <= 0:
        raise TrialKeyError("bad_max_calls", "回数上限は1以上で指定してください",
                            "--max-calls を正の数にしてください")
    if rate_per_minute is None or int(rate_per_minute) <= 0:
        raise TrialKeyError("bad_rate", "頻度上限は1以上で指定してください",
                            "--rate-per-minute を正の数にしてください")
    if endpoints:
        eps = [normalize_endpoint(e) for e in endpoints if e and str(e).strip()]
    else:
        eps = list(allowed)
    if not eps:
        raise TrialKeyError("no_endpoint", "対象エンドポイントが指定されていません",
                            "--endpoints に対象範囲の経路を指定してください")
    for ep in eps:
        if ep not in allowed:
            raise TrialKeyError(
                "endpoint_not_public", f"プロファイルの対象範囲の外のエンドポイントです: {ep}",
                f"許可できるのは {', '.join(allowed)} だけです")
    if rotate_days is not None and int(rotate_days) <= 0:
        raise TrialKeyError("bad_rotate_days", "ローテーション間隔は1日以上で指定してください",
                            "--rotate-days に正の数を指定してください")
    if grace_hours is None or int(grace_hours) < 0:
        raise TrialKeyError("bad_grace_hours", "猶予時間は0以上で指定してください",
                            "--grace-hours に0以上の数を指定してください")
    # 相手先ごとに1キー: 同じ持ち主の有効なキーがあれば追加発行しない。
    # ただし交代による後継発行（_internal）は、旧キーが猶予期間中も
    # 有効なまま残る設計のため、この重複チェックの対象外とする。
    if not _internal:
        for rec in ledger["keys"].values():
            if rec.get("holder") == holder and rec.get("status") == "active":
                raise TrialKeyError(
                    "duplicate_holder",
                    f"持ち主「{holder}」には既に有効な試用キーがあります: {rec['id']}",
                    "相手先ごとに1キーです。先に revoke してから発行してください")
    base = at or now_dt()
    ledger["seq"] = int(ledger.get("seq", 0)) + 1
    key_id = "TK-%04d" % ledger["seq"]
    plain = generate_key()
    rec = {
        "id": key_id,
        "hint": plain[:len(KEY_PREFIX) + 2],
        "holder": holder,
        "hash": hash_key(plain),
        "profile": profile["name"],
        "product": profile.get("product", ""),
        "target_api": profile.get("target_api", ""),
        "endpoints": eps,
        "created_at": fmt(base),
        "expires_at": fmt(base + timedelta(days=int(days))),
        "max_calls": int(max_calls),
        "rate_per_minute": int(rate_per_minute),
        "calls": 0,
        "recent_verify_ts": [],
        "status": "active",
        "revoked_at": None,
        "validity_days": int(days),
        "rotation": {
            "enabled": rotate_days is not None,
            "rotate_days": int(rotate_days) if rotate_days is not None else None,
            "grace_hours": int(grace_hours),
            "generation": int(_generation),
            "previous_id": _previous_id,
            "next_id": None,
            "last_rotated_at": _last_rotated_at,
            "next_rotation_at": (fmt(base + timedelta(days=int(rotate_days)))
                                 if rotate_days is not None else None),
            "grace_until": None,
        },
    }
    ledger["keys"][key_id] = rec
    return rec, plain


def find_by_key(ledger, plain):
    if not plain:
        return None
    h = hash_key(plain)
    for rec in ledger["keys"].values():
        if rec.get("hash") == h:
            return rec
    return None


# ---------------- ローテーション ----------------

def rotation_info(rec):
    """記録の rotation 情報を、旧形式（v0.1.0）の記録でも読める形で返す。"""
    rot = dict(rec.get("rotation") or {})
    rot.setdefault("enabled", False)
    rot.setdefault("rotate_days", None)
    rot.setdefault("grace_hours", 24)
    rot.setdefault("generation", 1)
    rot.setdefault("previous_id", None)
    rot.setdefault("next_id", None)
    rot.setdefault("last_rotated_at", None)
    rot.setdefault("next_rotation_at", None)
    rot.setdefault("grace_until", None)
    return rot


def log_rotation(rotation_log_path, old_id, new_id, holder, at=None):
    """交代履歴を1行足す。残すのは日時・旧キーID・新キーID・持ち主だけ。
    キーの値（平文・ハッシュ）は残さない。"""
    entry = {
        "ts": fmt(at or now_dt()),
        "old_key_id": old_id,
        "new_key_id": new_id,
        "holder": holder,
    }
    with open(rotation_log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def read_rotation_log(rotation_log_path):
    if not rotation_log_path or not os.path.exists(rotation_log_path):
        return []
    out = []
    with open(rotation_log_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
    return out


def _validity_days_of(rec, at):
    days = rec.get("validity_days")
    if days:
        return int(days)
    created = parse_dt(rec.get("created_at"))
    expires = parse_dt(rec.get("expires_at"))
    if created and expires:
        return max(1, (expires - created).days)
    return 7


def rotate_key(ledger, key_id, at=None, rotation_log_path=None):
    """指定キーの後継キーを発行する。(旧記録, 新記録, 平文) を返す。

    後継は同じ持ち主・プロファイル・対象範囲・上限・有効日数で作る。
    旧キーは即時無効化せず、猶予期限（grace_until）までは照合を通し、
    猶予を過ぎたら key_rotated で拒否する（check_record 参照）。
    平文が表示されるのは発行時の1回だけ（v0.1.0と同じ作法）。
    """
    at = at or now_dt()
    old = ledger["keys"].get(key_id)
    if old is None:
        raise TrialKeyError("not_found", f"そのIDの試用キーはありません: {key_id}",
                            "list で ID を確認してください")
    rot = rotation_info(old)
    if rot.get("next_id"):
        raise TrialKeyError(
            "already_rotated",
            f"{key_id} は既に交代済みです（後継: {rot['next_id']}）",
            "後継キーの方を rotate してください")
    if old.get("status") != "active":
        raise TrialKeyError("not_active",
                            f"{key_id} は有効なキーではないため交代できません（状態: {old.get('status')}）",
                            "有効なキーを指定してください")
    profile = get_profile(old.get("profile"))
    new_rec, plain = issue_key(
        ledger, old["holder"], _validity_days_of(old, at),
        endpoints=list(old.get("endpoints") or []),
        max_calls=old.get("max_calls", 100),
        rate_per_minute=old.get("rate_per_minute", 10),
        at=at, profile=profile,
        rotate_days=rot.get("rotate_days") if rot.get("enabled") else None,
        grace_hours=rot.get("grace_hours", 24),
        _internal=True,
        _generation=int(rot.get("generation", 1)) + 1,
        _previous_id=old["id"],
        _last_rotated_at=fmt(at))
    grace_until = fmt(at + timedelta(hours=int(rot.get("grace_hours", 24))))
    old_rot = old.setdefault("rotation", rotation_info(old))
    old_rot.update({
        "enabled": rot.get("enabled", False),
        "rotate_days": rot.get("rotate_days"),
        "grace_hours": rot.get("grace_hours", 24),
        "generation": int(rot.get("generation", 1)),
        "previous_id": rot.get("previous_id"),
        "next_id": new_rec["id"],
        "last_rotated_at": fmt(at),
        "next_rotation_at": None,
        "grace_until": grace_until,
    })
    if rotation_log_path:
        log_rotation(rotation_log_path, old["id"], new_rec["id"],
                     old["holder"], at=at)
    return old, new_rec, plain


def find_due_rotations(ledger, at=None):
    """次回交代予定日時を過ぎた有効キー（交代対象）の一覧を返す。"""
    at = at or now_dt()
    due = []
    for rec in ledger["keys"].values():
        if rec.get("status") != "active":
            continue
        rot = rotation_info(rec)
        if not rot.get("enabled") or rot.get("next_id"):
            continue
        nxt = parse_dt(rot.get("next_rotation_at"))
        if nxt is not None and at >= nxt:
            due.append(rec)
    return due


def rotate_due(ledger, at=None, rotation_log_path=None):
    """交代対象を一括で交代する。[(旧記録, 新記録, 平文), ...] を返す。"""
    at = at or now_dt()
    done = []
    for rec in find_due_rotations(ledger, at=at):
        done.append(rotate_key(ledger, rec["id"], at=at,
                               rotation_log_path=rotation_log_path))
    return done


# ---------------- 照合 ----------------

def check_record(rec, endpoint, at=None):
    """検証だけを行う（台帳は変更しない）。(True, None) か (False, 拒否コード)。

    拒否コード: unknown_key / key_revoked / key_expired /
    out_of_scope / limit_exceeded / rate_limited / key_rotated
    """
    at = at or now_dt()
    if rec is None:
        return False, "unknown_key"
    if rec.get("status") != "active":
        return False, "key_revoked"
    rot = rotation_info(rec)
    if rot.get("next_id"):
        grace_until = parse_dt(rot.get("grace_until"))
        if grace_until is not None and at > grace_until:
            return False, "key_rotated"
        if grace_until is None:
            return False, "key_rotated"
    exp = parse_dt(rec.get("expires_at"))
    if exp is not None and at > exp:
        return False, "key_expired"
    ep = normalize_endpoint(endpoint)
    if ep not in (rec.get("endpoints") or []):
        return False, "out_of_scope"
    mc = rec.get("max_calls")
    if mc is not None and int(rec.get("calls", 0)) >= int(mc):
        return False, "limit_exceeded"
    rate = rec.get("rate_per_minute")
    if rate is not None:
        now_ts = at.timestamp()
        recent = [t for t in (rec.get("recent_verify_ts") or [])
                  if now_ts - float(t) < RATE_WINDOW_SECONDS]
        if len(recent) >= int(rate):
            return False, "rate_limited"
    return True, None


def log_usage(usage_path, key_id, endpoint, result, at=None):
    """利用記録を1行足す。残すのは日時・キーID・エンドポイント・結果だけ。
    鍵の値（平文・ハッシュ）は残さない。"""
    entry = {
        "ts": fmt(at or now_dt()),
        "key_id": key_id,
        "endpoint": normalize_endpoint(endpoint) if endpoint else None,
        "result": result,
    }
    with open(usage_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def read_usage(usage_path):
    if not os.path.exists(usage_path):
        return []
    out = []
    with open(usage_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out


def verify_and_record(ledger_path, usage_path, plain, endpoint, at=None):
    """台帳を読み直して照合し、結果を利用記録に残す。

    成功したら回数と頻度窓を台帳へ書き戻す。無効化は台帳を
    読み直すため、次の照合から効く。
    戻り値: (ok, code, key_id) ― code は成功時 "ok"。
    """
    at = at or now_dt()
    ledger, _warn = load_ledger(ledger_path)
    rec = find_by_key(ledger, plain)
    ok, code = check_record(rec, endpoint, at=at)
    if not ok:
        log_usage(usage_path, rec["id"] if rec else None, endpoint,
                  "denied_" + code, at=at)
        return False, code, (rec["id"] if rec else None)
    now_ts = at.timestamp()
    rec["recent_verify_ts"] = [
        t for t in (rec.get("recent_verify_ts") or [])
        if now_ts - float(t) < RATE_WINDOW_SECONDS]
    rec["recent_verify_ts"].append(now_ts)
    rec["calls"] = int(rec.get("calls", 0)) + 1
    save_ledger(ledger_path, ledger)
    log_usage(usage_path, rec["id"], endpoint, "ok", at=at)
    return True, "ok", rec["id"]


def revoke_key(ledger, key_id, at=None):
    """キーを無効化する。(記録, 変更したか) を返す。"""
    rec = ledger["keys"].get(key_id)
    if rec is None:
        raise TrialKeyError("not_found", f"そのIDの試用キーはありません: {key_id}",
                            "list で ID を確認してください")
    if rec.get("status") != "active":
        return rec, False
    rec["status"] = "revoked"
    rec["revoked_at"] = fmt(at or now_dt())
    return rec, True


# ---------------- 連携キット ----------------

def build_kit(rec, profile=None):
    """相手先向け連携キット文書（Markdown）を組み立てる。

    キーの値その物は絶対に印刷しない。先頭のヒント（接頭辞＋2文字）
    だけを載せ、値は「別にお渡しする」前提の設計にする。
    """
    if profile is None:
        profile = get_profile(rec.get("profile"))
    lines = []
    lines.append(f"# 連携キット ― {profile.get('product', '')} 試用キー")
    lines.append("")
    lines.append(f"発行元: {profile.get('issuer', 'AIS')}")
    lines.append(f"相手先: {rec['holder']}")
    lines.append(f"キーID: {rec['id']}（キーの先頭: {rec.get('hint', '')}... 。値その物は別にお渡しします）")
    lines.append("")
    lines.append("## 接続仕様")
    lines.append("")
    lines.append(f"- 接続先: {rec.get('target_api', '')}")
    lines.append("- 渡し方: HTTPヘッダ `X-AIS-Trial-Key` に試用キーの値を入れてください")
    lines.append("- 対象エンドポイント（読み取り専用）:")
    for ep in rec.get("endpoints") or []:
        lines.append(f"  - GET {ep}")
    lines.append("")
    lines.append("## 呼び出しの例")
    lines.append("")
    lines.append("```")
    ep0 = (rec.get("endpoints") or ["/"])[0]
    lines.append(f"curl -H \"X-AIS-Trial-Key: （別にお渡しした試用キーの値）\" \\")
    lines.append(f"  {rec.get('target_api', '')}{ep0}")
    lines.append("```")
    lines.append("")
    lines.append("## 試用の条件")
    lines.append("")
    lines.append(f"- 期限: {rec.get('expires_at', '')} まで")
    lines.append(f"- 回数上限: {rec.get('max_calls', '')} 回")
    lines.append(f"- 頻度上限: 1分あたり {rec.get('rate_per_minute', '')} 回")
    for t in profile.get("terms") or []:
        lines.append(f"- {t}")
    rot = rotation_info(rec)
    if rot.get("enabled"):
        lines.append("")
        lines.append("## キーの自動ローテーション（交代）")
        lines.append("")
        lines.append(f"- このキーにはローテーション方針があります: {rot.get('rotate_days')}日ごとに新しいキーへ交代します（現在は第{rot.get('generation')}世代）")
        lines.append(f"- 次回交代予定: {rot.get('next_rotation_at')}")
        lines.append(f"- 交代後も旧キーは {rot.get('grace_hours')}時間 の猶予の間だけ使えます。猶予を過ぎると旧キーは key_rotated として拒否されます")
        lines.append("- 交代時は、新しいキーの値を発行元から別にお渡しします。猶予が終わる前に新しいキーへ切り替えてください")
    lines.append("")
    lines.append("## 問い合わせ先")
    lines.append("")
    lines.append(profile.get("contact", ""))
    lines.append("")
    return "\n".join(lines)


# ---------------- 配布台帳 ----------------

def empty_dist():
    return {"records": {}}


def load_dist(path):
    if not os.path.exists(path):
        return empty_dist()
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and "records" in data:
            return data
    except Exception:
        pass
    return empty_dist()


def save_dist(path, dist):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dist, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def distribute(dist, rec, channel, at=None):
    """配布を台帳に記録する。キーの値は記録しない。"""
    channel = guard_label(channel, "配布経路")
    if rec["id"] in dist["records"]:
        raise TrialKeyError("already_distributed",
                            f"{rec['id']} は配布台帳に記録済みです",
                            "配布は1キー1回だけ記録します。状態の変更は dist-state で行ってください")
    d = {
        "key_id": rec["id"],
        "holder": rec["holder"],
        "profile": rec.get("profile", ""),
        "product": rec.get("product", ""),
        "distributed_at": fmt(at or now_dt()),
        "channel": channel,
        "expires_at": rec.get("expires_at", ""),
        "max_calls": rec.get("max_calls", ""),
        "rate_per_minute": rec.get("rate_per_minute", ""),
        "state": "未開始",
        "history": [{"state": "未開始", "at": fmt(at or now_dt())}],
    }
    dist["records"][rec["id"]] = d
    return d


def set_dist_state(dist, key_id, state, at=None):
    if state not in DIST_STATES:
        raise TrialKeyError("bad_state", f"状態は {'／'.join(DIST_STATES)} のいずれかです",
                            "dist-state の --state を見直してください")
    d = dist["records"].get(key_id)
    if d is None:
        raise TrialKeyError("not_distributed", f"{key_id} は配布台帳にありません",
                            "先に distribute で配布を記録してください")
    d["state"] = state
    d["history"].append({"state": state, "at": fmt(at or now_dt())})
    return d


# ---------------- CLI ----------------

def emit(args, command, result, human_lines=None):
    if getattr(args, "json", False):
        print(json.dumps({"ok": True, "command": command, "result": result},
                         ensure_ascii=False, indent=2))
    else:
        for line in (human_lines or []):
            print(line)


def fail(err):
    print(json.dumps({"ok": False, "error": {"code": err.code,
                                             "message": err.message,
                                             "next": err.next}},
                     ensure_ascii=False, indent=2))
    return err.exit_code


def cmd_issue(args):
    ledger, warn = load_ledger(args.ledger)
    profile = get_profile(getattr(args, "profile", None),
                          getattr(args, "config", None))
    rec, plain = issue_key(
        ledger, args.holder, args.days,
        endpoints=(args.endpoints.split(",") if args.endpoints else None),
        max_calls=args.max_calls, rate_per_minute=args.rate_per_minute,
        profile=profile,
        rotate_days=getattr(args, "rotate_days", None),
        grace_hours=getattr(args, "grace_hours", 24))
    save_ledger(args.ledger, ledger)
    result = public_record(rec)
    result["key"] = plain
    result["note"] = "試用キーの平文が表示されるのは発行時の今回だけです。台帳にはハッシュだけが残ります。"
    if warn:
        result["warning"] = warn
    lines = [f"試用キーを発行しました: {rec['id']}（持ち主: {rec['holder']}）",
             f"試用キー: {plain}",
             "この平文が表示されるのは今回だけです。",
             f"対象: {rec['target_api']} の読み取り専用・公開範囲",
             f"エンドポイント: {', '.join(rec['endpoints'])}",
             f"期限: {rec['expires_at']} / 回数上限: {rec['max_calls']} / "
             f"頻度上限: 1分あたり{rec['rate_per_minute']}回"]
    rot = rotation_info(rec)
    if rot.get("enabled"):
        lines.append(f"ローテーション: {rot['rotate_days']}日ごと（猶予{rot['grace_hours']}時間） "
                     f"次回交代予定: {rot['next_rotation_at']}")
    emit(args, "issue", result, lines)
    return 0


def cmd_verify(args):
    ok, code, key_id = verify_and_record(args.ledger, args.usage,
                                         args.key, args.endpoint)
    result = {"ok_key": ok, "code": code, "key_id": key_id,
              "endpoint": normalize_endpoint(args.endpoint)}
    if getattr(args, "json", False):
        print(json.dumps({"ok": True, "command": "verify", "result": result},
                         ensure_ascii=False, indent=2))
    else:
        print(f"照合: {'使えます' if ok else '使えません（' + code + '）'} "
              f"キーID: {key_id} エンドポイント: {result['endpoint']}")
    return 0 if ok else 1


def cmd_revoke(args):
    ledger, _ = load_ledger(args.ledger)
    rec, changed = revoke_key(ledger, args.id)
    save_ledger(args.ledger, ledger)
    lines = [f"{rec['id']} を無効化しました。次の照合から止まります。" if changed
             else f"{rec['id']} は既に無効化済みです。"]
    emit(args, "revoke", {"key": public_record(rec), "changed": changed}, lines)
    return 0


def _at_arg(args):
    raw = getattr(args, "at", None)
    if not raw:
        return None
    at = parse_dt(raw)
    if at is None:
        raise TrialKeyError("bad_at", f"日時の形式が違います: {raw}",
                            "--at は YYYY-MM-DD HH:MM:SS の形式で指定してください")
    return at


def cmd_rotate(args):
    at = _at_arg(args)
    ledger, _ = load_ledger(args.ledger)
    old, new_rec, plain = rotate_key(
        ledger, args.id, at=at,
        rotation_log_path=getattr(args, "rotation_log", None) or DEFAULT_ROTATION_LOG)
    save_ledger(args.ledger, ledger)
    result = {"old_key": public_record(old), "new_key": public_record(new_rec),
              "key": plain,
              "grace_until": rotation_info(old).get("grace_until"),
              "note": "後継キーの平文が表示されるのは今回だけです。旧キーは猶予期限まで使えます。"}
    lines = [f"{old['id']} を交代しました。後継は {new_rec['id']}（第{rotation_info(new_rec)['generation']}世代）です",
             f"後継キー: {plain}",
             "この平文が表示されるのは今回だけです。",
             f"旧キー {old['id']} は {result['grace_until']} まで使えます（猶予）"]
    emit(args, "rotate", result, lines)
    return 0


def cmd_rotate_due(args):
    at = _at_arg(args)
    ledger, _ = load_ledger(args.ledger)
    due = find_due_rotations(ledger, at=at)
    due_view = [{"id": r["id"], "holder": r["holder"],
                 "generation": rotation_info(r)["generation"],
                 "next_rotation_at": rotation_info(r)["next_rotation_at"]}
                for r in due]
    rotated = []
    if getattr(args, "apply", False) and due:
        done = rotate_due(ledger, at=at,
                          rotation_log_path=getattr(args, "rotation_log", None) or DEFAULT_ROTATION_LOG)
        save_ledger(args.ledger, ledger)
        for old, new_rec, plain in done:
            rotated.append({"old_key": public_record(old),
                            "new_key": public_record(new_rec), "key": plain})
    result = {"due": due_view, "due_count": len(due_view),
              "applied": bool(getattr(args, "apply", False)),
              "rotated": rotated,
              "note": ("--apply の時だけ交代を実行します。後継キーの平文はこの結果の中に今回だけ表示されます。"
                       if rotated else "一覧だけの確認です（--apply で交代を実行）")}
    lines = [f"交代対象は {len(due_view)} 件です"]
    for d in due_view:
        lines.append(f"- {d['id']} 持ち主:{d['holder']} 世代:{d['generation']} 次回交代予定:{d['next_rotation_at']}")
    for r in rotated:
        lines.append(f"交代しました: {r['old_key']['id']} → {r['new_key']['id']} 後継キー: {r['key']}")
    emit(args, "rotate-due", result, lines)
    return 0


def cmd_list(args):
    ledger, warn = load_ledger(args.ledger)
    keys = [public_record(r) for r in ledger["keys"].values()]
    lines = [f"試用キーは {len(keys)} 件です"]
    for r in keys:
        rot = rotation_info(r)
        lines.append(f"- {r['id']} 持ち主:{r['holder']} 状態:{r['status']} "
                     f"使った回数:{r['calls']}/{r['max_calls']} "
                     f"頻度上限:1分あたり{r['rate_per_minute']}回 "
                     f"期限:{r['expires_at']} "
                     f"世代:{rot['generation']} "
                     f"次回交代予定:{rot['next_rotation_at'] or 'なし'}")
    emit(args, "list", {"keys": keys, "count": len(keys), "warning": warn}, lines)
    return 0


def cmd_usage(args):
    entries = read_usage(args.usage)
    if args.key:
        entries = [e for e in entries if e.get("key_id") == args.key]
    total = len(entries)
    shown = entries[-args.limit:]
    counts = {}
    for e in entries:
        counts[e.get("result")] = counts.get(e.get("result"), 0) + 1
    lines = [f"利用記録は {total} 件（結果の内訳: {counts}）"]
    for e in shown:
        lines.append(f"- {e['ts']} {e.get('key_id')} {e.get('endpoint')} {e.get('result')}")
    emit(args, "usage", {"entries": shown, "count": total, "by_result": counts}, lines)
    return 0


def cmd_status(args):
    ledger, warn = load_ledger(args.ledger)
    counts = {}
    total_calls = 0
    for rec in ledger["keys"].values():
        counts[rec.get("status")] = counts.get(rec.get("status"), 0) + 1
        total_calls += int(rec.get("calls", 0))
    key_details = []
    for rec in ledger["keys"].values():
        rot = rotation_info(rec)
        key_details.append({"id": rec["id"], "holder": rec.get("holder"),
                            "status": rec.get("status"),
                            "generation": rot["generation"],
                            "rotation_enabled": rot["enabled"],
                            "next_rotation_at": rot["next_rotation_at"]})
    result = {"keys_total": len(ledger["keys"]), "by_status": counts,
              "total_calls": total_calls, "target_api": TARGET_API,
              "public_read_endpoints": list(PUBLIC_READ_ENDPOINTS),
              "keys": key_details,
              "warning": warn}
    lines = [f"試用キー: 全{result['keys_total']}件（状態別: {counts}） "
             f"照合に成功した回数: {total_calls}",
             f"対象: {TARGET_API} の読み取り専用・公開範囲のみ"]
    for d in key_details:
        lines.append(f"- {d['id']} 世代:{d['generation']} "
                     f"次回交代予定:{d['next_rotation_at'] or 'なし'}")
    emit(args, "status", result, lines)
    return 0


def cmd_kit(args):
    ledger, _ = load_ledger(args.ledger)
    rec = ledger["keys"].get(args.id)
    if rec is None:
        raise TrialKeyError("not_found", f"そのIDの試用キーはありません: {args.id}",
                            "list で ID を確認してください")
    profile = get_profile(rec.get("profile"), getattr(args, "config", None))
    kit = build_kit(rec, profile)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(kit)
    result = {"key_id": rec["id"], "holder": rec["holder"],
              "out": args.out, "kit": kit if not args.out else None,
              "note": "キット文書にキーの値は含まれていません"}
    emit(args, "kit", result, [kit] if not args.out else
         [f"連携キットを {args.out} へ出しました（キーの値は含まれていません）"])
    return 0


def cmd_distribute(args):
    ledger, _ = load_ledger(args.ledger)
    rec = ledger["keys"].get(args.id)
    if rec is None:
        raise TrialKeyError("not_found", f"そのIDの試用キーはありません: {args.id}",
                            "list で ID を確認してください")
    dist = load_dist(args.dist)
    d = distribute(dist, rec, args.channel)
    save_dist(args.dist, dist)
    emit(args, "distribute", d,
         [f"配布を記録しました: {d['key_id']}（{d['holder']}／{d['channel']}／状態: 未開始）"])
    return 0


def cmd_dist_state(args):
    dist = load_dist(args.dist)
    d = set_dist_state(dist, args.id, args.state)
    save_dist(args.dist, dist)
    emit(args, "dist-state", d, [f"{d['key_id']} の状態を「{d['state']}」にしました"])
    return 0


def cmd_dist_list(args):
    dist = load_dist(args.dist)
    recs = list(dist["records"].values())
    lines = [f"配布台帳は {len(recs)} 件です"]
    for d in recs:
        lines.append(f"- {d['key_id']} {d['holder']} 状態:{d['state']} "
                     f"配布:{d['distributed_at']} 経路:{d['channel']}")
    emit(args, "dist-list", {"records": recs, "count": len(recs)}, lines)
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="trialkey.py",
                                description="外部試用キー係（汎用。プロファイルで対象を差し替え）")
    sub = p.add_subparsers(dest="command")

    def common(sp):
        sp.add_argument("--json", action="store_true", help="機械可読なJSONで返す")
        sp.add_argument("--ledger", default=DEFAULT_LEDGER)
        sp.add_argument("--usage", default=DEFAULT_USAGE)
        sp.add_argument("--dist", default=DEFAULT_DIST)
        sp.add_argument("--config", default=DEFAULT_CONFIG)
        sp.add_argument("--rotation-log", default=DEFAULT_ROTATION_LOG)

    sp = sub.add_parser("issue", help="試用キーを発行する（平文の表示は今回だけ）")
    common(sp)
    sp.add_argument("--holder", required=True,
                    help="持ち主名（相手先の会社名・団体名・用途名。メール・電話番号は不可）")
    sp.add_argument("--days", type=int, required=True,
                    help="有効日数（期限つきのため必須）")
    sp.add_argument("--endpoints", default=None,
                    help="許可エンドポイント（カンマ区切り。省略時は公開読み取り範囲の全て）")
    sp.add_argument("--max-calls", type=int, default=100, help="回数上限（既定100）")
    sp.add_argument("--rate-per-minute", type=int, default=10,
                    help="頻度上限・1分あたりの回数（既定10）")
    sp.add_argument("--profile", default=None,
                    help="プロファイル名（省略時は設定の既定。AIS APIプリセット等）")
    sp.add_argument("--rotate-days", type=int, default=None,
                    help="自動ローテーションの間隔（日）。指定するとN日ごとに交代する方針を付ける")
    sp.add_argument("--grace-hours", type=int, default=24,
                    help="交代後も旧キーが使える猶予時間（既定24時間）")
    sp.set_defaults(func=cmd_issue)

    sp = sub.add_parser("rotate", help="指定キーの後継キーを発行する（旧キーは猶予期限まで使える）")
    common(sp)
    sp.add_argument("--id", required=True)
    sp.add_argument("--at", default=None, help="交代日時の固定（テスト用。YYYY-MM-DD HH:MM:SS）")
    sp.set_defaults(func=cmd_rotate)

    sp = sub.add_parser("rotate-due", help="交代予定を過ぎた有効キーの一覧（--apply で一括交代）")
    common(sp)
    sp.add_argument("--apply", action="store_true", help="一覧だけでなく交代を実行する")
    sp.add_argument("--at", default=None, help="判定日時の固定（テスト用。YYYY-MM-DD HH:MM:SS）")
    sp.set_defaults(func=cmd_rotate_due)

    sp = sub.add_parser("kit", help="連携キット文書を生成する（キーの値は含めない）")
    common(sp)
    sp.add_argument("--id", required=True)
    sp.add_argument("--out", default=None, help="出力先ファイル（省略時は標準出力）")
    sp.set_defaults(func=cmd_kit)

    sp = sub.add_parser("distribute", help="配布を配布台帳へ記録する（状態: 未開始）")
    common(sp)
    sp.add_argument("--id", required=True)
    sp.add_argument("--channel", required=True,
                    help="配布経路（例: メールで個別送付。メールアドレス自体は書かない）")
    sp.set_defaults(func=cmd_distribute)

    sp = sub.add_parser("dist-state", help="配布台帳の試用状態を進める")
    common(sp)
    sp.add_argument("--id", required=True)
    sp.add_argument("--state", required=True,
                    help="未開始／試用中／終了／評価済み")
    sp.set_defaults(func=cmd_dist_state)

    sp = sub.add_parser("dist-list", help="配布台帳の一覧")
    common(sp)
    sp.set_defaults(func=cmd_dist_list)

    sp = sub.add_parser("verify", help="試用キーをローカル台帳で照合する（外部へは出ない）")
    common(sp)
    sp.add_argument("--key", required=True)
    sp.add_argument("--endpoint", required=True,
                    help="対象エンドポイント（例: /capsule/lookup）")
    sp.set_defaults(func=cmd_verify)

    sp = sub.add_parser("revoke", help="試用キーを無効化する（次の照合から効く）")
    common(sp)
    sp.add_argument("--id", required=True)
    sp.set_defaults(func=cmd_revoke)

    sp = sub.add_parser("list", help="試用キーの一覧（ハッシュは出さない）")
    common(sp)
    sp.set_defaults(func=cmd_list)

    sp = sub.add_parser("usage", help="利用記録を見る")
    common(sp)
    sp.add_argument("--key", default=None, help="キーIDで絞る")
    sp.add_argument("--limit", type=int, default=20)
    sp.set_defaults(func=cmd_usage)

    sp = sub.add_parser("status", help="状態の要約")
    common(sp)
    sp.set_defaults(func=cmd_status)

    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 2
    try:
        return args.func(args)
    except TrialKeyError as e:
        return fail(e)


if __name__ == "__main__":
    sys.exit(main())
