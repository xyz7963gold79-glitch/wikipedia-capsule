# -*- coding: utf-8 -*-
"""
思考推論エンジン接続 ― 仮想大規模モデルの「統合と点検」を、
十諦論の思考推論エンジン（jutai-large、v0.10.0）へ接続する
多連装モジュール。

2026-12-20、代表の指示「十諦論アーキテクチャエンジンを、
多連装モジュール型として使ってください」を受けて追加した。
従来の統合（integrate.py）は規則だけの部品だった。本モジュールは
その上に、思考推論エンジンの段取り（前提の台帳→三諦→点検→
清浄→根本）を重ね、統合の結果を点検させる。

進め方（設計決定 2026-12-19 は崩さない）:
  1. 採用候補の決定は、従来どおり出典優先の規則（integrate）が
     担う。多数決にしない。出典のある答えを優先し、出典照合で
     定まらなければ「分からない」に倒す。この決定を、推論
     エンジン側の文章生成で上書きする事はしない。
  2. 各経路の答えと出典は「前提の台帳」の材料として推論
     エンジンへ渡す（台帳に無い事を根拠として示さない、という
     思考推論エンジンの決めに従う）。採用候補とその根拠も
     材料に含める。
  3. 推論エンジンの点検（第7識）で指摘が残った時は、採用を
     取り消して「分からない」に倒し、指摘を記録する。
     推論エンジンが「分からない」・未完走・例外の時は、その
     理由を記録した上で、規則側の決定をそのまま使う
     （点検が効かなかった事を、効いた事にはしない）。
     v0.7.0 で、指摘の仕分けを足した: 採用した答えに含まれる
     内容語その物だけの短い指摘（「東京」の反復等）は問題の
     言明ではないため、採用を取り消さず記録にだけ残す。
     問題を示す言葉を含む指摘・文の形の指摘・答えに無い語の
     指摘は、従来どおり実質的な指摘として扱う
     （classify_check_issues）。

土台の差し替え口:
  engine に思考推論エンジン互換の物（reason を持つ物）を渡せる。
  テストでは疑似のエンジンを渡す。渡さなければ、jutai-large の
  ReasoningEngine を手元の小モデル（local）で作る。
"""
import os
import sys

from .integrate import integrate

_WS = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
JUTAI_DIR = os.path.join(_WS, "jutai-large")

INTEGRATOR_NAME = "jutai"
ENGINE_KIND = "十諦論・思考推論エンジン（jutai-large）"

# --- 点検の指摘の仕分け（v0.7.0） ---------------------------------------
#
# 実測（首都の質問）で、点検（第7識）が「東京／東京／東京」の
# ように、採用した答えに含まれる内容語その物を指摘として返し、
# 正しい採用まで取り消される例が確認された。点検の指摘は土台の
# モデルが文章で出す物で、問題を言い表した文とは限らない。
# そこで、指摘を次の2つに仕分ける:
#
#   - 実質的な指摘: 問題を示す言葉（矛盾・食い違い・誤り・
#     根拠なし・出典なし・不一致・不足・確認できない等）を含む
#     物、文の形をした物、短い断片でも採用した答えの中に現れ
#     ない物（答えに欠けた語を指している可能性がある）。
#     → 従来どおり、残れば採用を取り消す。
#   - 内容語の反復: 短い断片で、採用した答えの中にそのまま
#     現れる語だけの物。問題の言明ではないため、採用は取り
#     消さず、記録にだけ残す。
#
# 仕分けに迷う形（文らしい物、問題の言葉を含む物）は実質的な
# 指摘側に倒す。出典のある事実同士の食い違いを「分からない」
# へ倒す規則側の原則は、この仕分けでは変えていない。

_PROBLEM_MARKERS = (
    "矛盾", "食い違", "誤", "間違", "根拠がな", "根拠なし", "根拠の不足",
    "出典がな", "出典なし", "出典の不足", "不一致", "不足", "不明",
    "確認でき", "確認ができ", "異な", "違っ", "違う", "問題", "欠け",
    "欠落", "含まれていない", "含まれてない", "反し", "反する",
    "おかし", "不適切", "不十分", "未確認", "証明でき", "示されていない",
    "示されず", "基づいていない", "基づかない", "根拠", "出典",
)
_SENTENCE_HINTS = ("。", "、", "です", "ます", "である", "ではない",
                   "ない", "なかった", "すべき", "ため")


