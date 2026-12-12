# -*- coding: utf-8 -*-
"""
わいわいチャットキット 簡易動作テスト（スモークテスト）
- 基本版と拡張版を一時フォルダへコピーして起動し、画面の取得・投稿・取得を確認します。
- AIの返事は、APIキーが無い状態での「混み合っています」の予備返事までを確認します
  （本物のGemini応答は、買い手が自分のAPIキーを設定してから確認する範囲です）。
使い方: python3 run_tests.py
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import ThreadingHTTPServer

for k in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "gemini"):
    os.environ.pop(k, None)

KIT = os.path.dirname(os.path.abspath(__file__))
results = []


def check(name, ok, detail=""):
    results.append((name, ok, detail))
    print(("OK  " if ok else "NG  ") + name + ((" | " + detail) if detail else ""))


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def req(method, url, obj=None):
    data = json.dumps(obj).encode("utf-8") if obj is not None else None
    r = urllib.request.Request(url, data=data, method=method,
                               headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=10) as resp:
        return resp.status, resp.read().decode("utf-8")


def test_basic(tmp):
    dst = os.path.join(tmp, "basic")
    shutil.copytree(os.path.join(KIT, "basic"), dst)
    mod = load_module("kit_basic", os.path.join(dst, "chat_server.py"))
    mod.DATA_FILE = os.path.join(dst, "chat_data.json")
    check("基本版: 部屋に基本3室＋キャラクター部屋がある",
          mod.ROOMS[:3] == ["一般", "ゲーム", "雑談"] and "ねじこと話す" in mod.ROOMS
          and "こまちと話す" in mod.ROOMS, str(mod.ROOMS))
    prompts = [mod.load_prompt(c) for c in mod.CHARACTERS]
    check("基本版: キャラクター性格文が読める", all(len(p) > 20 for p in prompts))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), mod.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        code, body = req("GET", base + "/")
        check("基本版: 画面が返る", code == 200 and "わいわいチャット" in body)
        code, _ = req("POST", base + "/api/messages",
                      {"room": "一般", "name": "テスト", "text": "こんにちは", "ai": False})
        check("基本版: 投稿できる", code == 200)
        code, body = req("GET", base + "/api/messages?room=" + urllib.parse.quote("一般"))
        msgs = json.loads(body)["messages"]
        check("基本版: 投稿が取得できる", any(m["text"] == "こんにちは" for m in msgs))
        code, _ = req("POST", base + "/api/messages",
                      {"room": "ねじこと話す", "name": "テスト", "text": "やあ", "ai": False})
        time.sleep(1.5)
        code, body = req("GET", base + "/api/messages?room=" + urllib.parse.quote("ねじこと話す"))
        msgs = json.loads(body)["messages"]
        check("基本版: キャラクターの予備返事が付く（キー未設定時）",
              any(m["name"] == "ねじこ" for m in msgs), str([m["name"] for m in msgs]))
    finally:
        srv.shutdown()


def test_advanced(tmp):
    import urllib.parse
    dst = os.path.join(tmp, "advanced")
    shutil.copytree(os.path.join(KIT, "advanced"), dst)
    mod = load_module("kit_adv", os.path.join(dst, "api_server.py"))
    mod.DATA_FILE = os.path.join(dst, "waiwai_data.json")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), mod.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        code, body = req("GET", base + "/")
        check("拡張版: 画面（chat.html）が返る", code == 200 and "わいわい" in body)
        code, _ = req("POST", base + "/api/messages",
                      {"room": "一般", "name": "テスト", "text": "拡張版テスト"})
        check("拡張版: 投稿できる", code == 200)
        code, body = req("GET", base + "/api/messages?room=" + urllib.parse.quote("一般"))
        msgs = json.loads(body)["messages"]
        check("拡張版: 投稿が取得できる", any(m["text"] == "拡張版テスト" for m in msgs))
        code, body = req("GET", base + "/api/worlds")
        check("拡張版: ワールド一覧が返る", code == 200 and "worlds" in json.loads(body))
    finally:
        srv.shutdown()


def main():
    import urllib.parse  # noqa: F401 (test_basic uses it via closure import)
    tmp = tempfile.mkdtemp(prefix="waiwai-kit-test-")
    try:
        test_basic(tmp)
        test_advanced(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    ng = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(ng)}/{len(results)} 件合格")
    return 1 if ng else 0


if __name__ == "__main__":
    sys.exit(main())
