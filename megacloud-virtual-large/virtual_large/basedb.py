# -*- coding: utf-8 -*-
"""
基盤DBモジュール（2026-12-20、基盤DB 第1段で新設）。

代表の指示「今まで蓄えたDBを、メガクラウドサーバーエンジン
多連装モジュール型の中に内蔵し、基盤DBとして各端末からの
アクセスに対応する。SNSとしても機能させる」の第1段。

基盤DB = 今まで蓄えたDBを、サーバー側の1つの部品に集約した物。

  層の順（正本→補い）:
    capsule   世界カプセル（Zカプセル日本語版 jawiki。出典引きの
              正本。あかり・しおり・ミネルバと同じ LocalCapsuleSearch）
    points    要点層（jawiki 要点層、教育向け700記事）
    textbook  教科書群（ハルカ教科書群、19冊375章）
    dictionary 世界辞書（英語ハブの言語間対応辞書。構築中。
              題名引き専用のため、第1段では状態表示と題名引きの
              接続点まで。本検索への統合は第2段）

使い方の口:
  - capsule_search(question): 世界カプセルだけを引く。
    capsule_source.fetch_sources（= 公開窓口 /agents/ask の全経路の
    材料引き）は、ここを通る形に集約した。検索器は従来どおり
    capsule_source と共用の物で、引ける材料・出典の形は変えない。
  - search(question): 層の順に引き、主題の歯止め
    （topic_expand.source_on_topic_wide。fields.source_on_topic に
    言い換え吸収を足した物）を通った出典の列を返す。窓口の
    直接検索（bridge_server の POST /basedb/search）と、SNS
    （ブルーウィング8・しおりの質問箱）の受け口が使う。
    言い換え吸収は第1段の実施記録の改善点1（「高さ↔標高」で
    正しい記事が落ちる）への対策で、2026-12-20 のともしび改造で
    入れた。歯止め自体は外していない。
  - dict_status() / dict_lookup(): 世界辞書の状態と題名引き。
  - textbook_search(question): 教科書群の深引き（v0.9.6で追加）。
    全章の本文を2グラムで照合し、最大3章まで、質問の語が集まる
    箇所の抜粋で返す。統合（integrate）の常識照合が使う。
    従来の TextbookSearch（題の門・1章・冒頭800字）では届か
    なかった、教科書群の中に実在する内容へ届くようにする物。
    search() の層引き（routes 共用の検索器）は従来どおり。

守る線:
  - found の時だけ出典を付け、引けなければ「分からない」側に
    倒すための status を返す。出典の無い物を出典つきに見せない。
  - 検索器の実体は既存部品（routes._get_searchers）を共用し、
    重ねて作らない。
"""
import json
import os
import re
import subprocess
import sys
import threading

HOME = os.path.expanduser("~")
WS = os.path.join(HOME, "workspace")
DICT_DIR = os.path.join(WS, "your_files", "世界辞書-2026-12-15")
DICT_TOOL = os.path.join(DICT_DIR, "tools", "world_dict.py")
DICT_STATE = os.path.join(DICT_DIR, "構築状態.json")

VERSION = "0.3.0"
LAYERS = ("capsule", "points", "textbook")
LAYER_NAMES = {
    "capsule": "世界カプセル（Zカプセル日本語版 jawiki）",
    "points": "要点層（jawiki要点層・700記事）",
    "textbook": "教科書群（ハルカ教科書群・19冊375章）",
    "dictionary": "世界辞書（構築中・題名引き）",
}

_searchers = None
_searchers_for_test = None
_lock = threading.Lock()


def _get_searchers():
    """基盤DBの検索器（世界カプセル／要点層／教科書群）を使い回す。

    出典引き経路（routes._get_searchers）と共用する。先頭は
    capsule_source と共用の世界カプセルの検索器。
    """
    global _searchers
    if _searchers_for_test is not None:
        return _searchers_for_test
    if _searchers is None:
        with _lock:
            if _searchers is None:
                from . import routes
                _searchers = routes._get_searchers()
    return _searchers


