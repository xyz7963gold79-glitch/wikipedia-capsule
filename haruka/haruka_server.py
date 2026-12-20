#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ハルカ受け口サーバー（作り直し版、2026-12-16）。

連装の経路：
  入力 → 守り（危険・個人情報） → 十諦論演算エンジン perceive（土台 local）
       → 根拠引き（多連装メガクラウドエンジンから検証つきで取り出した知識で、
          内蔵教科書 → 電子書籍 → 世界カプセルの順に当たる。
          続きの質問では文脈と直前の根拠を優先する）
       → エンジン answer_material（三諦→点検→清浄→根本、土台 local）
       → 後点検（要点照合：答えが根拠の要点を含むか。外れたら根拠寄せで
          組み直し、それでも外れたら根拠そのものを出す）
       → 必要ならオンライン解決（無料枠のみ・AI判断・明示・個人情報なし）
       → 回答（出典つき）

エンジンの分担（2026-12-16、十識エンジン組み込み）：
  十識エンジン（jutai_engine.jushiki）が知覚・受け止めの側を担い、
  質問が十層（九識＋第十識）を通る流れと、その追跡（十層トレース、
  結果の "jushiki"）を返す。判断・根拠の実計算（三諦→点検→清浄→
  根本、蔵の根拠引きと「分からない」の線引き）は、従来どおり
  十諦論演算エンジン（JutaiEngine／jutai_heart）が担う。
  反応の枠組み（2026-12-16、代表の定め）：反応（入力の受け止めと
  応答の組み立て）は十如是論と五蘊世間論に拠り、各反応の結果に
  "reaction" として、十如是の観点と三世間（五陰・衆生・国土）の
  担い手の働きを記録する（対応は五蘊モジュール設計書 2.1・2.2節）。

会話履歴と学習記録は端末側だけに持つ。サーバーは履歴を保存しない
（リクエストごとに受け取り、台帳には個人情報を除いた要約だけを残す）。

