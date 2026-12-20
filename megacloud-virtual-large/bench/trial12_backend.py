# -*- coding: utf-8 -*-
"""
12コア試行のバックエンド（bench 専用、2026-12-20）。

仮想大規模モデルの経路（コア）を12本に組むための試行部品。
既存の正本（virtual_large/）の振る舞いは変えない:

  - 新しい経路キーは、このモジュールを読み込んだプロセスの
    中だけで routes.ROUTES へ実行時登録する（ファイルは
    書き換えない。本番の既定 DEFAULT_ROUTES も変えない）。
  - 既存6経路は routes.default_backend へそのまま委譲する。
  - 新 API 経路（nvidia／gemini-alt／groq-alt／openrouter-alt）は
    コネクタのヘルパー CLI を直接呼び、答える前に世界カプセル
    から材料を引いて添える（第1段の標準化と同じ形）。
  - capsule（しおり）と akari（あかり）は、それぞれの CLI を
    呼ぶ独立パイプライン。

バックエンドの署名は routes.default_backend と同じ:
  backend(route_key, messages) -> (本文, モデル名, 出典の列)
  失敗時は routes.RateLimited / routes.ProviderError を送る。
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from virtual_large import capsule_source  # noqa: E402
from virtual_large import routes as _routes  # noqa: E402

HOME = os.path.expanduser("~")
CONNECTORS = os.path.join(HOME, "workspace", "custom-connectors")
NVIDIA_HELPER = os.path.join(CONNECTORS, "custom.nvidia", "bin",
                             "nvidia_api.py")
GROQ_HELPER = os.path.join(CONNECTORS, "custom.groq", "bin",
                           "groq_api.py")
OPENROUTER_HELPER = os.path.join(CONNECTORS, "custom.openrouter",
                                 "bin", "openrouter_api.py")
CAPSULE_ASK = os.path.join(HOME, "workspace", "capsule-ai", "ask.py")
AKARI_CLI = os.path.join(HOME, "workspace", "ais-agent", "agent_cli.py")

API_TIMEOUT = 150       # ヘルパー呼び出しの上限（秒）
PIPELINE_TIMEOUT = 280  # しおり／あかりの上限（秒）

# 試行で足す経路の登録内容（ROUTES へ実行時だけ足す）。
TRIAL_ROUTE_SPECS = {
    "nvidia": {
        "name": "NVIDIA NIM（無料API）", "kind": "api",
        "grounded": False,
    },
    "groq-qwen": {
        "name": "Groq Qwen3.8 27B（無料API・別モデル）", "kind": "api",
        "grounded": False,
    },
    "groq-alt": {
        "name": "Groq gpt-oss-120b（無料API・別モデル）",
        "kind": "api", "grounded": False,
    },
    "openrouter-alt": {
        "name": "OpenRouter GLM-5.3 free（無料API・別モデル）",
        "kind": "api", "grounded": False,
    },
    "capsule": {
        "name": "しおり（世界カプセル出典特化）", "kind": "local",
        "grounded": True,
    },
    "akari": {
        "name": "あかり（手元モデル＋出典引き＋数値の守り）",
        "kind": "local", "grounded": True,
    },
}

# 12コアの並び（前半6本が既存経路、後半6本が試行の追加経路）。
TRIAL12_ROUTES = ["gemini", "groq", "openrouter", "cloudflare",
                  "local", "local-grounded",
                  "nvidia", "groq-alt", "groq-qwen", "openrouter-alt",
                  "capsule", "akari"]

# 新 API 経路のヘルパーとモデル。
_API_ROUTES = {
    "nvidia": (NVIDIA_HELPER, "chat",
               "nvidia/nemotron-3.5-lightning-30b-a3b"),
    "groq-alt": (GROQ_HELPER, "chat", "openai/gpt-oss-120b"),
    "groq-qwen": (GROQ_HELPER, "chat", "qwen/qwen3.8-27b"),
    "openrouter-alt": (OPENROUTER_HELPER, "chat", "z-ai/glm-5.3:free"),
}


def register_trial_routes():
    """試行経路を routes.ROUTES へ実行時登録する（冪等）。"""
    for key, spec in TRIAL_ROUTE_SPECS.items():
        _routes.ROUTES.setdefault(key, dict(spec))
    return list(TRIAL12_ROUTES)


def _question_of(messages):
    for m in reversed(messages):
        if m.get("role") == "user":
            return str(m.get("content", ""))
    return ""


def _prompt_of(messages):
    """messages をヘルパー向けの1本の文字列へつなぐ。"""
    parts = []
    for m in messages:
        content = str(m.get("content", "")).strip()
        if content:
            parts.append(content)
    return "\n\n".join(parts)


def _run_json(argv, timeout):
    """サブプロセスを走らせ、標準出力の JSON を読む。"""
    try:
        r = subprocess.run(argv, capture_output=True, text=True,
                           timeout=timeout)
    except subprocess.TimeoutExpired:
        raise _routes.ProviderError("時間切れ（%d秒）" % timeout)
    except Exception as e:
        raise _routes.ProviderError("起動失敗: %s" % e)
    out = (r.stdout or "").strip()
    err = (r.stderr or "").strip()
    if r.returncode != 0:
        blob = (err or out)
        if "429" in blob or "RateLimited" in blob or "rate" in blob.lower():
            raise _routes.RateLimited(blob[:200])
        raise _routes.ProviderError(
            "rc=%d: %s" % (r.returncode, blob[:200]))
    try:
        return json.loads(out)
    except Exception:
        # 先頭が JSON でない行（注意書き等）が混ざる場合に備え、
        # 最初の波括弧から読み直す。
        idx = out.find("{")
        if idx >= 0:
            try:
                return json.loads(out[idx:])
            except Exception:
                pass
        raise _routes.ProviderError("JSONでない応答: %s" % out[:160])


def _openai_text(data):
    """OpenAI 形式の応答から本文を取り出す。"""
    try:
        msg = data["choices"][0]["message"]
    except Exception:
        raise _routes.ProviderError(
            "応答の形が想定と違う: %s" % json.dumps(data)[:160])
    text = (msg.get("content") or "").strip()
    if not text:
        # 推論専用で本文が空の場合は推論文の末尾を使う（保険）。
        text = (msg.get("reasoning_content") or "").strip()[-800:]
    if not text:
        raise _routes.ProviderError("空の応答")
    return text


def _gemini_text(data):
    """Gemini 形式の応答から本文を取り出す。"""
    try:
        parts = data["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts).strip()
    except Exception:
        raise _routes.ProviderError(
            "応答の形が想定と違う: %s" % json.dumps(data)[:160])
    if not text:
        raise _routes.ProviderError("空の応答")
    return text


def _api_route(route_key, messages):
    """新 API 経路: カプセル材料を添えてヘルパーを呼ぶ。"""
    helper, cmd, model = _API_ROUTES[route_key]
    grounded_messages, sources = capsule_source.fetch_for_messages(
        messages)
    prompt = _prompt_of(grounded_messages)
    data = _run_json([sys.executable, helper, cmd, model, prompt],
                     API_TIMEOUT)
    text = _openai_text(data)
    return text, model, sources


def _capsule_route(messages):
    """しおり（世界カプセル出典特化）を呼ぶ。"""
    question = _question_of(messages)
    data = _run_json([sys.executable, CAPSULE_ASK, question],
                     PIPELINE_TIMEOUT)
    answer = (data.get("answer") or "").strip()
    if not answer:
        raise _routes.ProviderError("しおり: 答えが空でした")
    sources = []
    cap = data.get("capsule_result") or {}
    title = cap.get("title") or data.get("title") or ""
    if title:
        sources.append({"title": title,
                        "citation": cap.get("citation", ""),
                        "text": (cap.get("excerpt") or "")[:400]})
    return answer, "しおり（世界カプセルAI）", sources


def _akari_route(messages):
    """あかり（ais-agent）を呼ぶ。既定はオフライン基盤のみ。"""
    question = _question_of(messages)
    data = _run_json([sys.executable, AKARI_CLI, "--json", question],
                     PIPELINE_TIMEOUT)
    # agent_cli の出力は {"ok":..., "result": {...}} の入れ子。
    result = data.get("result") or data
    if not result.get("ok"):
        raise _routes.ProviderError(
            "あかり: %s" % str(result.get("error", ""))[:160])
    answer = (result.get("answer") or "").strip()
    if not answer:
        raise _routes.ProviderError(
            "あかり: 答えが空でした（outcome=%s）"
            % result.get("outcome", ""))
    sources = []
    kn = result.get("knowledge") or {}
    if kn.get("status") == "found" and kn.get("title"):
        sources.append({"title": kn.get("title", ""),
                        "citation": kn.get("citation", ""),
                        "text": (kn.get("excerpt") or "")[:400]})
    return answer, str(result.get("model") or "あかり"), sources


def trial_backend(route_key, messages):
    """12コア試行のバックエンド。"""
    if route_key in _API_ROUTES:
        return _api_route(route_key, messages)
    if route_key == "capsule":
        return _capsule_route(messages)
    if route_key == "akari":
        return _akari_route(messages)
    # 既存経路は正本の既定バックエンドへ委譲する。
    return _routes.default_backend(route_key, messages)


__all__ = ["TRIAL12_ROUTES", "TRIAL_ROUTE_SPECS", "register_trial_routes",
           "trial_backend"]