def _is_substantive_issue(issue, answer_text):
    """点検の指摘1件が、実質的な指摘（採用を取り消す対象）か。"""
    text = str(issue or "").strip()
    if not text:
        return False
    if any(m in text for m in _PROBLEM_MARKERS):
        return True
    if len(text) >= 16 or any(h in text for h in _SENTENCE_HINTS):
        return True  # 文の形をした指摘は、問題を言い表したと見る
    # 短い断片: 採用した答えの中にそのまま現れる語は、内容語の
    # 反復であり問題の言明ではない。答えに現れない断片は、
    # 欠けた内容を指している可能性があるため実質側に倒す。
    if answer_text and text in answer_text:
        return False
    return True


def classify_check_issues(issues, answer_text):
    """指摘の列を (実質的な指摘, 内容語の反復) に仕分ける。

    重複は除く（「東京／東京／東京」は1件として扱う）。
    """
    blocking, echoes = [], []
    for raw in issues or []:
        text = str(raw or "").strip()
        if not text:
            continue
        target = blocking if _is_substantive_issue(
            text, answer_text) else echoes
        if text not in target:
            target.append(text)
    return blocking, echoes


def _default_engine():
    """jutai-large の ReasoningEngine を、手元モデルで作る。

    前提の出どころは呼び出し側の材料だけにする（内の蔵は引か
    ない）。この接続では、前提は各経路の答えと出典に限るため。
    """
    if JUTAI_DIR not in sys.path:
        sys.path.insert(0, JUTAI_DIR)
    import providers as jutai_providers
    from jutai_engine.reasoning import ReasoningEngine
    return ReasoningEngine(
        config={"default_provider": "local"},
        provider_factory=jutai_providers.get_provider,
        premise_source=lambda question: [])


def _field(obj, name, default=None):
    """オブジェクト属性／辞書キーのどちらからでも値を取る。"""
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


