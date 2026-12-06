# -*- coding: utf-8 -*-
"""
クウタル保存アプリ（サーバー）

クウタル・メガクラウドをエンジンにした、使い易い保存アプリです。
パソコンやスマホのブラウザで開いて、大きなボタンで
「保存する」「取り出す」「確かめる」が出来ます。

起動:
    python3 server.py [--port 8765] [--data 保存先フォルダ]

エンジン (kuutaru_megacloud) は ../kuutaru-megacloud か、
環境変数 KUUTARU_MEGACLOUD で指定した場所から読み込みます。
"""
import argparse
import json
import os
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))

# --- エンジンの読み込み ---
_engine_dir = os.environ.get("KUUTARU_MEGACLOUD") or os.path.join(
    HERE, "..", "..", "kuutaru-megacloud")
sys.path.insert(0, os.path.abspath(_engine_dir))
from kuutaru_megacloud import MegaCloud, MegaCloudError  # noqa: E402

DATA_DIR = os.environ.get(
    "KUUTARU_HOZON_DATA", os.path.join(HERE, "..", "hozon-data"))
_cloud = None


def cloud():
    global _cloud
    if _cloud is None:
        _cloud = MegaCloud(DATA_DIR)
    return _cloud


def human_size(n):
    if n < 1024:
        return f"{n} バイト"
    v = float(n)
    for unit in ("KB", "MB", "GB", "TB"):
        v /= 1024.0
        if v < 1024 or unit == "TB":
            return f"{v:.1f} {unit}".replace(".0 ", " ")
    return f"{n} バイト"


class Handler(BaseHTTPRequestHandler):
    server_version = "KuutaruHozon/1.0"

    def log_message(self, fmt, *args):  # 静かにする
        pass

    # ---------- 応答ヘルパ ----------
    def _send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_error_json(self, message, status=400):
        self._send_json({"ok": False, "message": message}, status=status)

    # ---------- GET ----------
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        try:
            if path == "/" or path == "/index.html":
                return self._serve_index()
            if path == "/api/list":
                items = []
                for o in cloud().list_objects():
                    items.append({
                        "name": o["name"],
                        "size": o["size"],
                        "size_text": human_size(o["size"]),
                    })
                return self._send_json({"ok": True, "items": items})
            if path == "/api/get":
                return self._api_get(qs)
            if path == "/api/verify":
                return self._api_verify(qs)
            if path == "/api/prove":
                return self._api_prove(qs)
            return self._send_error_json("ページが見つかりません", 404)
        except MegaCloudError as e:
            return self._send_error_json(f"エンジンからのお知らせ: {e}", 404)
        except Exception as e:  # 予期しないエラーも日本語で返す
            return self._send_error_json(f"うまくいきませんでした: {e}", 500)

    def _serve_index(self):
        with open(os.path.join(HERE, "index.html"), "rb") as f:
            body = f.read()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _name_from(self, qs):
        names = qs.get("name", [])
        if not names or not names[0]:
            raise MegaCloudError("名前が指定されていません")
        return names[0]

    def _api_get(self, qs):
        name = self._name_from(qs)
        data, _report = cloud().get(name)
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header(
            "Content-Disposition",
            "attachment; filename*=UTF-8''" + urllib.parse.quote(name))
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _api_verify(self, qs):
        name = self._name_from(qs)
        v = cloud().verify(name)
        bad = []
        for cap in v["capsules"]:
            for rep in cap["replicas"]:
                if rep["result"] != "ok":
                    bad.append(rep["result"])
        ok = bool(v["all_replicas_ok"] and v["grand_total_ok"])
        self._send_json({
            "ok": True,
            "name": name,
            "all_ok": ok,
            "message": ("全部たしかめました。壊れている所はありません。"
                        if ok else
                        "壊れている所が見つかりました: " + "、".join(bad[:3])),
        })

    def _api_prove(self, qs):
        name = self._name_from(qs)
        cert = cloud().prove(name)
        self._send_json({"ok": True, "certificate": cert})

    # ---------- POST（保存） ----------
    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/api/put":
            return self._send_error_json("ページが見つかりません", 404)
        qs = urllib.parse.parse_qs(parsed.query)
        try:
            name = self._name_from(qs)
            source = (qs.get("source", [""])[0] or "保存アプリから")
            length = int(self.headers.get("Content-Length", "0"))
            data = self.rfile.read(length) if length > 0 else b""
            m = cloud().put(name, data, source=source)
            self._send_json({
                "ok": True,
                "name": name,
                "size": m["size"],
                "size_text": human_size(m["size"]),
                "message": f"「{name}」を保存しました。",
            })
        except MegaCloudError as e:
            return self._send_error_json(f"保存できませんでした: {e}")
        except Exception as e:
            return self._send_error_json(f"保存できませんでした: {e}", 500)


def main():
    ap = argparse.ArgumentParser(description="クウタル保存アプリ")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--data", default=None, help="保存先フォルダ")
    args = ap.parse_args()
    global DATA_DIR
    if args.data:
        DATA_DIR = args.data
    cloud()  # 起動時にエンジンを用意する
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"クウタル保存アプリを起動しました: http://{args.host}:{args.port}/")
    print(f"保存先: {os.path.abspath(DATA_DIR)}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
