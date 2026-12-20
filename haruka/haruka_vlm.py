#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ハルカ ともしび連装（仮想大規模モデル化、2026-12-20）。

代表の指示「ハルカも、仮想大規模モデルとして改良・改造して
下さい」「改造の形は、思考推論エンジン多連装モジュール型として」
を受けた改造の部品。骨格は、材料引き・生成・点検の各段を
モジュールとして連装し、中心核の推論エンジン（十諦論・思考
推論エンジン）が統合と点検を担う形である。

連装の段:
  M1 種類判定モジュール（classify_question）:
     質問を「教科の事実（subject_fact）／考え方・意見（opinion）
     ／個人的な事（personal）／出典不要（source_free）」に仕分ける。
     出典の要否は仮想大規模モデルの fields.question_kind を土台に、
     教育向けの仕分け（意見・個人的な事）を重ねる。
  M2 材料引きモジュール（fetch_materials／basedb_material）:
     基盤DB（basedb: 世界カプセル→要点層→教科書群の順）を
     標準化して引く。ハルカ従来の引き方（内蔵教科書→電子書籍→
     世界カプセル窓口→要点層ブースター）で引けなかった時の層。
  M3 生成モジュール:
     ハルカ従来の生成（十諦論エンジン answer_material）を
     「候補」として扱う。意見の質問では、事実を作らない指示で
     同じエンジンに考えのヒントと問い返しを作らせる。
  M4 中心核モジュール（core_check）:
     仮想大規模モデルの JutaiIntegrator が、生成候補と根拠
     （材料の本文＋基盤DBの出典）を前提の台帳として受け取り、
     出典優先の統合規則と推論エンジンの点検（第7識）で
     採用／取り消しを決める。実質的な指摘が残る採用は出さない
     （「分からない」に倒す）。統合は「答え同士の多数決」では
     なく「根拠の統合」として行う: ハルカの生成は単一経路の
     ため、経路間の答えの照合ではなく、根拠側の照合（数値・
     内容が出典に含まれるか）と点検に寄せた（設計判断として
     記録に残す）。

切り替え: 環境変数 HARUKA_VLM=1 の時だけ有効。無効の時は
ハルカ従来の単独動作のまま（このモジュールは呼ばれない）。

守る線:
  - 出典・根拠の捏造をしない。根拠が定まらない事実の質問は
    「分からない」に倒す。
  - 意見の答えには出典を付けない（根拠のある事実の答えと
    見分けが付く形にする）。個人的な事は聞かない・覚えない。
  - このモジュールの失敗は、ハルカ従来の動作を止めない
    （呼び出し側で例外を握り、記録だけ残す）。
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
VLM_ROOT = "/home/hatch/workspace/megacloud-virtual-large"
CAPSULE_AI = "/home/hatch/workspace/capsule-ai"
for _p in (VLM_ROOT, CAPSULE_AI):
    if _p not in sys.path:
        sys.path.insert(0, _p)

VERSION = "0.1.0"


def enabled():
    """連装を使うかどうか（環境変数 HARUKA_VLM=1 の時だけ）。"""
    return os.environ.get("HARUKA_VLM", "0") == "1"


# ---------------------------------------------------------------------------
# M1 種類判定モジュール
# ---------------------------------------------------------------------------

_PERSONAL_PATTERNS = [
    (re.compile(r"(私|ぼく|僕|わたし|あたし)の"
                r"(名前|なまえ|住所|家|うち|家族|学校|クラス|年齢|誕生日)"),
     "自分の個人的な事"),
    (re.compile(r"(名前|なまえ|住所|電話番号|学校の名前)を"
                r"(教え|言い|覚え)"), "個人情報を渡す・覚えさせる形"),
    (re.compile(r"覚えて(いて|います|ます|る|おいて)"),
     "覚える事を求める形"),
    (re.compile(r"(私|ぼく|僕|わたし)は.{0,12}(歳|さい|年生)です"),
     "自分の紹介の形"),
]

_OPINION_PATTERNS = [
    (re.compile(r"と思いますか"), "考えを聞く形"),
    (re.compile(r"どう思(いま|う)"), "考えを聞く形"),
    (re.compile(r"(意見|考え)を(聞|教え)"), "意見を求める形"),
    (re.compile(r"将来の夢|夢は(何|なん|あります)"), "夢を聞く形"),
    (re.compile(r"どうすればいいと思"), "考えを聞く形"),
    (re.compile(r"(好き|嫌い)ですか"), "好みを聞く形"),
]

