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

    # 前提へ載せる出典本文の上限（v0.9.2、速さの手当て）。
    # 点検の材料は出典の冒頭（記事の要旨部）に要点が集まる事が
    # 多く、全文を載せると手元モデルの処理が桁違いに重くなる
    # （v0.9.1 の実測で、点検1回に160秒超）。照合その物は
    # integrate 側が全文で担うため、点検の前提は冒頭で足りる。
    PREMISE_SOURCE_LIMIT = 1000
    PREMISE_ANSWER_LIMIT = 1000

    @staticmethod
    def _clip(text, limit):
        t = (text or "").strip()
        if len(t) <= limit:
            return t
        return t[:limit] + "…（以下、前提では省略）"

    @staticmethod
    def _premises(question, ok_candidates, base):
        """各経路の答えと出典を、前提の台帳の材料（文字列）にする。"""
        premises = []
        for cand in ok_candidates:
            mark = "出典あり" if cand.get("sources") else "出典なし"
            premises.append("経路「%s」の答え（%s）：%s"
                            % (cand["route"], mark,
                               JutaiIntegrator._clip(
                                   cand.get("text"),
                                   JutaiIntegrator.PREMISE_ANSWER_LIMIT)))
            for src in cand.get("sources") or []:
                if src.get("text"):
                    premises.append(
                        "経路「%s」の出典「%s」の本文：%s"
                        % (cand["route"], src.get("title", ""),
                           JutaiIntegrator._clip(
                               src["text"],
                               JutaiIntegrator.PREMISE_SOURCE_LIMIT)))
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
                  "check_blocking": [], "check_echoes": [],
                  "layers_ran": [], "stage_timings": None}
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
            # 一念三千の枠組みの記録（v0.9.2）: 点検の一巡で
            # 実際に働いた十層（十識エンジンのトレース）と、
            # 段ごとの所要時間を、結果へ写して残す。従来は
            # トレースはエンジン内部に留まり、総合システムの
            # 記録へ現れなかった。働かなかった層は ran=False
            # のまま写す（推測で埋めない）。
            trace = _field(steps[0], "trace") or []
            record["layers_ran"] = [
                _field(rec, "shiki") for rec in trace
                if _field(rec, "ran")]
            record["layers_all"] = [
                {"shiki": _field(rec, "shiki"),
                 "ran": bool(_field(rec, "ran"))} for rec in trace]
            timings = _field(steps[0], "timings")
            if timings:
                record["stage_timings"] = timings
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


def framework_summary():
    """中心核の管理の物差し（一念三千の枠組み）の要約を返す。

    十諦論エンジン側が既に持つ形を写すだけで、新しい解釈は
    足さない:
      - 十層（九識＋第十識）: jutai_engine.jushiki の LAYERS。
        点検の一巡はこの層のトレースで記録される。
      - 十如是・三世間: jutai_engine.jushiki の
        build_reaction_frame（反応の枠組み。五蘊モジュール
        設計書 2.1節・2.2節に基づく）。一巡の記録の読み方
        として、エンジン側に実装済み。
      - 十界互具: エンジン内部の計算としては実装されて
        いない。総合システムの側で、各モジュールが互いの
        働きを取り次ぎ・補いで含み合う連装の形に写した
        （設計書 4.11節の対応づけを参照）。
    エンジンが読み込めない環境では、層の名だけの静かな
    要約を返す（状態表示を止めないため）。
    """
    out = {"measure": "一念三千（十界互具・十如是・三世間）",
           "foundation": "一切の平等と尊貴（設計原則の層の土台。"
                   "一元論の出発点は実相＝事実という共通の"
                   "素因数1つで、代表のZ式（Ζ=(0~∞)）がその"
                   "数式表現。すべての存在は事実ゆえに平等→"
                   "尊厳（尊貴）。"
                   "各モジュール・候補・記録は中心の前で対等な"
                   "事実として扱い、判定は共通の物差し（出典の"
                   "照合）だけで行う。自由・高貴・友愛・絶対"
                   "平和への連なりは設計の目指す所として記すに"
                   "留め、実装した事にはしない）",
           "eternal_dignity": "永遠の尊厳（記録と証明は期限で"
                   "価値を失わず、消さずに残し続ける形。"
                   "多念無辺経門の記録の継続と結びつく。"
                   "保存の実物の限界は併記し、「永遠」は原則"
                   "としての方向）",
           "root": "南無妙法蓮華経（総合システム全体が立ち返る"
                   "根本。仕組みへの写しは中心の根本の確認＝"
                   "出典の照合・生命の尊厳・記録の完全さの単一の"
                   "照合点。設計書 4.11節）",
           "gates": {
               "一念無量経門": "1件の質問（一念）から、中心が"
                   "必要なモジュールと経路を連装して展開する"
                   "多連装の形。展開の上限は実物の制約"
                   "（経路数・モジュール数・同時実行の上限）"
                   "があり、「無量」は原則としての方向",
               "多念無辺経門": "1件ごとの呼び出し（念）が"
                   "多念として連なる形。呼び出し台帳の"
                   "ハッシュチェーンと Vault 証明で、記録を"
                   "消さず積み重ね、つながりを確かめられる。"
                   "保存の限界（容量・媒体）は実物の制約"
                   "として併記する",
               "南無正法蓮華経": "「正法」への帰一として、根本の"
                   "確認のうち出典の照合（正しさの物差しへ"
                   "立ち返る事）に対応づける",
               "南舞妙琉蓮華経": "既存の層（根本への帰一・連装の"
                   "展開・記録の継続）と重なる部分はその層で"
                   "扱い、固有の対応は今後の検討（実装した事に"
                   "しない）",
               "百花繚乱の法華経": "多様なモジュールがそれぞれの"
                   "専門（花）を持って働く複数システムモジュール"
                   "型その物の姿。専門化と多様な働きが、中心の"
                   "法（根本）による統合の下に共存する形"},
           "layers": [], "juunyoze": [], "sanseken": [],
           "engine_side": "jutai-large/jutai_engine/jushiki.py",
           "note": "十界互具はエンジン内部の計算ではなく、総合"
                   "システムの連装の形への写し（設計書 4.11節）"}
    try:
        if JUTAI_DIR not in sys.path:
            sys.path.insert(0, JUTAI_DIR)
        from jutai_engine import jushiki
        out["layers"] = [
            {"shiki": layer["shiki"], "layer": layer["layer"],
             "role": layer["role"]}
            for layer in jushiki.layers_table()]
        out["juunyoze"] = [item["factor"] for item in jushiki.JUUNYOZE]
        out["sanseken"] = ["五陰世間", "衆生世間", "国土世間"]
    except Exception as exc:  # noqa: BLE001 - 状態表示は止めない
        out["error"] = "%s: %s" % (type(exc).__name__, exc)
    return out


__all__ = ["JutaiIntegrator", "INTEGRATOR_NAME", "ENGINE_KIND",
           "classify_check_issues", "framework_summary"]
