#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""サンクチュアリAI ― ニューハイパー・マルチモーダル共有LLM 統括プログラム

正式名「サンクチュアリAI」は代表・岡崎幸雄の決定（2026-12-15 21:26）。
構成の指示（同日21:14）：「Claudeと組み合わせて、LLM、ニューハイパー・
マルチモーダル共有LLMを構成して下さい。」あわせて同日21:26の決定で
(1) AISの各ツールを利用する事、(2) マルチプルなモデル（複数モデル構成）
にする事が定められた。同日21:26の代表の言葉「あなたも、実装して、
進化して下さい」を受け、軍師Claudeの層は、規則・統合手順・点検の観点を
このプログラムの中の実物（CLAUDE_RULESET と review 関数）として実装し、
呼び出し記録と点検記録から規則を見直す進化の仕組み（--evolve-report）を
備える。

このプログラムは、AISで利用できる複数のAIモデル（各社の無料API）と
専門AI（しおり＝世界カプセルAI／ハルカ＝教育AI）と、AISの道具群
（係シリーズ等）を、1つの共有LLM「サンクチュアリAI」として束ねる
統括プログラムです。

統括の正直な形：
  - 軍師Claude本人を外部APIとして呼び出す接続は、この仕組みには無い。
  - Claudeの統括は (1) このプログラムに実装された規則・手順・点検
    （CLAUDE_RULESET。Claudeが定め、版として管理し、Claudeが点検して
    改訂する）と、(2) 実行時にその手順どおりにプール内モデルが束ね役を
    担う形で働く。
  - 実行時の統合（束ね）はプール内モデル（既定はGemini）が行い、その旨は
    応答JSONの synthesis_by に明記する。Claude本人が実行時に答えたとは
    言わない。

振り分け（ルーティング、規則ベース・理由を応答に明記）：
  - tool      : AISの道具で出来る仕事 → 該当する係を --json で呼ぶ。
                期限係（期限）／予算係（予算）／段取り係（段取り）／
                記憶係（記憶）／要約係（チェックポイント）／世界辞書
                （対訳）／クウタル・メガクラウド（保管の一覧）。
  - knowledge : 知識・事実の質問 → しおり（capsule-ai/ask.py）へ。
  - education : 学び・教科の質問 → ハルカ（capsule-ai/haruka.py）へ。
  - chat      : 一般の対話・文章仕事 → プールの単独モデル。
  - ensemble  : 複数モデルに並行で聞き、統合役が束ねる。

使い方：
  python3 shared_llm.py "質問" [--mode auto|tool|knowledge|education|chat|ensemble]
                              [--tool deadline|budget|dandori|kioku|summary|dict|megacloud]
                              [--provider gemini|groq|openrouter|nvidia|cloudflare]
                              [--level ハルカの段階] [--json]
  python3 shared_llm.py --status [--json]
  python3 shared_llm.py --evolve-report [--json]

出力： 既定は人間向けの整形表示。--json では AIS標準の包み
  成功 {"ok": true, "result": {...}} ／ 失敗 {"ok": false, "error": {...}}
終了コード： 0=成功 / 2=無料枠の制限（429） / 4=失敗
鍵： 各社の接続ヘルパー（custom-connectors）が渡す。このファイルには書かない。
記録： 呼び出し記録を shared_llm_log.jsonl へ、点検記録を
  sanctuary_review.jsonl へ残す（進化の仕組みの材料）。
