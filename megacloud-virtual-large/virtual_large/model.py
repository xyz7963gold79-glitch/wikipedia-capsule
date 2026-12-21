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

from . import capsule_source
from .fields import FIELD_NAMES, classify, question_kind
from .integrate import extract_numbers, integrate
from .jutai_integrator import JutaiIntegrator
from .parallel import DEFAULT_DEADLINE, run_parallel, run_sequential
from .record import Recorder
from .router import Router
from .routes import default_backend, route_info

MODEL_NAME = "megacloud-virtual-large"
MODEL_VERSION = "0.9.6"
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
                 field_routing=True, integrator="rules", jutai_engine=None,
                 capsule_grounding=True,
                 overall_timeout=DEFAULT_DEADLINE):
        self.router = Router(routes=routes, offline=offline)
        self.mode = mode
        # 並列連装の全体の上限（秒、v0.7.0）。最も遅い経路に
        # 全体が引きずられる事への歯止め。None で上限なし。
        self.overall_timeout = overall_timeout
        self.backend = backend or default_backend
        # カプセル材料の標準化（2026-12-20、開発計画 第1段）。
        # 既定バックエンドを使う時だけ、世界カプセルからの材料
        # 引きの有効・無効を capsule_source へ伝える（プロセス内で
        # 共用の設定。差し替えバックエンドの時は材料引き自体が
        # 既定バックエンドの仕事のため、触らない）。
        self.capsule_grounding = bool(capsule_grounding)
        if backend is None:
            capsule_source.set_enabled(self.capsule_grounding)
        self.recorder = recorder if recorder is not None else Recorder()
        self.record_enabled = record_enabled
        # 分野毎の振り分け（2026-12-19）。routes の明示指定がある
        # 場合はそちらが優先され、分野は判定の記録だけが残る。
        self.field_routing = bool(field_routing)
        # 統合と点検の担い手（2026-12-20）。"rules" は従来の規則
        # だけの統合、"jutai" は十諦論の思考推論エンジンへ接続し、
        # 出典優先の決定へ点検を重ねる（jutai_integrator）。
        # jutai_engine は思考推論エンジンの差し替え口（テスト用）。
        # 本クラスを直接作る場合の既定は "rules" のまま。標準の
        # 入口（engine_adapter.VirtualLargeEngine）経由の既定は
        # v0.4.0 で "jutai" へ切り替えた（中心化の第1段、
        # 2026-12-20、代表の決定）。
        if integrator not in ("rules", "jutai"):
            raise ValueError("integrator は rules か jutai です: %s"
                             % integrator)
        self.integrator_name = integrator
        self.jutai = (JutaiIntegrator(engine=jutai_engine)
                      if integrator == "jutai" else None)

    def status(self):
        plan_routes = self.router.plan(mode=self.mode)["routes"]
        out = {
            "model": MODEL_NAME, "version": MODEL_VERSION,
            "mode": self.mode, "offline": self.router.offline,
            "field_routing": self.field_routing,
            "overall_timeout_s": self.overall_timeout,
            "integrator": self.integrator_name,
            "capsule_grounding": capsule_source.status(),
            "fields": FIELD_NAMES,
            "routes": [route_info(r) for r in plan_routes],
        }
        if self.jutai is not None:
            out["jutai"] = self.jutai.status()
        return out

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

    def _guard_for(self, messages, finfo):
        """質問の種類から、統合の守りの掛け方を決める（v0.6.0）。

        出典が要らない種類（あいさつ・簡単な計算・基礎常識）は
        "relaxed"（経路の一致で答える）。それ以外と、個人的な事
        の分野は "strict"（従来どおり出典確認を厳しく見る）。
        戻り値: (guard, 種類判定の辞書)
        """
        question = ""
        for m in reversed(messages):
            if m.get("role") == "user":
                question = str(m.get("content", ""))
                break
        kinfo = question_kind(question)
        if kinfo["source_free"] and finfo.get("field") != "personal":
            return "relaxed", kinfo
        return "strict", kinfo

    def chat(self, messages, field=None):
        """messages（role/content の列）へ1回答える。"""
        started = time.time()
        finfo = (self._classify(messages, field)
                 if self.field_routing else
                 {"field": None, "field_name": "", "reasons": []})
        guard, kinfo = self._guard_for(messages, finfo)
        plan = self.router.plan(mode=self.mode, field=finfo["field"])
        mode = plan["mode"]
        if mode == "sequential":
            candidates = run_sequential(plan["routes"], messages,
                                        backend=self.backend)
            result = self._integrate_sequential(candidates, plan["routes"])
        else:
            candidates = run_parallel(plan["routes"], messages,
                                      backend=self.backend,
                                      deadline=self.overall_timeout)
            if self.jutai is not None:
                question = ""
                for m in reversed(messages):
                    if m.get("role") == "user":
                        question = str(m.get("content", ""))
                        break
                result = self.jutai.integrate_with_jutai(
                    question, candidates, route_order=plan["routes"],
                    question_numbers=_question_numbers(messages),
                    guard=guard, kind=kinfo["kind"])
            else:
                result = integrate(
                    candidates, route_order=plan["routes"],
                    question_numbers=_question_numbers(messages),
                    guard=guard, kind=kinfo["kind"],
                    question=next(
                        (str(m.get("content", "")) for m in
                         reversed(messages) if m.get("role") == "user"),
                        ""))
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
            "question_kind": kinfo["kind"],
            "question_kind_name": kinfo["kind_name"],
            "guard": guard,
            "answer": answer,
            "display_answer": answer if answer is not None
                              else UNKNOWN_ANSWER,
            "basis": result["basis"],
            "chosen_route": result["chosen_route"],
            "sources": result["sources"],
            "disagreements": result["disagreements"],
            "checks": result.get("checks", []),
            "integrator": self.integrator_name,
            "jutai": result.get("jutai"),
            "candidates": [
                {"route": c["route"], "status": c["status"],
                 "model": c.get("model", ""),
                 "elapsed_s": c.get("elapsed_s"),
                 "has_sources": bool(c.get("sources")),
                 "capsules": c.get("capsules"),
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
                "question_kind": kinfo["kind"], "guard": guard,
                "plan_routes": plan["routes"],
                "messages": messages,
                "candidates": candidates,
                "integrator": self.integrator_name,
                "jutai": result.get("jutai"),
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
