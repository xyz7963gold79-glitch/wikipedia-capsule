#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
成立点認証（販売版）v0.1.0

岡崎幸雄「新型認証システム ― 多重多層成立点認証」の「作れる核」の実装。
論文の7層モデル全部ではなく、次の3要素だけを実装する。

1. ワンタイム証明の発給（ナンバー単調増加、短い有効期限、HMAC署名）
2. 発行・検証の出来事のハッシュチェーン記録（改ざん検出、rootの表示）
3. 検証は「署名一致・未使用・期限内」が全て揃った瞬間だけ成立を返す
   （成立した証明は使用済みになり、再利用は必ず不成立＝リプレイ防止）

【正直な線引き（販売版）】
- 現行版の用途は「成立の記録と証拠作り」です。お金やアカウントの
  本番の承認・本人確認に使う物ではありません
- 鍵の保管は簡易です（データフォルダ内の key ファイルに平文で置き、
  ファイル権限は0600。本番の設計では端末の安全領域に置く想定です）
- 未実装の層：JPKI（マイナンバーカード）・キャリア証明・ライブデータ・
  環境情報・AI相互証明。これらは機関の協力や別の設計が前提のため、
  現行版には含みません

使い方:
  python3 seiritsu.py [--data FOLDER] issue [--ttl SECONDS] [--label TEXT]
  python3 seiritsu.py [--data FOLDER] verify TOKEN
  python3 seiritsu.py [--data FOLDER] chain

データフォルダ内:
  key         共有の秘密鍵（16進文字列、パーミッション0600。値は表示しない）
  state.json  次のナンバーと使用済みナンバーの一覧
  ledger.jsonl ハッシュチェーン台帳（1行1レコード）
