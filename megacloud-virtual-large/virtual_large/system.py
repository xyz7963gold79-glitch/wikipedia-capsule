# -*- coding: utf-8 -*-
"""
総合システム（複数システムモジュール型、v0.9.0、2026-12-20）。

代表の指示：大規模モデルとの能力差は、各モジュールに役目を
持たせて専門性を高め、総合システムとして束ねる事で補う。

役割の正本は モジュール役割定義.md。ここは実物側の束ね役:

  入口（このクラス）
    → 種類の判定（fields／意見判定）
    → 振り分け（担当モジュールの決定。根拠を記録に残す）
    → 連装（主担当＋基盤DBの材料。主担当が定まらなければ
       補いへ回す）
    → 中心核の統合と点検（事実・教育は JutaiIntegrator の
       厳しめの点検を通す。あかりの答えは最終形として
       書き換えない）
    → 記録（台帳 data/system-ledger.jsonl）

守る線（従来の原則のまま）:
  - 出典の捏造をしない。出典のある事実同士が本当に食い違う
    時は「分からない」に倒す（中心核の統合規則）。
  - あかりの数値の守りは弱めない（あかりの答えを生成で
    書き換えない）。
  - 各AIの単独動作は壊さない（連装はこの層の追加であり、
    各正本には触らない）。
  - エリカは下書きまで。送信はしない。
"""
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone

from . import modules as modreg
from .center import CenterManager, looks_opinion

JST = timezone(timedelta(hours=9))
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LEDGER_PATH = os.path.join(ROOT, "data", "system-ledger.jsonl")
UNKNOWN = "分からない"



