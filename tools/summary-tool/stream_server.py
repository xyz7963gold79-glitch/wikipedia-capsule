#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""stream_server.py — 要約係・ストリーム要約モジュールのRESTサーバ

ストリーム要約モジュール（stream_summary.py）を、HTTPのREST
エンドポイントで使えるようにする薄いサーバです。本体は Python
標準ライブラリだけ（http.server）で、外部ライブラリは使いません。
注文（候補5）の「ストリーム要約モジュールをAPIで提供する」への
受け皿です。

エンドポイント：
  GET  /health                       生存確認（認証なしで応答します）
  GET  /streams                      ストリームの一覧          【要認証】
  POST /streams                      ストリームの作成          【要認証】
  GET  /streams/<ST-番号>            ストリーム全文（統合要約と履歴）【要認証】
  POST /streams/<ST-番号>/chunks     差分の追加（新しい分だけ付加）【要認証】
  GET  /streams/<ST-番号>/summary    統合要約（読み戻し用）    【要認証】
  POST /streams/<ST-番号>/export     要約係の台帳へチェックポイントとして書き出し【要認証】

作成（POST /streams）の本文：
  {"title": "題名", "purpose": "目的"}
  （任意で "from_checkpoint": "S-0001" を付けると、要約係の既存
   チェックポイントの内容を取り込んで始める）

差分の追加（POST /streams/<ST-番号>/chunks）の本文：
  {"decisions": ["決まった事", ...], "pending": ["未完了", ...],
   "done": ["完了した項目", ...], "notes": ["経過メモ", ...],
   "position": "現在地", "next": "次の一手", "caution": "注意",
   "text": "決：…\n未：…（自由文。行頭の目印で振り分け）",
   "chunk_key": "呼び出し側の目印（同じ目印の再送は二重に追加しない）"}
  戻り値には、追加した件数・重複として除外した件数・完了の移動の
  件数が入ります。

書き出し（export）の宛先は、サーバ側の設定（--checkpoints か
config.json の stream.checkpoints_file）で固定します。呼び出し側が
任意のファイルパスを指定する事はできません。

認証（簡易トークン認証）：
- 既定では認証が必須です。鍵（トークン）は、次のいずれかで渡します。
  コードや文書に鍵の値を直書きしないでください。
  1. 環境変数 STREAM_API_TOKEN
  2. --token-file で指定したファイル（鍵だけを書いたファイル）
     （環境変数 STREAM_API_TOKEN_FILE、config.json の
       rest.token_file でも指定できます）
- 呼び出し側は、ヘッダ X-Stream-Token: <鍵>、または
  Authorization: Bearer <鍵> のどちらかで鍵を送ります。
  鍵が無い・合わない場合は 401 を返し、読み書きはしません。
- 認証なしの動作は、明示した場合だけ許可します：
  --allow-no-auth フラグ、環境変数 STREAM_ALLOW_NO_AUTH=1、
  config.json の rest.allow_no_auth=true のいずれか。
  鍵が無く、認証なしの許可も無い場合は、サーバは起動を止めます。

【正直な線引き】
- これは「鍵を知っているか」を確かめるだけの簡易認証です。通信
  その物は暗号化されません（HTTP）。外部へ公開する場合は、暗号化
  された経路（HTTPS等）の後ろに置いてください。
- 差分の付加は、項目の照合による「新しい分だけの追加」です。
  文章の言い換え（抽象的な要約）はしません。

使い方：
  STREAM_API_TOKEN=<鍵> python3 stream_server.py [--data 台帳]
      [--host 127.0.0.1] [--port 8766]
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
import stream_summary as ss
import summary as summary_tool

VERSION = "0.2.0"
TOKEN_ENV = "STREAM_API_TOKEN"
TOKEN_FILE_ENV = "STREAM_API_TOKEN_FILE"
ALLOW_NO_AUTH_ENV = "STREAM_ALLOW_NO_AUTH"


def load_config():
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
    """鍵と、認証なし許可の有無を決める。戻り値: (token, allow_no_auth)"""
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


