#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
絶対認証システム（zettai-auth-tool）v0.1.0

AISの既存の部品をすべて組み合わせた「入口の認証」の仕組みです。

組み合わせた部品:
1. 成立点認証：HMAC-SHA256署名＋ハッシュチェーン台帳＋リプレイ防止。
   「正しく成立した物」だけが証明を持てます。
2. システムAPI連携キー：鍵の発行、危険時の即時カット、失効。
   台帳には鍵のハッシュだけを残し、値は発行時に1回だけ表示します。
   門は判定のたびに台帳を読み直すため、カット・失効は次の判定から
   即時に効きます（手作業の反映手順はありません）。
3. タイムラインゲート：入口の門。証明を示せない物は通しません
   （fail-closed＝迷ったら閉める）。
4. タイムラインパトロール：通過と拒否のすべてを台帳に残し、
   後から見回って異常（偽造の試み・スパム的な集中など）を拾えます。

スパム対策:
- ワンタイムの値（ノンス）：1回通ったお願いは二度と通しません。
- 頻度の制限：鍵ごとに1分あたりの判定回数の上限を設けます。
- 証明のない自動送信、失効した鍵、使い回しは、すべて門で拒否します。

【正直な線引き】
- 「絶対」は製品名です。侵入の防止を保証する物ではありません。
- 守るのは、この門を通るアクセスだけです。門の外の経路は守れません。
- 鍵その物が盗まれた場合は弱くなります。鍵の保管が前提です
  （現行版の鍵の保管は、権限0600のファイルという簡易な方式です）。
- お金やアカウントの本番の承認・本人確認・決済に使う物ではありません。
  用途は「自分のAPIや道具の入口を守る」ための認証です。
- 個人データは扱いません。鍵のラベルにメールアドレス・電話番号
  らしい文字列が入っていたら登録を止めます。

使い方:
  python3 zettai.py [--data FOLDER] issue-key --label TEXT
  python3 zettai.py [--data FOLDER] list-keys
  python3 zettai.py [--data FOLDER] revoke --id KEYID
  python3 zettai.py [--data FOLDER] cut --id KEYID        （緊急カット）
  python3 zettai.py [--data FOLDER] cut-all               （全鍵カット）
  python3 zettai.py [--data FOLDER] prove --client FILE --resource TEXT [--body TEXT]
  python3 zettai.py [--data FOLDER] check --request JSON  （通れば0、拒否は1）
  python3 zettai.py [--data FOLDER] patrol [--report]
  python3 zettai.py [--data FOLDER] chain
  python3 zettai.py [--data FOLDER] status

データフォルダ内:
  keys.json     鍵の台帳（ID・ラベル・発行日・状態・ハッシュのみ。値は残らない）
  secrets.json  鍵の値の保管（権限0600。本番では安全領域に置く想定）
  state.json    使用済みノンスと頻度カウンタ
  audit.jsonl   ハッシュチェーン監査台帳（発行・カット・通過・拒否の全記録）
