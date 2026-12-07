#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""snapshot_server.py — スナップショット係のRESTサーバ

スナップショット係（snapshot.py）を、HTTPのRESTエンドポイントで
使えるようにする薄いサーバです。本体は Python 標準ライブラリだけ
（http.server）で、外部ライブラリは使いません。

エンドポイント：
  GET  /health                    生存確認（認証なしで応答します）
  GET  /snapshots                 一覧（台帳の写し）        【要認証】
  POST /snapshots                 保存（本文は snapshot.py の spec と同じJSON）【要認証】
  GET  /snapshots/<SN-番号>       スナップショット全文（checksum照合済み）【要認証】
  POST /snapshots/<SN-番号>/restore  自動復元（再開用の形を返す）【要認証】

認証（簡易トークン認証）：
- 既定では認証が必須です。鍵（トークン）は、次のいずれかで渡します。
  コードや文書に鍵の値を直書きしないでください。
  1. 環境変数 SNAPSHOT_API_TOKEN
  2. --token-file で指定したファイル（鍵だけを書いたファイル）
     （環境変数 SNAPSHOT_API_TOKEN_FILE、config.json の
       rest.token_file でも指定できます）
- 呼び出し側は、ヘッダ X-Snapshot-Token: <鍵>、または
  Authorization: Bearer <鍵> のどちらかで鍵を送ります。
  鍵が無い・合わない場合は 401 を返し、読み書きはしません。
- 認証なしの従来動作は、明示した場合だけ許可します：
  --allow-no-auth フラグ、環境変数 SNAPSHOT_ALLOW_NO_AUTH=1、
  config.json の rest.allow_no_auth=true のいずれか。
  鍵が無く、認証なしの許可も無い場合は、サーバは起動を止めます。

【正直な線引き】
- これは「鍵を知っているか」を確かめるだけの簡易認証です。通信
  その物は暗号化されません（HTTP）。外部へ公開する場合は、暗号化
  された経路（HTTPS等）の後ろに置いてください。
- 返すのは保存した記録です。外部の実状態は別に確かめてください。

使い方：
  SNAPSHOT_API_TOKEN=<鍵> python3 snapshot_server.py [--store 保存庫]
      [--host 127.0.0.1] [--port 8765]
  （--port 0 を指定すると、空いている番号を自動で選び、起動時に
   「PORT <番号>」と表示します。試験用です）
