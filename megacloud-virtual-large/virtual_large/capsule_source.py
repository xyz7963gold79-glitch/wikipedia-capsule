# -*- coding: utf-8 -*-
"""
カプセル材料モジュール（2026-12-20、開発計画「大規模モデル相当AI」
第1段で新設）。

仮想大規模モデルの全経路に共通する、答えの材料の引き方を標準化
する部品。材料の正本は世界カプセル（ウィキペディア各国語版DB。
現在の窓口は日本語版 jawiki）であり、引きはあかり（ais-agent）の
LocalCapsuleSearch（しおり・ミネルバと同じ capsule_window 窓口）
をそのまま使う。重ねて作らない。

従来は、材料を引くのは local-grounded 経路だけで、しかも要点層・
教科書群が中心だった。API経路（Gemini／Groq／OpenRouter／
Cloudflare）は材料なしで答えていた。第1段では:

  - どの経路でも、答える前にカプセルから材料を引く（標準）。
  - 材料が引けたら、材料を添えた形で経路へ渡し、出典を候補へ
    付ける。統合（出典優先）の土台はこれで全経路に揃う。
  - 材料が引けなければ、従来どおり材料なしで答える（出典なしの
    答え同士は全一致の時だけ採用される、という統合の決めは不変）。

歯止め（材料を引かない質問）:
  - 会話・要約・個人的な事の分野（fields.classify の判定）。
    個人的な事は、従来どおり出典引き経路（要点層・教科書群）の
    材料と「出典必須」の方針で守る。一般記事（例:「体重」）が
    個人の答えの材料に化ける事を防ぐため、カプセル標準化の
    対象から外す。
  - 長い文（200字超。要約の対象文など）。
  - 無効化の指定がある時（環境変数 VLM_CAPSULE_GROUNDING=0、
    または set_enabled(False)）。

キャッシュ: 同じ質問への材料引きは、プロセス内で1回だけに
する（並列連装で全経路が同じ材料を使うため）。上限を超えたら
古い物から捨てる。

基盤DB集約（2026-12-20、基盤DB 第1段）: 材料引きの実体は
基盤DBモジュール（basedb）の capsule_search 経由に集約した。
基盤DBは、世界カプセルを正本に、要点層・教科書群を補いに、
世界辞書（構築中）を題名引きに持つ、サーバー側の集約部品で
ある。設計は基盤DB-設計.md。この標準化の材料は従来どおり
世界カプセルの層だけであり、要点層・教科書群は出典引き経路
（routes）側で従来どおり補う。

正直な線引き: 材料引きはタイトル候補の決め打ち（heuristic）と
窓口の一致引きであり、質問の主題を取り違える事がある。
v0.7.0 で、引けた材料が質問の主題の語を含むかを確かめる
歯止め（fields.source_on_topic）を足した。主題を取り違えた
材料は使わない。ただし主題の語が偶然含まれるだけの関係の
薄い記事は、なお通りうる。統合側の出典照合（数値・内容の
照合）と合わせて、二重の歯止めとする。
"""
import importlib.util
import os
import threading

HOME = os.path.expanduser("~")
AIS_AGENT_PATH = os.path.join(HOME, "workspace", "ais-agent",
                              "ais_agent.py")

MAX_QUESTION_CHARS = 200
CACHE_MAX = 128
EXCERPT_CHARS = 1200

_SKIP_FIELDS = ("conversation", "summary", "personal")

_ais_agent = None
_searcher = None
_searcher_for_test = None
_enabled = None  # None = 環境変数に従う
_cache = {}
_cache_lock = threading.Lock()


