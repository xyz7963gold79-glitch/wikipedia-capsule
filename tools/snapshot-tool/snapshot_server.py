#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""snapshot_server.py — スナップショット係のRESTサーバ

スナップショット係（snapshot.py）を、HTTPのRESTエンドポイントで
使えるようにする薄いサーバです。本体は Python 標準ライブラリだけ
（http.server）で、外部ライブラリは使いません。

エンドポイント：
  GET  /health                    生存確認
  GET  /snapshots                 一覧（台帳の写し）
  POST /snapshots                 保存（本文は snapshot.py の spec と同じJSON）
  GET  /snapshots/<SN-番号>       スナップショット全文（checksum照合済み）
  POST /snapshots/<SN-番号>/restore  自動復元（再開用の形を返す）

【正直な線引き】
- 認証はありません。自分の機械の中（既定は 127.0.0.1）だけで使う
  前提です。外部へ公開しないでください。
- 返すのは保存した記録です。外部の実状態は別に確かめてください。

使い方：
  python3 snapshot_server.py [--store 保存庫] [--host 127.0.0.1] [--port 8765]
  （--port 0 を指定すると、空いている番号を自動で選び、起動時に
   「PORT <番号>」と表示します。試験用です）
"""
import argparse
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

STORE = None


def make_handler(store):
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

        def do_GET(self):
            path = self.path.split("?", 1)[0].rstrip("/") or "/"
            if path == "/health":
                self._send_json(200, {"status": "ok", "tool": "snapshot-tool",
                                      "version": "0.1.0"})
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
    p = argparse.ArgumentParser(description="スナップショット係のRESTサーバ（認証なし。自分の機械の中だけで使ってください）")
    p.add_argument("--store", default=DEFAULT_STORE, help="保存庫の場所（既定：store/）")
    p.add_argument("--host", default="127.0.0.1", help="待ち受ける住所（既定：127.0.0.1）")
    p.add_argument("--port", type=int, default=8765, help="待ち受ける番号（既定：8765。0で自動選択）")
    args = p.parse_args()
    store = SnapshotStore(args.store)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(store))
    port = server.server_address[1]
    print(f"PORT {port}", flush=True)
    print(f"スナップショット係RESTサーバを起動しました：http://{args.host}:{port}"
          "（認証はありません。外部へ公開しないでください）", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