"""
import argparse
import hmac
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
from snapshot import DEFAULT_STORE, SnapshotStore

VERSION = "0.2.0"
TOKEN_ENV = "SNAPSHOT_API_TOKEN"
TOKEN_FILE_ENV = "SNAPSHOT_API_TOKEN_FILE"
ALLOW_NO_AUTH_ENV = "SNAPSHOT_ALLOW_NO_AUTH"


def load_config():
    """config.json（本体と同じ場所）を読む。無ければ空の辞書。"""
    path = os.path.join(BASE, "config.json")
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def read_token_file(path):
    with open(path, encoding="utf-8") as f:
        return f.read().strip()


def resolve_auth(token_file_arg=None):
    """鍵と、認証なし許可の有無を決める。

    戻り値: (token, allow_no_auth)
      token は文字列または None（鍵が渡されなかった時）。
    鍵の優先順位: 環境変数 SNAPSHOT_API_TOKEN →
      --token-file → 環境変数 SNAPSHOT_API_TOKEN_FILE →
      config.json の rest.token_file。
    """
    cfg_rest = (load_config().get("rest") or {})
    token = (os.environ.get(TOKEN_ENV) or "").strip() or None
    if token is None:
        path = (token_file_arg or os.environ.get(TOKEN_FILE_ENV)
                or cfg_rest.get("token_file") or "")
        path = str(path).strip()
        if path:
            token = read_token_file(path) or None
    allow_no_auth = False
    env_flag = (os.environ.get(ALLOW_NO_AUTH_ENV) or "").strip().lower()
    if env_flag in ("1", "true", "yes"):
        allow_no_auth = True
    if cfg_rest.get("allow_no_auth") is True:
        allow_no_auth = True
    return token, allow_no_auth


def make_handler(store, auth_token=None):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # 静かにする（標準のアクセスログは出さない）
            pass

        def _send_json(self, code, obj):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self):
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            return json.loads(raw.decode("utf-8"))

        def _authorized(self):
            """鍵の照合。auth_token が None の時は、起動時に認証なしが
            明示許可された場合だけ呼ばれる前提で、常に許可します。"""
            if auth_token is None:
                return True
            sent = (self.headers.get("X-Snapshot-Token") or "").strip()
            if not sent:
                authz = (self.headers.get("Authorization") or "").strip()
                if authz.lower().startswith("bearer "):
                    sent = authz[7:].strip()
            if not sent:
                return False
            return hmac.compare_digest(sent.encode("utf-8"),
                                       auth_token.encode("utf-8"))

        def _require_auth(self):
            if self._authorized():
                return True
            self._send_json(401, {"error": "認証が必要です。鍵（トークン）をヘッダ X-Snapshot-Token または Authorization: Bearer で送ってください。"})
            return False

        def do_GET(self):
            path = self.path.split("?", 1)[0].rstrip("/") or "/"
            if path == "/health":
                self._send_json(200, {"status": "ok", "tool": "snapshot-tool",
                                      "version": VERSION,
                                      "auth": "token" if auth_token else "none"})
                return
            if path == "/snapshots" or path.startswith("/snapshots/"):
                if not self._require_auth():
                    return
            if path == "/snapshots":
                self._send_json(200, {"snapshots": store.entries()})
                return
            if path.startswith("/snapshots/"):
                snap_id = path.split("/", 2)[2]
                try:
                    snap = store.load(snap_id)
                except FileNotFoundError:
                    self._send_json(404, {"error": f"スナップショット {snap_id} がありません。"})
                    return
                except ValueError as e:
                    self._send_json(409, {"error": str(e)})
                    return
                self._send_json(200, snap)
                return
            self._send_json(404, {"error": "その宛先はありません。"})

        def do_POST(self):
            path = self.path.split("?", 1)[0].rstrip("/") or "/"
            if path == "/snapshots" or path.startswith("/snapshots/"):
                if not self._require_auth():
                    return
            if path == "/snapshots":
                try:
                    spec = self._read_json()
                    snap_id = store.save(spec)
                except (ValueError, FileNotFoundError, KeyError, json.JSONDecodeError) as e:
                    self._send_json(400, {"error": str(e)})
                    return
                snap = store.load(snap_id)
                self._send_json(201, {"id": snap_id, "title": snap["task"]["title"],
                                      "created": snap["created"]})
                return
            if path.startswith("/snapshots/") and path.endswith("/restore"):
                snap_id = path.split("/")[2]
                try:
                    pack = store.restore(snap_id)
                except FileNotFoundError:
                    self._send_json(404, {"error": f"スナップショット {snap_id} がありません。"})
                    return
                except ValueError as e:
                    self._send_json(409, {"error": str(e)})
                    return
                self._send_json(200, pack)
                return
            self._send_json(404, {"error": "その宛先はありません。"})

    return Handler


def main():
    p = argparse.ArgumentParser(description="スナップショット係のRESTサーバ（既定は簡易トークン認証つき）")
    p.add_argument("--store", default=DEFAULT_STORE, help="保存庫の場所（既定：store/）")
    p.add_argument("--host", default="127.0.0.1", help="待ち受ける住所（既定：127.0.0.1）")
    p.add_argument("--port", type=int, default=8765, help="待ち受ける番号（既定：8765。0で自動選択）")
    p.add_argument("--token-file", default=None,
                   help="鍵（トークン）だけを書いたファイルの場所。環境変数 SNAPSHOT_API_TOKEN でも渡せます")
    p.add_argument("--allow-no-auth", action="store_true",
                   help="認証なしで起動する事を明示的に許可する（従来動作。自分の機械の中だけで使う時だけ）")
    args = p.parse_args()
    try:
        token, allow_no_auth = resolve_auth(args.token_file)
    except OSError as e:
        print(f"鍵ファイルを読めませんでした：{e}", file=sys.stderr)
        return 2
    if args.allow_no_auth:
        allow_no_auth = True
    if token is None and not allow_no_auth:
        print("鍵（トークン）が渡されていないため、起動を止めます。", file=sys.stderr)
        print(f"鍵は環境変数 {TOKEN_ENV} か --token-file で渡してください。", file=sys.stderr)
        print("認証なしで使う場合は --allow-no-auth を明示してください"
              "（自分の機械の中だけで使う時だけにしてください）。", file=sys.stderr)
        return 2
    store = SnapshotStore(args.store)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(store, token))
    port = server.server_address[1]
    print(f"PORT {port}", flush=True)
    if token:
        print(f"スナップショット係RESTサーバを起動しました：http://{args.host}:{port}"
              "（簡易トークン認証つき。鍵は表示しません）", flush=True)
    else:
        print(f"スナップショット係RESTサーバを起動しました：http://{args.host}:{port}"
              "（認証なし＝明示許可された従来動作。外部へ公開しないでください）", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
