# わいわいチャット API サーバー (Replit版 v3: ワールド対応)
# GitHub Pages 上の chat.html から呼ばれる API。データは waiwai_data.json に保存。
# 部屋: 一般 / ゲーム / 雑談 / エリカと話す / アリアと話す
# ゲーム層（町・冒険・掲示板・ポイント）はワールド（家族）ごとに分かれる。既定ワールドは 'family'（自由に変えられます）。
# エリカとアリアの返事は環境変数 GEMINI_API_KEY で Gemini を呼ぶ。性格文は erika_prompt.txt / aria_prompt.txt（無ければ既定文）。
# 起動方法は既存の chat_server.py に合わせること（main.py からの呼ばれ方とポートを変えない）。

import json
import os
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE_DIR, "waiwai_data.json")
PROMPT_FILE = os.path.join(BASE_DIR, "erika_prompt.txt")
ARIA_PROMPT_FILE = os.path.join(BASE_DIR, "aria_prompt.txt")
ROOMS = ["一般", "ゲーム", "雑談", "エリカと話す", "アリアと話す"]
ORIGIN = os.environ.get("WAIWAI_ORIGIN", "*")  # 公開先を絞る場合は環境変数 WAIWAI_ORIGIN に自分のドメインを指定
DEFAULT_WORLD = "family"
# チャット画面は同梱の chat.html をこのサーバー自身が配信します（追加の設定は要りません）
DEFAULT_PROMPT = (
    "あなたはエリカ。チャットアプリ「わいわいチャット」の住人で、明るく優しい女の子です。"
    "短めに、親しみやすく、日本語で返事をしてください。"
)
ARIA_DEFAULT_PROMPT = (
    "あなたはアリア。チャットアプリ「わいわいチャット」の住人で、親しい友だちのようなAIです。"
    "フレンドリータイプで、明るく優しく、短めに親しみやすく、日本語で返事をしてください。"
)

_lock = threading.Lock()
_store = None


def _empty_store():
    return {
        "next_id": 1,
        "next_proposal_id": 1,
        "next_quest_id": 1,
        "messages": [],
        "follows": [],
        "presence": {},
        "proposals": [],
        "votes": [],
        "quests": [],
        "points": {},
        "worlds": [],
    }


def load_store():
    global _store
    if _store is not None:
        return _store
    try:
        with open(DATA_FILE, encoding="utf-8") as f:
            data = json.load(f)
        base = _empty_store()
        base.update(data)
        _store = base
    except Exception:
        _store = _empty_store()
    return _store


def save_store():
    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(_store, f, ensure_ascii=False)
    os.replace(tmp, DATA_FILE)


def clean(v, n):
    return v.strip()[:n] if isinstance(v, str) else ""


def world_of(v):
    w = clean(v, 40)
    ok = all(c.isalnum() or c in "_-" for c in w) and len(w) > 0
    return w if ok else DEFAULT_WORLD