def delta_from_json(spec):
    """JSONの本文から差分を作る。自由文（text）の振り分けも含む。"""
    delta = ss.parse_text_block(spec.get("text") or "")
    for field in ("decisions", "pending", "done", "notes"):
        values = spec.get(field) or []
        if isinstance(values, str):
            values = [values]
        delta[field] += [str(v).strip() for v in values if str(v).strip()]
    for field in ss.STATE_FIELDS:
        value = str(spec.get(field) or "").strip()
        if value:
            delta[field] = value
    return delta


def delta_is_empty(delta):
    return not any(delta.get(f) for f in ("decisions", "pending", "done", "notes")) \
        and not any(delta.get(f) for f in ss.STATE_FIELDS)


def make_handler(data_path, checkpoints_path, auth_token=None):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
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
            if auth_token is None:
                return True
            sent = (self.headers.get("X-Stream-Token") or "").strip()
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
            self._send_json(401, {"error": "認証が必要です。鍵（トークン）をヘッダ X-Stream-Token または Authorization: Bearer で送ってください。"})
            return False

        def _load_stream(self, stream_id):
            streams = ss.load_streams(data_path)
            return streams, ss.find_stream(streams, stream_id)

        def do_GET(self):
            path = self.path.split("?", 1)[0].rstrip("/") or "/"
            if path == "/health":
                self._send_json(200, {"status": "ok", "tool": "summary-tool/stream",
                                      "version": VERSION,
                                      "auth": "token" if auth_token else "none"})
                return
            if path == "/streams" or path.startswith("/streams/"):
                if not self._require_auth():
                    return
            if path == "/streams":
                streams = ss.load_streams(data_path)
                self._send_json(200, {"streams": [
                    {"id": st["id"], "title": st["title"],
                     "updated": st.get("updated", ""),
                     "line": ss.fmt_stream_line(st)} for st in streams]})
                return
            if path.startswith("/streams/"):
                parts = path.split("/")
                stream_id = parts[2]
                streams, st = self._load_stream(stream_id)
                if st is None:
                    self._send_json(404, {"error": f"ストリーム {stream_id} がありません。"})
                    return
                if len(parts) == 4 and parts[3] == "summary":
                    self._send_json(200, {
                        "stream_id": stream_id,
                        "checkpoint": ss.summary_as_checkpoint(st),
                        "resume_text": ss.fmt_stream_resume(st)})
                    return
                self._send_json(200, st)
                return
            self._send_json(404, {"error": "その宛先はありません。"})

        def do_POST(self):
            path = self.path.split("?", 1)[0].rstrip("/") or "/"
            if path == "/streams" or path.startswith("/streams/"):
                if not self._require_auth():
                    return
            if path == "/streams":
                try:
                    spec = self._read_json()
                except json.JSONDecodeError as e:
                    self._send_json(400, {"error": f"本文のJSONが読めません：{e}"})
                    return
                title = str(spec.get("title") or "").strip()
                purpose = str(spec.get("purpose") or "").strip()
                if not title or not purpose:
                    self._send_json(400, {"error": "title と purpose が必要です。"})
                    return
                if not summary_tool.check_text("題名", title) \
                        or not summary_tool.check_text("目的", purpose):
                    self._send_json(400, {"error": "個人データらしい文字列が含まれているため、作成を止めました。"})
                    return
                streams = ss.load_streams(data_path)
                st = {"id": ss.next_stream_id(streams), "title": title,
                      "purpose": purpose, "created": ss.today(),
                      "updated": ss.today(), "summary": ss.empty_summary(),
                      "chunks": [], "chunk_keys": []}
                seed_id = str(spec.get("from_checkpoint") or "").strip()
                if seed_id:
                    cp = ss._read_checkpoint(seed_id, checkpoints_path)
                    if cp is None:
                        self._send_json(400, {"error": f"チェックポイント {seed_id} が台帳にありません。"})
                        return
                    s = st["summary"]
                    s["position"] = cp.get("position", "")
                    s["decisions"] = list(cp.get("decisions", []))
                    s["pending"] = list(cp.get("pending", []))
                    s["next"] = cp.get("next", "")
                    s["caution"] = cp.get("caution", "")
                    st["seeded_from"] = cp.get("id", "")
                streams.append(st)
                ss.save_streams(streams, data_path)
                self._send_json(201, {"id": st["id"], "title": st["title"],
                                      "created": st["created"]})
                return
            if path.startswith("/streams/"):
                parts = path.split("/")
                stream_id = parts[2]
                streams, st = self._load_stream(stream_id)
                if st is None:
                    self._send_json(404, {"error": f"ストリーム {stream_id} がありません。"})
                    return
                if len(parts) == 4 and parts[3] == "chunks":
                    try:
                        spec = self._read_json()
                    except json.JSONDecodeError as e:
                        self._send_json(400, {"error": f"本文のJSONが読めません：{e}"})
                        return
                    delta = delta_from_json(spec)
                    if delta_is_empty(delta):
                        self._send_json(400, {"error": "追加する差分が空です。"})
                        return
                    if not ss.check_delta(delta):
                        self._send_json(400, {"error": "個人データらしい文字列が含まれているため、追加を止めました（台帳は書き換えていません）。"})
                        return
                    result = ss.append_delta(streams, st, delta,
                                             chunk_key=str(spec.get("chunk_key") or ""))
                    if not result.get("duplicate_chunk"):
                        ss.save_streams(streams, data_path)
                    self._send_json(200, result)
                    return
                if len(parts) == 4 and parts[3] == "export":
                    old_path = summary_tool.DATA_PATH
                    try:
                        summary_tool.DATA_PATH = checkpoints_path
                        checkpoints = summary_tool.load_checkpoints()
                        cp = ss.summary_as_checkpoint(st)
                        cp["id"] = summary_tool.next_id(checkpoints)
                        cp["date"] = ss.today()
                        cp["created"] = ss.today()
                        checkpoints.append(cp)
                        summary_tool.save_checkpoints(checkpoints)
                    finally:
                        summary_tool.DATA_PATH = old_path
                    self._send_json(200, {"stream_id": stream_id,
                                          "checkpoint_id": cp["id"],
                                          "checkpoints_file": checkpoints_path})
                    return
            self._send_json(404, {"error": "その宛先はありません。"})

    return Handler