class JutaiIntegrator:
    """出典優先の統合へ、思考推論エンジンの点検を重ねる部品。

    engine: 思考推論エンジン互換の物。None の時は初回の利用時に
    _default_engine で作る（作れなければ、その旨を記録して
    規則側の決定だけを使う）。
    """

    def __init__(self, engine=None):
        self._engine = engine
        self._engine_error = None

    def _get_engine(self):
        if self._engine is not None:
            return self._engine
        if self._engine_error is not None:
            return None
        try:
            self._engine = _default_engine()
        except Exception as exc:  # 読めない・作れない時は記録して継続
            self._engine_error = "%s: %s" % (type(exc).__name__, exc)
            return None
        return self._engine

    def status(self):
        return {"integrator": INTEGRATOR_NAME, "engine": ENGINE_KIND,
                "jutai_dir": JUTAI_DIR,
                "engine_ready": self._engine is not None,
                "engine_error": self._engine_error}

    @staticmethod
    def _premises(question, ok_candidates, base):
        """各経路の答えと出典を、前提の台帳の材料（文字列）にする。"""
        premises = []
        for cand in ok_candidates:
            mark = "出典あり" if cand.get("sources") else "出典なし"
            premises.append("経路「%s」の答え（%s）：%s"
                            % (cand["route"], mark,
                               (cand.get("text") or "").strip()))
            for src in cand.get("sources") or []:
                if src.get("text"):
                    premises.append(
                        "経路「%s」の出典「%s」の本文：%s"
                        % (cand["route"], src.get("title", ""), src["text"]))
        if base.get("answer") is not None:
            premises.append(
                "出典優先の照合による採用候補：経路「%s」の答え"
                "（根拠：%s）" % (base.get("chosen_route"), base.get("basis")))
        else:
            premises.append(
                "出典優先の照合では、答えは1つに定まらなかった"
                "（根拠：%s）" % base.get("basis"))
        return premises

    @staticmethod
    def _citation_of(candidates, route):
        for cand in candidates:
            if cand.get("route") == route:
                for src in cand.get("sources") or []:
                    if src.get("citation"):
                        return src["citation"]
        return None

    def integrate_with_jutai(self, question, candidates, route_order=None,
                             question_numbers=frozenset(),
                             guard="strict", kind=None):
        """候補を統合し、思考推論エンジンの点検を重ねて返す。

        戻り値は integrate と同じ形に、"jutai" の記録を足した物。

        guard／kind は integrate へそのまま渡す（出典が要らない
        種類の質問では、守りを緩めた統合になる）。出典不要の
        種類（guard="relaxed"）では、点検の指摘は記録に残すが
        採用の取り消しはしない（v0.6.0。出典確認が要る質問では
        従来どおり、指摘が残れば採用を取り消す）。
        """
        base = integrate(candidates, route_order=route_order,
                         question_numbers=question_numbers,
                         guard=guard, kind=kind, question=question)
        record = {"used": False, "engine": ENGINE_KIND,
                  "premises": 0, "check_issues": [], "unknown": None,
                  "incomplete": None, "conclusion": None, "error": None,
                  "check_blocking": [], "check_echoes": []}
        base["jutai"] = record
        ok = [c for c in candidates
              if c.get("status") == "ok" and (c.get("text") or "").strip()]
        if not ok:
            base.setdefault("checks", []).append(
                "思考推論エンジン: 候補が無いため点検なし")
            return base
        engine = self._get_engine()
        if engine is None:
            record["error"] = self._engine_error
            base.setdefault("checks", []).append(
                "思考推論エンジン: 用意できず点検なし（%s）"
                % self._engine_error)
            return base
        premises = self._premises(question, ok, base)
        citation = self._citation_of(ok, base.get("chosen_route"))
        try:
            result = engine.reason(question, premises=premises,
                                   citation=citation, max_steps=1,
                                   retry_on_check=False)
        except Exception as exc:  # 土台の不調など。規則側の決定で続ける
            record["error"] = "%s: %s" % (type(exc).__name__, exc)
            base.setdefault("checks", []).append(
                "思考推論エンジン: 点検が完了せず、規則側の決定を使う"
                "（%s）" % record["error"])
            return base
        record["premises"] = len(_field(result, "premises") or premises)
        record["unknown"] = bool(_field(result, "unknown", False))
        record["incomplete"] = bool(_field(result, "incomplete", False))
        record["conclusion"] = _field(result, "conclusion")
        issues = []
        steps = _field(result, "steps") or []
        if steps:
            issues = list(_field(steps[0], "check_issues") or [])
        record["check_issues"] = issues
        if record["unknown"] or record["incomplete"]:
            base.setdefault("checks", []).append(
                "思考推論エンジン: 前提から結論が出ず（分からない／"
                "未完走）、規則側の決定を使う")
            return base
        record["used"] = True
        if issues and base.get("answer") is not None \
                and guard == "relaxed":
            # 出典不要の種類では、点検の指摘は記録のみとする
            base.setdefault("checks", []).append(
                "思考推論エンジン: 点検の指摘は記録のみ"
                "（出典不要の種類のため採用は取り消さない。指摘：%s）"
                % "／".join(issues))
            return base
        if issues and base.get("answer") is not None:
            # 指摘の仕分け（v0.7.0）: 内容語の反復だけの指摘は
            # 採用を取り消さず記録に残す。実質的な指摘が残る
            # 採用は、従来どおり出さない（分からないに倒す）。
            blocking, echoes = classify_check_issues(
                issues, base.get("answer"))
            record["check_blocking"] = blocking
            record["check_echoes"] = echoes
            if echoes:
                base.setdefault("checks", []).append(
                    "思考推論エンジン: 内容語の反復だけの指摘は記録のみ"
                    "（採用は取り消さない。指摘：%s）"
                    % "／".join(echoes))
            if not blocking:
                base.setdefault("checks", []).append(
                    "思考推論エンジンの点検: 実質的な指摘なし（前提%d件）"
                    % record["premises"])
                return base
            issues = blocking
            # 点検の指摘が残る採用は出さない（分からないに倒す）
            base["disagreements"] = list(base.get("disagreements") or [])
            base["disagreements"].append({
                "kind": "思考推論エンジンの点検の指摘",
                "routes": [base.get("chosen_route")],
                "texts": {base.get("chosen_route"): base["answer"][:300]},
                "issues": issues})
            base["answer"] = None
            base["chosen_route"] = None
            base["sources"] = []
            base["basis"] = ("思考推論エンジンの点検で指摘が残ったため"
                             "分からない（指摘：%s）" % "／".join(issues))
            base.setdefault("checks", []).append(
                "思考推論エンジン: 点検の指摘により採用を取り消し")
            return base
        base.setdefault("checks", []).append(
            "思考推論エンジンの点検: 指摘なし（前提%d件）"
            % record["premises"])
        return base


__all__ = ["JutaiIntegrator", "INTEGRATOR_NAME", "ENGINE_KIND",
           "classify_check_issues"]