def _load_ais_agent():
    global _ais_agent
    if _ais_agent is not None:
        return _ais_agent
    spec = importlib.util.spec_from_file_location(
        "vlm_capsule_ais_agent", AIS_AGENT_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _ais_agent = mod
    return mod


def get_capsule_searcher():
    """世界カプセルの検索器（LocalCapsuleSearch）を使い回す。"""
    global _searcher
    if _searcher_for_test is not None:
        return _searcher_for_test
    if _searcher is None:
        _searcher = _load_ais_agent().LocalCapsuleSearch()
    return _searcher


def set_searcher_for_test(searcher):
    """テスト用: 検索器を差し替え、キャッシュを空にする。"""
    global _searcher_for_test
    _searcher_for_test = searcher
    with _cache_lock:
        _cache.clear()


def set_enabled(flag):
    """カプセル標準化の有効・無効を切り替える（None で環境変数へ）。"""
    global _enabled
    _enabled = None if flag is None else bool(flag)


def enabled():
    if _enabled is not None:
        return _enabled
    return os.environ.get("VLM_CAPSULE_GROUNDING", "1") != "0"


def status():
    return {"enabled": enabled(),
            "source": "世界カプセル（Zカプセル日本語版 jawiki）",
            "skip_fields": list(_SKIP_FIELDS),
            "cache_size": len(_cache)}


def warmup():
    """検索器とカプセルの窓口を先に読み込む（常駐モード用）。

    失敗しても例外は外へ出さない（材料なしで動けるため）。
    """
    try:
        searcher = get_capsule_searcher()
        win = searcher.window  # 窓口モジュールの読み込み
        win.status()           # カプセル本体（索引）の読み込み
        return True
    except Exception:
        return False


def _question_of(messages):
    for m in reversed(messages or []):
        if m.get("role") == "user":
            return str(m.get("content", ""))
    return ""


def _should_fetch(question):
    if not enabled():
        return False
    q = (question or "").strip()
    if not q or len(q) > MAX_QUESTION_CHARS:
        return False
    try:
        from .fields import classify, question_kind
        if classify(q)["field"] in _SKIP_FIELDS:
            return False
        # 出典が要らない種類（簡単な計算・基礎常識）には材料を
        # 引かない。無関係な記事が材料に当たると、経路が
        # 「材料に無いので分かりません」と答えてしまう
        # （開発第1段の実測。v0.6.0 で追加）。
        if question_kind(q)["kind"] in ("arithmetic", "basic"):
            return False
    except Exception:
        pass
    return True


def fetch_sources(question):
    """質問への材料（出典の列）を世界カプセルから引く。

    戻り値: [{"title", "citation", "text"}]（引けなければ空の列）。
    失敗しても例外は外へ出さない。
    """
    q = (question or "").strip()
    if not _should_fetch(q):
        return []
    with _cache_lock:
        if q in _cache:
            return list(_cache[q])
    sources = []
    try:
        # 材料引きは基盤DB（basedb）経由に集約した（基盤DB 第1段、
        # 2026-12-20）。検索器その物は従来どおり capsule_source と
        # 共用の世界カプセルの検索器で、引ける材料・出典の形と、
        # この後の主題の歯止めは変えていない。
        from . import basedb
        hit = basedb.capsule_search(q)
        if isinstance(hit, dict) and hit.get("status") == "found":
            text = hit.get("excerpt") or hit.get("text") or ""
            if text:
                sources = [{
                    "title": hit.get("title", ""),
                    "citation": hit.get("citation", ""),
                    "text": text,
                }]
    except Exception:
        sources = []
    if sources:
        # 主題の歯止め（v0.7.0）: 引けた材料が質問の主題に合って
        # いなければ、材料として使わない。決め打ち候補は汎用的な
        # 断片（「日本」等）でも当たるため、主題を取り違えた材料が
        # 全経路へ配られ、その抜粋が答えに採用される事故があった
        # （「日本で一番大きい湖は？」の実測）。主題を取り違えた
        # 材料は、無い物として扱う（経路は材料なしで答える）。
        # 注（v0.9.3）: 判定を言い換え吸収つき（topic_expand.
        # source_on_topic_wide）へ広げる案を試したが、物差し
        # （bench_v080）で誤った答えの採用が増えたため採用せず、
        # 従来判定のままにした。言い換え吸収は基盤DBとあかり側
        # （従来から wide の経路）だけに残る。詳細は
        # results/実施記録-2026-12-21-v0.9.3改良.md。
        from .fields import source_on_topic
        sources = [s for s in sources if source_on_topic(q, s)]
    with _cache_lock:
        if len(_cache) >= CACHE_MAX:
            _cache.pop(next(iter(_cache)))
        _cache[q] = sources
    return list(sources)


def ground_messages(messages, sources):
    """材料を添えた messages を返す（元の列は書き換えない）。

    添え方は、従来の出典引き経路（routes._grounded_local）と同じ
    文面に揃える。
    """
    if not sources:
        return messages
    material = "\n\n".join(
        "［材料］%s\n%s" % (s["title"], s["text"][:EXCERPT_CHARS])
        for s in sources)
    return list(messages) + [{
        "role": "user",
        "content": (
            "次の材料だけを根拠に、簡潔に答えてください。"
            "材料に無い事は書かないでください。\n\n" + material),
    }]


def fetch_for_messages(messages):
    """messages から質問を取り、材料を引き、(材料つきmessages, 出典)
    を返す。材料が無ければ (元のmessages, [])。"""
    sources = fetch_sources(_question_of(messages))
    if not sources:
        return messages, []
    return ground_messages(messages, sources), sources


__all__ = ["fetch_sources", "fetch_for_messages", "ground_messages",
           "enabled", "set_enabled", "status", "warmup",
           "get_capsule_searcher", "set_searcher_for_test"]
