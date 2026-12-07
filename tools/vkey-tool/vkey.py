# -*- coding: utf-8 -*-
"""仮キー係（vkey-tool）v0.1.0

AIエージェントが使う「仮のAPI連携キー（バーチャルAPI連携キー）」の
発行・検証・無効化と、仮キーを受けて本物APIへ中継するゲートウェイ。

考え方:
- 本物のAPIキーは表に出さない。AIには仮キーだけを渡す。
- ゲートウェイ自身も本物のキーを持たない。中継は既存コネクタの
  ヘルパー（custom.gemini 等）に任せ、本物のキーはコネクタの
  保管仕組みの中に留まる。
- 台帳には仮キーの平文を保存しない（SHA-256ハッシュのみ）。
- 仮キーはいつでも即時に断ち切れる。ゲートウェイはリクエストの
  たびに台帳を読み直すため、無効化は次の1回から効く。

操作はすべてAIエージェントが行う前提。全ての命令は --json で
機械可読なJSONを返す。成功 {"ok": true, "command": ..., "result": ...}、
失敗 {"ok": false, "error": {"code", "message", "next"}}。

終了コード: 0=成功 / 1=操作の失敗（拒否・中継の失敗） / 2=道具その物の異常・指定の誤り
台帳（vkeys.json）が壊れていたら .broken-日時 へ自動退避して空から始める。
"""
import argparse
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = "0.1.0"
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_LEDGER = os.path.join(HERE, "vkeys.json")
DEFAULT_USAGE = os.path.join(HERE, "usage.jsonl")
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8791
KEY_PREFIX = "aisvk_"
CONNECTORS = os.path.join(os.path.expanduser("~"), "workspace", "custom-connectors")

# 中継先の表。jutai-large の providers.py と同じヘルパー・同じ呼び出し方を使う。
# (ヘルパーの相対パス, サブコマンド, 応答の形式, 既定モデル)
PROVIDERS = {
    "gemini": ("custom.gemini/bin/gemini_api.py", "generate", "gemini", "gemini-3.5-flash-lite"),
    "groq": ("custom.groq/bin/groq_api.py", "chat", "openai", "openai/gpt-oss-20b"),
    "openrouter": ("custom.openrouter/bin/openrouter_api.py", "chat", "openai", "google/gemma-4-31b-it:free"),
    "nvidia": ("custom.nvidia/bin/nvidia_api.py", "chat", "openai", "google/gemma-3-12b-it"),
    "mistral": ("custom.mistral/bin/mistral_api.py", "chat", "openai", "mistral-small-latest"),
    "fake": None,  # テスト・実演用の疑似の土台（ネットワークを使わない）
}
KNOWN_PROVIDERS = tuple(PROVIDERS.keys())

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"0\d{9,10}|\d{3}-\d{4}-\d{4}")


class VKeyError(Exception):
    def __init__(self, code, message, nxt, exit_code=2):
        super().__init__(message)
        self.code = code
        self.message = message
        self.next = nxt
        self.exit_code = exit_code


class RelayError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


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


def parse_expires(spec, base=None):
    """期限の指定を読む。'2026-12-31' / '2026-12-31 23:59' / '+7d' / '+24h' / '+30m'。"""
    base = base or now_dt()
    if spec is None or spec == "":
        return None
    m = re.fullmatch(r"\+(\d+)([dhm])", spec.strip())
    if m:
        n = int(m.group(1))
        unit = m.group(2)
        delta = {"d": timedelta(days=n), "h": timedelta(hours=n), "m": timedelta(minutes=n)}[unit]
        return base + delta
    dt = parse_dt(spec.strip())
    if dt is None:
        raise VKeyError("bad_expires", f"期限の指定が読めません: {spec}",
                        "YYYY-MM-DD か +7d / +24h / +30m の形で指定してください")
    return dt


def hash_key(key):
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def generate_key():
    return KEY_PREFIX + secrets.token_hex(16)