def set_searchers_for_test(searchers):
    """テスト用: 検索器の組を差し替える。"""
    global _searchers_for_test
    _searchers_for_test = searchers


# ---------------------------------------------------------------------------
# 教科書群の深引き（v0.9.6、代表の決定「知識の置き場へ厚く組み込む」）
#
# 従来の TextbookSearch（あかり側、routes 共用）は、章の題との
# 重なりを門にして、最も近い1章の冒頭800字だけを返す。そのため、
# 教科書群の中に実在する内容（社会「世界の国々」章の「フランス
# ではパリが首都です」等）でも、題に質問の語が無い章は引けず、
# 章の途中にある数値や事実も抜粋に入らなかった。
#
# ここでは基盤DBの側に、教科書群の全章の本文を対象にした引き方
# （深引き）を置く:
#   - 全375章の本文と題を2グラムで照合し、近い章を最大3章まで
#     返す（題の重なりは加点に留め、門にはしない）。
#   - 抜粋は章の冒頭ではなく、質問の語が集まる箇所の窓
#     （前後を含む約900字）を切り出す。章が短ければ全文。
#   - 主題の歯止め（source_on_topic_wide）は search と同じく
#     掛ける。教科書群に無い内容は引けない（無い物をあるように
#     扱わない）。
# 実データは従来と同じ haruka-textbook.json（ハルカ教科書群
# 19冊375章）を読み、重ねて複製は作らない。
# ---------------------------------------------------------------------------
TEXTBOOK_PATH = os.environ.get(
    "AIS_TEXTBOOK_PATH",
    os.path.join(WS, "capsule-ai", "haruka-textbook.json"))

_textbook_chapters = None
_textbook_lock = threading.Lock()


def _load_textbook_chapters():
    global _textbook_chapters
    if _textbook_chapters is None:
        with _textbook_lock:
            if _textbook_chapters is None:
                with open(TEXTBOOK_PATH, encoding="utf-8") as f:
                    _textbook_chapters = json.load(f)
    return _textbook_chapters


def _grams(text):
    t = re.sub(r"[\s　]", "", text or "")
    return {t[i:i + 2] for i in range(max(0, len(t) - 1))}


def _textbook_excerpt(text, qg, width=900):
    """章の本文から、質問の語が集まる箇所の窓を切り出す。

    本文が width 以下なら全文。そうでなければ、200字の窓
    ごとに質問の2グラムの出現数を数え、最も集まる窓の
    少し前から width 字を返す。
    """
    if len(text) <= width:
        return text
    best_pos, best_count = 0, -1
    step = 100
    for start in range(0, len(text) - 200 + 1, step):
        window = text[start:start + 200]
        count = sum(1 for i in range(len(window) - 1)
                    if window[i:i + 2] in qg)
        if count > best_count:
            best_pos, best_count = start, count
    start = max(0, best_pos - 100)
    return text[start:start + width]