"""
import argparse
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

HOME = os.path.expanduser("~")
WS = os.path.join(HOME, "workspace")
LAST_MODEL = {}  # 実際に使われたモデル（予備への切り替えを正直に残すため）
HERE = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(HERE, "shared_llm_log.jsonl")
REVIEW_PATH = os.path.join(HERE, "sanctuary_review.jsonl")
CONNECTORS = os.path.join(WS, "custom-connectors")
CAPSULE_AI = os.path.join(WS, "capsule-ai")
AIS_API = "https://ais-api.xyz7963gold79.workers.dev"

NAME = "サンクチュアリAI"
SUBTITLE = "ニューハイパー・マルチモーダル共有LLM"
VERSION = "0.2.0"

# ---------------------------------------------------------------------------
# 軍師Claudeの層（実装された部分）
# Claudeが定める振り分け規則・統合の手順・点検の観点を、規則と手順の実物
# としてこのプログラムに組み込んだもの。実行時はこの規則どおりに動き、
# 結果は review() の点検を通る。規則の改訂はClaudeが行い、版と変更履歴で
# 管理する（進化の仕組み：第E節相当。--evolve-report が材料を集計する）。
# ---------------------------------------------------------------------------
CLAUDE_RULESET = {
    "version": "1.0",
    "set_by": "軍師Claude（設計・指示・点検の層）",
    "note": "Claude本体を実行時にAPIで呼ぶ接続は無い。Claudeの統括は、この規則・手順・点検として実装され、Claudeが記録を点検して改訂する形で働く。",
    "routing_rules": [
        {"id": "R1", "route": "tool", "desc": "道具の合図の言葉（期限・予算・段取り・記憶・チェックポイント・対訳・保管）を含む問いは、該当するAISの係へ振り分ける"},
        {"id": "R2", "route": "education", "desc": "学びの言葉を含む問いは教育AIハルカへ振り分ける"},
        {"id": "R3", "route": "knowledge", "desc": "知識の問いの形を含む問いは世界カプセルAIしおりへ振り分ける"},
        {"id": "R4", "route": "chat", "desc": "上記に当たらない一般の対話はモデルプールの単独モデルへ振り分ける"},
        {"id": "R5", "route": "ensemble", "desc": "明示指定の場合は複数モデルへ並行に聞き、統合手順で束ねる"},
        {"id": "R6", "route": "all", "desc": "振り分けの理由は必ず応答と記録に残す。実際に使ったモデル名も残す"},
    ],
    "synthesis_procedure": [
        "各モデルの答えを、モデル名と実際に使われたモデルを明記して集める",
        "統合役は (1) 一致点 (2) 相違点 (3) 束ねた結論 の3つに分けて書く",
        "元の答えに無い事実を足さない",
        "統合役は自分をClaudeや軍師と名乗らない。実施者は synthesis_by に明記する",
        "一部のモデルが制限・失敗の場合は、その一員だけを落として残りで続ける",
    ],
    "review_points": [
        "経路と振り分け理由が記録されている事",
        "知識・教育の経路では出典が示されている事",
        "対話・束ねの経路では実際に使ったモデルが記録されている事",
        "統合の実施者（synthesis_by）が正直に明記され、Claude本人の実行と偽っていない事",
        "道具の経路では、道具名と道具の返答が記録されている事",
    ],
}
RULES_CHANGELOG = [
    {"version": "1.0", "date": "2026-12-15", "by": "軍師Claude",
     "change": "規則・統合手順・点検の観点を CLAUDE_RULESET として実装。道具への振り分け（R1）を新設し、点検 review() と進化レポート --evolve-report を備えた（サンクチュアリAI 版0.2.0）"},
]

# 2026-12-15 に各社の models 読み取りで現行確認したモデル
PROVIDERS = {
    "gemini": {
        "helper": os.path.join(CONNECTORS, "custom.gemini", "bin", "gemini_api.py"),
        "cmd": "generate",
        "model": "gemini-3.5-flash-lite",
        "kind": "text",
        "note": "文章生成の主力。多言語・長文整理向き。画像生成・音声合成モデルも同社に在る（未接続）",
    },
    "groq": {
        "helper": os.path.join(CONNECTORS, "custom.groq", "bin", "groq_api.py"),
        "cmd": "chat",
        "model": "openai/gpt-oss-20b",
        "kind": "text",
        "note": "高速な推論。音声文字起こし（whisper）も同社に在るが、接続ヘルパーは未対応",
    },
    "openrouter": {
        "helper": os.path.join(CONNECTORS, "custom.openrouter", "bin", "openrouter_api.py"),
        "cmd": "chat",
        "status_cmd": "key",
        "model": "google/gemma-4-26b-a4b-it:free",
        "fallback_models": ["nvidia/nemotron-3.5-lightning:free"],
        "kind": "text",
        "note": "無料モデルの寄り合い。アカウント全体で1日50回まで",
    },
    "nvidia": {
        "helper": os.path.join(CONNECTORS, "custom.nvidia", "bin", "nvidia_api.py"),
        "cmd": "chat",
        "model": "nvidia/nemotron-3.5-lightning-30b-a3b",
        "kind": "text",
        "note": "高速な文章モデル（コネクタ文書で実証済み）。画像対応モデルも目録に在るが接続ヘルパーは文章のみのため画像入力は未接続",
    },
    "cloudflare": {
        "helper": None,  # cf.call 経由（下の call_cloudflare）
        "cmd": None,
        "model": "@cf/meta/llama-4-scout-17b-16e-instruct",
        "kind": "text",
        "note": "Workers AI。ブルーウィング8のハルカ受け口でも使用中",
    },
}

# ---------------------------------------------------------------------------
# AISの道具（係シリーズ等）。--json の受け口で実際に呼べる物だけを登録する。
# 呼び出しは読み取り系に限る（登録・変更系は振り分けの対象外）。
# ---------------------------------------------------------------------------
TOOLS = {
    "deadline": {
        "name": "期限係", "dir": os.path.join(WS, "deadline-tool"),
        "desc": "期限が近い順の一覧（due）",
        "words": ["期限", "締切", "締め切り", "いつまで", "期限切れ"],
    },
    "budget": {
        "name": "予算係", "dir": os.path.join(WS, "budget-tool"),
        "desc": "予算の現況（残り・使用率）",
        "words": ["予算", "使用率"],
    },
    "dandori": {
        "name": "段取り係", "dir": os.path.join(WS, "dandori-tool"),
        "desc": "段取り（タスク）の現況集計",
        "words": ["段取り", "タスクの状況", "作業の進み具合", "進捗"],
    },
    "kioku": {
        "name": "記憶係", "dir": os.path.join(WS, "kioku-tool"),
        "desc": "出典つきの記憶を引く（recall）",
        "words": ["思い出して", "記憶では", "記憶係", "以前に決めた"],
    },
    "summary": {
        "name": "要約係", "dir": os.path.join(WS, "summary-tool"),
        "desc": "最新のチェックポイント（作業の要約）",
        "words": ["チェックポイント", "前回の作業", "どこまで進んだ"],
    },
    "dict": {
        "name": "世界辞書", "dir": os.path.join(WS, "your_files", "世界辞書-2026-12-15"),
        "desc": "記事名の対訳（日本語⇔英語、9言語分の辞書を収録済み）",
        "words": ["を英語で", "の英語名", "を日本語で", "の日本語名"],
    },
    "megacloud": {
        "name": "クウタル・メガクラウド", "dir": os.path.join(WS, "kuutaru-megacloud"),
        "desc": "保管済みの一覧（list、出典つき格納の台帳）",
        "words": ["メガクラウド", "格納済み", "保管済み", "保管されている"],
    },
}
# --json の受け口が無い、または振り分けの対象にしない道具（正直な線引き）
TOOLS_NOT_CONNECTED = [
    "顧客台帳（customer.py）: --json の受け口が無いため未接続",
    "受付係（reception.py）: --json の受け口が無いため未接続",
    "復旧係（recovery.py）: 作業状態の復旧専用の道具であり、問い合わせの振り分け対象外",
    "道具の登録・変更系の操作（期限の登録、予算の使用記録など）: 振り分けでは読み取りのみを扱う",
]

EDUCATION_WORDS = [
    "算数", "数学", "理科", "国語", "社会科", "英語の勉強", "漢字", "勉強",
    "宿題", "学年", "教科", "授業", "テスト勉強", "練習問題", "家庭教師",
    "小学生", "中学生", "高校生", "大学院", "専門学校", "保育園", "幼稚園",
]
KNOWLEDGE_PATTERNS = ["とは", "について教えて", "の歴史", "の意味", "は誰",
                      "はいつ", "はどこ", "の仕組み", "の人口", "の首都"]


class RateLimited(Exception):
    pass


class ProviderError(Exception):
    pass


def _log(entry):
    entry["at"] = datetime.now(timezone.utc).isoformat()
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass  # 記録の失敗で答えを止めない


def _review_log(entry):
    entry["at"] = datetime.now(timezone.utc).isoformat()
    try:
        with open(REVIEW_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _run_helper(provider_key, prompt, timeout=120):
    spec = PROVIDERS[provider_key]
    models = [spec["model"]] + spec.get("fallback_models", [])
    last_rate = None
    for model in models:
        r = subprocess.run(
            [sys.executable, spec["helper"], spec["cmd"], model, prompt],
            capture_output=True, text=True, timeout=timeout)
        out = (r.stdout or "") + (r.stderr or "")
        low = out.lower()
        if "429" in out or ("rate" in low and "limit" in low):
            last_rate = RateLimited(f"{provider_key}/{model}: {out[:300]}")
            continue  # 無料プールが混んでいる場合は予備モデルへ切り替える
        if r.returncode != 0:
            raise ProviderError(f"{provider_key} rc={r.returncode}: {out[:300]}")
        try:
            data = json.loads(r.stdout)
            LAST_MODEL[provider_key] = model
            return data
        except Exception:
            raise ProviderError(f"{provider_key}: JSONでない応答: {r.stdout[:200]}")
    raise last_rate


def _text_of(provider_key, data):
    if provider_key == "gemini":
        try:
            parts = data["candidates"][0]["content"]["parts"]
            return "".join(p.get("text", "") for p in parts).strip()
        except Exception:
            raise ProviderError(f"gemini: 応答の形が想定と違う: {json.dumps(data)[:200]}")
    try:
        return (data["choices"][0]["message"]["content"] or "").strip()
    except Exception:
        raise ProviderError(f"{provider_key}: 応答の形が想定と違う: {json.dumps(data)[:200]}")


def call_cloudflare(prompt, timeout=120):
    sys.path.insert(0, os.path.join(CONNECTORS, "custom.cloudflare", "bin"))
    import cf  # custom.cloudflare のヘルパー（call を提供）
    account = "5c74d8ec6e4a269bced37b82fdf6ac8a"  # コネクタ文書に記載の情報
    model = PROVIDERS["cloudflare"]["model"]
    res = cf.call("POST", f"/accounts/{account}/ai/run/{model}",
                  body={"messages": [{"role": "user", "content": prompt}],
                        "max_tokens": 1024})
    data = res[1] if isinstance(res, tuple) else res
    if isinstance(data, dict):
        result = data.get("result") or data
        if isinstance(result, dict) and result.get("response"):
            LAST_MODEL["cloudflare"] = model
            return str(result["response"]).strip()
    raise ProviderError(f"cloudflare: 応答の形が想定と違う: {str(data)[:200]}")


def call_provider(provider_key, prompt):
    if provider_key == "cloudflare":
        return call_cloudflare(prompt)
    return _text_of(provider_key, _run_helper(provider_key, prompt))


# ---------------------------------------------------------------------------
# 振り分け（CLAUDE_RULESET の routing_rules の実装）
# ---------------------------------------------------------------------------
def pick_tool(question):
    """道具の合図から道具を選ぶ。戻り値: (道具キー, きっかけの言葉) または None"""
    for key, spec in TOOLS.items():
        for w in spec["words"]:
            if w in question:
                return key, w
    return None


def route(question, mode, tool_arg=None):
    """振り分け。戻り値: (経路, 理由, 道具キーまたはNone)"""
    if mode == "tool":
        if tool_arg:
            return "tool", "利用者が --mode tool と --tool で指定", tool_arg
        picked = pick_tool(question)
        if picked:
            return "tool", f"利用者が --mode tool を指定し、合図「{picked[1]}」から{TOOLS[picked[0]]['name']}を選定", picked[0]
        return "tool", "利用者が --mode tool を指定（道具は定まらず）", None
    if mode != "auto":
        return mode, "利用者が --mode で指定", None
    picked = pick_tool(question)
    if picked:
        return "tool", f"規則R1：道具の合図「{picked[1]}」を含むため{TOOLS[picked[0]]['name']}へ", picked[0]
    for w in EDUCATION_WORDS:
        if w in question:
            return "education", f"規則R2：学びの言葉「{w}」を含むため教育AIハルカへ", None
    for p in KNOWLEDGE_PATTERNS:
        if p in question:
            return "knowledge", f"規則R3：知識の問い「{p}」を含むため世界カプセルAIしおりへ", None
    return "chat", "規則R4：一般の対話としてプールの単独モデルへ", None


def _run_tool_cmd(argv, cwd, timeout=120):
    r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, cwd=cwd)
    out = (r.stdout or "").strip()
    try:
        return json.loads(out)
    except Exception:
        raise ProviderError(f"道具の応答がJSONでない rc={r.returncode}: {(out + (r.stderr or ''))[:300]}")


def do_tool(tool_key, question):
    spec = TOOLS[tool_key]
    d = spec["dir"]
    if tool_key == "deadline":
        data = _run_tool_cmd([sys.executable, os.path.join(d, "deadline.py"), "due", "--json"], d)
    elif tool_key == "budget":
        data = _run_tool_cmd([sys.executable, os.path.join(d, "budget.py"), "status", "--json"], d)
    elif tool_key == "dandori":
        data = _run_tool_cmd([sys.executable, os.path.join(d, "dandori.py"), "status", "--json"], d)
    elif tool_key == "kioku":
        q = question
        for w in spec["words"]:
            q = q.replace(w, "")
        q = q.strip(" 　についてのはをにへと、。？?") or question
        data = _run_tool_cmd([sys.executable, os.path.join(d, "kioku.py"),
                              "recall", "--query", q, "--limit", "5", "--json"], d)
    elif tool_key == "summary":
        data = _run_tool_cmd([sys.executable, os.path.join(d, "summary.py"), "latest", "--json"], d)
    elif tool_key == "dict":
        script = os.path.join(d, "tools", "world_dict.py")
        m = re.search(r"「?(.+?)」?(?:を英語で|の英語名)", question)
        if m:
            data = _run_tool_cmd([sys.executable, script, "to-en", "ja", m.group(1), "--json"], d)
        else:
            m = re.search(r"「?(.+?)」?(?:を日本語で|の日本語名)", question)
            if not m:
                raise ProviderError("世界辞書：対訳したい記事名が読み取れませんでした")
            data = _run_tool_cmd([sys.executable, script, "to-lang", "ja", m.group(1), "--json"], d)
    elif tool_key == "megacloud":
        base = os.path.join(WS, "kuutaru-megacloud-data")
        data = _run_tool_cmd([sys.executable, "-m", "kuutaru_megacloud",
                              "--base", base, "list"], d)
        if isinstance(data, list):
            data = {"ok": True, "result": {"stored": data}}
    else:
        raise ProviderError(f"未知の道具: {tool_key}")
    return {"tool": spec["name"], "tool_key": tool_key, "detail": data}


def run_specialist(script, question, extra_args=None, timeout=600):
    cmd = [sys.executable, os.path.join(CAPSULE_AI, script), question]
    if extra_args:
        cmd += extra_args
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    out = r.stdout or ""
    try:
        return json.loads(out), r.returncode
    except Exception:
        raise ProviderError(f"{script}: JSONでない応答 rc={r.returncode}: {out[:300]}")


def do_knowledge(question):
    res, rc = run_specialist("ask.py", question)
    if rc == 2:
        raise RateLimited("しおりの土台モデルが無料枠の制限（429）")
    return {"specialist": "しおり（世界カプセルAI）", "detail": res}


def do_education(question, level):
    extra = ["--level", level] if level else None
    res, rc = run_specialist("haruka.py", question, extra)
    if rc == 2:
        raise RateLimited("ハルカの土台モデルが無料枠の制限（429）")
    return {"specialist": "ハルカ（教育AI）", "detail": res}


def do_chat(question, provider_key):
    text = call_provider(provider_key, question)
    return {"provider": provider_key,
            "model": LAST_MODEL.get(provider_key, PROVIDERS[provider_key]["model"]),
            "answer": text}


def do_ensemble(question):
    members = ["gemini", "groq", "openrouter"]
    answers, errors = {}, {}

    def one(key):
        try:
            answers[key] = call_provider(key, question)
        except RateLimited:
            errors[key] = "rate_limited"
        except Exception as e:
            errors[key] = f"error: {e}"

    with ThreadPoolExecutor(max_workers=3) as ex:
        list(ex.map(one, members))
    if not answers:
        if errors and all(v == "rate_limited" for v in errors.values()):
            raise RateLimited("全モデルが無料枠の制限（429）")
        raise ProviderError(f"全モデルが失敗: {errors}")
    joined = "\n\n".join(
        f"【{k}（{LAST_MODEL.get(k, PROVIDERS[k]['model'])}）の答え】\n{v}"
        for k, v in answers.items())
    steps = "\n".join(f"{i+1}. {s}" for i, s in enumerate(CLAUDE_RULESET["synthesis_procedure"]))
    synth_prompt = (
        "次は、同じ質問に対する複数のAIモデルの答えです。軍師Claudeが定めた"
        "次の統合手順に厳密に従って、日本語で簡潔にまとめてください。\n"
        f"{steps}\n\n"
        f"質問: {question}\n\n{joined}")
    synthesis, synthesis_by = None, None
    try:
        synthesis = call_provider("gemini", synth_prompt)
        synthesis_by = "gemini（プール内モデル。Claudeの定めた統合手順による）"
    except Exception as e:
        synthesis = None
        synthesis_by = f"統合に失敗したため各答えをそのまま返します: {e}"
    return {"members": members, "answers": answers, "errors": errors,
            "synthesis": synthesis, "synthesis_by": synthesis_by,
            "procedure": "CLAUDE_RULESET.synthesis_procedure（版 "
                           + CLAUDE_RULESET["version"] + "）"}


# ---------------------------------------------------------------------------
# 点検（CLAUDE_RULESET の review_points の実装）
# 応答が規則どおりかを機械的に点検し、結果を応答と点検記録に残す。
# これはClaudeの点検の観点をプログラム化したもので、最終の点検は
# Claude自身が記録を読んで行う（進化の仕組み）。
# ---------------------------------------------------------------------------
def review(base):
    route_name = base.get("route", "")
    result = base.get("result") or {}
    blob = json.dumps(result, ensure_ascii=False)
    points = []

    ok = bool(base.get("route") and base.get("route_reason"))
    points.append({"point": "経路と振り分け理由が記録されている事",
                   "ok": ok, "note": base.get("route_reason", "")})

    if route_name in ("knowledge", "education"):
        has_source = ("出典" in blob) or ("source" in blob)
        points.append({"point": "知識・教育の経路では出典が示されている事",
                       "ok": has_source,
                       "note": "出典の記載を確認" if has_source else "出典らしき記載が見当たらない"})
    if route_name in ("chat", "ensemble"):
        has_model = bool(result.get("model")) or bool(result.get("answers"))
        points.append({"point": "対話・束ねの経路では実際に使ったモデルが記録されている事",
                       "ok": has_model,
                       "note": str(result.get("model") or list((result.get("answers") or {}).keys()))})
    if route_name == "ensemble":
        sb = str(result.get("synthesis_by") or "")
        honest = ("プール内モデル" in sb) or ("統合に失敗" in sb)
        points.append({"point": "統合の実施者が正直に明記されている事",
                       "ok": honest, "note": sb[:120]})
    if route_name == "tool":
        has_tool = bool(result.get("tool")) and result.get("detail") is not None
        points.append({"point": "道具の経路では道具名と道具の返答が記録されている事",
                       "ok": has_tool, "note": str(result.get("tool", ""))})
    passed = all(p["ok"] for p in points)
    return {"ruleset_version": CLAUDE_RULESET["version"],
            "points": points, "passed": passed}


# ---------------------------------------------------------------------------
# 進化の仕組み：呼び出し記録と点検記録を集計し、規則見直しの材料を出す。
# 改訂そのものはClaudeが行い、CLAUDE_RULESET の版と RULES_CHANGELOG に残す。
# ---------------------------------------------------------------------------
def _read_jsonl(path):
    rows = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        rows.append(json.loads(line))
                    except Exception:
                        pass
    return rows


def evolve_report():
    calls = _read_jsonl(LOG_PATH)
    reviews = _read_jsonl(REVIEW_PATH)
    by_route, by_status = {}, {}
    for c in calls:
        by_route[c.get("route", "?")] = by_route.get(c.get("route", "?"), 0) + 1
        by_status[c.get("status", "?")] = by_status.get(c.get("status", "?"), 0) + 1
    fail_points = {}
    for r in reviews:
        for p in r.get("points", []):
            if not p.get("ok"):
                fail_points[p["point"]] = fail_points.get(p["point"], 0) + 1
    candidates = []
    for point, n in sorted(fail_points.items(), key=lambda x: -x[1]):
        candidates.append(f"点検で落ちた観点「{point}」が{n}件。該当する経路の規則・実装の見直し候補")
    errs = [c for c in calls if c.get("status") == "error"]
    if errs:
        candidates.append(f"失敗した呼び出しが{len(errs)}件。失敗の多い経路の規則見直し候補")
    rl = [c for c in calls if c.get("status") == "rate_limited_429"]
    if rl:
        candidates.append(f"無料枠の制限が{len(rl)}件。モデルの配分・予備への切替規則の見直し候補")
    if not candidates:
        candidates.append("現時点の記録では、規則見直しの候補は挙がっていません")
    return {
        "ruleset_version": CLAUDE_RULESET["version"],
        "changelog": RULES_CHANGELOG,
        "calls_total": len(calls),
        "calls_by_route": by_route,
        "calls_by_status": by_status,
        "reviews_total": len(reviews),
        "review_failed_points": fail_points,
        "revision_candidates": candidates,
        "flow": "呼び出し記録と点検記録を残す → この集計（--evolve-report）で見直し候補を出す → Claudeが点検して規則を改訂し、版と変更履歴に残す → 改訂後の規則で運用する",
    }


def status():
    providers = {}
    for key, spec in PROVIDERS.items():
        entry = {"model": spec["model"], "kind": spec["kind"], "note": spec["note"]}
        if spec["helper"]:
            try:
                r = subprocess.run([sys.executable, spec["helper"],
                                    spec.get("status_cmd", "models")],
                                   capture_output=True, text=True, timeout=60)
                entry["reachable"] = (r.returncode == 0)
            except Exception as e:
                entry["reachable"] = False
                entry["error"] = str(e)[:120]
        else:
            entry["reachable"] = "未確認（生成系のため status では呼ばない）"
        providers[key] = entry
    tools = {}
    for key, spec in TOOLS.items():
        tools[key] = {"name": spec["name"], "desc": spec["desc"],
                      "dir_exists": os.path.isdir(spec["dir"])}
    specialists = {
        "しおり": {"path": os.path.join(CAPSULE_AI, "ask.py"),
                  "exists": os.path.exists(os.path.join(CAPSULE_AI, "ask.py"))},
        "ハルカ": {"path": os.path.join(CAPSULE_AI, "haruka.py"),
                  "exists": os.path.exists(os.path.join(CAPSULE_AI, "haruka.py"))},
    }
    ais = {}
    try:
        r = subprocess.run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}",
                            "--max-time", "20", AIS_API + "/capsule"],
                           capture_output=True, text=True, timeout=30)
        ais = {"reachable": r.stdout.strip() == "200", "url": AIS_API}
    except Exception as e:
        ais = {"reachable": False, "url": AIS_API, "error": str(e)[:120]}
    return {
        "name": NAME,
        "subtitle": SUBTITLE,
        "version": VERSION,
        "orchestration": "軍師Claudeの層は CLAUDE_RULESET（規則・統合手順・点検）として実装され、実行時はその規則で動く。Claude本体の実行時API呼び出しは無い。実行時の統合はプール内モデルがClaudeの定めた手順で行う",
        "claude_ruleset": {"version": CLAUDE_RULESET["version"],
                           "rules": len(CLAUDE_RULESET["routing_rules"]),
                           "review_points": len(CLAUDE_RULESET["review_points"]),
                           "changelog": RULES_CHANGELOG},
        "providers": providers,
        "tools": tools,
        "tools_not_connected": TOOLS_NOT_CONNECTED,
        "specialists": specialists,
        "ais_api": ais,
        "evolution": "呼び出し記録 shared_llm_log.jsonl と点検記録 sanctuary_review.jsonl を残し、--evolve-report で規則見直しの候補を集計する",
        "not_connected": [
            "Claude本体の外部API呼び出し（接続その物が無い。統括は規則・手順・点検として実装された層と、Claude自身の点検で働く）",
            "Mistralの生成（課金設定が無く HTTP 402。無料のみの決めにより不採用）",
            "GitHub Models（このVMの出口でホストが塞がれ未検証）",
            "Hugging Faceの推論（未検証）",
            "画像の入力（NVIDIA等の画像対応モデルは在るが、接続ヘルパーが文章のみのため未接続）",
            "音声の入出力（Groqの文字起こし・Geminiの音声合成モデルは在るが、接続ヘルパー未対応のため未接続）",
        ],
    }


def main():
    ap = argparse.ArgumentParser(description=f"{NAME}（{SUBTITLE}）統括プログラム")
    ap.add_argument("question", nargs="?", help="質問")
    ap.add_argument("--mode", default="auto",
                    choices=["auto", "tool", "knowledge", "education", "chat", "ensemble"])
    ap.add_argument("--tool", default=None, choices=list(TOOLS.keys()),
                    help="--mode tool の時に使う道具")
    ap.add_argument("--provider", default="gemini", choices=list(PROVIDERS.keys()))
    ap.add_argument("--level", default=None, help="ハルカの段階（education時）")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--evolve-report", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    def emit(result, code=0):
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return code

    if args.status:
        result = status()
        if args.json:
            print(json.dumps({"ok": True, "result": result}, ensure_ascii=False, indent=2))
            return 0
        return emit(result)
    if args.evolve_report:
        result = evolve_report()
        if args.json:
            print(json.dumps({"ok": True, "result": result}, ensure_ascii=False, indent=2))
            return 0
        return emit(result)
    if not args.question:
        if args.json:
            print(json.dumps({"ok": False, "error": {
                "code": "no_question", "message": "質問が指定されていません",
                "next": "質問を引数で渡してください"}}, ensure_ascii=False, indent=2))
        else:
            print("質問が指定されていません")
        return 4

    route_name, reason, tool_key = route(args.question, args.mode, args.tool)
    base = {"system": NAME, "question": args.question,
            "route": route_name, "route_reason": reason}
    try:
        if route_name == "tool":
            if not tool_key:
                raise ProviderError("道具が定まりませんでした。--tool で道具を指定してください")
            base["result"] = do_tool(tool_key, args.question)
        elif route_name == "knowledge":
            base["result"] = do_knowledge(args.question)
        elif route_name == "education":
            base["result"] = do_education(args.question, args.level)
        elif route_name == "ensemble":
            base["result"] = do_ensemble(args.question)
        else:
            base["result"] = do_chat(args.question, args.provider)
    except RateLimited as e:
        _log({"question_head": args.question[:40], "route": route_name,
              "status": "rate_limited_429"})
        if args.json:
            print(json.dumps({"ok": False, "error": {
                "code": "rate_limited", "message": str(e),
                "next": "無料枠の回復を待つか、別モデルへ切り替えてください"}},
                ensure_ascii=False, indent=2))
        else:
            print(f"無料枠の制限のため打ち切り: {e}")
        return 2
    except Exception as e:
        _log({"question_head": args.question[:40], "route": route_name,
              "status": "error", "error": str(e)[:200]})
        if args.json:
            print(json.dumps({"ok": False, "error": {
                "code": "provider_error", "message": str(e)[:300],
                "next": "接続とモデルの現行を確認してください"}},
                ensure_ascii=False, indent=2))
        else:
            print(f"失敗: {e}")
        return 4
    base["review"] = review(base)
    _log({"question_head": args.question[:40], "route": route_name, "status": "ok",
          "review_passed": base["review"]["passed"]})
    _review_log({"question_head": args.question[:40], "route": route_name,
                 "ruleset_version": CLAUDE_RULESET["version"],
                 "passed": base["review"]["passed"],
                 "points": base["review"]["points"]})
    if args.json:
        print(json.dumps({"ok": True, "result": base}, ensure_ascii=False, indent=2))
        return 0
    return emit(base)


if __name__ == "__main__":
    sys.exit(main())
