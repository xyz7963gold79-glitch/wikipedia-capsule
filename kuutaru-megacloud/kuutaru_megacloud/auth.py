# -*- coding: utf-8 -*-
"""
認証（v0.4.0で追加）: 仮キー（バーチャルキー）による操作の認証。

仮キー係（vkey-tool）の考え方を、この道具の中へ取り込んだもの:
- 本物の鍵（従来の access.key や暗号化の鍵）は表に出さない。
  操作する側（AIエージェントや他の仕組み）には、持ち主ごとの
  「仮キー」だけを渡す。
- 台帳（<base>/vkeys.json）には仮キーの平文を保存しない
  （SHA-256 ハッシュのみ）。
- 仮キーには、持ち主・使える操作の範囲（scopes）・期限・回数上限を
  付けられる。いつでも無効化でき、照合のたびに台帳を読み直すため、
  無効化は次の操作から即時に効く。

認証の効き方:
- 台帳ファイルが <base> にある時だけ認証が有効になる（無い時は
  従来どおり、認証なし／access.key の照合のみ）。
- CLI と HTTP 受け口（server.py）が、操作の前にここで照合する。
  MegaCloud 本体へは authorizer として渡され、put / get / verify /
  prove / list の各操作でも照合される（二重の守り）。
"""
import hashlib
import hmac
import json
import os
import re
import secrets
from datetime import datetime, timedelta

from .megacloud import MegaCloudError

KEY_PREFIX = "aismk_"
LEDGER_NAME = "vkeys.json"
OPS = ("put", "get", "verify", "prove", "list", "compute")

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"0\d{9,10}|\d{3}-\d{4}-\d{4}")


def _now():
    return datetime.now()


def _fmt(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def _parse_dt(s):
    if not s:
        return None
    for f in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, f)
        except ValueError:
            continue
    return None


def parse_expires(spec, base=None):
    """期限の指定: '2026-12-31' / '2026-12-31 23:59' / '+7d' / '+24h' / '+30m'。"""
    base = base or _now()
    if spec is None or spec == "":
        return None
    m = re.fullmatch(r"\+(\d+)([dhm])", str(spec).strip())
    if m:
        n = int(m.group(1))
        delta = {"d": timedelta(days=n), "h": timedelta(hours=n),
                 "m": timedelta(minutes=n)}[m.group(2)]
        return base + delta
    dt = _parse_dt(str(spec).strip())
    if dt is None:
        raise MegaCloudError(
            f"期限の指定が読めません: {spec}"
            "（YYYY-MM-DD か +7d / +24h / +30m の形で指定してください）")
    return dt


def _hash_key(plain: str) -> str:
    return hashlib.sha256(plain.encode("utf-8")).hexdigest()


def _guard_holder(holder):
    """持ち主の表示名に個人データらしい文字列は登録しない（vkey-tool と同じ作法）。"""
    if not holder or not str(holder).strip():
        raise MegaCloudError("持ち主の表示名が空です")
    t = str(holder)
    if EMAIL_RE.search(t) or PHONE_RE.search(t):
        raise MegaCloudError(
            "持ち主の表示名に個人データらしい文字列が含まれています"
            "（メールアドレス・電話番号は登録できません。"
            "AIの名前や用途で指定してください）")
    return t.strip()


def _empty_ledger():
    return {"keys": {}, "seq": 0}


