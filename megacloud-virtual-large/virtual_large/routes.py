# -*- coding: utf-8 -*-
"""
経路（ルート）モジュール ― 極大メガクラウド多連装の最小単位。

1つの経路 = 1つの答えの出し手。呼び出し口（バックエンド）は差し替え
可能で、既定ではクウタル・メガクラウドの会話エンジン
（kuutaru_megacloud.conversation、v0.8.0）の経路を使う。

経路の種類:
  - api   : 回線が要る無料の大規模モデル経路（Gemini／Groq／
            OpenRouter／Cloudflare）。各社の無料枠の上限がある。
  - local : 端末・手元だけで動く経路（回線なしで動く）。

「local-grounded」は出典つき経路。あかり（ais-agent）の知識引き
（世界カプセル LocalCapsuleSearch／要点層 PointsSearch／教科書群
TextbookSearch）で材料を引き、出典（記事名・引用文・本文抜粋）
つきで手元モデルに答えさせる。材料が引けない時は、出典なしの
通常の手元モデルの答えになる。

カプセル材料の標準化（2026-12-20、開発計画 第1段）:
  従来は材料を引くのが local-grounded 経路だけだった。第1段では
  capsule_source（世界カプセルを正本とする全経路共通の材料引き）
  を標準にし、どの経路でも、答える前にカプセルから材料を引き、
  引けたら材料を添えて出典つきで答えさせる形に揃えた。歯止め
  （会話・要約・個人的な事、長い文、無効化の指定）は
  capsule_source 側にある。

バックエンドの署名:
  backend(route_key, messages) -> (本文, モデル名, 出典の列)
  出典の列は {"title": ..., "citation": ..., "text": ...} の辞書の列。
  出典を返せない経路は空の列を返す。
  失敗時は RateLimited / ProviderError を送る。
"""
import importlib.util
import os
import sys

from . import capsule_source

HOME = os.path.expanduser("~")
WS = os.path.join(HOME, "workspace")
MEGACLOUD_CONVERSATION = os.path.join(
    WS, "kuutaru-megacloud", "kuutaru_megacloud", "conversation.py")
AIS_AGENT_PATH = os.path.join(WS, "ais-agent", "ais_agent.py")


class RateLimited(Exception):
    """無料枠の上限（429 等）。"""


class ProviderError(Exception):
    """その経路では答えられなかった。"""


ROUTES = {
    "gemini": {
        "name": "Gemini（無料API）", "kind": "api", "grounded": False,
    },
    "groq": {
        "name": "Groq（無料API）", "kind": "api", "grounded": False,
    },
    "openrouter": {
        "name": "OpenRouter（無料API）", "kind": "api", "grounded": False,
    },
    "cloudflare": {
        "name": "Cloudflare Workers AI（無料API）", "kind": "api",
        "grounded": False,
    },
    "local": {
        "name": "手元の小モデル（端末内・Qwen2.5）", "kind": "local",
        "grounded": False,
    },
    "local-grounded": {
        "name": "手元の小モデル＋出典引き（要点層・教科書群）",
        "kind": "local", "grounded": True,
    },
}

# 並列連装の既定の経路。逐次連装（フェイルオーバー）でもこの順に試す。
DEFAULT_ROUTES = ["gemini", "groq", "openrouter", "cloudflare",
                  "local-grounded"]


def route_info(route_key):
    spec = ROUTES[route_key]
    return {"route": route_key, "name": spec["name"],
            "kind": spec["kind"], "grounded": spec["grounded"]}


# ---------------------------------------------------------------------------
# 土台の読み込み（重ねて作らない。既存部品をそのまま使う）
# ---------------------------------------------------------------------------
_mc_conv = None


def _load_megacloud_conversation():
    """kuutaru_megacloud.conversation をファイルから直接読む。"""
    global _mc_conv
    if _mc_conv is not None:
        return _mc_conv
    spec = importlib.util.spec_from_file_location(
        "vlm_mc_conversation", MEGACLOUD_CONVERSATION)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _mc_conv = mod
    return mod


_ais_agent = None


