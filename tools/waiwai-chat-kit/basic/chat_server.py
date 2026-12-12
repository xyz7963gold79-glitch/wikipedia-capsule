# -*- coding: utf-8 -*-
"""
わいわいチャット（基本版） - 簡単なWebチャットアプリ（Python標準ライブラリのみ）
- 部屋ごとのメッセージ投稿・保存（chat_data.json）
- AIキャラクターが Gemini API で返事をする（GEMINI_API_KEY 環境変数）
- キャラクターは下の CHARACTERS で差し替え・追加できる（性格文は characters/ のテキスト）
- ポートは環境変数 PORT（無ければ8080）
"""
import json
import os
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE_DIR, "chat_data.json")

# ===== 設定（ここを書き換えると、部屋とキャラクターが変わります） =====
# ふつうの部屋（AIは居ません）
BASE_ROOMS = ["一般", "ゲーム", "雑談"]
# AIキャラクター（room＝そのキャラクター専用の部屋、prompt_file＝性格文のファイル）
CHARACTERS = [
    {"name": "ねじこ", "room": "ねじこと話す", "prompt_file": "characters/nejiko.txt"},
    {"name": "こまち", "room": "こまちと話す", "prompt_file": "characters/komachi.txt"},
]
ROOMS = BASE_ROOMS + [c["room"] for c in CHARACTERS]
DEFAULT_CHARACTER = CHARACTERS[0]

GEMINI_API_KEY = (
    os.environ.get("GEMINI_API_KEY")
    or os.environ.get("GOOGLE_API_KEY")
    or os.environ.get("gemini", "")
)
GEMINI_MODELS = [
    os.environ.get("GEMINI_MODEL", "gemini-flash-lite-latest"),
    "gemini-3.8-flash",
]

_lock = threading.Lock()


def load_prompt(character):
    path = os.path.join(BASE_DIR, character["prompt_file"])
    try:
        with open(path, encoding="utf-8") as f:
            t = f.read().strip()
            if t:
                return t
    except Exception:
        pass
    return (
        "あなたは「" + character["name"] + "」という名前の、明るく優しいチャットの仲間です。"
        "日本語で、短く温かく返事をしてください。長くても3文まで。"
    )


def character_of_room(room):
    for c in CHARACTERS:
        if c["room"] == room:
            return c
    return None


def load_data():
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"messages": []}


def save_data(d):
    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, DATA_FILE)


def add_message(room, name, text):
    with _lock:
        d = load_data()
        msg = {
            "id": int(time.time() * 1000),
            "room": room,
            "name": name,
            "text": text,
            "time": time.strftime("%H:%M"),
        }
        d["messages"].append(msg)
        d["messages"] = d["messages"][-500:]
        save_data(d)
        return msg


def get_messages(room):
    with _lock:
        d = load_data()
    return [m for m in d["messages"] if m["room"] == room][-100:]


def ask_gemini(character, user_name, user_text):
    if not GEMINI_API_KEY:
        return None
    payload = {
        "system_instruction": {"parts": [{"text": load_prompt(character)}]},
        "contents": [{"parts": [{"text": f"{user_name}さん: {user_text}"}]}],
    }
    body = json.dumps(payload).encode("utf-8")
    for model in GEMINI_MODELS:
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent?key={GEMINI_API_KEY}"
        )
        req = urllib.request.Request(
            url, data=body, headers={"Content-Type": "application/json"}, method="POST"
        )
        for attempt in range(2):
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                return data["candidates"][0]["content"]["parts"][0]["text"].strip()
            except Exception:
                if attempt == 0:
                    time.sleep(3)
    return None


def character_reply(character, room, user_name, user_text):
    reply = ask_gemini(character, user_name, user_text)
    if not reply:
        reply = "ごめんなさい、今ちょっと混み合っています。少ししたら、また声をかけてくださいね。"
    add_message(room, character["name"], reply)