"""

import argparse
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import time
from datetime import datetime, timedelta, timezone

VERSION = "0.1.0"
GENESIS = "0" * 64
JST = timezone(timedelta(hours=9))
KEY_PREFIX = "aisza_"

DEFAULT_CONFIG = {
    "ts_window_seconds": 120,      # お願いの時刻のゆるし幅（秒）
    "rate_limit_per_minute": 60,   # 鍵ごとの1分あたり判定回数の上限
    "nonce_ttl_seconds": 600,      # 使用済みノンスを覚えておく期間（秒）
    "patrol_burst_threshold": 5,   # 巡回で「集中」とみなす拒否の件数
}

EMAIL_LIKE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_LIKE = re.compile(r"0\d{1,4}-\d{1,4}-\d{4}|\d{10,}")


# ---------- 汎用 ----------

def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode("utf-8")


def now_iso():
    return datetime.now(JST).isoformat(timespec="seconds")


def sha256_hex(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def guard_label(label):
    """ラベルに個人データらしい文字列が入っていたら止める。"""
    if EMAIL_LIKE.search(label) or PHONE_LIKE.search(label):
        raise ValueError(
            "ラベルにメールアドレス・電話番号らしい文字列が含まれています。"
            "台帳には個人データを記録しないでください")


# ---------- 門（本体） ----------

class ZettaiGate:
    def __init__(self, data_dir, config=None):
        self.dir = data_dir
        self.keys_path = os.path.join(data_dir, "keys.json")
        self.secrets_path = os.path.join(data_dir, "secrets.json")
        self.state_path = os.path.join(data_dir, "state.json")
        self.audit_path = os.path.join(data_dir, "audit.jsonl")
        os.makedirs(data_dir, exist_ok=True)
        self.config = dict(DEFAULT_CONFIG)
        if config:
            self.config.update(config)

    # ----- ファイルの読み書き -----

    def _load_json(self, path, default):
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        return default

    def _save_json(self, path, data, mode=None):
        tmp = path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
                     mode if mode is not None else 0o644)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
        if mode is not None:
            os.chmod(path, mode)

    def load_keys(self):
        """鍵の台帳は判定のたびに読み直す（カット・失効を即時に効かせるため）。"""
        return self._load_json(self.keys_path, {"keys": []})

    def load_secrets(self):
        return self._load_json(self.secrets_path, {})

    def load_state(self):
        return self._load_json(self.state_path,
                               {"used_nonces": {}, "attempts": {}})

    def save_state(self, state):
        self._save_json(self.state_path, state)

    # ----- ハッシュチェーン監査台帳（成立点認証の部品） -----

    def audit_records(self):
        records = []
        if os.path.exists(self.audit_path):
            with open(self.audit_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        records.append(json.loads(line))
        return records

    @staticmethod
    def record_hash(prev, body):
        return hashlib.sha256(prev.encode("ascii") + canonical(body)).hexdigest()

    def append_audit(self, event, key_id, detail):
        records = self.audit_records()
        prev = records[-1]["hash"] if records else GENESIS
        body = {
            "seq": len(records),
            "ts": now_iso(),
            "event": event,
            "key_id": key_id or "",
            "detail": detail,
            "prev": prev,
        }
        rec = dict(body)
        rec["hash"] = self.record_hash(prev, body)
        with open(self.audit_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec

    def verify_chain(self):
        records = self.audit_records()
        prev = GENESIS
        for i, rec in enumerate(records):
            if rec.get("seq") != i or rec.get("prev") != prev:
                return False, i
            body = {k: rec[k] for k in
                    ("seq", "ts", "event", "key_id", "detail", "prev")}
            if self.record_hash(prev, body) != rec.get("hash"):
                return False, i
            prev = rec["hash"]
        return True, None

    def chain_root(self):
        records = self.audit_records()
        return records[-1]["hash"] if records else GENESIS

    # ----- 鍵の発行・失効・カット（連携キーの部品） -----

    def issue_key(self, label=""):
        guard_label(label or "")
        data = self.load_keys()
        seq = len(data["keys"]) + 1
        key_id = "ZA-%04d" % seq
        while any(k["id"] == key_id for k in data["keys"]):
            seq += 1
            key_id = "ZA-%04d" % seq
        secret = KEY_PREFIX + secrets.token_hex(20)
        data["keys"].append({
            "id": key_id,
            "label": label or "",
            "issued": now_iso(),
            "status": "active",
            "hash": sha256_hex(secret),
        })
        self._save_json(self.keys_path, data)
        sec = self.load_secrets()
        sec[key_id] = secret
        self._save_json(self.secrets_path, sec, mode=0o600)
        self.append_audit("key_issue", key_id, "label=%s" % (label or ""))
        return key_id, secret

    def _set_status(self, key_id, status, event, detail):
        data = self.load_keys()
        for k in data["keys"]:
            if k["id"] == key_id:
                if k["status"] == status:
                    return False
                k["status"] = status
                k[event + "_at"] = now_iso()
                self._save_json(self.keys_path, data)
                self.append_audit(event, key_id, detail)
                return True
        raise KeyError("鍵ID %s は台帳にありません" % key_id)

    def revoke(self, key_id):
        """失効。次の判定から即時に効く。"""
        return self._set_status(key_id, "revoked", "key_revoke", "失効")

    def cut(self, key_id):
        """緊急カット。危険な時にその鍵だけを即時に止める。"""
        return self._set_status(key_id, "cut", "key_cut", "緊急カット")

    def cut_all(self):
        """全鍵カット。門その物を緊急停止する。"""
        data = self.load_keys()
        n = 0
        for k in data["keys"]:
            if k["status"] == "active":
                k["status"] = "cut"
                k["key_cut_at"] = now_iso()
                n += 1
        self._save_json(self.keys_path, data)
        self.append_audit("key_cut_all", "", "全鍵カット（%d件）" % n)
        return n

    def find_key(self, key_id):
        for k in self.load_keys()["keys"]:
            if k["id"] == key_id:
                return k
        return None

    # ----- お願いの組み立て（クライアント側の手伝い） -----

    @staticmethod
    def sign(secret, req_body):
        return hmac.new(secret.encode("utf-8"), canonical(req_body),
                        hashlib.sha256).hexdigest()

    @staticmethod
    def make_request(key_id, secret, resource, body="", ts=None, nonce=None):
        body_hash = sha256_hex(body or "")
        req_body = {
            "key_id": key_id,
            "ts": int(ts if ts is not None else time.time()),
            "nonce": nonce or secrets.token_hex(16),
            "resource": resource,
            "body_sha256": body_hash,
        }
        req = dict(req_body)
        req["sig"] = ZettaiGate.sign(secret, req_body)
        return req

    # ----- 門の判定（タイムラインゲートの部品） -----

    def check(self, request, body=""):
        """門の判定。戻り値は {"allow": bool, "reason": str, "key_id": str}。
        理由のコード:
          ok / no_proof（証明なし） / bad_format / unknown_key /
          revoked_key（失効・カット済み） / stale_timestamp /
          replay（使い回し） / rate_limited（頻度超過） /
          body_mismatch / bad_signature（署名不一致）
        判定のたびに監査台帳へ1行残す。どの段で落ちても拒否（fail-closed）。
        """
        def deny(reason, key_id=""):
            self.append_audit("deny", key_id, reason)
            return {"allow": False, "reason": reason, "key_id": key_id}

        if not isinstance(request, dict):
            return deny("no_proof")
        key_id = request.get("key_id")
        if not key_id:
            return deny("no_proof")
        ts = request.get("ts")
        nonce = request.get("nonce")
        resource = request.get("resource")
        sig = request.get("sig")
        body_hash = request.get("body_sha256")
        if not (isinstance(ts, int) and isinstance(nonce, str) and nonce
                and isinstance(resource, str)
                and isinstance(sig, str) and isinstance(body_hash, str)):
            return deny("bad_format", key_id)

        key = self.find_key(key_id)
        if key is None:
            return deny("unknown_key", key_id)
        if key["status"] != "active":
            return deny("revoked_key", key_id)

        now = time.time()
        if abs(now - ts) > self.config["ts_window_seconds"]:
            return deny("stale_timestamp", key_id)

        state = self.load_state()
        used = state.setdefault("used_nonces", {})
        # 期限切れのノンス覚えを掃除する
        ttl = self.config["nonce_ttl_seconds"]
        used = {k: v for k, v in used.items() if now - v < ttl}
        state["used_nonces"] = used
        nonce_mark = key_id + ":" + nonce
        if nonce_mark in used:
            self.save_state(state)
            return deny("replay", key_id)

        # 頻度の制限（試行回数で数える：洪水のような自動送信を止める）
        attempts = state.setdefault("attempts", {})
        window = [t for t in attempts.get(key_id, []) if now - t < 60]
        if len(window) >= self.config["rate_limit_per_minute"]:
            attempts[key_id] = window
            state["attempts"] = attempts
            self.save_state(state)
            return deny("rate_limited", key_id)
        window.append(now)
        attempts[key_id] = window
        state["attempts"] = attempts

        if body is not None and body != "":
            if sha256_hex(body) != body_hash:
                self.save_state(state)
                return deny("body_mismatch", key_id)
        elif body_hash != sha256_hex(""):
            # 本文が渡されていないのに本文ハッシュが空でない場合は、
            # 呼び出し側の不備として閉める（fail-closed）
            self.save_state(state)
            return deny("body_mismatch", key_id)

        secret = self.load_secrets().get(key_id)
        if not secret:
            self.save_state(state)
            return deny("bad_signature", key_id)
        req_body = {
            "key_id": key_id,
            "ts": ts,
            "nonce": nonce,
            "resource": resource,
            "body_sha256": body_hash,
        }
        expected = self.sign(secret, req_body)
        if not hmac.compare_digest(expected, sig):
            self.save_state(state)
            return deny("bad_signature", key_id)

        used[nonce_mark] = now
        state["used_nonces"] = used
        self.save_state(state)
        self.append_audit("pass", key_id, "resource=%s" % resource)
        return {"allow": True, "reason": "ok", "key_id": key_id}

    # ----- 巡回（タイムラインパトロールの部品） -----

    def patrol(self):
        """監査台帳を見回り、通過・拒否の集計と異常の疑いを返す。"""
        records = self.audit_records()
        ok, broken = self.verify_chain()
        passes = [r for r in records if r["event"] == "pass"]
        denies = [r for r in records if r["event"] == "deny"]
        by_reason = {}
        for r in denies:
            by_reason[r["detail"]] = by_reason.get(r["detail"], 0) + 1
        by_key_reason = {}
        for r in denies:
            kk = (r["key_id"] or "(なし)", r["detail"])
            by_key_reason[kk] = by_key_reason.get(kk, 0) + 1
        threshold = self.config["patrol_burst_threshold"]
        alerts = []
        for (kid, reason), n in sorted(by_key_reason.items()):
            if n >= threshold:
                alerts.append(
                    "集中した拒否：鍵 %s で %s が %d 件（攻撃やスパムの疑い）"
                    % (kid, reason, n))
        if not ok:
            alerts.append(
                "監査台帳のチェーン異常：seq=%d で不整合（改ざんの疑い）" % broken)
        return {
            "records": len(records),
            "passes": len(passes),
            "denies": len(denies),
            "by_reason": by_reason,
            "chain_ok": ok,
            "chain_broken_at": broken,
            "root": self.chain_root(),
            "alerts": alerts,
        }


# ---------- CLI ----------

def load_config(data_dir):
    cfg_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "config.json")
    config = None
    if os.path.exists(cfg_path):
        with open(cfg_path, "r", encoding="utf-8") as f:
            config = json.load(f)
    return config


def make_gate(args):
    return ZettaiGate(args.data, config=load_config(args.data))


def cmd_issue_key(gate, args):
    try:
        key_id, secret = gate.issue_key(args.label or "")
    except ValueError as e:
        print("エラー: %s" % e, file=sys.stderr)
        return 2
    print("鍵を発行しました。この値は今この1回だけ表示されます。")
    print("台帳にはハッシュだけを記録しました（値その物は残りません）。")
    print("")
    print("鍵ID: %s" % key_id)
    print("ラベル: %s" % (args.label or ""))
    print("鍵: %s" % secret)
    if args.client_file:
        client = {"key_id": key_id, "secret": secret}
        fd = os.open(args.client_file,
                     os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(client, f, ensure_ascii=False, indent=2)
        print("クライアント用の控えを %s に書きました（権限0600）"
              % args.client_file)
    return 0


def cmd_list_keys(gate, args):
    keys = gate.load_keys()["keys"]
    if not keys:
        print("台帳は空です（発行済みの鍵はありません）")
        return 0
    for k in keys:
        print("%s  ラベル:%s  発行:%s  状態:%s" % (
            k["id"], k["label"], k["issued"], k["status"]))
    return 0


def cmd_revoke(gate, args):
    try:
        changed = gate.revoke(args.id)
    except KeyError as e:
        print("エラー: %s" % e, file=sys.stderr)
        return 1
    print("%s は既に失効しています" % args.id if not changed
          else "%s を失効させました（次の判定から即時に効きます）" % args.id)
    return 0


def cmd_cut(gate, args):
    try:
        changed = gate.cut(args.id)
    except KeyError as e:
        print("エラー: %s" % e, file=sys.stderr)
        return 1
    print("%s は既に止まっています" % args.id if not changed
          else "%s を緊急カットしました（次の判定から即時に効きます）" % args.id)
    return 0


def cmd_cut_all(gate, args):
    n = gate.cut_all()
    print("有効だった鍵 %d 件をすべてカットしました" % n)
    return 0


def cmd_prove(gate, args):
    with open(args.client, "r", encoding="utf-8") as f:
        client = json.load(f)
    req = ZettaiGate.make_request(client["key_id"], client["secret"],
                                  args.resource, args.body or "")
    print(json.dumps(req, ensure_ascii=False))
    return 0


def cmd_check(gate, args):
    try:
        request = json.loads(args.request)
    except Exception:
        print(json.dumps({"allow": False, "reason": "bad_format"},
                         ensure_ascii=False))
        return 1
    result = gate.check(request, body=args.body or "")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["allow"] else 1


def cmd_patrol(gate, args):
    result = gate.patrol()
    lines = []
    lines.append("監査台帳：%d 件（通過 %d 件／拒否 %d 件）"
                 % (result["records"], result["passes"], result["denies"]))
    if result["by_reason"]:
        lines.append("拒否の理由：")
        for reason, n in sorted(result["by_reason"].items()):
            lines.append("  %s：%d 件" % (reason, n))
    lines.append("チェーン照合：%s"
                 % ("正常" if result["chain_ok"] else "異常"))
    lines.append("現在のroot：%s" % result["root"])
    if result["alerts"]:
        lines.append("見回りの注意：")
        for a in result["alerts"]:
            lines.append("  ! %s" % a)
    else:
        lines.append("見回りの注意：なし")
    text = "\n".join(lines)
    print(text)
    if args.report:
        stamp = datetime.now(JST).strftime("%Y-%m-%d-%H%M")
        path = os.path.join(gate.dir, "patrol-%s.md" % stamp)
        with open(path, "w", encoding="utf-8") as f:
            f.write("# 絶対認証システム 巡回報告（%s）\n\n```\n%s\n```\n"
                    % (stamp, text))
        print("報告書：%s" % path)
    return 0


def cmd_chain(gate, args):
    ok, broken = gate.verify_chain()
    records = gate.audit_records()
    print("レコード数：%d" % len(records))
    print("現在のroot：%s" % gate.chain_root())
    if ok:
        print("チェーン照合：正常（改ざんは検出されませんでした）")
        return 0
    print("チェーン照合：異常（seq=%d のレコードで不整合を検出しました）" % broken)
    return 1


def cmd_status(gate, args):
    keys = gate.load_keys()["keys"]
    active = sum(1 for k in keys if k["status"] == "active")
    stopped = len(keys) - active
    records = gate.audit_records()
    passes = sum(1 for r in records if r["event"] == "pass")
    denies = sum(1 for r in records if r["event"] == "deny")
    print("鍵：発行 %d 件（有効 %d 件／停止 %d 件）" % (len(keys), active, stopped))
    print("監査台帳：%d 件（通過 %d 件／拒否 %d 件）" % (len(records), passes, denies))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="絶対認証システム（zettai-auth-tool）v%s" % VERSION)
    parser.add_argument("--data", default=os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "data"),
        help="データ保存フォルダ（既定：このスクリプトと同じ場所の data）")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("issue-key", help="鍵を発行する（値は1回だけ表示）")
    p.add_argument("--label", default="", help="鍵のラベル（個人データは入れない）")
    p.add_argument("--client-file", help="クライアント用の控えを書く場所（任意）")

    sub.add_parser("list-keys", help="鍵の台帳の一覧（値は出ない）")

    p = sub.add_parser("revoke", help="鍵を失効させる")
    p.add_argument("--id", required=True, help="鍵ID（例: ZA-0001）")

    p = sub.add_parser("cut", help="鍵を緊急カットする")
    p.add_argument("--id", required=True, help="鍵ID（例: ZA-0001）")

    sub.add_parser("cut-all", help="有効な鍵をすべてカットする")

    p = sub.add_parser("prove", help="クライアント用の控えから署名つきのお願いを作る")
    p.add_argument("--client", required=True, help="issue-key --client-file で作った控え")
    p.add_argument("--resource", required=True, help="お願い先の識別子")
    p.add_argument("--body", default="", help="本文（任意）")

    p = sub.add_parser("check", help="門の判定（通れば終了コード0）")
    p.add_argument("--request", required=True, help="prove が出した JSON 文字列")
    p.add_argument("--body", default="", help="本文（お願いに本文がある時）")

    p = sub.add_parser("patrol", help="監査台帳の見回り")
    p.add_argument("--report", action="store_true", help="報告書ファイルも残す")

    sub.add_parser("chain", help="監査台帳のrootとチェーン照合結果を表示する")
    sub.add_parser("status", help="件数のまとめ")

    args = parser.parse_args(argv)
    gate = make_gate(args)
    dispatch = {
        "issue-key": cmd_issue_key,
        "list-keys": cmd_list_keys,
        "revoke": cmd_revoke,
        "cut": cmd_cut,
        "cut-all": cmd_cut_all,
        "prove": cmd_prove,
        "check": cmd_check,
        "patrol": cmd_patrol,
        "chain": cmd_chain,
        "status": cmd_status,
    }
    return dispatch[args.command](gate, args)


if __name__ == "__main__":
    sys.exit(main())