使い方: python3 haruka_server.py [--port 8794]
前提：llama-server が HARUKA_LLAMA_URL（既定 127.0.0.1:8793）で動いている事。
"""
import json
import os
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
CAPSULE_AI = "/home/hatch/workspace/capsule-ai"
JUTAI = "/home/hatch/workspace/jutai-large"
sys.path.insert(0, HERE)
sys.path.insert(0, CAPSULE_AI)
sys.path.insert(0, JUTAI)

# local は外部APIではないため、仮キー経由にしない（受け口の既定）。
os.environ.setdefault("SHIORI_VKEY", "0")
os.environ.setdefault("HARUKA_JUTAI_HEART", "1")

import haruka  # noqa: E402
import jutai_heart as heart  # noqa: E402
try:
    from jutai_engine.jushiki import VERSION as _JUSHIKI_VERSION
    from jutai_engine.jushiki import build_trace as _jushiki_trace
    from jutai_engine.jushiki import build_reaction_frame as _reaction_frame
except Exception:  # 十識エンジンが読めない時はトレースなしで従来どおり動く
    _JUSHIKI_VERSION = None
    _jushiki_trace = None
    _reaction_frame = None
import providers  # noqa: E402
import tools_bridge  # noqa: E402
try:
    import haruka_vlm  # ともしび連装（仮想大規模モデル化、2026-12-20）
except Exception:  # 連装部品が読めなくても従来動作は止めない
    haruka_vlm = None
from knowledge_engine import KnowledgeEngines  # noqa: E402

sys.path.insert(0, os.path.join(HERE, "tools", "youten-tool"))
import youten  # noqa: E402  要点係（2026-12-16 新規作成の部品）


def _booster_jawiki_enabled():
    """増幅ブースターパックの jawiki 要点層を使うかどうか。

    決め方（優先順）：環境変数 HARUKA_BOOSTER_JAWIKI（"1"/"0"）が
    あればそれに従う。無ければパックの台帳（booster/pack.json）の
    knowledge/jawiki-points 部品の status が "adopted" の時だけ使う。
    採用は evolution/ の循環（固定の物差しで測り、点検を通った物だけ）
    を通してから、pack.json の status を書き換える事で行う。
    """
    v = os.environ.get("HARUKA_BOOSTER_JAWIKI")
    if v is not None:
        return v == "1"
    try:
        with open(os.path.join(HERE, "booster", "pack.json"),
                  encoding="utf-8") as f:
            pack = json.load(f)
        for comp in pack.get("components", []):
            if comp.get("id") == "knowledge/jawiki-points":
                return comp.get("status") == "adopted"
    except Exception:
        pass
    return False

LEDGER = os.path.join(HERE, "server-ledger.jsonl")
PROVIDER = "local"


def _attach_jushiki(result, log, answer=None, unknown=False):
    """十層トレース（十識エンジン）と反応の枠組みを結果へ付ける。

    反応の枠組みは、代表の定め（2026-12-16）により十如是論と
    五蘊世間論に拠る（jutai_engine.jushiki.build_reaction_frame、
    対応は五蘊モジュール設計書 2.1節・2.2節）。失敗しても答えは止めない。
    """
    if _jushiki_trace is None:
        return
    try:
        result["jushiki"] = {
            "version": _JUSHIKI_VERSION,
            "layers": _jushiki_trace(log or {}, excerpt_limit=200)}
    except Exception:
        pass
    if _reaction_frame is not None:
        try:
            result["reaction"] = _reaction_frame(
                log or {}, question=result.get("question"),
                answer=answer, unknown=unknown)
        except Exception:
            pass
_cache = {}

# ---------- 個人情報の守り（聞かない・書かない・オンラインへ送らない） ----------
_PII_PATTERNS = [
    (re.compile(r"0\d{1,4}[-‐ ]?\d{1,4}[-‐ ]?\d{4}"), "（電話番号）"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "（メール）"),
    (re.compile(r"〒?\d{3}[-‐ ]?\d{4}"), "（郵便番号）"),
    (re.compile(r"(東京都|北海道|(?:京都|大阪)府|.{2,3}県).{1,20}?(市|区|町|村)"), "（住所）"),
]


def scrub_pii(text):
    """個人情報らしい部分を伏せた文を返す。(伏せた文, 伏せたかどうか)"""
    if not text:
        return text, False
    hit = False
    out = text
    for pat, repl in _PII_PATTERNS:
        out2 = pat.sub(repl, out)
        if out2 != out:
            hit = True
            out = out2
    return out, hit


# ---------- 電子書籍の検索（全冊・章単位、段階で絞らない） ----------
def search_ebooks(question, books):
    """電子書籍エンジンから取り出した本ごと章を、全冊対象に探す。
    採点は内蔵教科書と同じ考え方（主キーワードの一致＋章題名の一致）。"""
    keywords, gram_set = haruka.extract_keywords(question)
    if not keywords:
        return []
    results = []
    for title, chapters in books.items():
        for ch in chapters:
            lower = ch["text"].lower()
            score, matched = 0.0, []
            for kw in keywords:
                if kw in lower:
                    score += 1.0
                    matched.append(kw)
            main_matched = [k for k in matched if k not in gram_set]
            if not main_matched:
                continue
            if score >= 1.5:
                results.append({**ch, "matchedKeywords": matched,
                                "score": score})
    results.sort(key=lambda r: -r["score"])
    results = results[:3]
    # 章の題名が質問に含まれていれば最優先
    title_hits = [ch for chapters in books.values() for ch in chapters
                  if len(ch["chapterTitle"]) >= 2
                  and ch["chapterTitle"] in question]
    if title_hits:
        best = max(title_hits, key=lambda c: len(c["chapterTitle"]))
        results = [r for r in results
                   if r["chapterTitle"] != best["chapterTitle"]]
        results.insert(0, {**best, "matchedKeywords": [best["chapterTitle"]],
                           "score": 99})
    return results


# ---------- 検索 v2（訓練課題の対策、2026-12-16） ----------
# 旧検索は質問文を丸ごと1語として扱うため、自然な文の質問で根拠が
# 引けなかった（評価0.5Bの実例：雨の質問・総理大臣の誤ヒット）。
# 要点係 terms_of の語候補＋出現頻度の重みで採点し、弱い一致は
# 根拠にしない。未来の事実を聞く質問は根拠引きの対象外にする。
_FUTURE_Q = re.compile(r"(来年|来月|明日|あした|将来|未来).{0,12}"
                       r"(誰|だれ|どうなる|何に)")
_STOPQ = {"どうして", "なぜ", "何", "だれ", "誰", "いつ", "どこ",
          "どんな", "どう", "ください", "教えて", "ですか", "ますか"}


def _segment_words(q):
    q2 = re.sub(r"(とは何ですか|って何ですか|とは|って|ですか|ますか|"
                r"でしょうか|について|を教えて|何ですか|のですか|"
                r"どうして|どうやって|なぜ)", " ", q)
    words = []
    for seg in re.split(r"[はがをにへとでや、。！？\s]", q2):
        seg = seg.strip("の")
        if seg and seg not in _STOPQ and len(seg) <= 8:
            words.append(seg)
    return words


def _df_weights(texts, terms):
    w = {}
    for t in terms:
        df = sum(1 for tx in texts if t in tx)
        if df == 0:
            w[t] = 0.0
        elif df <= 3:
            w[t] = 3.0
        elif df <= 10:
            w[t] = 2.0
        elif df <= 30:
            w[t] = 1.0
        else:
            w[t] = 0.2
    return w


def _variants(t):
    """日本語の動詞の活用ゆらぎ（降る/降り）を吸収する簡易形。"""
    out = [t]
    if len(t) >= 2 and t.endswith("る"):
        out.append(t[:-1] + "り")
    elif len(t) >= 2 and t.endswith("り"):
        out.append(t[:-1] + "る")
    return out


def _score_pool2(pool, question, boost=None):
    """章の候補を採点し、最良のヒット dict（score つき）だけを
    リストで返す。弱い一致は返さない。"""
    terms = youten.terms_of(question)
    words = _segment_words(question)
    _TOPIC = None
    if "は" in question:
        cand = question.split("は", 1)[0].strip()
        if 1 <= len(cand) <= 6 and cand not in _STOPQ:
            _TOPIC = cand
    texts = [c.get("text", "") for c in pool]
    # 出現頻度の重みは、活用ゆらぎを含めて数える
    w = {}
    for t in terms:
        vs = _variants(t)
        df = sum(1 for tx in texts if any(v in tx for v in vs))
        w[t] = (0.0 if df == 0 else 3.0 if df <= 3 else 2.0 if df <= 10
                else 1.0 if df <= 30 else 0.2)
    title_hits = [c for c in pool
                  if len(c.get("chapterTitle", "")) >= 2
                  and c["chapterTitle"] in question]
    if title_hits:
        best = max(title_hits,
                   key=lambda c: (boost(c) if boost else 0,
                                  len(c["chapterTitle"])))
        return [{**best, "score": 99}]
    scored = []
    for ch in pool:
        text = ch.get("text", "")
        matched = [t for t in terms
                   if w.get(t, 0) > 0
                   and any(v in text for v in _variants(t))]
        score = sum(w[t] for t in matched)
        if boost:
            score += boost(ch)
        word_hit = any(len(x) >= 2 and x in text for x in words) or \
            any(len(x) == 1 and x in text and w.get(x, 0) >= 2.0
                for x in words)
        # 受け入れ条件：十分な得点があり、珍しい語（重み2以上）が
        # 1つでも合っている事（ありふれた語だけの偶然の一致を根拠にしない）
        rare_hit = any(w.get(t, 0) >= 2.0 for t in matched)
        # 主題（「〜は」の前）の語が合っていない章は、述語だけの
        # 偶然の一致（例：地震の質問へ「起きる」を含む認知症の章）を
        # 根拠にしない。
        topic_ok = True
        if _TOPIC and _TOPIC not in matched:
            topic_ok = any(v in text for v in _variants(_TOPIC))
        if not topic_ok:
            continue
        # 出現回数の小さな後押し（同点の時の並べ替え用）
        occ = sum(text.count(v) for t in matched for v in _variants(t))
        score += 0.1 * min(occ, 10)
        if rare_hit and ((score >= 4.0 and len(set(matched)) >= 2)
                         or (word_hit and score >= 2.0)):
            scored.append((score, ch))
    if not scored:
        return []
    scored.sort(key=lambda x: -x[0])
    score, ch = scored[0]
    return [{**ch, "score": round(score, 2)}]


def search_textbook2(question, textbook, level):
    web_level = haruka.WEB_LEVEL.get(level)

    def boost(ch):
        if web_level and web_level in (ch.get("levels") or []):
            return 1.0
        return 0.0
    return _score_pool2(list(textbook), question, boost)


def search_ebooks2(question, books):
    pool = []
    for chapters in books.values():
        pool.extend(chapters)
    return _score_pool2(pool, question)


def _kanji_ratio(text):
    """答え本文（出典行を除く）の漢字率＝漢字/(漢字+かな)。"""
    body = "\n".join(ln for ln in (text or "").splitlines()
                     if not ln.startswith("出典"))
    kanji = sum(1 for c in body if "一" <= c <= "鿿")
    kana = sum(1 for c in body if "぀" <= c <= "ヿ")
    if kanji + kana == 0:
        return None
    return round(kanji / (kanji + kana), 3)


# ---------- 後点検：要点照合（要点係の部品を使う） ----------
def key_points(material_text, limit=6):
    return youten.extract_points(material_text, limit=limit)


def check_coverage(answer, points):
    return youten.coverage_of(answer, points)


def compress_material(text, max_chars=900):
    """材料を要点係で圧縮する（小さなモデルへ渡す前に短くし、速くする）。"""
    return youten.compress_text(text or "", max_chars=max_chars)


# ---------- オンライン解決の判断（AI側＝エンジン側の決め） ----------
COMPLEX_MARKERS = ["比較", "違い", "なぜ", "理由", "仕組みを詳しく",
                   "論じ", "考察", "証明", "歴史的", "影響"]
HIGH_LEVELS = ("こうこう", "せんもん", "いっぱん", "だいがくいん")


def judge_online(question, level, grounded, coverage):
    """オンライン解決へ回すかを決める。(使うか, 理由)"""
    if grounded and coverage is not None and coverage >= 0.34:
        return False, "根拠と要点照合で足りている"
    if not grounded:
        if level in HIGH_LEVELS:
            return True, "根拠が無く、段階が高い"
        if len(question) >= 40:
            return True, "根拠が無く、問いが長い"
        if any(m in question for m in COMPLEX_MARKERS):
            return True, "根拠が無く、複雑な問い"
        return False, "根拠なし・単純な問い（分からないで正直に返す）"
    # 根拠はあるが要点照合で外れ続けた場合
    if level in HIGH_LEVELS:
        return True, "要点照合で外れ、段階が高い"
    return False, "要点照合で外れたが、根拠そのものを出す方が正直"


ONLINE_ORDER = ("groq", "gemini", "openrouter")


def online_resolve(question, level, material, citation):
    """無料枠の大きなモデルへ言葉の生成を委ねる。個人情報は送らない。
    戻り値：(回答, 土台名) 失敗時は (None, 理由)。"""
    q_clean, _ = scrub_pii(question)
    m_clean, _ = scrub_pii(material or "")
    if material:
        prompt = (
            f"{haruka.SAFETY}\n{haruka.LEVELS[level]}\n\n"
            "次の根拠の文章に書かれている事だけを使って、質問に答えてください。"
            "書かれていない事は足さないでください。出典表記は付けないでください。\n\n"
            f"質問: {q_clean}\n\n根拠の文章:\n{m_clean}")
    else:
        prompt = (
            "あなたは教育AI「ハルカ」です。子どもも使う相手です。"
            "個人情報は聞かないでください。根本は生命の尊厳です。\n"
            f"{haruka.LEVELS[level]}\n\n質問: {q_clean}")
    last_reason = None
    for name in ONLINE_ORDER:
        try:
            prov = providers.get_provider(name)
            text = prov.generate(prompt)
            if text and len(text.strip()) >= 10:
                return text.strip(), name
        except providers.RateLimited as e:
            last_reason = f"{name}: 無料枠の制限"
            continue
        except Exception as e:
            last_reason = f"{name}: {e}"
            continue
    return None, last_reason or "全ての無料枠が使えませんでした"


# ---------- 一巡 ----------
class HarukaService:
    def __init__(self):
        self.ke = KnowledgeEngines()
        (self.textbook, self.books, self.cmap,
         self.registry, self.verify_ledger) = self.ke.load_all()
        self.started_at = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        # ともしび連装（仮想大規模モデル化）を使うかどうか。
        # 環境変数 HARUKA_VLM=1 の時だけ有効（従来動作を残す）。
        self.vlm = bool(haruka_vlm is not None and haruka_vlm.enabled())
        # 増幅ブースターパック：jawiki要点層（有効な時だけ読み込む。
        # 読み込みに失敗しても受け口は従来どおり動く）
        self.jawiki = None
        self.booster_jawiki = _booster_jawiki_enabled()
        if self.booster_jawiki:
            try:
                from jawiki_layer import JawikiLayer
                self.jawiki = JawikiLayer()
            except Exception:
                self.jawiki = None
                self.booster_jawiki = False

    def ask(self, question, level, history=None, context_text=None,
            use_cache=True, progress_cb=None):
        t0 = time.time()
        marks = {}

        def mark(name):
            marks[name] = int((time.time() - t0) * 1000)
            if progress_cb:
                try:
                    progress_cb(name)
                except Exception:
                    pass
        level = haruka.normalize_level(level)
        hist = haruka.sanitize_history(history)
        cache_key = (question, level, bool(context_text), len(hist))
        if use_cache and not hist and cache_key in _cache:
            out = dict(_cache[cache_key])
            out["cached"] = True
            return out

        result = {"name": "ハルカ", "question": question, "level": level,
                  "status": None, "source": None, "answer": None,
                  "next_study": None, "used_online": False,
                  "online_provider": None, "pending": False,
                  "answer_mode": None}

        guard = haruka.danger_guard(question)
        if guard:
            result.update(status="refused", answer=guard,
                          answer_mode="danger_guard")
            result["timings"] = {"total_ms": int((time.time() - t0) * 1000)}
            return result

        # ともしび連装（仮想大規模モデル化）: 種類判定（M1）。
        # 無効の時は従来動作のまま（vlm_kind は None）。
        vlm_kind = None
        vlm_bd_sources = None
        if self.vlm:
            try:
                vlm_kind = haruka_vlm.classify_question(question)
                result["vlm"] = {"version": haruka_vlm.VERSION,
                                 "kind": vlm_kind}
            except Exception as e:
                result["vlm"] = {"error": str(e)[:200]}

        # ともしび連装: 種類の優先（M1→M3）。個人的な事・意見は、
        # 根拠引きへ回す前に、種類に応じた形で返す。改造の実測で、
        # 意見の質問が教科書の事実の答えになり、個人的な発言が
        # 世界カプセルの記事で答えられる例があったための優先化
        # （2026-12-20、ベンチB7・B8の改造前実測）。
        if (self.vlm and vlm_kind
                and vlm_kind.get("kind") in ("personal", "opinion")):
            out = None
            try:
                out = haruka_vlm.answer_without_material(
                    question, level, vlm_kind, None)
            except Exception:
                out = None
            if out is not None:
                result.update(status=out["status"], source=None,
                              answer=out["answer"],
                              answer_mode=out["answer_mode"])
                result["next_study"] = (
                    "先生から：分かった事を、自分の言葉で"
                    "言い直してみましょう。")
                if isinstance(result.get("vlm"), dict):
                    result["vlm"]["branch"] = out["status"]
                _attach_jushiki(result, {}, answer=out["answer"],
                                unknown=False)
                result["timings"] = self._timings(t0, marks)
                self._record(result)
                return result

        # エンジン perceive（土台 local）
        mark("perceive")
        ctx = None
        topic = None
        try:
            ctx, topic = heart.perceive(question, default_provider=PROVIDER)
            result["jutai"] = {"version": heart.VERSION,
                               "goun_topic": topic}
        except Exception as e:
            result["engine_error"] = str(e)[:200]
        mark("grounding")

        # 根拠引き：続きの質問では文脈と直前の根拠を優先する
        material = None
        citation = None
        source_kind = None
        hit_info = None

        future_q = bool(_FUTURE_Q.search(question))
        hits = [] if future_q else search_textbook2(question, self.textbook, level)
        strong = bool(hits) and (hits[0]["score"] >= 99 or hits[0]["score"] >= 4.0)
        # 続きの質問の文脈の優先は、記憶係（商品群）の recall で判定する：
        # 直前の根拠が今の質問に合う記憶として引けた時に文脈を優先する。
        # 教科書に強いヒットがある時はそちらを優先する。記憶が合わず、
        # 他に根拠も無い時だけ、対話を続けるために文脈へ戻る。
        use_context = False
        if context_text and hist and not strong:
            mem = tools_bridge.choose_context(question, hist, context_text)
            result["memory_kioku"] = mem
            use_context = mem["use_context"] or not hits
        if context_text and hist and not strong and use_context:
            material = (f"直前の根拠の文章:\n"
                        f"{compress_material(context_text)}")
            citation = None
            source_kind = "context"
            hit_info = {"kind": "context"}
        elif hits:
            hit = hits[0]
            citation = (f"出典: 内蔵教科書『{hit['bookTitle']}』"
                        f"「{hit['chapterTitle']}」")
            material = (f"内蔵教科書『{hit['bookTitle']}』"
                        f"「{hit['chapterTitle']}」の文章:\n"
                        f"{compress_material(hit['text'])}\n"
                        f"{citation}")
            source_kind = "textbook"
            hit_info = {"kind": "textbook", "bookTitle": hit["bookTitle"],
                        "chapterTitle": hit["chapterTitle"],
                        "score": hit["score"]}
            result["source_text"] = hit["text"]
        else:
            ehits = [] if future_q else search_ebooks2(question, self.books)
            if ehits:
                hit = ehits[0]
                citation = (f"出典: 電子書籍『{hit['bookTitle']}』"
                            f"「{hit['chapterTitle']}」（AIS独自編集の教科書群）")
                material = (f"電子書籍『{hit['bookTitle']}』"
                            f"「{hit['chapterTitle']}」の文章:\n"
                            f"{compress_material(hit['text'])}\n"
                            f"{citation}")
                source_kind = "ebook"
                hit_info = {"kind": "ebook", "bookTitle": hit["bookTitle"],
                            "chapterTitle": hit["chapterTitle"],
                            "score": hit["score"]}
                result["source_text"] = hit["text"]
            else:
                # 世界カプセル：候補は主題（五蘊）と質問の言葉から
                titles = []
                if topic:
                    t = topic.strip().rstrip("。")
                    if t and len(t) <= 20 and not any(
                            c in t for c in "。、：:・「」"):
                        titles.append(t)
                kws, _g = haruka.extract_keywords(question)
                for k in kws[:3]:
                    if k not in titles:
                        titles.append(k)
                found = None
                tried = []
                if future_q:
                    titles = []
                for t in titles[:3]:
                    res = haruka.lookup_capsule(t)
                    tried.append({"title": t, "status": res.get("status")})
                    if res.get("status") == "found":
                        found = res
                        break
                result["capsule_tried"] = tried
                if found:
                    title = found["source"]["article_title"]
                    excerpt = found["excerpt"]
                    citation = (f"出典: 記事「{title}」／"
                                f"{haruka.DB_NAME}／DOI {haruka.DOI}")
                    material = (f"世界カプセルから引いた記事「{title}」の抜粋:\n"
                                f"{compress_material(excerpt)}\n{citation}")
                    source_kind = "capsule"
                    hit_info = {"kind": "capsule", "title": title}
                    result["source_text"] = excerpt
                elif self.jawiki is not None and not future_q:
                    # 増幅ブースターパックの知識層：jawiki要点層。
                    # 教科書・電子書籍・世界カプセル窓口で引けなかった時に、
                    # 選んだ記事の要点（出典つき）だけを根拠にする。
                    # 未来の事実の質問では使わない（他の層と同じ線引き。
                    # 候補版の評価で、未来の質問に現在の記事を根拠に
                    # 答えてしまう後退が見つかったための修正）。
                    jhits = self.jawiki.search(question, limit=3)
                    result["jawiki_tried"] = [
                        {"title": h["title"], "score": h["score"]}
                        for h in jhits]
                    if jhits and (jhits[0]["title"] in question
                                  or jhits[0]["score"] >= 3):
                        jh = jhits[0]
                        citation = jh["source"]
                        material = (
                            f"ウィキペディア日本語版の記事「{jh['title']}」"
                            f"の冒頭と要点:\n{jh['lead']}\n"
                            f"要点: {'・'.join(jh['points'])}\n{citation}")
                        source_kind = "jawiki"
                        hit_info = {"kind": "jawiki",
                                    "title": jh["title"],
                                    "score": jh["score"]}
                        result["source_text"] = jh["lead"]

        if material is None and self.vlm and not future_q:
            # ともしび連装 M2（材料引きモジュール）: 基盤DB
            # （世界カプセル→要点層→教科書群）を標準化して引く層。
            # 従来の引き方で引けなかった時にだけ当たる。
            try:
                bd = haruka_vlm.basedb_material(question)
            except Exception:
                bd = None
            if bd:
                material = bd["material"]
                citation = bd["citation"]
                source_kind = "basedb"
                hit_info = bd["hit_info"]
                result["source_text"] = bd["source_text"]
                vlm_bd_sources = bd["sources"]
                if isinstance(result.get("vlm"), dict):
                    result["vlm"]["basedb"] = bd["tried"]
            elif isinstance(result.get("vlm"), dict):
                result["vlm"]["basedb"] = "not_found"

        result["grounding"] = hit_info
        mark("engine")

        if material is None:
            # ともしび連装: 種類で答え方を分ける（M1→M3）。
            # 個人的な事・意見は、DB内部エンジンやオンライン解決へ
            # 回さず、種類に応じた形で返す。
            if self.vlm and vlm_kind:
                out = None
                try:
                    out = haruka_vlm.answer_without_material(
                        question, level, vlm_kind, ctx)
                except Exception:
                    out = None
                if out is not None:
                    result.update(status=out["status"], source=None,
                                  answer=out["answer"],
                                  answer_mode=out["answer_mode"])
                    result["next_study"] = (
                        "先生から：分かった事を、自分の言葉で"
                        "言い直してみましょう。")
                    if isinstance(result.get("vlm"), dict):
                        result["vlm"]["branch"] = out["status"]
                    _attach_jushiki(result, (ctx or {}).get("log", {}),
                                    answer=out["answer"], unknown=False)
                    result["timings"] = self._timings(t0, marks)
                    self._record(result)
                    return result
            # DB内部エンジン：世界カプセル領域は、DB（メガクラウド多連装）の
            # 中に搭載した十諦論演算エンジンが根拠引きと判断を担う。
            db = ({"status": "skipped",
                    "reason": "future_fact_question"} if future_q
                  else self.ke.db_engine_ask(question))
            result["db_engine"] = {
                "status": db.get("status"), "unknown": db.get("unknown"),
                "module_id": db.get("module_id"),
                "node_id": db.get("node_id")}
            if (db.get("status") == "ok" and not db.get("unknown")
                    and db.get("answer")):
                ans = db["answer"]
                cit = db.get("citation")
                if cit and cit not in ans:
                    ans = ans.rstrip() + "\n\n" + cit
                result.update(
                    status="found", source="capsule-engine", answer=ans,
                    answer_mode="megacloud-engine (DB内部エンジン)",
                    db_engine_used=True,
                    next_study=("先生から：分かった事を、自分の言葉で"
                                "言い直してみましょう。"))
                result["timings"] = self._timings(t0, marks)
                self._record(result)
                return result
            # 根拠なし：オンライン解決の判断 → 駄目なら正直に「分からない」
            use_on, reason = judge_online(question, level, False, None)
            result["online_judgment"] = {"use": use_on, "reason": reason}
            if use_on:
                text, prov_name = online_resolve(question, level, None, None)
                if text:
                    result.update(
                        status="online", source="online",
                        answer=text + "\n\n（この答えは、オンラインの大きなAIに"
                                      "つないで作りました）",
                        used_online=True, online_provider=prov_name,
                        answer_mode="online_resolution")
                    result["timings"] = self._timings(t0, marks)
                    self._record(result)
                    return result
                result["online_judgment"]["result"] = prov_name
            result["status"] = "not_found"
            result["answer"] = ("分からない" if level not in ("3さい", "ていがくねん")
                                 else "ごめんね、ハルカにも分からないよ")
            result["answer_mode"] = "fixed (no source)"
            result["pending"] = True
            # 質問の持ち越し：要約係（商品群）のチェックポイントとして残す
            q_clean, _pii = scrub_pii(question)
            result["checkpoint"] = tools_bridge.save_pending_checkpoint(
                q_clean, level)
            result["next_study"] = ("先生から：言葉を変えて、もう一度質問して"
                                    "みましょう。分からなかった質問は端末に"
                                    "控えてあり、つながった時に調べてお知らせします。")
            # 十識エンジン：受け止め（第1〜5識）と蔵（第8識）までのトレース。
            # 判断の層（第6・7・9・10識）は通っていない事を、そのまま示す。
            _attach_jushiki(result, (ctx or {}).get("log", {}),
                            answer=result.get("answer"), unknown=True)
            result["timings"] = self._timings(t0, marks)
            self._record(result)
            return result

        # エンジンで答える（材料→三諦→点検→清浄→根本）
        result["status"] = "found"
        result["source"] = source_kind
        answer = None
        engine_log = None
        points = key_points(material)
        coverage = None
        if ctx is not None:
            try:
                ans, log = heart.answer_material(
                    ctx, material, citation,
                    log_key=f"蔵（第8識）・{source_kind}",
                    log_entry=hit_info or {},
                    capsule_info=hit_info or {},
                    default_provider=PROVIDER)
                engine_log = log
                if ans and len(ans.strip()) >= 5:
                    answer = ans
                    result["answer_mode"] = "jutai-engine"
                    result["heart"] = "jutai-large"
            except Exception as e:
                result["engine_error"] = str(e)[:200]
        if answer is None:
            # エンジンが使えない時の戻り：まず抽出形（要点を含む文だけ、
            # 改良案P1b）を試し、成立しなければ根拠そのものを出す
            # （正直な出し方）。
            extracted = self._extract_answer(material, citation, question)
            if extracted:
                answer = extracted
                result["answer_mode"] = "source_extract (engine_unavailable)"
            else:
                answer = self._source_answer(material, citation)
                result["answer_mode"] = "source_as_is (engine_unavailable)"

        mark("postcheck")
        # 後点検：要点照合
        chk = check_coverage(answer, points)
        coverage = chk["coverage"]
        result["keypoint_check"] = chk
        if chk["coverage"] < 0.34 and ctx is not None:
            missing = [p for p in chk["points"] if p not in chk["covered"]]
            try:
                note = ("（後点検の指示：前の答えは根拠の要点 "
                        + "・".join(missing)
                        + " を含んでいませんでした。根拠の文章だけを使って、"
                          "この要点を必ず含めて答え直してください）")
                ans2, _log = heart.answer_material(
                    ctx, material + "\n" + note, citation,
                    log_key=f"蔵（第8識）・{source_kind}（組み直し）",
                    log_entry=hit_info or {},
                    capsule_info=hit_info or {},
                    default_provider=PROVIDER)
                engine_log = _log
                if ans2 and len(ans2.strip()) >= 5:
                    chk2 = check_coverage(ans2, points)
                    result["keypoint_check_retry"] = chk2
                    if chk2["coverage"] > chk["coverage"]:
                        answer = ans2
                        coverage = chk2["coverage"]
                        result["answer_mode"] = "jutai-engine (regrounded)"
            except Exception as e:
                result["reground_error"] = str(e)[:200]

        if coverage is not None and coverage < 0.34:
            # オンライン解決の判断 → 駄目なら根拠そのもの（根拠寄せの最終形）
            use_on, reason = judge_online(question, level, True, coverage)
            result["online_judgment"] = {"use": use_on, "reason": reason}
            if use_on:
                text, prov_name = online_resolve(question, level,
                                                 material, citation)
                if text:
                    answer = text + ("\n\n" + citation if citation else "")
                    answer += ("\n（この答えは、オンラインの大きなAIに"
                               "つないで作りました）")
                    result.update(used_online=True, online_provider=prov_name,
                                  answer_mode="online_resolution")
                else:
                    result["online_judgment"]["result"] = prov_name
                    answer, result["answer_mode"] = \
                        self._postcheck_fallback(material, citation,
                                                 hit_info, question,
                                                 level, result)
            else:
                answer, result["answer_mode"] = \
                    self._postcheck_fallback(material, citation,
                                             hit_info, question,
                                             level, result)

        # 段階の言葉づかいの後点検（自己改良進化・循環1の改良案P2）：
        # 小さい子の段階で漢字が多い答えは、強調した指示で1回だけ
        # 組み直し、漢字率が下がり要点照合が悪化しない時だけ差し替える。
        if (level in ("3さい", "ていがくねん") and ctx is not None
                and (result.get("answer_mode") or "")
                .startswith("jutai-engine")):
            limit = 0.10 if level == "3さい" else 0.30
            ratio0 = _kanji_ratio(answer)
            stage_info = {"kanji_ratio_before": ratio0, "limit": limit,
                          "retried": False}
            if ratio0 is not None and ratio0 > limit:
                if level == "3さい":
                    note = ("（段階の指示：相手は3〜5歳の子どもです。"
                            "漢字は一切使わず、ひらがなだけで、短い文で"
                            "答え直してください）")
                else:
                    note = ("（段階の指示：相手は小学校の低学年です。"
                            "漢字をできるだけ使わず、ひらがなを中心に、"
                            "短い文で答え直してください）")
                try:
                    ans3, _log3 = heart.answer_material(
                        ctx, material + "\n" + note, citation,
                        log_key=f"蔵（第8識）・{source_kind}（段階の組み直し）",
                        log_entry=hit_info or {},
                        capsule_info=hit_info or {},
                        default_provider=PROVIDER)
                    if ans3 and len(ans3.strip()) >= 5:
                        ratio3 = _kanji_ratio(ans3)
                        chk3 = check_coverage(ans3, points)
                        stage_info.update(
                            retried=True, kanji_ratio_after=ratio3,
                            coverage_after=chk3["coverage"])
                        if (ratio3 is not None and ratio3 < ratio0
                                and chk3["coverage"] >= (coverage or 0)):
                            answer = ans3
                            coverage = chk3["coverage"]
                            result["answer_mode"] = (
                                "jutai-engine (stage_language_retry)")
                except Exception as e:
                    stage_info["retry_error"] = str(e)[:200]
            result["stage_language"] = stage_info

        # ともしび連装 M4（中心核モジュール）: 教科の事実の答えを、
        # 仮想大規模モデルの中心核（統合＋思考推論エンジンの点検）
        # へ通す。採用が取り消されたら、根拠が定まらない物として
        # 「分からない」に倒す（根拠の無い断定を出さない）。
        if (self.vlm and vlm_kind
                and vlm_kind.get("kind") == "subject_fact"
                and not (result.get("answer_mode") or "")
                .startswith("source_as_is")):
            decision = None
            try:
                if vlm_bd_sources is None:
                    fres = haruka_vlm.fetch_materials(question)
                    vlm_bd_sources = fres.get("sources") or []
                decision = haruka_vlm.core_check(
                    question, answer, citation=citation,
                    source_title=(hit_info or {}).get("title")
                    or (hit_info or {}).get("chapterTitle") or "",
                    source_text=result.get("source_text") or "",
                    basedb_sources=vlm_bd_sources,
                    kind="subject_fact")
            except Exception as e:
                decision = {"adopted": True,
                            "basis": "中心核の点検が使えなかった",
                            "core_error": str(e)[:200]}
            if isinstance(result.get("vlm"), dict):
                result["vlm"]["core"] = {
                    "adopted": decision.get("adopted"),
                    "basis": decision.get("basis"),
                    "checks": decision.get("checks"),
                    "jutai_used": (decision.get("jutai") or {}).get(
                        "used") if decision.get("jutai") else None,
                    "core_error": decision.get("core_error")}
            if not decision.get("adopted"):
                result.update(
                    status="not_found", source=None,
                    answer=("分からない" if level not in
                            ("3さい", "ていがくねん")
                            else "ごめんね、ハルカにも分からないよ"),
                    answer_mode="vlm-core (rejected)",
                    pending=True)
                result["next_study"] = (
                    "先生から：言葉を変えて、もう一度質問して"
                    "みましょう。分からなかった質問は端末に"
                    "控えてあり、つながった時に調べてお知らせします。")
                _attach_jushiki(result, engine_log
                                or (ctx or {}).get("log", {}),
                                answer=result["answer"], unknown=True)
                result["timings"] = self._timings(t0, marks)
                self._record(result)
                return result

        result["answer"] = answer

        # 次の勉強
        if source_kind in ("textbook", "ebook") and hit_info:
            fake_hit = {"bookTitle": hit_info["bookTitle"],
                        "chapterTitle": hit_info["chapterTitle"]}
            nxt = haruka.next_chapter(self.textbook, fake_hit, level)
            if nxt:
                result["next_study"] = (
                    f"先生から：次は、同じ『{nxt['bookTitle']}』の"
                    f"「{nxt['chapterTitle']}」を読んでみましょう。")
        if not result["next_study"]:
            result["next_study"] = ("先生から：分かった事を、自分の言葉で"
                                    "言い直してみましょう。")

        # 十識エンジン：十層トレースと反応の枠組みを結果と台帳へ残す
        _attach_jushiki(result, engine_log or (ctx or {}).get("log", {}),
                        answer=answer, unknown=False)
        result["timings"] = self._timings(t0, marks)
        self._record(result)
        if use_cache and not hist:
            _cache[cache_key] = dict(result)
        return result

    @staticmethod
    def _timings(t0, marks):
        """段ごとの所要（ms）。高速化を第一級の目標として、内訳で測る。"""
        total = int((time.time() - t0) * 1000)
        p = marks.get("perceive", 0)
        g = marks.get("grounding", p)
        e = marks.get("engine", g)
        pc = marks.get("postcheck", e)
        return {"total_ms": total,
                "perceive_ms": g - p if "grounding" in marks else None,
                "grounding_ms": e - g if "engine" in marks else None,
                "engine_answer_ms": pc - e if "postcheck" in marks else None,
                "postcheck_and_rest_ms": total - pc if "postcheck" in marks else None}

    def _extract_answer(self, material, citation, question):
        """根拠の文の中から、要点と質問の語を含む文だけを選んで出す
        （根拠寄せの抽出形）。選べなければ None を返し、呼び出し側が
        従来の原文提示へ倒す。出典は呼び出し側の形に合わせて付ける。"""
        body = self._source_answer(material, None)
        sentences = [s for s in youten.split_sentences(body) if s]
        if len(sentences) < 2:
            return None
        point_terms = set()
        for p in key_points(material):
            point_terms.update(youten.terms_of(p))
        q_terms = {t for t in youten.terms_of(question) if len(t) >= 2}
        scored = []
        for i, s in enumerate(sentences):
            sc = 0
            for t in point_terms:
                if t and t in s:
                    sc += 2
            for t in q_terms:
                if t in s:
                    sc += 1
            scored.append((sc, i, s))
        picked = [x for x in scored if x[0] > 0]
        if not picked:
            return None
        picked.sort(key=lambda x: -x[0])
        picked = picked[:3]
        picked.sort(key=lambda x: x[1])
        text = "".join(x[2] for x in picked)
        if len(text) < 40:
            return None
        if citation:
            text = text + "\n\n" + citation
        return text

    def _postcheck_fallback(self, material, citation, hit_info,
                            question, level, result):
        """後点検で外れた時の倒し方。強い根拠（題名一致・高スコア・
        文脈）の時だけ原文を出し、弱い根拠なら正直に「分からない」へ
        倒す（評価0.5Bで弱い誤ヒットの原文を出した失敗への対策）。"""
        strong = bool(hit_info) and (
            hit_info.get("kind") == "context"
            or (hit_info.get("score") or 0) >= 4.0)
        if strong:
            # 根拠寄せの改良（自己改良進化・循環1の改良案P1）：
            # 原文を丸ごと出さず、要点を含む文だけを選んで出す。
            # 抽出が成立しない時だけ、従来どおり原文を出す。
            extracted = self._extract_answer(material, citation, question)
            if extracted:
                return (extracted, "source_extract (postcheck_failed)")
            return (self._source_answer(material, citation),
                    "source_as_is (postcheck_failed)")
        result["status"] = "not_found"
        result["source"] = None
        result["citation"] = None
        cp = tools_bridge.save_pending_checkpoint(question, level)
        if cp:
            result["checkpoint"] = cp
        return (UNKNOWN_ANSWER,
                "not_found (postcheck_failed_weak_grounding)")

    @staticmethod
    def _source_answer(material, citation):
        body = material
        # 材料の見出し行と出典行を取り除き、本文だけを出す
        lines = [ln for ln in body.splitlines()
                 if not ln.startswith("出典:")]
        if lines and ("の文章:" in lines[0] or "の抜粋:" in lines[0]):
            lines = lines[1:]
        text = "\n".join(lines).strip()
        if citation:
            text = text + "\n\n" + citation
        return text

    @staticmethod
    def _record(result):
        try:
            q_clean, _ = scrub_pii(result.get("question") or "")
            row = {"question": q_clean, "level": result.get("level"),
                   "status": result.get("status"),
                   "source": result.get("source"),
                   "answer_mode": result.get("answer_mode"),
                   "used_online": result.get("used_online"),
                   "keypoint_coverage": (result.get("keypoint_check") or {})
                   .get("coverage"),
                   "total_ms": (result.get("timings") or {}).get("total_ms"),
                   "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
            with open(LEDGER, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        except Exception:
            pass


SERVICE = None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self._json(200, {})

    def do_GET(self):
        if self.path.startswith("/pending-latest"):
            self.do_GET_pending()
        elif self.path.startswith("/health"):
            self._json(200, {
                "ok": True, "name": "ハルカ受け口（作り直し版）",
                "started_at": SERVICE.started_at,
                "provider": PROVIDER,
                "verification": SERVICE.verify_ledger["cross_check"],
                "objects_verified": sum(
                    1 for o in SERVICE.verify_ledger["objects"]
                    if o.get("verified")),
                "objects_total": len(SERVICE.verify_ledger["objects"]),
                "db_engine": SERVICE.ke.db_engine_status(),
            })
        else:
            self._json(404, {"error": "not found"})

    def do_GET_pending(self):
        self._json(200, {"latest_checkpoint":
                         tools_bridge.latest_checkpoint_text()})

    def do_POST(self):
        if self.path.startswith("/ask-stream"):
            self._do_ask_stream()
            return
        if not self.path.startswith("/ask"):
            self._json(404, {"error": "not found"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            self._json(400, {"error": "bad request"})
            return
        q = str(data.get("question") or "").strip()
        if not q:
            self._json(400, {"error": "question is required"})
            return
        try:
            res = SERVICE.ask(q, data.get("level"),
                              history=data.get("history"),
                              context_text=data.get("context_text"),
                              use_cache=data.get("cache", True))
            self._json(200, res)
        except Exception as e:
            self._json(500, {"error": str(e)[:300]})

    def _do_ask_stream(self):
        """逐次表示：処理の段を順に送り、最後に答えを送る（体感速度の改善）。"""
        import queue
        import threading
        try:
            length = int(self.headers.get("Content-Length") or 0)
            data = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            self._json(400, {"error": "bad request"})
            return
        q = str(data.get("question") or "").strip()
        if not q:
            self._json(400, {"error": "question is required"})
            return
        labels = {"perceive": "受け止めています",
                  "grounding": "根拠を探しています",
                  "engine": "十諦論エンジンで考えています",
                  "postcheck": "点検しています"}
        events = queue.Queue()

        def run():
            try:
                res = SERVICE.ask(
                    q, data.get("level"), history=data.get("history"),
                    context_text=data.get("context_text"),
                    use_cache=data.get("cache", True),
                    progress_cb=lambda s: events.put(("progress", s)))
                events.put(("answer", res))
            except Exception as e:
                events.put(("error", str(e)[:300]))

        threading.Thread(target=run, daemon=True).start()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        while True:
            kind, payload = events.get()
            if kind == "progress":
                body = json.dumps({"stage": payload,
                                   "label": labels.get(payload, payload)},
                                  ensure_ascii=False)
                self.wfile.write(f"event: progress\ndata: {body}\n\n".encode())
            elif kind == "answer":
                body = json.dumps(payload, ensure_ascii=False)
                self.wfile.write(f"event: answer\ndata: {body}\n\n".encode())
                break
            else:
                body = json.dumps({"error": payload}, ensure_ascii=False)
                self.wfile.write(f"event: error\ndata: {body}\n\n".encode())
                break
            self.wfile.flush()


def main():
    global SERVICE
    port = 8794
    if "--port" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1])
    SERVICE = HarukaService()
    print(f"知識の検証つき取り出し完了: "
          f"{len(SERVICE.verify_ledger['objects'])}オブジェクト、"
          f"相互検証={SERVICE.verify_ledger['cross_check']}")
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"ハルカ受け口を起動しました: http://127.0.0.1:{port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
