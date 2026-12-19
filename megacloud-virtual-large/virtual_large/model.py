# -*- coding: utf-8 -*-
"""
仮想大規模モデル（受け口）。

外からは1つのモデルに見える入口。内側では、振り分け（router）→
並列分担（parallel）→統合・点検（integrate）→記録（record）の
多連装モジュールが働く。

使い方:
  from virtual_large import VirtualLargeModel
  model = VirtualLargeModel()
  res = model.ask("富士山の標高は何メートルですか？")
  # res["answer"] が本文、res["basis"] が根拠の説明、
  # res["sources"] が出典、res["disagreements"] が食い違いの記録。
  # 答えが定まらない時は answer=None で、display_answer が
  # 「分からない」側に倒した文になる。

正直な線引き:
  多連装で上げられるのは、処理量と出典・点検による確かさであり、
  単体の大規模モデルその物の考える力（文章の質・難しい推論）が
  生まれるわけではない。速さは、分野毎の振り分けで経路を絞った
  場合に改善しうるが、環境と質問に依存する。詳細は設計書。
"""
import time

from .fields import FIELD_NAMES, classify
from .integrate import extract_numbers, integrate
from .parallel import run_parallel, run_sequential
from .record import Recorder
from .router import Router
from .routes import default_backend, route_info

MODEL_NAME = "megacloud-virtual-large"
MODEL_VERSION = "0.2.0"
UNKNOWN_ANSWER = "分からない"


def _question_numbers(messages):
    """最後の利用者の発言に含まれる数字（照合から除く用）。"""
    for m in reversed(messages):
        if m.get("role") == "user":
            return extract_numbers(str(m.get("content", "")))
    return set()


class VirtualLargeModel:
    """仮想大規模モデル。

    routes / offline: Router へ渡す。
    mode: "parallel"（既定）または "sequential"。
    backend: テスト用の差し替え口。routes.default_backend と同じ署名。
    recorder: テスト用の差し替え口。record_enabled=False で記録なし。
    """

    def __init__(self, routes=None, offline=False, mode="parallel",
                 backend=None, recorder=None, record_enabled=True,
                 field_routing=True):
        self.router = Router(routes=routes, offline=offline)
        self.mode = mode
        self.backend = backend or default_backend
        self.recorder = recorder if recorder is not None else Recorder()
        self.record_enabled = record_enabled
        # 分野毎の振り分け（2026-12-19）。routes の明示指定がある
        # 場合はそちらが優先され、分野は判定の記録だけが残る。
        self.field_routing = bool(field_routing)

    def status(self):
        plan_routes = self.router.plan(mode=self.mode)["routes"]
        return {
            "model": MODEL_NAME, "version": MODEL_VERSION,
            "mode": self.mode, "offline": self.router.offline,
            "field_routing": self.field_routing,
            "fields": FIELD_NAMES,
            "routes": [route_info(r) for r in plan_routes],
        }

    def _classify(self, messages, field_override=None):
        """分野を判定する。field_override があればそれを使う。"""
        if field_override:
            return {"field": field_override,
                    "field_name": FIELD_NAMES.get(field_override, ""),
                    "reasons": ["明示指定"]}
        question = ""
        for m in reversed(messages):
            if m.get("role") == "user":
                question = str(m.get("content", ""))
                break
        return classify(question)

    def chat(self, messages, field=None):
        """messages（role/content の列）へ1回答える。"""
        started = time.time()
        finfo = (self._classify(messages, field)
                 if self.field_routing else
                 {"field": None, "field_name": "", "reasons": []})
        plan = self.router.plan(mode=self.mode, field=finfo["field"])
        mode = plan["mode"]
        if mode == "sequential":
            candidates = run_sequential(plan["routes"], messages,
                                        backend=self.backend)
            result = self._integrate_sequential(candidates, plan["routes"])
        else:
            candidates = run_parallel(plan["routes"], messages,
                                      backend=self.backend)
            result = integrate(candidates, route_order=plan["routes"],
                               question_numbers=_question_numbers(messages))
        # 分野の方針で出典が必須の時（個人的な事）は、材料（出典）が
        # 引けていなければ答えを出さず「分からない」に倒す。
        if (plan.get("require_sources") and result["answer"] is not None
                and not result.get("sources")):
            result = dict(result)
            result["answer"] = None
            result["basis"] = (
                "分野「%s」: 材料（出典）が引けなかったため分からない"
                % finfo["field_name"])
            result.setdefault("checks", []).append(
                "分野の方針: 出典必須だが材料なし")
        elapsed = round(time.time() - started, 2)
        answer = result["answer"]
        out = {
            "ok": answer is not None,
            "model": MODEL_NAME, "version": MODEL_VERSION,
            "mode": mode,
            "field": finfo["field"], "field_name": finfo["field_name"],
            "field_reasons": finfo["reasons"],
            "answer": answer,
            "display_answer": answer if answer is not None
                              else UNKNOWN_ANSWER,
            "basis": result["basis"],
            "chosen_route": result["chosen_route"],
            "sources": result["sources"],
            "disagreements": result["disagreements"],
            "checks": result.get("checks", []),
            "candidates": [
                {"route": c["route"], "status": c["status"],
                 "model": c.get("model", ""),
                 "elapsed_s": c.get("elapsed_s"),
                 "has_sources": bool(c.get("sources")),
                 "detail": c.get("detail", "")}
                for c in candidates],
            "elapsed_s": elapsed,
            "record": None,
        }
        if self.record_enabled:
            entry = {
                "model": MODEL_NAME, "version": MODEL_VERSION,
                "mode": mode, "elapsed_s": elapsed,
                "field": finfo["field"],
                "field_reasons": finfo["reasons"],
                "plan_routes": plan["routes"],
                "messages": messages,
                "candidates": candidates,
                "integration": {k: result[k] for k in
                                ("answer", "basis", "chosen_route",
                                 "sources", "disagreements")},
            }
            out["record"] = self.recorder.record(entry)
        return out

    def ask(self, question, field=None):
        """質問文（文字列）へ1回答える。field は分野の明示指定。"""
        return self.chat([{"role": "user", "content": question}],
                         field=field)

    @staticmethod
    def _integrate_sequential(candidates, route_order):
        """逐次連装の統合: 最初の成功をそのまま採る（従来の連装）。"""
        for cand in candidates:
            if cand.get("status") == "ok" and (cand.get("text") or "").strip():
                return {"answer": cand["text"],
                        "basis": "逐次連装（最初に成功した経路）",
                        "chosen_route": cand["route"],
                        "sources": cand.get("sources", []),
                        "disagreements": [], "checks": []}
        return {"answer": None, "basis": "全ての経路が答えられませんでした",
                "chosen_route": None, "sources": [],
                "disagreements": [], "checks": []}


__all__ = ["VirtualLargeModel", "MODEL_NAME", "MODEL_VERSION",
           "UNKNOWN_ANSWER"]