def textbook_search(question, top_k=3):
    """教科書群を本文まで深く引く（v0.9.6）。

    戻り値は search と同じ形:
      {"status": "found"/"not_found",
       "sources": [{"layer", "kind", "title", "citation", "text"}],
       "tried": [{"layer", "status", ...}]}
    章の題・本文の2グラム照合で候補を拾い、主題の歯止めを
    通った章だけを出典にする。教科書群に材料が無ければ
    not_found（=「分からない」側）。
    """
    q = (question or "").strip()
    tried = []
    sources = []
    if not q:
        return {"status": "not_found", "sources": sources, "tried": tried}
    try:
        chapters = _load_textbook_chapters()
    except Exception as e:  # noqa: BLE001
        return {"status": "not_found", "sources": sources,
                "tried": [{"layer": "textbook", "status": "error",
                           "reason": str(e)[:200]}]}
    try:
        from .topic_expand import source_on_topic_wide as source_on_topic
    except Exception:  # noqa: BLE001
        try:
            from .fields import source_on_topic
        except Exception:  # noqa: BLE001
            source_on_topic = None
    qg = _grams(q)
    scored = []
    for ch in chapters:
        head = (ch.get("bookTitle", "") + ch.get("chapterTitle", "")
                + ch.get("chapterTitle", ""))
        head_score = len(qg & _grams(head))
        body_score = len(qg & _grams(ch.get("text", "")))
        # 題の重なりは加点に留める。本文との重なりが一定以上
        # ある章だけを候補にする（共通語だけの当たりを避ける）。
        # 短い質問では質問の2グラム自体が少ないため、絶対数
        # だけでなく「質問の2グラムの1/4以上が本文に在る」
        # 割合の条件も併せて見る。
        if (body_score < 6 and head_score < 2
                and not (body_score >= 3
                         and body_score * 4 >= len(qg))):
            continue
        scored.append((head_score * 3 + body_score, ch))
    scored.sort(key=lambda p: -p[0])
    for score, ch in scored[:top_k]:
        book = ch.get("bookTitle", "")
        chapter = ch.get("chapterTitle", "")
        src = {"layer": "textbook", "kind": "textbook",
               "title": "%s「%s」" % (book, chapter),
               "citation": ("出典: 教科書『%s』「%s」章"
                            "／AIS独自編集の教科書群（ハルカ教科書群）"
                            % (book, chapter)),
               "text": _textbook_excerpt(ch.get("text", "") or "", qg)}
        if src["text"] and (source_on_topic is None
                            or source_on_topic(q, src)):
            sources.append(src)
            tried.append({"layer": "textbook", "status": "found",
                          "title": src["title"], "score": score})
        else:
            tried.append({"layer": "textbook", "status": "off_topic",
                          "title": src["title"], "score": score})
    if not sources and not tried:
        tried.append({"layer": "textbook", "status": "not_found"})
    return {"status": "found" if sources else "not_found",
            "sources": sources, "tried": tried}


def textbook_status():
    """教科書群の収録の範囲（冊数・章数・本文の総字数）。"""
    try:
        chapters = _load_textbook_chapters()
        books = sorted({ch.get("bookTitle", "") for ch in chapters})
        return {"available": True, "books": len(books),
                "book_titles": books, "chapters": len(chapters),
                "total_chars": sum(len(ch.get("text", "") or "")
                                   for ch in chapters),
                "path": TEXTBOOK_PATH}
    except Exception as e:  # noqa: BLE001
        return {"available": False, "reason": str(e)[:200]}


def capsule_search(question):
    """世界カプセル（正本）だけを引く。found の hit 辞書か None。

    例外は外へ出さない（引けなかった物として扱う）。
    """
    try:
        from . import capsule_source
        hit = capsule_source.get_capsule_searcher().search(question)
    except Exception:  # noqa: BLE001
        return None
    if isinstance(hit, dict) and hit.get("status") == "found":
        return hit
    return None