def guard_label(text, what="表示名"):
    """個人データらしい文字列は登録を止める（段取り係と同じ作法）。"""
    if not text or not str(text).strip():
        raise VKeyError("empty_label", f"{what}が空です", f"{what}を入れてください")
    t = str(text)
    if EMAIL_RE.search(t) or PHONE_RE.search(t):
        raise VKeyError("personal_data_like",
                        f"{what}に個人データらしい文字列が含まれています: {t}",
                        "メールアドレス・電話番号は登録できません。AIの名前や用途で指定してください")
    return t.strip()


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
    out = {k: v for k, v in rec.items() if k != "hash"}
    return out


def issue_key(ledger, holder, providers, models=None, expires_spec=None, max_calls=None):
    holder = guard_label(holder, "持ち主の表示名")
    providers = [p.strip() for p in (providers or []) if p and p.strip()]
    if not providers:
        raise VKeyError("no_provider", "対象APIが指定されていません",
                        "--providers に gemini 等の対象APIを指定してください")
    for p in providers:
        if p not in PROVIDERS:
            raise VKeyError("unknown_provider", f"知らない対象APIです: {p}",
                            f"使えるのは {', '.join(KNOWN_PROVIDERS)} です")
    models = [m.strip() for m in (models or []) if m and m.strip()]
    if max_calls is not None and max_calls <= 0:
        raise VKeyError("bad_max_calls", "回数上限は1以上で指定してください",
                        "--max-calls を正の数にしてください")
    expires_at = parse_expires(expires_spec)
    ledger["seq"] = int(ledger.get("seq", 0)) + 1
    key_id = "VK-%04d" % ledger["seq"]
    plain = generate_key()
    rec = {
        "id": key_id,
        "hint": plain[:len(KEY_PREFIX) + 2],
        "holder": holder,
        "hash": hash_key(plain),
        "providers": providers,
        "models": models,
        "created_at": now_str(),
        "expires_at": fmt(expires_at) if expires_at else None,
        "max_calls": max_calls,
        "calls": 0,
        "status": "active",
        "revoked_at": None,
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


def effective_model(provider, model):
    if model:
        return model
    spec = PROVIDERS.get(provider)
    if spec is None:
        return None
    return spec[3]


def check_record(rec, provider, model, at=None):
    """検証だけを行う。(True, None) か (False, 拒否コード) を返す。"""
    at = at or now_dt()
    if rec is None:
        return False, "unknown_key"
    if rec.get("status") != "active":
        return False, "key_revoked"
    exp = parse_dt(rec.get("expires_at"))
    if exp is not None and at > exp:
        return False, "key_expired"
    if provider not in (rec.get("providers") or []):
        return False, "out_of_scope"
    models = rec.get("models") or []
    if models and effective_model(provider, model) not in models:
        return False, "out_of_scope"
    mc = rec.get("max_calls")
    if mc is not None and int(rec.get("calls", 0)) >= int(mc):
        return False, "limit_exceeded"
    return True, None


# ---------------- 利用記録 ----------------

def log_usage(usage_path, rec, provider, model, result, prompt_len=0, elapsed_ms=None):
    """利用記録を1行足す。鍵の値（平文・ハッシュ）とプロンプト本文は残さない。"""
    entry = {
        "ts": now_str(),
        "key_id": rec.get("id") if rec else None,
        "holder": rec.get("holder") if rec else None,
        "provider": provider,
        "model": model,
        "result": result,
        "prompt_chars": prompt_len,
        "elapsed_ms": elapsed_ms,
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


# ---------------- 中継 ----------------

def _parse_gemini(stdout):
    data = json.loads(stdout)
    return data["candidates"][0]["content"]["parts"][0]["text"].strip()


def _parse_openai(stdout):
    data = json.loads(stdout)
    return data["choices"][0]["message"]["content"].strip()


def relay(provider, model, prompt):
    """既存コネクタのヘルパー経由で先方APIを呼ぶ。本物のキーは扱わない。"""
    if provider not in PROVIDERS:
        raise RelayError("unknown_provider", f"知らない対象APIです: {provider}")
    model = effective_model(provider, model)
    if provider == "fake":
        return "（fakeの応答）" + prompt
    relpath, subcommand, form, _default = PROVIDERS[provider]
    helper = os.path.join(CONNECTORS, relpath)
    if not os.path.exists(helper):
        raise RelayError("upstream_error", f"接続ヘルパーが見つかりません: {relpath}")
    try:
        r = subprocess.run([sys.executable, helper, subcommand, model, prompt],
                           capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        raise RelayError("upstream_error", f"{provider}: 制限時間を超えました")
    out = (r.stdout or "") + (r.stderr or "")
    if "429" in out or "RESOURCE_EXHAUSTED" in out:
        # 無料枠の制限にかかったら、再試行せず止まる（正直な線引き）
        raise RelayError("rate_limited", f"{provider}: 無料枠の制限にかかりました")
    if r.returncode != 0:
        raise RelayError("upstream_error", f"{provider}: ヘルパーが失敗しました: {out[-400:]}")
    try:
        return _parse_gemini(r.stdout) if form == "gemini" else _parse_openai(r.stdout)
    except Exception as e:
        raise RelayError("upstream_error", f"{provider}: 応答の読み取りに失敗しました: {e}")


# ---------------- ゲートウェイ ----------------

class Gateway:
    def __init__(self, ledger_path, usage_path):
        self.ledger_path = ledger_path
        self.usage_path = usage_path
        self.lock = threading.Lock()

    def handle_generate(self, plain_key, provider, model, prompt):
        """(HTTP状態, 応答dict) を返す。台帳は毎回読み直す（無効化を即時に効かせる）。"""
        started = time.time()
        with self.lock:
            ledger, _warn = load_ledger(self.ledger_path)
            rec = find_by_key(ledger, plain_key)
            if rec is None:
                log_usage(self.usage_path, None, provider, model, "denied_unknown_key", len(prompt or ""))
                return 401, {"ok": False, "error": {"code": "unknown_key",
                                                    "message": "仮キーが台帳にありません"}}
            ok, code = check_record(rec, provider, model)
            if not ok:
                log_usage(self.usage_path, rec, provider, model, "denied_" + code, len(prompt or ""))
                status = 401 if code == "unknown_key" else 403
                return status, {"ok": False, "error": {"code": code,
                                                       "message": f"仮キーは使えません: {code}"}}
            # 上限の数えは「中継を試みた回数」。先に数えて台帳へ戻す。
            rec["calls"] = int(rec.get("calls", 0)) + 1
            save_ledger(self.ledger_path, ledger)
            key_id = rec["id"]
            holder = rec["holder"]
        try:
            text = relay(provider, model, prompt)
        except RelayError as e:
            elapsed = int((time.time() - started) * 1000)
            with self.lock:
                ledger2, _ = load_ledger(self.ledger_path)
                rec2 = ledger2["keys"].get(key_id)
                log_usage(self.usage_path, rec2 or rec, provider,
                          effective_model(provider, model), e.code, len(prompt or ""), elapsed)
            return 502, {"ok": False, "error": {"code": e.code, "message": e.message}}
        elapsed = int((time.time() - started) * 1000)
        with self.lock:
            ledger2, _ = load_ledger(self.ledger_path)
            rec2 = ledger2["keys"].get(key_id)
            log_usage(self.usage_path, rec2 or rec, provider,
                      effective_model(provider, model), "ok", len(prompt or ""), elapsed)
        return 200, {"ok": True, "text": text, "provider": provider,
                     "model": effective_model(provider, model),
                     "key_id": key_id, "holder": holder}


def make_handler(gateway):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, status, obj):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path.rstrip("/") in ("/health", ""):
                self._send(200, {"ok": True, "service": "vkey-gateway", "version": VERSION})
            else:
                self._send(404, {"ok": False, "error": {"code": "not_found", "message": "ない経路です"}})

        def do_POST(self):
            if self.path.rstrip("/") != "/v1/generate":
                self._send(404, {"ok": False, "error": {"code": "not_found", "message": "ない経路です"}})
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                data = json.loads(raw.decode("utf-8")) if raw else {}
            except Exception:
                self._send(400, {"ok": False, "error": {"code": "invalid_json",
                                                        "message": "JSONが読めません"}})
                return
            plain_key = self.headers.get("X-Virtual-Key") or ""
            provider = data.get("provider") or ""
            model = data.get("model")
            prompt = data.get("prompt") or ""
            if not provider or not prompt:
                self._send(400, {"ok": False, "error": {"code": "bad_request",
                                                        "message": "provider と prompt が必要です"}})
                return
            status, obj = gateway.handle_generate(plain_key, provider, model, prompt)
            self._send(status, obj)

    return Handler


def serve(host, port, ledger_path, usage_path):
    gateway = Gateway(ledger_path, usage_path)
    server = ThreadingHTTPServer((host, port), make_handler(gateway))
    return server


# ---------------- クライアント ----------------

def call_gateway(url, plain_key, provider, model, prompt):
    body = json.dumps({"provider": provider, "model": model, "prompt": prompt},
                      ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url.rstrip("/") + "/v1/generate", data=body, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("X-Virtual-Key", plain_key)
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8"))
        except Exception:
            return e.code, {"ok": False, "error": {"code": "http_error", "message": str(e)}}


# ---------------- CLI ----------------

def emit(args, command, result, human_lines=None):
    if getattr(args, "json", False):
        print(json.dumps({"ok": True, "command": command, "result": result},
                         ensure_ascii=False, indent=2))
    else:
        for line in (human_lines or []):
            print(line)


def fail(err):
    print(json.dumps({"ok": False, "error": {"code": err.code, "message": err.message,
                                             "next": err.next}},
                     ensure_ascii=False, indent=2))
    return err.exit_code


def cmd_issue(args):
    ledger, warn = load_ledger(args.ledger)
    rec, plain = issue_key(ledger, args.holder, args.providers.split(","),
                           models=(args.models.split(",") if args.models else None),
                           expires_spec=args.expires, max_calls=args.max_calls)
    save_ledger(args.ledger, ledger)
    result = public_record(rec)
    result["key"] = plain
    result["note"] = "仮キーの平文が表示されるのは発行時の今回だけです。台帳にはハッシュだけが残ります。"
    if warn:
        result["warning"] = warn
    lines = [f"仮キーを発行しました: {rec['id']}（持ち主: {rec['holder']}）",
             f"仮キー: {plain}",
             "この平文が表示されるのは今回だけです。使うAIへ渡してください。",
             f"対象API: {', '.join(rec['providers'])} / 期限: {rec['expires_at'] or 'なし'} / 回数上限: {rec['max_calls'] or 'なし'}"]
    emit(args, "issue", result, lines)
    return 0


def cmd_list(args):
    ledger, warn = load_ledger(args.ledger)
    keys = [public_record(r) for r in ledger["keys"].values()]
    lines = [f"仮キーは {len(keys)} 件です"]
    for r in keys:
        lines.append(f"- {r['id']} 持ち主:{r['holder']} 状態:{r['status']} "
                     f"対象:{','.join(r['providers'])} 使った回数:{r['calls']} "
                     f"期限:{r['expires_at'] or 'なし'}")
    emit(args, "list", {"keys": keys, "count": len(keys), "warning": warn}, lines)
    return 0


def cmd_show(args):
    ledger, _ = load_ledger(args.ledger)
    rec = ledger["keys"].get(args.id)
    if rec is None:
        raise VKeyError("not_found", f"そのIDの仮キーはありません: {args.id}",
                        "list で ID を確認してください")
    r = public_record(rec)
    emit(args, "show", r, [json.dumps(r, ensure_ascii=False, indent=2)])
    return 0


def _revoke_one(ledger, key_id):
    rec = ledger["keys"].get(key_id)
    if rec is None:
        raise VKeyError("not_found", f"そのIDの仮キーはありません: {key_id}",
                        "list で ID を確認してください")
    if rec.get("status") != "active":
        return rec, False
    rec["status"] = "revoked"
    rec["revoked_at"] = now_str()
    return rec, True


def cmd_revoke(args):
    ledger, _ = load_ledger(args.ledger)
    rec, changed = _revoke_one(ledger, args.id)
    save_ledger(args.ledger, ledger)
    lines = [f"{rec['id']} を無効化しました。次の呼び出しから止まります。" if changed
             else f"{rec['id']} は既に無効化済みです。"]
    emit(args, "revoke", {"key": public_record(rec), "changed": changed}, lines)
    return 0


def cmd_revoke_all(args):
    ledger, _ = load_ledger(args.ledger)
    changed = []
    for rec in ledger["keys"].values():
        if rec.get("holder") == args.holder and rec.get("status") == "active":
            rec["status"] = "revoked"
            rec["revoked_at"] = now_str()
            changed.append(rec["id"])
    save_ledger(args.ledger, ledger)
    lines = [f"持ち主「{args.holder}」の仮キーを {len(changed)} 件無効化しました: {', '.join(changed) or 'なし'}"]
    emit(args, "revoke_all", {"holder": args.holder, "revoked_ids": changed,
                              "count": len(changed)}, lines)
    return 0


def cmd_verify(args):
    ledger, _ = load_ledger(args.ledger)
    rec = find_by_key(ledger, args.key)
    ok, code = check_record(rec, args.provider, args.model)
    result = {"ok_key": ok, "code": code or "ok",
              "key_id": rec["id"] if rec else None,
              "provider": args.provider,
              "model": effective_model(args.provider, args.model)}
    if getattr(args, "json", False):
        print(json.dumps({"ok": True, "command": "verify", "result": result},
                         ensure_ascii=False, indent=2))
    else:
        print(f"検証: {'使えます' if ok else '使えません（' + code + '）'} "
              f"キーID: {result['key_id']} 対象: {args.provider}")
    return 0 if ok else 1


def cmd_usage(args):
    entries = read_usage(args.usage)
    if args.key:
        entries = [e for e in entries if e.get("key_id") == args.key]
    total = len(entries)
    entries = entries[-args.limit:]
    counts = {}
    for e in read_usage(args.usage):
        if args.key and e.get("key_id") != args.key:
            continue
        counts[e.get("result")] = counts.get(e.get("result"), 0) + 1
    lines = [f"利用記録は {total} 件（結果の内訳: {counts}）"]
    for e in entries:
        lines.append(f"- {e['ts']} {e.get('key_id')} {e.get('provider')}/{e.get('model')} "
                     f"{e.get('result')} {e.get('elapsed_ms')}ms")
    emit(args, "usage", {"entries": entries, "count": total, "by_result": counts}, lines)
    return 0


def cmd_status(args):
    ledger, warn = load_ledger(args.ledger)
    counts = {"active": 0, "revoked": 0}
    total_calls = 0
    for rec in ledger["keys"].values():
        counts[rec.get("status")] = counts.get(rec.get("status"), 0) + 1
        total_calls += int(rec.get("calls", 0))
    result = {"keys_total": len(ledger["keys"]), "by_status": counts,
              "total_calls": total_calls, "providers": list(KNOWN_PROVIDERS),
              "warning": warn}
    lines = [f"仮キー: 全{result['keys_total']}件（有効 {counts.get('active', 0)} / "
             f"無効化 {counts.get('revoked', 0)}） 中継した回数: {total_calls}"]
    emit(args, "status", result, lines)
    return 0


def cmd_serve(args):
    server = serve(args.host, args.port, args.ledger, args.usage)
    print(f"仮キー係ゲートウェイを起動しました: http://{args.host}:{args.port} "
          f"(POST /v1/generate, ヘッダ X-Virtual-Key)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


def cmd_call(args):
    status, obj = call_gateway(args.url, args.key, args.provider, args.model, args.prompt)
    if getattr(args, "json", False):
        print(json.dumps({"ok": bool(obj.get("ok")), "command": "call",
                          "http_status": status, "result": obj},
                         ensure_ascii=False, indent=2))
    else:
        if obj.get("ok"):
            print(obj.get("text", ""))
        else:
            err = obj.get("error", {})
            print(f"使えませんでした（HTTP {status} / {err.get('code')}）: {err.get('message')}")
    return 0 if obj.get("ok") else 1


def build_parser():
    p = argparse.ArgumentParser(prog="vkey.py", description="仮キー係（バーチャルAPI連携キー）")
    sub = p.add_subparsers(dest="command")

    def common(sp):
        sp.add_argument("--json", action="store_true", help="機械可読なJSONで返す")
        sp.add_argument("--ledger", default=DEFAULT_LEDGER)
        sp.add_argument("--usage", default=DEFAULT_USAGE)

    sp = sub.add_parser("issue", help="仮キーを発行する")
    common(sp)
    sp.add_argument("--holder", required=True, help="持ち主の表示名（AIの名前や用途）")
    sp.add_argument("--providers", required=True, help="対象API（カンマ区切り）")
    sp.add_argument("--models", default=None, help="使えるモデル（カンマ区切り、任意）")
    sp.add_argument("--expires", default=None, help="期限（YYYY-MM-DD か +7d / +24h / +30m、任意）")
    sp.add_argument("--max-calls", type=int, default=None, help="回数上限（任意）")
    sp.set_defaults(func=cmd_issue)

    sp = sub.add_parser("list", help="仮キーの一覧")
    common(sp)
    sp.set_defaults(func=cmd_list)

    sp = sub.add_parser("show", help="仮キーの詳細")
    common(sp)
    sp.add_argument("--id", required=True)
    sp.set_defaults(func=cmd_show)

    sp = sub.add_parser("revoke", help="仮キーを無効化する（即時に効く）")
    common(sp)
    sp.add_argument("--id", required=True)
    sp.set_defaults(func=cmd_revoke)

    sp = sub.add_parser("revoke-all", help="持ち主の仮キーを全件無効化する")
    common(sp)
    sp.add_argument("--holder", required=True)
    sp.set_defaults(func=cmd_revoke_all)

    sp = sub.add_parser("verify", help="仮キーが使えるかローカルで検証する（中継はしない）")
    common(sp)
    sp.add_argument("--key", required=True)
    sp.add_argument("--provider", required=True)
    sp.add_argument("--model", default=None)
    sp.set_defaults(func=cmd_verify)

    sp = sub.add_parser("usage", help="利用記録を見る")
    common(sp)
    sp.add_argument("--key", default=None, help="キーIDで絞る")
    sp.add_argument("--limit", type=int, default=20)
    sp.set_defaults(func=cmd_usage)

    sp = sub.add_parser("status", help="状態の要約")
    common(sp)
    sp.set_defaults(func=cmd_status)

    sp = sub.add_parser("serve", help="ゲートウェイを起動する")
    sp.add_argument("--host", default=DEFAULT_HOST)
    sp.add_argument("--port", type=int, default=DEFAULT_PORT)
    sp.add_argument("--ledger", default=DEFAULT_LEDGER)
    sp.add_argument("--usage", default=DEFAULT_USAGE)
    sp.set_defaults(func=cmd_serve)

    sp = sub.add_parser("call", help="仮キーでゲートウェイを呼ぶ")
    sp.add_argument("--json", action="store_true")
    sp.add_argument("--url", default=f"http://{DEFAULT_HOST}:{DEFAULT_PORT}")
    sp.add_argument("--key", required=True)
    sp.add_argument("--provider", required=True)
    sp.add_argument("--model", default=None)
    sp.add_argument("--prompt", required=True)
    sp.set_defaults(func=cmd_call)

    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 2
    try:
        return args.func(args)
    except VKeyError as e:
        return fail(e)


if __name__ == "__main__":
    sys.exit(main())