def _load_ais_agent():
    """あかり（ais_agent）をファイルから直接読む。"""
    global _ais_agent
    if _ais_agent is not None:
        return _ais_agent
    spec = importlib.util.spec_from_file_location(
        "vlm_ais_agent", AIS_AGENT_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _ais_agent = mod
    return mod


_searchers = None


def _get_searchers():
    """出典引きの検索器を使い回す（常駐化、2026-12-19）。

    PointsSearch／TextbookSearch は、索引（要点層・教科書群の
    JSON）を実体ごとに遅延読み込みする作りのため、呼び出しの
    たびに作り直すと索引の読み直しが毎回かかる。プロセス内で
    1組だけ作って使い回し、索引は初回だけ読む。

    第1段（2026-12-20）で、先頭に世界カプセルの検索器
    （capsule_source と共用）を足し、カプセルを材料の正本、
    要点層・教科書群を補いの順にした。
    """
    global _searchers
    if _searchers is not None:
        return _searchers
    agent = _load_ais_agent()
    _searchers = (capsule_source.get_capsule_searcher(),
                  agent.PointsSearch(), agent.TextbookSearch())
    return _searchers


def warmup():
    """検索器と索引を先に読み込む（常駐モードの起動時用）。

    失敗しても例外は外へ出さない（出典引きなしで動けるため）。
    戻り値: 読み込めたら True。
    """
    ok = capsule_source.warmup()
    try:
        for searcher in _get_searchers():
            loader = getattr(searcher, "_load", None) or getattr(
                searcher, "_load_chapters", None)
            if loader is not None:
                loader()
        return True
    except Exception:
        return ok


# ---------------------------------------------------------------------------
# 既定バックエンド
# ---------------------------------------------------------------------------
def _mc_call(route_key, messages):
    conv = _load_megacloud_conversation()
    try:
        text, model = conv.call_route(route_key, messages)
    except conv.RateLimited as e:
        raise RateLimited(str(e))
    except conv.ProviderError as e:
        raise ProviderError(str(e))
    return text, model


def _grounded_local(messages):
    """出典引きつきで手元モデルに答えさせる。

    材料（世界カプセル・要点層・教科書群の順に引く）が引けたら、
    材料を添えて質問し、出典を返す。引けなければ通常の手元
    モデルの答え（出典なし）。
    """
    question = ""
    for m in reversed(messages):
        if m.get("role") == "user":
            question = str(m.get("content", ""))
            break
    # 個人的な事（v0.9.3）: 本人の事は公開の材料では答え
    # られない（飼い猫の体重等）。材料引き自体をせず、材料
    # なしの通常の答えにする。最終的な「分からない」への
    # 倒し方は model 側の分野方針（出典必須）が担う。
    # capsule_source.fetch_sources の歯止めと同じ線。
    try:
        from .fields import classify as _classify_field
        if _classify_field(question).get("field") == "personal":
            text, model = _mc_call("local", messages)
            return text, model, []
    except Exception:  # noqa: BLE001
        pass
    sources = []
    try:
        from .fields import source_on_topic
        for searcher in _get_searchers():
            try:
                hit = searcher.search(question)
            except Exception:
                continue
            if isinstance(hit, dict) and hit.get("status") == "found":
                text = hit.get("excerpt") or hit.get("text") or ""
                src = {
                    "title": hit.get("title", ""),
                    "citation": hit.get("citation", ""),
                    "text": text,
                }
                # 主題の歯止め（v0.7.0）: 主題を取り違えた材料は
                # 添えず、次の検索器を試す（capsule_source と同じ
                # 決め。「日本で一番大きい湖は？」に記事「日本」が
                # 当たった実測への対策）。
                if source_on_topic(question, src):
                    sources.append(src)
    except Exception:
        sources = []
    if sources:
        material = "\n\n".join(
            "［材料］%s\n%s" % (s["title"], s["text"][:1200])
            for s in sources)
        grounded_messages = list(messages) + [{
            "role": "user",
            "content": (
                "次の材料だけを根拠に、簡潔に答えてください。"
                "材料に無い事は書かないでください。\n\n" + material),
        }]
        text, model = _mc_call("local", grounded_messages)
        return text, model, sources
    text, model = _mc_call("local", messages)
    return text, model, []


def default_backend(route_key, messages):
    """既定のバックエンド。経路キーと messages から候補を作る。

    local-grounded 以外の経路も、答える前に世界カプセルから材料を
    引く形を標準にした（第1段、2026-12-20）。材料が引けたら、
    材料を添えた messages で経路を呼び、出典を候補へ付ける。
    引けなければ従来どおり（材料なし・出典なし）。
    """
    if route_key == "local-grounded":
        return _grounded_local(messages)
    grounded_messages, sources = capsule_source.fetch_for_messages(
        messages)
    text, model = _mc_call(route_key, grounded_messages)
    return text, model, sources


__all__ = ["ROUTES", "DEFAULT_ROUTES", "RateLimited", "ProviderError",
           "route_info", "default_backend", "warmup"]