class KeyStore:
    """仮キーの台帳。<base>/vkeys.json を読み書きする。

    照合（authorize / check）のたびに台帳を読み直すため、別の手順で
    無効化した結果が次の操作から即時に効く。
    """

    def __init__(self, path: str):
        self.path = path

    @classmethod
    def for_base(cls, base_dir: str):
        return cls(os.path.join(base_dir, LEDGER_NAME))

    def exists(self) -> bool:
        return os.path.exists(self.path)

    def load(self) -> dict:
        if not os.path.exists(self.path):
            return _empty_ledger()
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict) or "keys" not in data:
                raise ValueError("台帳の形が違います")
            return data
        except Exception as e:
            raise MegaCloudError(f"仮キーの台帳が読めません: {self.path}: {e}")

    def save(self, ledger: dict):
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(ledger, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    # ---------- 発行・無効化 ----------
    def issue(self, holder, scopes, expires_spec=None, max_calls=None):
        """仮キーを発行し、(記録, 平文) を返す。平文が分かるのは発行時のみ。"""
        holder = _guard_holder(holder)
        scopes = [s.strip() for s in (scopes or []) if s and s.strip()]
        if not scopes:
            raise MegaCloudError("使える操作の範囲（scopes）が指定されていません")
        for s in scopes:
            if s not in OPS:
                raise MegaCloudError(
                    f"知らない操作です: {s}（使えるのは {', '.join(OPS)}）")
        if max_calls is not None and int(max_calls) <= 0:
            raise MegaCloudError("回数上限は1以上で指定してください")
        expires_at = parse_expires(expires_spec)
        ledger = self.load()
        ledger["seq"] = int(ledger.get("seq", 0)) + 1
        key_id = "MK-%04d" % ledger["seq"]
        plain = KEY_PREFIX + secrets.token_hex(16)
        rec = {
            "id": key_id,
            "hint": plain[:len(KEY_PREFIX) + 2],
            "holder": holder,
            "hash": _hash_key(plain),
            "scopes": scopes,
            "created_at": _fmt(_now()),
            "expires_at": _fmt(expires_at) if expires_at else None,
            "max_calls": int(max_calls) if max_calls is not None else None,
            "calls": 0,
            "status": "active",
            "revoked_at": None,
        }
        ledger["keys"][key_id] = rec
        self.save(ledger)
        return self._public(rec), plain

    def revoke(self, key_id: str) -> dict:
        ledger = self.load()
        rec = ledger["keys"].get(key_id)
        if rec is None:
            raise MegaCloudError(f"そのIDの仮キーはありません: {key_id}")
        if rec.get("status") == "active":
            rec["status"] = "revoked"
            rec["revoked_at"] = _fmt(_now())
            self.save(ledger)
        return self._public(rec)

    def list_records(self):
        ledger = self.load()
        return [self._public(r) for r in ledger["keys"].values()]

    @staticmethod
    def _public(rec: dict) -> dict:
        return {k: v for k, v in rec.items() if k != "hash"}

    # ---------- 照合 ----------
    def _find(self, ledger, plain):
        if not plain:
            return None
        h = _hash_key(plain.strip())
        for rec in ledger["keys"].values():
            if hmac.compare_digest(rec.get("hash", ""), h):
                return rec
        return None

    def check(self, plain, op, at=None):
        """照合だけを行う（回数は数えない）。(True, None) か (False, 理由コード)。"""
        at = at or _now()
        ledger = self.load()
        rec = self._find(ledger, plain)
        if rec is None:
            return False, "unknown_key"
        if rec.get("status") != "active":
            return False, "key_revoked"
        exp = _parse_dt(rec.get("expires_at"))
        if exp is not None and at > exp:
            return False, "key_expired"
        if op not in (rec.get("scopes") or []):
            return False, "out_of_scope"
        mc = rec.get("max_calls")
        if mc is not None and int(rec.get("calls", 0)) >= int(mc):
            return False, "limit_exceeded"
        return True, None

    def authorize(self, plain, op):
        """照合し、通れば使った回数を1つ数えて記録を返す。
        拒否する場合は MegaCloudError を投げる。"""
        ok, code = self.check(plain, op)
        if not ok:
            raise MegaCloudError(f"認証に失敗しました: {code}")
        ledger = self.load()
        rec = self._find(ledger, plain)
        rec["calls"] = int(rec.get("calls", 0)) + 1
        self.save(ledger)
        return self._public(rec)


class PresentedKey:
    """提示された仮キーを MegaCloud の authorizer として使うための包み。

    MegaCloud は操作ごとに authorize(操作名) を呼ぶ。ここでは台帳へ
    照合し直すため、途中で無効化されれば次の操作から止まる。
    """

    def __init__(self, store: KeyStore, plain: str):
        self.store = store
        self.plain = plain

    def authorize(self, op):
        return self.store.authorize(self.plain, op)

    def check(self, op):
        return self.store.check(self.plain, op)
