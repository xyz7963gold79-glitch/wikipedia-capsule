#!/usr/bin/env python3
"""AIS API bridge for subcontractor models (Groq / OpenRouter / NVIDIA / Mistral / Cloudflare Workers AI).

Each provider's model is given one tool, `capsule_lookup`, which actually calls
the AIS API (GET /capsule/lookup?title=...) on the Z capsule (jawiki).
The model must answer from the tool result only, with the source shown.

Usage:
  ask.py <provider> "<question>" [--model <model-id>]

Providers: groq | openrouter | nvidia | mistral | cloudflare
Credentials come from the registered connectors via dynamic_credentials
surrogates; no key is read, printed or stored here.
Every real AIS API call is appended to ais_calls.log as proof.
"""
import json
import sys
import time
import urllib.error
import urllib.parse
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

AIS_BASE = "https://ais-api.xyz7963gold79.workers.dev"
HERE = __file__.rsplit("/", 1)[0]
LOG_PATH = HERE + "/ais_calls.log"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

import os as _os
CF_ACCOUNT = _os.environ.get("CLOUDFLARE_ACCOUNT_ID", "")

PROVIDERS = {
    "groq": {
        "connector": "custom.groq",
        "hosts": ["api.groq.com"],
        "url": "https://api.groq.com/openai/v1/chat/completions",
        "model": "openai/gpt-oss-120b",
    },
    "openrouter": {
        "connector": "custom.openrouter",
        "hosts": ["openrouter.ai"],
        "url": "https://openrouter.ai/api/v1/chat/completions",
        "model": "nvidia/nemotron-3.5-lightning:free",
    },
    "nvidia": {
        "connector": "custom.nvidia",
        "hosts": ["integrate.api.nvidia.com"],
        "url": "https://integrate.api.nvidia.com/v1/chat/completions",
        "model": "nvidia/nemotron-3.5-lightning-30b-a3b",
    },
    "mistral": {
        "connector": "custom.mistral",
        "hosts": ["api.mistral.ai"],
        "url": "https://api.mistral.ai/v1/chat/completions",
        "model": "mistral-small-latest",
    },
    "cloudflare": {
        "connector": "custom.cloudflare",
        "hosts": ["api.cloudflare.com"],
        # OpenAI-compatible Workers AI endpoint
        "url": "https://api.cloudflare.com/client/v4/accounts/" + CF_ACCOUNT + "/ai/v1/chat/completions",
        "model": "@cf/meta/llama-3.3-70b-instruct-fp8-fast",
    },
}

TOOL = {
    "type": "function",
    "function": {
        "name": "capsule_lookup",
        "description": ("Zカプセル日本語版（Wikipedia日本語版の知識の蔵）から、"
                        "記事タイトルで記事の冒頭を引きます。事実を答える前に必ずこの道具で調べてください。"),
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string",
                          "description": "調べたい記事のタイトル（例：地球、富士山）"},
            },
            "required": ["title"],
        },
    },
}

SYSTEM = ("あなたはAISの知識の蔵につながる案内役です。事実に関する質問には、必ず capsule_lookup 道具で"
          "Zカプセル日本語版を引いてから、その結果だけを根拠に日本語で答えてください。"
          "引けた場合は出典（Zカプセル日本語版、記事タイトル、DOI）を文末に示してください。"
          "引けなかった場合は「分からない」と答えてください。道具の結果にない事を創作しないでください。")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused")


def http_json(url, connector=None, hosts=None, body=None, timeout=120):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if data else "GET")
    req.add_header("User-Agent", UA)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if connector:
        add_surrogate_to_request(req, connector, allowed_hosts=hosts)
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=timeout) as resp:
        return read_json_response(resp)


def ais_lookup(title):
    """Actually call the AIS API. Returns the tool-result string for the model."""
    url = AIS_BASE + "/capsule/lookup?title=" + urllib.parse.quote(title)
    try:
        result = http_json(url, timeout=60)
    except Exception as exc:  # network etc.
        result = {"status": "error", "error": str(exc)}
    entry = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
             "title": title,
             "status": result.get("status")}
    with open(LOG_PATH, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    if result.get("status") == "found":
        src = result.get("source", {})
        return json.dumps({
            "status": "found",
            "source": "Zカプセル日本語版（jawiki）",
            "article_title": src.get("article_title", title),
            "doi": src.get("doi"),
            "excerpt": result.get("excerpt", "")[:800],
        }, ensure_ascii=False)
    return json.dumps({"status": result.get("status", "not_found"),
                       "note": "記事は引けませんでした"}, ensure_ascii=False)


def run(provider, question, model_override=None):
    cfg = PROVIDERS[provider]
    model = model_override or cfg["model"]
    if not model:
        raise RuntimeError("model not set for provider " + provider)
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": question}]
    calls = []
    for _round in range(5):
        body = {"model": model, "messages": messages,
                "tools": [TOOL], "tool_choice": "auto",
                "temperature": 0.2, "max_tokens": 1200}
        result = http_json(cfg["url"], cfg["connector"], cfg["hosts"], body)
        choices = result.get("choices") or []
        if not choices:
            return {"provider": provider, "model": model, "ais_calls": calls,
                    "answer": None, "raw_error": result}
        msg = choices[0].get("message", {})
        tool_calls = msg.get("tool_calls") or []
        if not tool_calls:
            return {"provider": provider, "model": model, "ais_calls": calls,
                    "answer": msg.get("content")}
        messages.append({"role": "assistant", "content": msg.get("content") or "",
                         "tool_calls": tool_calls})
        for tc in tool_calls:
            fn = tc.get("function", {})
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            title = args.get("title", "")
            tool_result = ais_lookup(title)
            calls.append({"title": title,
                          "status": json.loads(tool_result).get("status")})
            messages.append({"role": "tool", "tool_call_id": tc.get("id"),
                             "name": fn.get("name", "capsule_lookup"),
                             "content": tool_result})
    return {"provider": provider, "model": model, "ais_calls": calls,
            "answer": None, "raw_error": "tool loop did not finish"}


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    provider, question = argv[1], argv[2]
    model = None
    if "--model" in argv:
        model = argv[argv.index("--model") + 1]
    try:
        out = run(provider, question, model)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:500]
        out = {"provider": provider, "http_error": exc.code, "detail": detail}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
