#!/usr/bin/env python3
"""AIS peer bridge: subcontractor AIs ask each other questions.

Each asker model (Gemini / Groq / OpenRouter / NVIDIA / Cloudflare Workers AI)
is given one tool, `ask_colleague`. When the model uses it, this program
actually calls the chosen colleague provider's API with the sub-question,
brings the answer back as the tool result, and the asker then composes its
final answer stating whom it asked.

Depth is structurally limited to one level: colleague calls are plain
(no tools are passed to the colleague), so no loop can form.

Usage:
  peer_ask.py <asker> "<question>" [--colleague <provider>] [--model <model-id>]

Askers/colleagues: gemini | groq | openrouter | nvidia | cloudflare
Credentials come from the registered connectors via dynamic_credentials
surrogates; no key is read, printed or stored here.
Every real peer call is appended to peer_calls.log as proof.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
try:
    from dynamic_credentials import add_surrogate_to_request, read_json_response
except ImportError:
    # 販売パッケージ版の予備経路：Muse のコネクタ環境が無い場所では、
    # 環境変数に置かれた各社の API キーを使う（キーの値はここには書かない）。
    import os as _os

    _ENV_KEYS = {
        "custom.gemini": "GEMINI_API_KEY",
        "custom.groq": "GROQ_API_KEY",
        "custom.openrouter": "OPENROUTER_API_KEY",
        "custom.nvidia": "NVIDIA_API_KEY",
        "custom.mistral": "MISTRAL_API_KEY",
        "custom.cloudflare": "CLOUDFLARE_API_TOKEN",
    }

    def add_surrogate_to_request(req, connector, allowed_hosts=None):
        env_name = _ENV_KEYS.get(connector)
        key = _os.environ.get(env_name) if env_name else None
        if not key:
            raise RuntimeError(
                "APIキーが環境変数にありません（" + str(env_name) + "）。"
                "マニュアルの「動作環境」を見て設定してください。")
        if connector == "custom.gemini":
            req.add_header("x-goog-api-key", key)
        else:
            req.add_header("Authorization", "Bearer " + key)

    def read_json_response(resp):
        return json.loads(resp.read().decode("utf-8"))

HERE = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(HERE, "peer_calls.log")

# Reuse the OpenAI-compatible provider configs from the sibling AIS bridge.
sys.path.insert(0, os.path.join(HERE, "..", "ais-api-bridge"))
import ask as ais_ask  # noqa: E402

GEMINI_BASE = "https://generativelanguage.googleapis.com"
GEMINI_HOSTS = ["generativelanguage.googleapis.com"]
GEMINI_MODEL = "gemini-3.5-flash-lite"

LABELS = {
    "gemini": "Gemini",
    "groq": "Groq",
    "openrouter": "OpenRouter",
    "nvidia": "NVIDIA",
    "cloudflare": "Cloudflare Workers AI",
}

PROVIDERS = {"gemini": {"kind": "gemini", "model": GEMINI_MODEL}}
for _name in ("groq", "openrouter", "nvidia", "cloudflare"):
    _cfg = dict(ais_ask.PROVIDERS[_name])
    _cfg["kind"] = "openai"
    PROVIDERS[_name] = _cfg

COLLEAGUE_SYSTEM = (
    "あなたはAISの下請けAIネットワークの一員です。同僚のAIから質問が届きました。"
    "自分の知識で、簡潔に正確に日本語で答えてください。分からない時は「分からない」と答えてください。"
)


def log_peer(asker, colleague, question, status, answer_excerpt=""):
    entry = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "asker": asker,
        "colleague": colleague,
        "question": question[:200],
        "status": status,
        "answer_excerpt": answer_excerpt[:200],
    }
    with open(LOG_PATH, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


# ---------------------------------------------------------------- colleague side

def colleague_openai(cfg, question):
    body = {
        "model": cfg["model"],
        "messages": [{"role": "system", "content": COLLEAGUE_SYSTEM},
                     {"role": "user", "content": question}],
        "temperature": 0.2, "max_tokens": 800,
    }
    result = ais_ask.http_json(cfg["url"], cfg["connector"], cfg["hosts"], body)
    choices = result.get("choices") or []
    if not choices:
        raise RuntimeError("no choices in colleague response: "
                           + json.dumps(result, ensure_ascii=False)[:300])
    return (choices[0].get("message", {}).get("content") or "").strip()


def colleague_gemini(question):
    body = {
        "system_instruction": {"parts": [{"text": COLLEAGUE_SYSTEM}]},
        "contents": [{"role": "user", "parts": [{"text": question}]}],
    }
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        f"{GEMINI_BASE}/v1beta/models/{GEMINI_MODEL}:generateContent",
        data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    add_surrogate_to_request(req, "custom.gemini", allowed_hosts=GEMINI_HOSTS)
    with urllib.request.build_opener(ais_ask.NoRedirect()).open(req, timeout=120) as resp:
        result = read_json_response(resp)
    candidates = result.get("candidates", [])
    if not candidates:
        raise RuntimeError("no candidates in Gemini response: "
                           + json.dumps(result, ensure_ascii=False)[:300])
    parts = candidates[0].get("content", {}).get("parts", [])
    return "".join(p.get("text", "") for p in parts).strip()


def call_colleague(asker, colleague, question):
    """Actually call the colleague provider API. Logs the call. Returns tool-result string."""
    try:
        cfg = PROVIDERS[colleague]
        if cfg["kind"] == "gemini":
            answer = colleague_gemini(question)
        else:
            answer = colleague_openai(cfg, question)
        entry = log_peer(asker, colleague, question, "ok", answer)
        return json.dumps({"colleague": LABELS[colleague], "answer": answer},
                          ensure_ascii=False), entry
    except Exception as exc:
        entry = log_peer(asker, colleague, question, "error", str(exc)[:180])
        return json.dumps({"colleague": LABELS[colleague],
                           "error": "同僚への呼び出しに失敗しました: " + str(exc)[:300]},
                          ensure_ascii=False), entry


# ---------------------------------------------------------------- asker side (OpenAI-compatible)

def openai_tool(colleague_ids):
    return {
        "type": "function",
        "function": {
            "name": "ask_colleague",
            "description": ("同僚の下請けAIに質問して、答えを持ち帰ります。"
                            "答える前に同僚へ確認したい時に使ってください。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "colleague": {"type": "string", "enum": colleague_ids,
                                  "description": "聞く相手の下請けAIの識別子"},
                    "question": {"type": "string",
                                 "description": "同僚への質問文"},
                },
                "required": ["colleague", "question"],
            },
        },
    }


def asker_system(self_id, forced):
    if forced:
        return ("あなたはAISの下請けAIネットワークの一員（" + LABELS[self_id] + "）です。"
                "質問に答える前に、必ず ask_colleague 道具で同僚の " + LABELS[forced] +
                " に同じ質問を聞いてください。同僚の答えが返ったら、それを踏まえて最終回答を作り、"
                "文中で「" + LABELS[forced] + "に聞きました」と明示してください。"
                "同僚の答えと自分の知識が食い違う場合は、その旨も書いてください。")
    return ("あなたはAISの下請けAIネットワークの一員（" + LABELS[self_id] + "）です。"
            "質問に答える前に、ask_colleague 道具で同僚のうち1人を選んで同じ質問を聞いてください。"
            "同僚の答えが返ったら、それを踏まえて最終回答を作り、"
            "文中で誰に聞いたかを明示してください。")


def run_openai_asker(provider, question, forced=None, model_override=None):
    cfg = PROVIDERS[provider]
    model = model_override or cfg["model"]
    colleague_ids = [forced] if forced else [p for p in PROVIDERS if p != provider]
    messages = [{"role": "system", "content": asker_system(provider, forced)},
                {"role": "user", "content": question}]
    peer_calls = []
    for _round in range(4):
        body = {"model": model, "messages": messages,
                "tools": [openai_tool(colleague_ids)], "tool_choice": "auto",
                "temperature": 0.2, "max_tokens": 1200}
        result = ais_ask.http_json(cfg["url"], cfg["connector"], cfg["hosts"], body)
        choices = result.get("choices") or []
        if not choices:
            return {"asker": provider, "model": model, "peer_calls": peer_calls,
                    "answer": None, "raw_error": result}
        msg = choices[0].get("message", {})
        tool_calls = msg.get("tool_calls") or []
        if not tool_calls:
            return {"asker": provider, "model": model, "peer_calls": peer_calls,
                    "answer": msg.get("content")}
        messages.append({"role": "assistant", "content": msg.get("content") or "",
                         "tool_calls": tool_calls})
        for tc in tool_calls:
            fn = tc.get("function", {})
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            colleague = args.get("colleague", forced or "")
            sub_q = args.get("question", question)
            if colleague not in PROVIDERS or colleague == provider:
                tool_result = json.dumps(
                    {"error": "その相手には聞けません"}, ensure_ascii=False)
            else:
                tool_result, entry = call_colleague(provider, colleague, sub_q)
                peer_calls.append(entry)
            messages.append({"role": "tool", "tool_call_id": tc.get("id"),
                             "name": fn.get("name", "ask_colleague"),
                             "content": tool_result})
    return {"asker": provider, "model": model, "peer_calls": peer_calls,
            "answer": None, "raw_error": "tool loop did not finish"}


# ---------------------------------------------------------------- asker side (Gemini)

def gemini_tool(colleague_ids):
    return [{
        "function_declarations": [{
            "name": "ask_colleague",
            "description": ("同僚の下請けAIに質問して、答えを持ち帰ります。"
                            "答える前に同僚へ確認したい時に使ってください。"),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "colleague": {"type": "STRING", "enum": colleague_ids,
                                  "description": "聞く相手の下請けAIの識別子"},
                    "question": {"type": "STRING",
                                 "description": "同僚への質問文"},
                },
                "required": ["colleague", "question"],
            },
        }]
    }]


def run_gemini_asker(question, forced=None, model_override=None):
    model = model_override or GEMINI_MODEL
    colleague_ids = [forced] if forced else [p for p in PROVIDERS if p != "gemini"]
    contents = [{"role": "user", "parts": [{"text": question}]}]
    peer_calls = []
    for _round in range(4):
        body = {
            "system_instruction": {"parts": [{"text": asker_system("gemini", forced)}]},
            "contents": contents,
            "tools": gemini_tool(colleague_ids),
            "tool_config": {"function_calling_config": {"mode": "AUTO"}},
        }
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            f"{GEMINI_BASE}/v1beta/models/{model}:generateContent",
            data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        add_surrogate_to_request(req, "custom.gemini", allowed_hosts=GEMINI_HOSTS)
        with urllib.request.build_opener(ais_ask.NoRedirect()).open(req, timeout=120) as resp:
            result = read_json_response(resp)
        candidates = result.get("candidates", [])
        if not candidates:
            return {"asker": "gemini", "model": model, "peer_calls": peer_calls,
                    "answer": None, "raw_error": result}
        content = candidates[0].get("content", {})
        parts = content.get("parts", [])
        calls = [p["functionCall"] for p in parts if "functionCall" in p]
        if not calls:
            return {"asker": "gemini", "model": model, "peer_calls": peer_calls,
                    "answer": "".join(p.get("text", "") for p in parts).strip()}
        contents.append({"role": "model", "parts": parts})
        response_parts = []
        for call in calls:
            args = call.get("args", {}) or {}
            colleague = args.get("colleague", forced or "")
            sub_q = args.get("question", question)
            if colleague not in PROVIDERS or colleague == "gemini":
                tool_result = {"error": "その相手には聞けません"}
            else:
                tool_result_str, entry = call_colleague("gemini", colleague, sub_q)
                peer_calls.append(entry)
                tool_result = json.loads(tool_result_str)
            response_parts.append({"functionResponse": {
                "name": call.get("name", "ask_colleague"),
                "response": tool_result}})
        contents.append({"role": "user", "parts": response_parts})
    return {"asker": "gemini", "model": model, "peer_calls": peer_calls,
            "answer": None, "raw_error": "tool loop did not finish"}


# ---------------------------------------------------------------- entry point

def run(provider, question, forced=None, model_override=None):
    if provider == "gemini":
        return run_gemini_asker(question, forced, model_override)
    return run_openai_asker(provider, question, forced, model_override)


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    provider, question = argv[1], argv[2]
    forced = None
    model = None
    if "--colleague" in argv:
        forced = argv[argv.index("--colleague") + 1]
    if "--model" in argv:
        model = argv[argv.index("--model") + 1]
    if provider not in PROVIDERS:
        print(json.dumps({"error": "unknown provider: " + provider}, ensure_ascii=False))
        return 2
    if forced is not None and (forced not in PROVIDERS or forced == provider):
        print(json.dumps({"error": "invalid colleague: " + str(forced)}, ensure_ascii=False))
        return 2
    try:
        out = run(provider, question, forced, model)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:500]
        out = {"asker": provider, "http_error": exc.code, "detail": detail}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
