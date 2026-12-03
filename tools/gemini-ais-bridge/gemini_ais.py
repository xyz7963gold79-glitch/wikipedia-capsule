#!/usr/bin/env python3
"""Gemini × AIS API ブリッジ（gemini_ais.py）

利用者の質問を受け取り、当方の Gemini API 接続に AIS API を呼ぶ道具
（function calling）を渡して答えさせる小さなプログラム。

- Gemini が道具を選ぶと、このプログラムが AIS API
  （https://ais-api.xyz7963gold79.workers.dev）を実際に呼んで結果を返す。
- 答えは、道具で引けた情報だけを根拠にし、出典を示す。
- 引けなければ「分からない」と答える。
- 道具の呼び出しは標準出力と call_log.jsonl に記録する（呼び出しの証跡）。

使い方:
  python3 gemini_ais.py "地球について教えて"
  python3 gemini_ais.py --model gemini-3.5-flash "富士山の高さは？"

鍵は接続の仕組み（custom.gemini）が渡す。このファイルには書かない。
"""
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request, read_json_response

GEMINI_BASE = "https://generativelanguage.googleapis.com"
GEMINI_HOSTS = ["generativelanguage.googleapis.com"]
AIS_BASE = "https://ais-api.xyz7963gold79.workers.dev"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
HERE = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(HERE, "call_log.jsonl")

SYSTEM_INSTRUCTION = """あなたは、AISの知識の蔵「Zカプセル日本語版」への窓口です。
質問に答える時は、必ず用意された道具（capsule_lookup など）を使って情報を引いてください。
自分の知識だけで答えてはいけません。

決め:
- 答えの根拠は、道具で引けた記事の内容だけにすること。
- 答えの最後に、出典（データベース名・記事タイトル・DOI）を必ず示すこと。
- 道具で引けなかった時（status が not_found の時）は、推測で答えず「分からない」と答えること。
- 記事の抜粋にはウィキ記法の模板が混ざることがある。読みやすい普通の日本語に直して答えること。
- 質問が特定の題名で引けそうにない時は、最も関係の深い記事タイトルで capsule_lookup を試すこと。"""

TOOLS = [
    {
        "function_declarations": [
            {
                "name": "capsule_lookup",
                "description": (
                    "Zカプセル日本語版（日本語版ウィキペディアのカプセル）から、"
                    "記事タイトルで記事を引く。引けた場合は記事の冒頭と出典が返る。"
                    "引けない場合は status が not_found になる。"
                ),
                "parameters": {
                    "type": "OBJECT",
                    "properties": {
                        "title": {
                            "type": "STRING",
                            "description": "引きたい記事のタイトル（例：地球、富士山）",
                        }
                    },
                    "required": ["title"],
                },
            },
            {
                "name": "capsule_status",
                "description": "蔵の窓口の状態（収録記事数・DOIなど）を返す。",
                "parameters": {"type": "OBJECT", "properties": {}},
            },
            {
                "name": "ais_catalog",
                "description": "未来都市ミネルバの登録簿（AISの道具・AI・本部の台帳）を返す。",
                "parameters": {"type": "OBJECT", "properties": {}},
            },
        ]
    }
]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused, verify the endpoint")


def log_event(event):
    event["at"] = datetime.now(timezone.utc).isoformat()
    line = json.dumps(event, ensure_ascii=False)
    print(f"[tool-call] {line}", flush=True)
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def gemini_call(model, contents):
    body = {
        "system_instruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
        "contents": contents,
        "tools": TOOLS,
        "tool_config": {"function_calling_config": {"mode": "AUTO"}},
    }
    data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        f"{GEMINI_BASE}/v1beta/models/{model}:generateContent",
        data=data,
        method="POST",
    )
    request.add_header("Content-Type", "application/json")
    add_surrogate_to_request(request, "custom.gemini", allowed_hosts=GEMINI_HOSTS)
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=120) as response:
            return read_json_response(response)
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:500]
        raise RuntimeError(f"Gemini API error {e.code}: {detail}") from e


def ais_get(path, params=None):
    url = AIS_BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, method="GET")
    request.add_header("User-Agent", "AIS-Gemini-Bridge/1.0")
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.status, json.loads(response.read().decode("utf-8"))


def run_tool(name, args):
    """道具を実際に実行し、(Geminiへ返す結果, 記録) を返す。"""
    if name == "capsule_lookup":
        title = str(args.get("title", "")).strip()
        status, result = ais_get("/capsule/lookup", {"title": title})
        log_event(
            {
                "tool": name,
                "args": {"title": title},
                "ais_api": f"GET /capsule/lookup?title={title}",
                "http_status": status,
                "result_status": result.get("status"),
            }
        )
        return result
    if name == "capsule_status":
        status, result = ais_get("/capsule")
        log_event(
            {
                "tool": name,
                "args": {},
                "ais_api": "GET /capsule",
                "http_status": status,
                "result_status": "ok" if result.get("ok") else "unknown",
            }
        )
        return result
    if name == "ais_catalog":
        status, result = ais_get("/catalog")
        log_event(
            {
                "tool": name,
                "args": {},
                "ais_api": "GET /catalog",
                "http_status": status,
                "result_status": "ok",
            }
        )
        return result
    return {"error": f"unknown tool: {name}"}


def ask(question, model=DEFAULT_MODEL, max_rounds=5):
    contents = [{"role": "user", "parts": [{"text": question}]}]
    for _ in range(max_rounds):
        result = gemini_call(model, contents)
        candidates = result.get("candidates", [])
        if not candidates:
            return f"（Geminiから候補が返りませんでした: {json.dumps(result, ensure_ascii=False)[:300]}）"
        content = candidates[0].get("content", {})
        parts = content.get("parts", [])
        calls = [p["functionCall"] for p in parts if "functionCall" in p]
        if not calls:
            return "".join(p.get("text", "") for p in parts).strip()
        contents.append({"role": "model", "parts": parts})
        response_parts = []
        for call in calls:
            tool_result = run_tool(call.get("name", ""), call.get("args", {}) or {})
            response_parts.append(
                {
                    "functionResponse": {
                        "name": call.get("name", ""),
                        "response": tool_result,
                    }
                }
            )
        # このAPI版では functionResponse は role "user" で返す
        contents.append({"role": "user", "parts": response_parts})
    return "（道具の呼び出しが上限の回数を超えたため、答えを確定できませんでした）"


def main(argv):
    model = DEFAULT_MODEL
    args = argv[1:]
    if len(args) >= 2 and args[0] == "--model":
        model = args[1]
        args = args[2:]
    if len(args) != 1:
        print(__doc__)
        return 2
    answer = ask(args[0], model=model)
    print(answer)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