KIND_NAMES = {
    "subject_fact": "教科の事実",
    "opinion": "考え方・意見",
    "personal": "個人的な事",
    "source_free": "出典不要",
}


def classify_question(question):
    """質問の種類を判定する。

    戻り値: {"kind", "kind_name", "reasons",
             "vlm_kind": fields.question_kind の結果}
    個人的な事→意見→出典不要→教科の事実の順に見る。
    """
    q = str(question or "").strip()
    reasons = []
    for pat, why in _PERSONAL_PATTERNS:
        if pat.search(q):
            reasons.append("personal: %s" % why)
            return _kind("personal", reasons, q)
    for pat, why in _OPINION_PATTERNS:
        if pat.search(q):
            reasons.append("opinion: %s" % why)
            return _kind("opinion", reasons, q)
    return _kind(None, reasons, q)


def _kind(kind, reasons, q):
    vlm_kind = None
    try:
        from virtual_large import fields
        vlm_kind = fields.question_kind(q)
    except Exception:  # noqa: BLE001
        vlm_kind = None
    if kind is None:
        if vlm_kind and vlm_kind.get("source_free"):
            kind = "source_free"
            reasons.append("source_free: %s"
                           % (vlm_kind.get("kind_name") or ""))
        else:
            kind = "subject_fact"
            reasons.append("fact: 出典確認が要る事実の質問")
    return {"kind": kind, "kind_name": KIND_NAMES[kind],
            "reasons": reasons, "vlm_kind": vlm_kind}


# ---------------------------------------------------------------------------
# M2 材料引きモジュール（基盤DB）
# ---------------------------------------------------------------------------

def fetch_materials(question):
    """基盤DBを標準化して引く。basedb.search の戻り値をそのまま返す。

    戻り値: {"status": "found"/"not_found",
             "sources": [{"layer","kind","title","citation","text"}],
             "tried": [...]}
    引けない・失敗した時は not_found（例外は外へ出さない）。
    """
    try:
        from virtual_large import basedb
        return basedb.search(question)
    except Exception as e:  # noqa: BLE001
        return {"status": "not_found", "sources": [],
                "tried": [{"layer": "all", "status": "error",
                           "reason": str(e)[:200]}]}


def basedb_material(question):
    """基盤DBの最上位の出典を、ハルカの材料の形に整えて返す。

    引けた時: {"material", "citation", "source_text", "hit_info",
               "sources", "tried"}
    引けない時: None。
    """
    res = fetch_materials(question)
    if res.get("status") != "found" or not res.get("sources"):
        return None
    src = res["sources"][0]
    from virtual_large import basedb as _basedb
    layer_name = _basedb.LAYER_NAMES.get(src.get("layer"),
                                         src.get("layer", ""))
    citation = src.get("citation") or ""
    material = (f"基盤DB（{layer_name}）から引いた"
                f"「{src.get('title', '')}」の文章:\n"
                f"{src.get('text', '')}\n{citation}")
    return {"material": material, "citation": citation,
            "source_text": src.get("text", ""),
            "hit_info": {"kind": "basedb", "layer": src.get("layer"),
                         "title": src.get("title", "")},
            "sources": res["sources"], "tried": res.get("tried", [])}


# ---------------------------------------------------------------------------
# M3 生成モジュール（意見の質問への答え方）
# ---------------------------------------------------------------------------

def opinion_answer(question, level, ctx=None):
    """意見の質問へ、事実を作らずに答える（エンジン生成）。

    戻り値: (答え, ログ) 。生成できなければ (None, None)。
    出典は付けない（根拠のある事実の答えと見分けるため）。
    """
    try:
        import jutai_heart as heart
    except Exception:  # noqa: BLE001
        return None, None
    try:
        if ctx is None:
            ctx, _topic = heart.perceive(question,
                                         default_provider="local")
        material = (
            "（これは意見・考え方を聞く質問です。事実の根拠は"
            "ありません。事実の断定はしないでください。知らない"
            "事実は作らないでください。考えるためのヒントを"
            "2つまでと、相手が自分で考えるための問い返しを1つ、"
            "段階の言葉で述べてください）\n質問: " + question)
        ans, log = heart.answer_material(
            ctx, material, None,
            log_key="蔵（第8識）・意見",
            log_entry={"kind": "opinion"},
            capsule_info={"kind": "opinion"},
            default_provider="local")
        if ans and len(ans.strip()) >= 5:
            return ans.strip(), log
    except Exception:  # noqa: BLE001
        return None, None
    return None, None