def main():
    cfg = load_config()
    cfg_rest = cfg.get("rest") or {}
    cfg_stream = cfg.get("stream") or {}
    p = argparse.ArgumentParser(description="要約係・ストリーム要約モジュールのRESTサーバ（既定は簡易トークン認証つき）")
    p.add_argument("--data", default=cfg_stream.get("data_file") or ss.DEFAULT_DATA,
                   help="ストリーム台帳の場所（既定：streams.json）")
    p.add_argument("--checkpoints", default=cfg_stream.get("checkpoints_file") or ss.DEFAULT_CHECKPOINTS,
                   help="書き出し先のチェックポイント台帳（既定：checkpoints.json）")
    p.add_argument("--host", default=cfg_rest.get("host") or "127.0.0.1",
                   help="待ち受ける住所（既定：127.0.0.1）")
    p.add_argument("--port", type=int, default=int(cfg_rest.get("port") or 8766),
                   help="待ち受ける番号（既定：8766。0で自動選択）")
    p.add_argument("--token-file", default=None,
                   help="鍵（トークン）だけを書いたファイルの場所。環境変数 STREAM_API_TOKEN でも渡せます")
    p.add_argument("--allow-no-auth", action="store_true",
                   help="認証なしで起動する事を明示的に許可する（自分の機械の中だけで使う時だけ）")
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
    server = ThreadingHTTPServer((args.host, args.port),
                                 make_handler(args.data, args.checkpoints, token))
    port = server.server_address[1]
    print(f"PORT {port}", flush=True)
    if token:
        print(f"ストリーム要約RESTサーバを起動しました：http://{args.host}:{port}"
              "（簡易トークン認証つき。鍵は表示しません）", flush=True)
    else:
        print(f"ストリーム要約RESTサーバを起動しました：http://{args.host}:{port}"
              "（認証なし＝明示許可された動作。外部へ公開しないでください）", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