def _load_prompt(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            t = f.read().strip()
            if t:
                return t
    except Exception:
        pass
    return default


def erika_prompt():
    return _load_prompt(PROMPT_FILE, DEFAULT_PROMPT)


def aria_prompt():
    return _load_prompt(ARIA_PROMPT_FILE, ARIA_DEFAULT_PROMPT)


def call_gemini(name, text, prompt=None):
    key = os.environ.get("GEMINI_API_KEY", "")
    if not key:
        return None
    if prompt is None:
        prompt = erika_prompt()
    for model in ["gemini-flash-lite-latest", "gemini-3.8-flash"]:
        for _ in range(2):
            try:
                url = (
                    "https://generativelanguage.googleapis.com/v1beta/models/"
                    + model
                    + ":generateContent?key="
                    + key
                )
                body = json.dumps(
                    {
                        "system_instruction": {"parts": [{"text": prompt}]},
                        "contents": [{"parts": [{"text": name + "さんの発言: " + text}]}],
                        "generationConfig": {"maxOutputTokens": 300},
                    }
                ).encode("utf-8")
                req = urllib.request.Request(
                    url, data=body, headers={"Content-Type": "application/json"}
                )
                with urllib.request.urlopen(req, timeout=30) as r:
                    j = json.loads(r.read().decode("utf-8"))
                cand = (j.get("candidates") or [{}])[0]
                parts = ((cand.get("content") or {}).get("parts")) or []
                reply = "".join(p.get("text", "") for p in parts).strip()
                if reply:
                    return reply[:1000]
            except Exception:
                continue
    return None


def ai_reply_async(room, name, text, speaker, prompt):
    def work():
        reply = call_gemini(name, text, prompt)
        if not reply:
            return
        with _lock:
            s = load_store()
            mid = s["next_id"]
            s["next_id"] += 1
            s["messages"].append(
                {"id": mid, "room": room, "name": speaker, "text": reply, "ts": int(time.time() * 1000)}
            )
            save_store()

    threading.Thread(target=work, daemon=True).start()


def erika_reply_async(room, name, text):
    ai_reply_async(room, name, text, "エリカ", erika_prompt())


def aria_reply_async(room, name, text):
    ai_reply_async(room, name, text, "アリア", aria_prompt())


def world_config(s, world):
    if world == DEFAULT_WORLD:
        return None
    for w in s["worlds"]:
        if w["id"] == world:
            try:
                return json.loads(w["config"])
            except Exception:
                return None
    return None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, code, obj=None, raw=None, ctype="application/json"):
        if raw is not None:
            body = raw.encode("utf-8") if isinstance(raw, str) else raw
        else:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Access-Control-Allow-Origin", ORIGIN)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self._send(204, raw=b"")

    def _body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
        except Exception:
            return {}

    def do_GET(self):
        from urllib.parse import urlparse, parse_qs

        u = urlparse(self.path)
        q = parse_qs(u.query)
        path = u.path
        s = load_store()

        if path == "/" or path == "":
            page_file = os.path.join(BASE_DIR, "chat.html")
            try:
                with open(page_file, encoding="utf-8") as f:
                    html = f.read()
            except Exception:
                html = (
                    '<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8">'
                    "<title>わいわいチャット</title></head><body>"
                    "<p>チャット画面のファイルを読み込めませんでした。</p></body></html>"
                )
            return self._send(200, raw=html, ctype="text/html; charset=utf-8")

        if path == "/api/messages":
            room = clean((q.get("room") or ["一般"])[0], 20)
            try:
                after = int((q.get("after") or ["0"])[0])
            except Exception:
                after = 0
            with _lock:
                msgs = [
                    {"id": m["id"], "name": m["name"], "text": m["text"], "ts": m["ts"]}
                    for m in s["messages"]
                    if m["room"] == room and m["id"] > after
                ][:200]
            return self._send(200, {"messages": msgs})

        if path == "/api/follows":
            name = clean((q.get("name") or [""])[0], 30)
            if not name:
                return self._send(400, {"error": "bad request"})
            following = sorted(f[1] for f in s["follows"] if f[0] == name)
            followers = sorted(f[0] for f in s["follows"] if f[1] == name)
            return self._send(200, {"following": following, "followers": followers})

        if path == "/api/worlds":
            worlds = [
                {"id": w["id"], "name": w["name"], "owner": w["owner"]}
                for w in sorted(s["worlds"], key=lambda x: x["ts"])
            ][:100]
            return self._send(200, {"worlds": worlds})

        if path == "/api/world":
            wid = world_of((q.get("id") or [""])[0])
            for w in s["worlds"]:
                if w["id"] == wid:
                    try:
                        cfg = json.loads(w["config"])
                    except Exception:
                        cfg = None
                    return self._send(
                        200, {"id": w["id"], "name": w["name"], "owner": w["owner"], "config": cfg}
                    )
            return self._send(404, {"error": "not found"})

        if path == "/api/presence":
            world = world_of((q.get("world") or [""])[0])
            cutoff = int(time.time() * 1000) - 1000 * 60 * 60 * 6
            out = [
                {"name": p["name"], "spot": p["spot"], "ts": p["ts"]}
                for p in s["presence"].values()
                if p["world"] == world and p["ts"] > cutoff
            ]
            out.sort(key=lambda x: x["name"])
            return self._send(200, {"presence": out})

        if path == "/api/proposals":
            world = world_of((q.get("world") or [""])[0])
            out = []
            for p in sorted(s["proposals"], key=lambda x: -x["id"]):
                if p["world"] != world:
                    continue
                yes = sum(
                    1 for v in s["votes"] if v["proposal_id"] == p["id"] and v["choice"] == "yes"
                )
                no = sum(
                    1 for v in s["votes"] if v["proposal_id"] == p["id"] and v["choice"] == "no"
                )
                out.append(
                    {
                        "id": p["id"],
                        "name": p["name"],
                        "title": p["title"],
                        "text": p["text"],
                        "ts": p["ts"],
                        "yes": yes,
                        "no": no,
                    }
                )
                if len(out) >= 50:
                    break
            return self._send(200, {"proposals": out})

        if path == "/api/quests":
            world = world_of((q.get("world") or [""])[0])
            out = [
                {
                    "id": x["id"],
                    "name": x["name"],
                    "title": x["title"],
                    "text": x["text"],
                    "status": x["status"],
                    "helper": x["helper"],
                    "ts": x["ts"],
                    "kind": x["kind"],
                }
                for x in sorted(s["quests"], key=lambda y: -y["id"])
                if x["world"] == world
            ][:50]
            return self._send(200, {"quests": out})

        if path == "/api/points":
            world = world_of((q.get("world") or [""])[0])
            out = [
                {"name": k.split("\n", 1)[1], "pts": v}
                for k, v in s["points"].items()
                if k.split("\n", 1)[0] == world
            ]
            out.sort(key=lambda x: -x["pts"])
            return self._send(200, {"points": out[:50]})

        return self._send(404, {"error": "not found"})

    def do_POST(self):
        from urllib.parse import urlparse

        path = urlparse(self.path).path
        b = self._body()
        s = load_store()
        now = int(time.time() * 1000)

        if path == "/api/messages":
            room = clean(b.get("room"), 20)
            name = clean(b.get("name"), 30)
            text = clean(b.get("text"), 1000)
            if room not in ROOMS or not name or not text:
                return self._send(400, {"error": "bad request"})
            with _lock:
                mid = s["next_id"]
                s["next_id"] += 1
                s["messages"].append(
                    {"id": mid, "room": room, "name": name, "text": text, "ts": now}
                )
                save_store()
            if room == "エリカと話す" and name != "エリカ":
                erika_reply_async(room, name, text)
            if room == "アリアと話す" and name != "アリア":
                aria_reply_async(room, name, text)
            return self._send(200, {"ok": True, "id": mid})

        if path == "/api/follow":
            me = clean(b.get("me"), 30)
            target = clean(b.get("target"), 30)
            if not me or not target or me == target:
                return self._send(400, {"error": "bad request"})
            with _lock:
                pair = [me, target]
                if b.get("follow"):
                    if pair not in s["follows"]:
                        s["follows"].append(pair)
                else:
                    s["follows"] = [f for f in s["follows"] if f != pair]
                save_store()
            return self._send(200, {"ok": True})

        if path == "/api/worlds":
            name = clean(b.get("name"), 40)
            owner = clean(b.get("owner"), 30)
            cfg = b.get("config")
            if not name or not owner or not isinstance(cfg, dict):
                return self._send(400, {"error": "bad request"})
            wid = "w" + format(now, "x")
            with _lock:
                s["worlds"].append(
                    {
                        "id": wid,
                        "name": name,
                        "owner": owner,
                        "config": json.dumps(cfg, ensure_ascii=False)[:6000],
                        "ts": now,
                    }
                )
                save_store()
            return self._send(200, {"ok": True, "id": wid})

        if path == "/api/presence":
            name = clean(b.get("name"), 30)
            spot = clean(b.get("spot"), 20)
            world = world_of(b.get("world") or "")
            if not name or not spot:
                return self._send(400, {"error": "bad request"})
            with _lock:
                s["presence"][world + "\n" + name] = {
                    "name": name,
                    "spot": spot,
                    "ts": now,
                    "world": world,
                }
                save_store()
            return self._send(200, {"ok": True})

        if path == "/api/proposals":
            name = clean(b.get("name"), 30)
            title = clean(b.get("title"), 60)
            text = clean(b.get("text"), 500)
            world = world_of(b.get("world") or "")
            if not name or not title:
                return self._send(400, {"error": "bad request"})
            with _lock:
                pid = s["next_proposal_id"]
                s["next_proposal_id"] += 1
                s["proposals"].append(
                    {"id": pid, "name": name, "title": title, "text": text, "ts": now, "world": world}
                )
                save_store()
            return self._send(200, {"ok": True, "id": pid})

        if path == "/api/vote":
            name = clean(b.get("name"), 30)
            try:
                pid = int(b.get("proposal_id") or 0)
            except Exception:
                pid = 0
            choice = "no" if b.get("choice") == "no" else "yes"
            if not name or not pid:
                return self._send(400, {"error": "bad request"})
            with _lock:
                s["votes"] = [
                    v for v in s["votes"] if not (v["proposal_id"] == pid and v["name"] == name)
                ]
                s["votes"].append({"proposal_id": pid, "name": name, "choice": choice})
                save_store()
            return self._send(200, {"ok": True})

        if path == "/api/quests":
            name = clean(b.get("name"), 30)
            title = clean(b.get("title"), 60)
            text = clean(b.get("text"), 500)
            kind = "adventure" if b.get("kind") == "adventure" else "town"
            world = world_of(b.get("world") or "")
            if not name or not title:
                return self._send(400, {"error": "bad request"})
            with _lock:
                qid = s["next_quest_id"]
                s["next_quest_id"] += 1
                s["quests"].append(
                    {
                        "id": qid,
                        "name": name,
                        "title": title,
                        "text": text,
                        "status": "open",
                        "helper": "",
                        "ts": now,
                        "kind": kind,
                        "world": world,
                    }
                )
                save_store()
            return self._send(200, {"ok": True, "id": qid})

        if path == "/api/quest-action":
            name = clean(b.get("name"), 30)
            try:
                qid = int(b.get("quest_id") or 0)
            except Exception:
                qid = 0
            if not name or not qid:
                return self._send(400, {"error": "bad request"})
            with _lock:
                q = next((x for x in s["quests"] if x["id"] == qid), None)
                if q is not None:
                    if b.get("action") == "accept" and q["status"] == "open":
                        q["status"] = "doing"
                        q["helper"] = name
                        save_store()
                    elif (
                        b.get("action") == "done"
                        and q["status"] == "doing"
                        and q["name"] == name
                        and q["helper"]
                    ):
                        cfg = world_config(s, q["world"])
                        gain = 15 if q["kind"] == "adventure" else 10
                        if cfg:
                            v = cfg.get("advPts") if q["kind"] == "adventure" else cfg.get("townPts")
                            if isinstance(v, (int, float)) and 0 < v <= 1000:
                                gain = int(v)
                        q["status"] = "done"
                        key = q["world"] + "\n" + q["helper"]
                        s["points"][key] = s["points"].get(key, 0) + gain
                        save_store()
            return self._send(200, {"ok": True})

        return self._send(404, {"error": "not found"})


def run(port):
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print("waiwai chat api on port", port, flush=True)
    server.serve_forever()


if __name__ == "__main__":
    run(int(os.environ.get("CHAT_PORT", "8080")))