def search(question, layers=LAYERS, excerpt_chars=None):
    """基盤DBを層の順（正本→補い）に引き、出典の列を返す。

    戻り値: {"status": "found"/"not_found",
             "sources": [{"layer", "kind", "title", "citation", "text"}],
             "tried": [{"layer", "status", ...}]}
    主題の歯止め（fields.source_on_topic）を通った物だけを
    出典にする。引けなければ sources は空で、status は
    "not_found"（=「分からない」側）。

    excerpt_chars: 抜粋（text）の上限の字数。端末向け（モバイル
    回線）では小さく指定し、応答を軽く保つ。None は無制限
    （手元内部の利用の従来どおり）。
    """
    q = (question or "").strip()
    tried = []
    sources = []
    if not q:
        return {"status": "not_found", "sources": sources, "tried": tried}
    try:
        from .topic_expand import source_on_topic_wide as source_on_topic
    except Exception:  # noqa: BLE001
        try:
            from .fields import source_on_topic
        except Exception:  # noqa: BLE001
            source_on_topic = None
    try:
        searchers = _get_searchers()
    except Exception as e:  # noqa: BLE001
        return {"status": "not_found", "sources": sources,
                "tried": [{"layer": "all", "status": "error",
                           "reason": str(e)[:200]}]}
    by_layer = dict(zip(LAYERS, searchers))
    for layer in layers:
        searcher = by_layer.get(layer)
        if searcher is None:
            continue
        try:
            hit = searcher.search(q)
        except Exception as e:  # noqa: BLE001
            tried.append({"layer": layer, "status": "error",
                          "reason": str(e)[:200]})
            continue
        if isinstance(hit, dict) and hit.get("status") == "found":
            text = hit.get("excerpt") or hit.get("text") or ""
            if excerpt_chars is not None:
                text = text[:excerpt_chars]
            src = {"layer": layer,
                   "kind": hit.get("kind", layer),
                   "title": hit.get("title", ""),
                   "citation": hit.get("citation", ""),
                   "text": text}
            if src["text"] and (source_on_topic is None
                                or source_on_topic(q, src)):
                sources.append(src)
                tried.append({"layer": layer, "status": "found",
                              "title": src["title"]})
            else:
                tried.append({"layer": layer, "status": "off_topic",
                              "title": src["title"]})
        else:
            status = hit.get("status", "not_found") \
                if isinstance(hit, dict) else "not_found"
            tried.append({"layer": layer, "status": status})
    return {"status": "found" if sources else "not_found",
            "sources": sources, "tried": tried}


# ---------------------------------------------------------------------------
# 世界辞書（構築中）: 状態表示と題名引きの接続点
# ---------------------------------------------------------------------------
def dict_status():
    """世界辞書の構築状態（構築状態.json の読み取り）。"""
    try:
        with open(DICT_STATE, encoding="utf-8") as f:
            state = json.load(f)
        wikis = state.get("wikis", {}) or {}
        done = sorted(k for k, v in wikis.items()
                      if isinstance(v, dict) and v.get("status") == "done")
        failed = sorted(k for k, v in wikis.items()
                        if isinstance(v, dict) and v.get("status") == "failed")
        return {"available": True, "building": True,
                "built_wikis": done, "failed_wikis": failed,
                "note": "構築中。完成した物としては案内しない"}
    except Exception:  # noqa: BLE001
        return {"available": False, "building": True,
                "built_wikis": [], "failed_wikis": [],
                "note": "構築状態の記録が読めませんでした"}


def dict_lookup(title, lang="ja", direction="to-en"):
    """世界辞書の題名引き（既存の world_dict.py CLI をそのまま使う）。

    direction: "to-en"（その言語の題名→英語の題名）か
    "to-lang"（英語の題名→その言語の題名）。
    """
    if direction not in ("to-en", "to-lang"):
        return {"status": "error", "reason": "direction must be to-en/to-lang"}
    if not os.path.exists(DICT_TOOL):
        return {"status": "unavailable", "reason": "世界辞書の道具がありません"}
    try:
        r = subprocess.run(
            [sys.executable, DICT_TOOL, "--json", direction, lang, title],
            capture_output=True, text=True, timeout=30)
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "reason": str(e)[:200]}
    out = (r.stdout or "").strip()
    try:
        return json.loads(out)
    except Exception:  # noqa: BLE001
        return {"status": "error", "reason": "辞書の応答が読めませんでした",
                "raw": out[:200]}


def status():
    return {"version": VERSION,
            "layers": list(LAYERS),
            "layer_names": dict(LAYER_NAMES),
            "textbook_deep": textbook_status(),
            "dictionary": dict_status()}


def warmup():
    """検索器と索引を先に読み込む（常駐モードの起動時用）。

    失敗しても例外は外へ出さない。戻り値: 読み込めたら True。
    """
    try:
        from . import routes
        return routes.warmup()
    except Exception:  # noqa: BLE001
        return False


__all__ = ["VERSION", "LAYERS", "LAYER_NAMES", "search", "capsule_search",
           "textbook_search", "textbook_status",
           "dict_status", "dict_lookup", "status", "warmup",
           "set_searchers_for_test"]