class VirtualLargeSystem:
    """複数システムモジュール型の総合システム入口。

    adapters: モジュール受け口の差し替え（テスト用）。
    vlm: 経路群（従来の VirtualLargeModel）の差し替え。
    integrator: 中心核の差し替え。
    ledger_enabled: 台帳への記録の有無（既定 True）。
    """

    def __init__(self, adapters=None, vlm=None, integrator=None,
                 ledger_enabled=True):
        self.adapters = adapters or modreg.default_adapters()
        self._vlm = vlm
        # 中央管理システム（十諦論アーキテクチャエンジン多連装
        # モジュール型）。振り分けの決定・連装の組み立て・統合と
        # 点検・状態の把握・記録は中央が担う（center.py）。
        self.center = CenterManager(integrator=integrator,
                                    adapters=self.adapters,
                                    ledger_enabled=ledger_enabled)
        self.ledger_enabled = ledger_enabled

    # -- 部品の遅延用意 -------------------------------------------------
    def _get_vlm(self):
        if self._vlm is None:
            from .model import VirtualLargeModel
            self._vlm = VirtualLargeModel(field_routing=True,
                                          integrator="jutai")
        return self._vlm


    # -- 状態 -----------------------------------------------------------
    def status(self):
        return self.center.state(adapters=self.adapters)

    # -- 振り分け -------------------------------------------------------
    def dispatch(self, question, context=None):
        """担当モジュールを決める（中央の計画。呼び出しはしない）。"""
        return self.center.plan(question, context)

    # -- 中心核の点検 ---------------------------------------------------
    def _core_check(self, question, cand, extra_sources=None,
                    kind="fact"):
        """候補を中央（統合＋思考推論エンジンの点検）へ通す。"""
        return self.center.supervise(question, cand,
                                     extra_sources=extra_sources,
                                     kind=kind)

    def _basedb_sources(self, question):
        ad = self.adapters.get("basedb")
        if ad is None:
            return []
        try:
            res = ad.search(question)
        except Exception:  # noqa: BLE001
            return []
        return (res or {}).get("sources") or []

    # -- 本体 -----------------------------------------------------------
    def ask(self, question, context=None):
        t0 = time.time()
        plan = self.dispatch(question, context)
        primary = plan["primary"]
        used = []
        result = {"question": question, "answer": None,
                  "display_answer": UNKNOWN, "status": "unknown",
                  "basis": None, "sources": [], "disagreements": [],
                  "field": plan["field"], "question_kind": plan["kind"],
                  "dispatch": plan, "modules_used": used,
                  "core": None}

        if primary == "erika":
            out = self.adapters["erika"].handle(question)
            used.append("erika")
            if any(d.get("to") == "shiori" for d in out.get("delegated", [])):
                used.append("shiori")
            result.update({"status": "draft", "draft": out.get("draft"),
                           "will_send": False,
                           "delegated": out.get("delegated", []),
                           "display_answer": out.get("draft") or UNKNOWN,
                           "basis": out.get("note")})
            return self._finish(result, t0)

        if primary == "akari":
            cand = self.adapters["akari"].answer(question)
            used.append("akari")
            if cand.get("status") == "ok" and cand.get("answer"):
                # あかりの答えは最終形。書き換えず、そのまま返す
                result.update({"status": "ok",
                               "answer": cand["answer"],
                               "display_answer": cand["answer"],
                               "sources": cand.get("sources", []),
                               "basis": cand.get("note")})
            elif cand.get("status") == "error":
                fb = self._ask_routes(question, plan)
                used.append("routes")
                result.update(fb)
                result["basis"] = ("あかりが使えなかったため経路群へ: "
                                   + str(result.get("basis") or ""))
            return self._finish(result, t0)

        if primary == "haruka":
            cand = self.adapters["haruka"].answer(question)
            used.append("haruka")
            if cand.get("status") != "ok" or not cand.get("answer"):
                # ハルカが使えない・根拠が定まらない時は、出典の
                # 専門（しおり）へ回す（役割定義の補いの順）。
                # それでも定まらなければ「分からない」のまま。
                fb = self._fact_path(
                    question, plan, used, result,
                    prefix_note="ハルカから出典の専門へ: "
                                + str(cand.get("note") or ""))
                return self._finish(fb, t0)
            if cand.get("status") == "ok" and cand.get("answer"):
                core = self._core_check(
                    question, cand,
                    extra_sources=self._basedb_sources(question),
                    kind=plan["kind"])
                used.append("core")
                result["core"] = {"basis": core.get("basis"),
                                  "checks": core.get("checks"),
                                  "jutai": core.get("jutai")}
                if core.get("answer") is not None:
                    result.update({"status": "ok",
                                   "answer": cand["answer"],
                                   "display_answer": cand["answer"],
                                   "sources": cand.get("sources", []),
                                   "basis": core.get("basis"),
                                   "disagreements":
                                       core.get("disagreements", [])})
                else:
                    result["basis"] = ("中心核の点検で採用されなかった: "
                                       + str(core.get("basis") or ""))
            return self._finish(result, t0)

        if primary == "shiori":
            fb = self._fact_path(question, plan, used, result)
            return self._finish(fb, t0)

        # routes（整理・要約／その他）
        fb = self._ask_routes(question, plan)
        used.append("routes")
        result.update(fb)
        result["modules_used"] = used
        return self._finish(result, t0)

    def _fact_path(self, question, plan, used, result, prefix_note=""):
        """出典の専門（しおり）＋中心核の点検の経路。

        しおりが答えを出せば中心核の点検を通し、採用されれば
        それを最終の答えにする。しおりが定まらなければ経路群
        （従来の仮想大規模モデル）へ回す。中心核が取り消せば
        「分からない」のまま（経路群へは回さない：出典のある
        答えが点検で落ちた物を、出典なしの生成で埋めないため）。
        """
        cand = self.adapters["shiori"].answer(question)
        used.append("shiori")
        if cand.get("status") == "ok" and cand.get("answer"):
            core = self._core_check(
                question, cand,
                extra_sources=self._basedb_sources(question),
                kind=plan["kind"])
            used.append("core")
            result["core"] = {"basis": core.get("basis"),
                              "checks": core.get("checks"),
                              "jutai": core.get("jutai")}
            if core.get("answer") is not None:
                result.update({"status": "ok",
                               "answer": cand["answer"],
                               "display_answer": cand["answer"],
                               "sources": cand.get("sources", []),
                               "basis": core.get("basis"),
                               "disagreements":
                                   core.get("disagreements", [])})
            else:
                result["basis"] = ("中心核の点検で採用されなかった: "
                                   + str(core.get("basis") or ""))
        else:
            fb = self._ask_routes(question, plan)
            used.append("routes")
            result.update(fb)
            result["modules_used"] = used
        if prefix_note:
            result["basis"] = prefix_note + "／" \
                + str(result.get("basis") or "")
        result["modules_used"] = used
        return result

    def _ask_routes(self, question, plan):
        res = self._get_vlm().ask(question, field=plan["field"])
        return {"status": "ok" if res.get("answer") else "unknown",
                "answer": res.get("answer"),
                "display_answer": res.get("display_answer") or UNKNOWN,
                "sources": res.get("sources", []),
                "basis": res.get("basis"),
                "disagreements": res.get("disagreements", [])}

    def _finish(self, result, t0):
        result["elapsed_s"] = round(time.time() - t0, 2)
        self.center.record(result)
        return result



__all__ = ["VirtualLargeSystem", "looks_opinion", "LEDGER_PATH"]
