# -*- coding: utf-8 -*-
"""
しおり × 仮想大規模モデル（ともしび）接続（2026-12-20、代表の指示）。

改造の形（代表の補足 2026-12-20 18:19）:
「思考推論エンジン多連装モジュール型」――材料引き・生成・点検の
各段をモジュールとして連装し、中心核の思考推論エンジン
（十諦論エンジン）が統合と点検を担う形。あかり（ais-agent）と
共通の骨格:

  段1 材料引きモジュール : 世界カプセル（基盤DBの正本の層）
  段2 生成モジュール     : 材料ごとの答え作り（この接続では
                           Gemini。あかりでは芯と手元モデル）
  段3 中心核             : 思考推論エンジン（JutaiIntegrator。
                           出典優先の照合で統合し、思考推論
                           エンジンの点検を重ねる）
  段4 記録               : 統合の根拠・食い違い・点検を残す

しおりの従来動作は「最初に引けた記事1つ」から答えを作る形だった。
この接続を有効にすると（環境変数 SHIORI_VLM=1）:

  1. 候補タイトルから引けた材料を、全部集める（従来は最初の1つ）。
  2. 主題の歯止め（言い換え吸収つき。virtual_large.topic_expand）で、
     主題を取り違えた材料を落とす。
  3. 材料ごとに、その抜粋だけを根拠に答えの候補を作る。
  4. 仮想大規模モデルの統合（出典優先の照合）と、十諦論エンジン
     （思考推論エンジン）の点検を通す（JutaiIntegrator）。
     - 出典のある答え同士が一致し、照合を通れば、その答えを出す。
     - 食い違って照合でも1つに定まらなければ、「分からない」に
       倒す（多数決では決めない。出典の捏造はしない）。
  5. 採用された候補の出典を付けて返す。

従来動作（SHIORI_VLM を付けない時）は変えない。VLM 側で例外が
起きた時は、呼び出し側（ask.py）が従来動作へ戻る。
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.expanduser("~"),
                                "workspace", "megacloud-virtual-large"))
try:
    from virtual_large.fields import question_focus
    from virtual_large.jutai_integrator import JutaiIntegrator
    from virtual_large.topic_expand import (question_segments,
                                            source_on_topic_wide)
    _IMPORT_ERROR = None
except Exception as e:  # noqa: BLE001
    JutaiIntegrator = None
    source_on_topic_wide = None
    question_segments = None
    question_focus = None
    _IMPORT_ERROR = "%s: %s" % (type(e).__name__, e)

# 「誰が作ったか」を聞く質問で、主題の末尾に来る役割の語。
# 例：「銀河鉄道の夜の作者は誰ですか？」では、候補タイトル
# 「宮沢賢治」の記事の冒頭に「銀河鉄道」も「作者」も出てこない
# ため、本文の語だけの歯止めでは正しい材料まで落ちる。この形の
# 質問に限り、歯止めで全部落ちた時はタイトル候補そのものを
# 主題とのつながりとして残す（正しさの歯止めは、統合段の
# 出典照合が担う）。
ROLE_HEADS = {"作者", "作曲者", "作詞者", "発明者", "創設者", "開発者",
              "設計者", "監督", "生みの親", "発見者"}


def _on_topic(question, material):
    """しおり側の主題の歯止め。

    本判定は言い換え吸収つきの歯止め（source_on_topic_wide）。
    予備の判定：しおりの材料は、質問の主題そのものを指す
    タイトル候補から引いた物に限られるため、主題の語の取り方
    がずれる質問（「銀河鉄道の夜の作者は誰ですか？」では主題の
    語が「作者」になり、記事「銀河鉄道の夜」が落ちる）では、
    質問の断片のどれかが題名か抜粋の冒頭に含まれているかでも
    確かめる（あかり側の意見の質問への予備判定と同じ考え方）。
    """
    src = {"title": material.get("title", ""),
           "text": material.get("excerpt", "")}
    if source_on_topic_wide(question, src):
        return True
    hay = "%s\n%s" % (src["title"], src["text"][:800])
    return any(s in hay for s in question_segments(question))


def vlm_enabled():
    """環境変数 SHIORI_VLM=1 の時だけ有効（従来動作が既定）。"""
    return os.environ.get("SHIORI_VLM", "0") == "1"


def available():
    return JutaiIntegrator is not None


def answer_with_vlm(question, materials, body_maker, integrator=None):
    """材料の列を統合・点検して答える。

    materials: [{"title", "excerpt", "citation"}]（引けた材料）
    body_maker: (question, title, excerpt) -> 答え本文（出典表記なし）
    戻り値: (answer or None, record)
      answer が None の時は「定まらない（分からないに倒す）」。
    """
    record = {"used": True,
              "skeleton": "思考推論エンジン多連装モジュール型",
              "stages": ["材料引き（世界カプセル）",
                         "生成（材料ごと）",
                         "中心核（思考推論エンジン：統合と点検）",
                         "記録"],
              "materials": len(materials),
              "on_topic": 0, "off_topic_titles": [], "basis": None,
              "disagreements": [], "checks": [], "jutai": None}
    if not available():
        raise RuntimeError("仮想大規模モデルを読み込めませんでした: %s"
                           % _IMPORT_ERROR)
    # 主題の歯止め（言い換え吸収つき＋断片の予備判定）
    kept = []
    for m in materials:
        if _on_topic(question, m):
            kept.append(m)
        else:
            record["off_topic_titles"].append(m.get("title", ""))
    if not kept and materials:
        # 役割を聞く質問（「Xの作者は誰ですか？」）では、正しい
        # 材料の本文冒頭に主題の語が出てこない事がある。全部落ちた
        # 時に限り、タイトル候補を主題とのつながりとして残す。
        try:
            _terms = question_focus(question)
            head = _terms[-1] if _terms else ""
        except Exception:  # noqa: BLE001
            head = ""
        if head in ROLE_HEADS:
            kept = list(materials)
            record["off_topic_titles"] = []
            record["guard_fallback"] = "role_question"
    record["on_topic"] = len(kept)
    if not kept:
        record["basis"] = "引けた材料が全て主題と合わなかった"
        return None, record
    # 材料ごとに候補を作る（抜粋だけを根拠にする）
    candidates = []
    for i, m in enumerate(kept):
        body = body_maker(question, m["title"], m["excerpt"])
        candidates.append({
            "route": "capsule-%d" % (i + 1),
            "status": "ok",
            "text": body,
            "sources": [{"title": m["title"], "text": m["excerpt"],
                         "citation": m["citation"]}],
        })
    integrator = integrator or JutaiIntegrator()
    res = integrator.integrate_with_jutai(question, candidates)
    record["basis"] = res.get("basis")
    record["disagreements"] = res.get("disagreements") or []
    record["checks"] = res.get("checks") or []
    jt = res.get("jutai") or {}
    record["jutai"] = {"used": jt.get("used"), "error": jt.get("error"),
                       "check_issues": jt.get("check_issues") or []}
    if res.get("answer") is None:
        return None, record
    answer = res["answer"]
    # 採用された候補の出典を付ける（既に含まれていれば付けない）
    citation = None
    for cand in candidates:
        if cand["route"] == res.get("chosen_route"):
            citation = cand["sources"][0]["citation"]
            break
    if citation is None and res.get("sources"):
        citation = res["sources"][0].get("citation")
    if citation and citation not in answer:
        answer = answer.rstrip() + "\n\n" + citation
    record["chosen_route"] = res.get("chosen_route")
    return answer, record


__all__ = ["vlm_enabled", "available", "answer_with_vlm"]
