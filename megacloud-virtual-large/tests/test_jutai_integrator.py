# -*- coding: utf-8 -*-
"""思考推論エンジン接続（jutai_integrator）の自動テスト。

推論エンジン側は疑似エンジン（reason の戻りだけを返す物）で、
回線・実モデルは使わない。接続の配線と、点検の効き方
（指摘が残れば採用を取り消す／エンジンが結論を出せなければ
規則側の決定を使う）を確かめる。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from virtual_large import VirtualLargeEngine, VirtualLargeModel  # noqa: E402
from virtual_large.routes import ProviderError  # noqa: E402

FAILURES = []


def check(name, cond, detail=""):
    if cond:
        print("ok - %s" % name)
    else:
        print("NG - %s %s" % (name, detail))
        FAILURES.append(name)


SRC_FUJI = [{"title": "富士山", "citation": "出典: 記事「富士山」",
             "text": "富士山の標高は3776メートルである。"}]


def fake_backend(table):
    def backend(route, messages):
        v = table[route]
        if isinstance(v, Exception):
            raise v
        if isinstance(v, tuple):
            return v
        return (v, "fake-model", [])
    return backend


class StubStep:
    def __init__(self, check_issues=None):
        self.check_issues = check_issues or []


class StubResult:
    def __init__(self, unknown=False, incomplete=False, check_issues=None,
                 conclusion="最終の答えです。"):
        self.unknown = unknown
        self.incomplete = incomplete
        self.steps = [StubStep(check_issues)]
        self.premises = [{"step": 1, "source": "呼び出し側", "text": "材料"}]
        self.conclusion = conclusion


class StubEngine:
    """reason の呼び出しを記録し、決まった結果を返す疑似エンジン。"""

    def __init__(self, result=None, error=None):
        self._result = result if result is not None else StubResult()
        self._error = error
        self.calls = []

    def reason(self, question, **kwargs):
        self.calls.append((question, kwargs))
        if self._error is not None:
            raise self._error
        return self._result


def make_model(engine, table):
    return VirtualLargeModel(
        routes=["gemini", "local-grounded", "local"],
        backend=fake_backend(table), record_enabled=False,
        integrator="jutai", jutai_engine=engine)


TABLE_FUJI = {
    "gemini": "富士山の標高は3000メートルです",
    "local-grounded": ("標高は3776メートルです", "fake", SRC_FUJI),
    "local": "富士山は高い山です",
}


def test_jutai_check_passes():
    engine = StubEngine()
    model = make_model(engine, TABLE_FUJI)
    res = model.ask("富士山の標高は？")
    check("jutai: 出典つきが採用される",
          res["chosen_route"] == "local-grounded", str(res))
    check("jutai: 点検が使われた", bool(res["jutai"] and res["jutai"]["used"]),
          str(res.get("jutai")))
    check("jutai: 点検の記録が checks に残る",
          any("思考推論エンジン" in c for c in res["checks"]),
          str(res["checks"]))
    check("jutai: 状態に接続先が出る",
          model.status()["integrator"] == "jutai"
          and "jutai" in model.status(), str(model.status()))


def test_jutai_premises_carry_candidates():
    engine = StubEngine()
    model = make_model(engine, TABLE_FUJI)
    model.ask("富士山の標高は？")
    check("jutai: 推論エンジンが呼ばれた", len(engine.calls) == 1)
    premises = engine.calls[0][1].get("premises") or []
    joined = "\n".join(premises)
    check("jutai: 前提に各経路の答えが入る",
          "3000" in joined and "3776" in joined, joined)
    check("jutai: 前提に出典の本文が入る",
          "富士山の標高は3776メートルである" in joined, joined)
    check("jutai: 前提に採用候補の根拠が入る",
          "採用候補" in joined, joined)
    check("jutai: 出典の引用が渡る",
          engine.calls[0][1].get("citation") == "出典: 記事「富士山」",
          str(engine.calls[0][1].get("citation")))


def test_jutai_check_issues_cancel():
    engine = StubEngine(StubResult(check_issues=["根拠が不足しています"]))
    model = make_model(engine, TABLE_FUJI)
    res = model.ask("富士山の標高は？")
    check("jutai: 指摘が残れば分からないに倒す",
          res["answer"] is None and res["display_answer"] == "分からない",
          str(res))
    check("jutai: 指摘が記録される",
          bool(res["jutai"] and res["jutai"]["check_issues"]), str(res))
    check("jutai: 根拠に指摘が出る",
          "点検で指摘が残ったため分からない" in res["basis"], res["basis"])


def test_jutai_unknown_keeps_rules():
    engine = StubEngine(StubResult(unknown=True, conclusion=None))
    model = make_model(engine, TABLE_FUJI)
    res = model.ask("富士山の標高は？")
    check("jutai: エンジンが分からないでも規則側の採用は残る",
          res["chosen_route"] == "local-grounded", str(res))
    check("jutai: 点検が効かなかった事が記録される",
          bool(res["jutai"] and not res["jutai"]["used"]
               and res["jutai"]["unknown"]), str(res.get("jutai")))


def test_jutai_error_falls_back():
    engine = StubEngine(error=RuntimeError("土台が落ちた"))
    model = make_model(engine, TABLE_FUJI)
    res = model.ask("富士山の標高は？")
    check("jutai: 例外でも規則側の決定で答える",
          res["chosen_route"] == "local-grounded", str(res))
    check("jutai: 例外が記録される",
          bool(res["jutai"] and res["jutai"]["error"]), str(res.get("jutai")))


def test_jutai_disagreement_stays_unknown():
    table = {"gemini": "日本の首都は東京です",
             "local-grounded": ProviderError("故障"),
             "local": "日本の首都は京都です"}
    engine = StubEngine()
    model = make_model(engine, table)
    res = model.ask("日本の首都は？")
    check("jutai: 出典なしの食い違いは分からないのまま",
          res["answer"] is None, str(res))
    check("jutai: 食い違いが記録される",
          len(res["disagreements"]) >= 1, str(res["disagreements"]))


def test_default_is_rules():
    model = VirtualLargeModel(
        routes=["local"], backend=fake_backend({"local": "東京です"}),
        record_enabled=False)
    check("既定の統合は rules", model.status()["integrator"] == "rules",
          str(model.status()))
    res = model.ask("日本の首都は？")
    check("既定では jutai の記録は無い", res.get("jutai") is None, str(res))
    check("既定でも答えは返る", res["answer"] == "東京です", str(res))


def test_adapter_default_is_jutai():
    # 中心化の第1段（v0.4.0）: 標準の入口（engine_adapter）の
    # 既定は jutai。思考推論エンジン本体は初回利用時に作られる
    # ため、ここでは配線（状態と部品の用意）だけを確かめる。
    engine = VirtualLargeEngine(record_enabled=False)
    check("標準の入口の既定は jutai",
          engine.vlm.status()["integrator"] == "jutai",
          str(engine.vlm.status()))
    check("標準の入口では点検モジュールが用意される",
          engine.vlm.jutai is not None)
    check("標準の入口の状態に jutai の項目が出る",
          "jutai" in engine.vlm.status(), str(engine.vlm.status()))


def test_adapter_explicit_rules():
    engine = VirtualLargeEngine(integrator="rules", record_enabled=False)
    check("標準の入口で rules 明示は従来どおり",
          engine.vlm.status()["integrator"] == "rules"
          and engine.vlm.jutai is None, str(engine.vlm.status()))


def test_adapter_jutai_end_to_end():
    # 標準の入口の既定（jutai）のまま、疑似バックエンドと疑似の
    # 思考推論エンジンで会話の受け口を通す。
    engine = VirtualLargeEngine(
        routes=["gemini", "local-grounded", "local"],
        backend=fake_backend(TABLE_FUJI), record_enabled=False,
        jutai_engine=StubEngine())
    out = engine.chat([{"role": "user", "content": "富士山の標高は？"}])
    check("標準の入口（既定 jutai）で出典つきが採用される",
          out.get("ok") and out.get("route") == "local-grounded",
          str(out))
    check("標準の入口の結果に jutai の記録が残る",
          bool(out.get("vlm", {}).get("jutai", {}).get("used")),
          str(out.get("vlm", {}).get("jutai")))


def main():
    test_jutai_check_passes()
    test_jutai_premises_carry_candidates()
    test_jutai_check_issues_cancel()
    test_jutai_unknown_keeps_rules()
    test_jutai_error_falls_back()
    test_jutai_disagreement_stays_unknown()
    test_default_is_rules()
    test_adapter_default_is_jutai()
    test_adapter_explicit_rules()
    test_adapter_jutai_end_to_end()
    if FAILURES:
        print("FAILED: %d 件" % len(FAILURES))
        return 1
    print("ALL OK (jutai integrator)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