"""

import argparse
import base64
import hashlib
import hmac
import json
import os
import secrets
import sys
import time
from datetime import datetime, timezone

GENESIS = "0" * 64
DEFAULT_TTL = 60


# ---------- 汎用 ----------

def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode("utf-8")


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------- データフォルダ ----------

class Store:
    def __init__(self, data_dir):
        self.dir = data_dir
        self.key_path = os.path.join(data_dir, "key")
        self.state_path = os.path.join(data_dir, "state.json")
        self.ledger_path = os.path.join(data_dir, "ledger.jsonl")
        os.makedirs(data_dir, exist_ok=True)
        self.key = self._load_or_create_key()
        self.state = self._load_state()

    def _load_or_create_key(self):
        if os.path.exists(self.key_path):
            with open(self.key_path, "r", encoding="ascii") as f:
                return bytes.fromhex(f.read().strip())
        key = secrets.token_bytes(32)
        fd = os.open(self.key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="ascii") as f:
            f.write(key.hex())
        return key

    def _load_state(self):
        if os.path.exists(self.state_path):
            with open(self.state_path, "r", encoding="utf-8") as f:
                return json.load(f)
        return {"next_number": 1, "used": []}

    def save_state(self):
        tmp = self.state_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.state, f, ensure_ascii=False)
        os.replace(tmp, self.state_path)

    # ---------- ハッシュチェーン台帳 ----------

    def ledger_records(self):
        records = []
        if os.path.exists(self.ledger_path):
            with open(self.ledger_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        records.append(json.loads(line))
        return records

    @staticmethod
    def record_hash(prev, body):
        return hashlib.sha256(prev.encode("ascii") + canonical(body)).hexdigest()

    def append_ledger(self, event, number, detail):
        records = self.ledger_records()
        prev = records[-1]["hash"] if records else GENESIS
        body = {
            "seq": len(records),
            "ts": now_iso(),
            "event": event,
            "number": number,
            "detail": detail,
            "prev": prev,
        }
        rec = dict(body)
        rec["hash"] = self.record_hash(prev, body)
        with open(self.ledger_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec

    def chain_root(self):
        records = self.ledger_records()
        return records[-1]["hash"] if records else GENESIS

    def verify_chain(self):
        """台帳全体を照合する。(True, None) または (False, 壊れたseq) を返す。"""
        records = self.ledger_records()
        prev = GENESIS
        for i, rec in enumerate(records):
            if rec.get("seq") != i or rec.get("prev") != prev:
                return False, i
            body = {k: rec[k] for k in ("seq", "ts", "event", "number", "detail", "prev")}
            if self.record_hash(prev, body) != rec.get("hash"):
                return False, i
            prev = rec["hash"]
        return True, None


# ---------- 証明 ----------

def sign(key, proof):
    return hmac.new(key, canonical(proof), hashlib.sha256).hexdigest()


def encode_token(proof, signature):
    payload = {"proof": proof, "sig": signature}
    return base64.urlsafe_b64encode(canonical(payload)).decode("ascii")


def decode_token(token):
    raw = base64.urlsafe_b64decode(token.encode("ascii"))
    payload = json.loads(raw.decode("utf-8"))
    return payload["proof"], payload["sig"]


# ---------- コマンド ----------

def cmd_issue(store, ttl, label):
    number = store.state["next_number"]
    issued = time.time()
    proof = {
        "v": 1,
        "number": number,
        "issued_at": issued,
        "expires_at": issued + ttl,
        "label": label or "",
    }
    token = encode_token(proof, sign(store.key, proof))
    store.state["next_number"] = number + 1
    store.save_state()
    store.append_ledger("issue", number,
                        "ttl=%ds label=%s" % (ttl, label or ""))
    print(json.dumps({
        "token": token,
        "number": number,
        "issued_at": proof["issued_at"],
        "expires_at": proof["expires_at"],
        "ttl_seconds": ttl,
    }, ensure_ascii=False))
    return 0


def cmd_verify(store, token):
    start = time.perf_counter()

    def fail(reason, number=None):
        store.append_ledger("verify_ng", number, reason)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        print("不成立：%s（検証 %.3f ミリ秒）" % (reason, elapsed_ms))
        return 1

    try:
        proof, signature = decode_token(token)
    except Exception:
        return fail("証明の形式が不正です")
    number = proof.get("number")

    expected = sign(store.key, proof)
    if not hmac.compare_digest(expected, str(signature)):
        return fail("署名が一致しません", number)
    if not isinstance(number, int) or number < 1 or number >= store.state["next_number"]:
        return fail("発行されていないナンバーです", number)
    if number in store.state["used"]:
        return fail("使用済みの証明です（リプレイを検出しました）", number)
    if time.time() > float(proof.get("expires_at", 0)):
        return fail("有効期限を過ぎています", number)

    store.state["used"].append(number)
    store.state["used"].sort()
    store.save_state()
    store.append_ledger("verify_ok", number, "成立")
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    print("成立：ナンバー %d の証明を受け付けました（検証 %.3f ミリ秒）"
          % (number, elapsed_ms))
    return 0


def cmd_chain(store):
    records = store.ledger_records()
    ok, broken = store.verify_chain()
    print("レコード数：%d" % len(records))
    print("現在のroot：%s" % store.chain_root())
    if ok:
        print("チェーン照合：正常（改ざんは検出されませんでした）")
        return 0
    print("チェーン照合：異常（seq=%d のレコードで不整合を検出しました）" % broken)
    return 1


def main(argv=None):
    parser = argparse.ArgumentParser(description="成立点認証（販売版）v0.1.0")
    parser.add_argument("--data", default=os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "data"),
        help="データ保存フォルダ（既定：このスクリプトと同じ場所の data）")
    sub = parser.add_subparsers(dest="command", required=True)

    p_issue = sub.add_parser("issue", help="ワンタイム証明を発給する")
    p_issue.add_argument("--ttl", type=int, default=DEFAULT_TTL,
                         help="有効期限（秒、既定60）")
    p_issue.add_argument("--label", default="", help="証明に付ける任意のラベル")

    p_verify = sub.add_parser("verify", help="証明を検証する")
    p_verify.add_argument("token", help="issue が出した token 文字列")

    sub.add_parser("chain", help="台帳のrootとチェーン照合結果を表示する")

    args = parser.parse_args(argv)
    store = Store(args.data)
    if args.command == "issue":
        return cmd_issue(store, args.ttl, args.label)
    if args.command == "verify":
        return cmd_verify(store, args.token)
    if args.command == "chain":
        return cmd_chain(store)
    return 2


if __name__ == "__main__":
    sys.exit(main())