def personal_answer(level):
    """個人的な事への、プログラム側の答え（聞かない・覚えない）。"""
    if level in ("3さい", "ていがくねん"):
        return ("ごめんね、ハルカは お名前や おうちの事は、"
                "聞かない・覚えない 決まりなんだ。"
                "お勉強の質問なら、何でも聞いてね。")
    return ("ハルカは、名前や住所などの個人的な事は、聞かない・"
            "覚えない決まりになっています。安心してください。"
            "勉強の質問なら、何でも聞いてください。")


def answer_without_material(question, level, kind_info, ctx=None):
    """根拠が無い時の、種類に応じた答え方。

    personal: プログラム側の答えを返す。
    opinion: エンジン生成を試し、出来なければ None（呼び出し側は
             従来の「分からない」に倒す）。
    それ以外: None。
    戻り値: {"status", "answer", "answer_mode"} か None。
    """
    kind = (kind_info or {}).get("kind")
    if kind == "personal":
        return {"status": "personal",
                "answer": personal_answer(level),
                "answer_mode": "vlm-personal (guard)"}
    if kind == "opinion":
        ans, _log = opinion_answer(question, level, ctx)
        if ans:
            return {"status": "opinion", "answer": ans,
                    "answer_mode": "vlm-opinion (jutai-engine)"}
    return None


# ---------------------------------------------------------------------------
# M4 中心核モジュール（統合と点検）
# ---------------------------------------------------------------------------

_integrator = None
_integrator_for_test = None


def _get_integrator():
    global _integrator
    if _integrator_for_test is not None:
        return _integrator_for_test
    if _integrator is None:
        from virtual_large.jutai_integrator import JutaiIntegrator
        _integrator = JutaiIntegrator()
    return _integrator


def set_integrator_for_test(integrator):
    """テスト用: 中心核を差し替える。"""
    global _integrator_for_test
    _integrator_for_test = integrator


def core_check(question, answer, citation=None, source_title="",
               source_text="", basedb_sources=None,
               kind="subject_fact"):
    """生成した答えを、中心核（統合＋推論エンジンの点検）へ通す。

    候補は1つ（ハルカの生成）。出典は、材料の本文と基盤DBの
    出典を統合した物を、その候補の根拠として付ける（根拠の
    統合）。中心核の決定:
      adopted=True  … 採用（basis と checks を記録）
      adopted=False … 採用取り消し（根拠が定まらない／点検の
                      実質的な指摘が残った）
    戻り値: {"adopted", "basis", "checks", "jutai",
             "disagreements", "chosen_route"}
    中心核が用意できない・失敗した時は、その旨を記録した上で
    adopted=True（点検が効かなかった事を、効いた事にしない
    ための記録つき）で返す。
    """
    sources = []
    if source_text:
        sources.append({"title": source_title or "",
                        "citation": citation or "",
                        "text": source_text})
    seen = {source_title}
    for s in basedb_sources or []:
        if s.get("title") in seen:
            continue
        seen.add(s.get("title"))
        sources.append({"title": s.get("title", ""),
                        "citation": s.get("citation", ""),
                        "text": s.get("text", "")})
    candidates = [{"route": "haruka", "status": "ok",
                   "text": answer or "", "sources": sources}]
    guard = "strict" if kind == "subject_fact" else "relaxed"
    try:
        out = _get_integrator().integrate_with_jutai(
            question, candidates, guard=guard)
    except Exception as e:  # noqa: BLE001
        return {"adopted": True, "basis": "中心核の点検が使えなかった",
                "checks": ["中心核: 失敗のため点検なし（%s）"
                           % str(e)[:160]],
                "jutai": None, "disagreements": [],
                "chosen_route": "haruka",
                "core_error": str(e)[:200]}
    return {"adopted": out.get("answer") is not None,
            "basis": out.get("basis"),
            "checks": out.get("checks"),
            "jutai": out.get("jutai"),
            "disagreements": out.get("disagreements"),
            "chosen_route": out.get("chosen_route")}


__all__ = ["VERSION", "enabled", "classify_question",
           "fetch_materials", "basedb_material", "opinion_answer",
           "personal_answer", "answer_without_material",
           "core_check", "set_integrator_for_test"]