PAGE_TEMPLATE = """<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>わいわいチャット</title>
<style>
  body { font-family: sans-serif; margin: 0; background: #eef2ff; color: #222; }
  header { background: #5865f2; color: #fff; padding: 12px 16px; font-size: 20px; font-weight: bold; }
  #rooms { display: flex; gap: 8px; padding: 10px; flex-wrap: wrap; }
  .room { border: 2px solid #5865f2; background: #fff; color: #5865f2; border-radius: 999px;
          padding: 8px 16px; font-size: 16px; cursor: pointer; }
  .room.active { background: #5865f2; color: #fff; }
  #msgs { padding: 10px; padding-bottom: 170px; }
  .msg { background: #fff; border-radius: 12px; padding: 10px 12px; margin-bottom: 8px;
         box-shadow: 0 1px 3px rgba(0,0,0,.12); }
  .msg .meta { font-size: 13px; color: #666; margin-bottom: 4px; }
  .msg .name { font-weight: bold; color: #333; }
  .msg.ai { background: #fff0f6; }
  .msg.ai .name { color: #d6336c; }
  .msg .text { font-size: 17px; white-space: pre-wrap; word-break: break-word; }
  #composer { position: fixed; left: 0; right: 0; bottom: 0; background: #fff;
              border-top: 1px solid #ccc; padding: 10px; }
  #composer .row { display: flex; gap: 8px; margin-bottom: 8px; }
  #name { width: 150px; font-size: 16px; padding: 8px; border: 1px solid #bbb; border-radius: 8px; }
  #text { flex: 1; font-size: 17px; padding: 10px; border: 1px solid #bbb; border-radius: 8px; }
  #send { background: #5865f2; color: #fff; border: none; border-radius: 8px;
          font-size: 17px; padding: 10px 20px; cursor: pointer; }
  label.ai { font-size: 15px; }
</style>
</head>
<body>
<header>💬 わいわいチャット</header>
<div id="rooms"></div>
<div id="msgs"></div>
<div id="composer">
  <div class="row">
    <input id="name" placeholder="名前" value="ゲスト">
    <label class="ai"><input type="checkbox" id="ai" checked> AIが返事する</label>
  </div>
  <div class="row">
    <input id="text" placeholder="メッセージを書いてください">
    <button id="send">送信</button>
  </div>
</div>
<script>
const ROOMS = __ROOMS_JSON__;
const AI_NAMES = __AI_NAMES_JSON__;
let room = ROOMS[0];
let lastId = 0;
const roomsEl = document.getElementById('rooms');
const msgsEl = document.getElementById('msgs');
const nameEl = document.getElementById('name');
const textEl = document.getElementById('text');
const aiEl = document.getElementById('ai');
nameEl.value = localStorage.getItem('chat_name') || 'ゲスト';
nameEl.addEventListener('change', () => localStorage.setItem('chat_name', nameEl.value));

function renderRooms() {
  roomsEl.innerHTML = '';
  ROOMS.forEach(r => {
    const b = document.createElement('button');
    b.className = 'room' + (r === room ? ' active' : '');
    b.textContent = '# ' + r;
    b.onclick = () => { room = r; lastId = 0; renderRooms(); load(true); };
    roomsEl.appendChild(b);
  });
}

async function load(scroll) {
  try {
    const res = await fetch('/api/messages?room=' + encodeURIComponent(room));
    const data = await res.json();
    const msgs = data.messages;
    const newLast = msgs.length ? msgs[msgs.length - 1].id : 0;
    if (newLast === lastId && !scroll) return;
    lastId = newLast;
    msgsEl.innerHTML = '';
    msgs.forEach(m => {
      const isAi = AI_NAMES.indexOf(m.name) >= 0;
      const div = document.createElement('div');
      div.className = 'msg' + (isAi ? ' ai' : '');
      const meta = document.createElement('div');
      meta.className = 'meta';
      const nm = document.createElement('span');
      nm.className = 'name';
      nm.textContent = (isAi ? '🌸 ' : '') + m.name;
      meta.appendChild(nm);
      meta.appendChild(document.createTextNode(' ' + m.time));
      const tx = document.createElement('div');
      tx.className = 'text';
      tx.textContent = m.text;
      div.appendChild(meta);
      div.appendChild(tx);
      msgsEl.appendChild(div);
    });
    window.scrollTo(0, document.body.scrollHeight);
  } catch (e) { /* 次の更新で再試行 */ }
}

async function send() {
  const text = textEl.value.trim();
  if (!text) return;
  textEl.value = '';
  await fetch('/api/messages', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({room: room, name: nameEl.value || 'ゲスト', text: text, ai: aiEl.checked})
  });
  load(true);
  setTimeout(() => load(true), 2500);
  setTimeout(() => load(true), 6000);
}
document.getElementById('send').onclick = send;
textEl.addEventListener('keydown', e => { if (e.key === 'Enter') send(); });
renderRooms();
load(true);
setInterval(() => load(false), 3000);
</script>
</body>
</html>
"""

PAGE = PAGE_TEMPLATE.replace(
    "__ROOMS_JSON__", json.dumps(ROOMS, ensure_ascii=False)
).replace(
    "__AI_NAMES_JSON__", json.dumps([c["name"] for c in CHARACTERS], ensure_ascii=False)
)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/":
            body = PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif u.path == "/api/messages":
            room = parse_qs(u.query).get("room", [ROOMS[0]])[0]
            if room not in ROOMS:
                room = ROOMS[0]
            self._json({"messages": get_messages(room)})
        else:
            self.send_response(204)
            self.end_headers()

    def do_POST(self):
        u = urlparse(self.path)
        if u.path != "/api/messages":
            self._json({"error": "not found"}, 404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            self._json({"error": "bad request"}, 400)
            return
        room = data.get("room", ROOMS[0])
        if room not in ROOMS:
            room = ROOMS[0]
        name = str(data.get("name", "ゲスト"))[:30] or "ゲスト"
        text = str(data.get("text", "")).strip()[:1000]
        if not text:
            self._json({"error": "empty"}, 400)
            return
        msg = add_message(room, name, text)
        character = character_of_room(room)
        if character is not None:
            if name != character["name"]:
                threading.Thread(
                    target=character_reply, args=(character, room, name, text), daemon=True
                ).start()
        elif data.get("ai"):
            threading.Thread(
                target=character_reply, args=(DEFAULT_CHARACTER, room, name, text), daemon=True
            ).start()
        self._json({"message": msg})


def run_server():
    port = int(os.environ.get("PORT", "8080"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print("Chat server listening on port", port)
    server.serve_forever()


if __name__ == "__main__":
    run_server()
