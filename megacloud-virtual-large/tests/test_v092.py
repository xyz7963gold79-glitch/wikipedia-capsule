# -*- coding: utf-8 -*-
"""v0.9.2 改良の自動テスト（2026-12-21）。

内容:
  1. 辞退判定の文単位化（refusal_profile／integrate）: 実質の
     答えの文を含む出典つき候補が、文中の辞退の言い回しだけで
     落ちない事。辞退だけの候補は従来どおり落ち、理由つきで
     dropped に残る事。
  2. 出典表記の分離（modules._strip_citation_footer と、しおり
     受け口）: DOI の数字が答えの照合を汚さない形。
  3. 共通の物差し（諸法実相の原則2）: 経路の順序ではなく、
     出典照合を通った候補が採用される事。
  4. 候補の処遇の記録（原則1）: 台帳の行に candidates と
     chain_plan が理由つきで残る事。
  5. 根本の確認（南無妙法蓮華経の写し）: supervise の結果に
     fundamental の記録が付き、尊厳を損なう表現は採用が
     取り消される事。
  6. 一念三千の記録: 点検のトレース（働いた十層）と段別の
     所要時間が jutai の記録に写る事。前提の出典本文が
     切り詰められる事（速さ）。
  7. 互具の記録: plan に mutual が付く事。

ネットワークも実モデルも使わない。
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from virtual_large.center import CenterManager  # noqa: E402
from virtual_large.integrate import integrate, refusal_profile  # noqa: E402
from virtual_large.jutai_integrator import JutaiIntegrator  # noqa: E402
from virtual_large.modules import (  # noqa: E402
    ShioriAdapter, _strip_citation_footer)
from virtual_large.system import VirtualLargeSystem  # noqa: E402

FAILURES = []


def check(name, cond, detail=""):
    if cond:
        print("ok - %s" % name)
    else:
        print("NG - %s %s" % (name, detail))
        FAILURES.append(name)


SRC_FUJI = [{"title": "富士山", "citation": "記事「富士山」",
             "text": "富士山（ふじさん）は、日本の活火山である。"
                     "標高は3775.56 m、山体の最高地点は3776.12 mで、"
                     "日本最高峰の独立峰である。"}]


def cand(route, text, sources=None):
    return {"route": route, "status": "ok", "text": text,
            "sources": sources or []}


# --- 1. 辞退判定の文単位化 -------------------------------------------------

def test_refusal_profile():
    prof = refusal_profile("材料に記載はありません。")
    check("文単位: 辞退だけの文は純粋な辞退", prof["pure"])
    prof = refusal_profile(
        "富士山の標高は3775.56メートルです。"
        "ただし、季節によっては正確な値は分かりません。")
    check("文単位: 実質の答えと辞退が混ざれば純粋ではない",
          not prof["pure"])
    check("文単位: 実質の部分が残る",
          prof["substantive"] == "富士山の標高は3775.56メートルです。",
          prof["substantive"])
    check("文単位: 辞退の文が仕分けられる",
          len(prof["refusal_sentences"]) == 1)
    prof = refusal_profile("富士山の標高は3775.56メートルです。")
    check("文単位: 辞退の無い文はそのまま",
          not prof["pure"] and not prof["refusal_sentences"])


def test_integrate_mixed_refusal():
    mixed = cand(
        "shiori",
        "富士山の標高は3775.56メートルです。"
        "ただし、最高地点の細かい値は分かりません。",
        SRC_FUJI)
    res = integrate([mixed], question="富士山の標高は何メートルですか？")
    check("統合: 混ざった候補は落ちずに採用される",
          res["answer"] is not None, str(res.get("basis")))
    check("統合: 採用文に辞退の文が残らない",
          res["answer"] is not None
          and "分かりません" not in res["answer"],
          str(res.get("answer")))
    check("統合: trimmed に理由つきで残る",
          len(res["trimmed"]) == 1
          and res["trimmed"][0]["route"] == "shiori",
          str(res.get("trimmed")))
    check("統合: dropped は空（候補は落ちていない）",
          res["dropped"] == [], str(res.get("dropped")))


def test_integrate_pure_refusal():
    pure = cand("shiori", "材料に記載はありません。", SRC_FUJI)
    res = integrate([pure], question="富士山の標高は何メートルですか？")
    check("統合: 辞退だけの候補は答えにならない",
          res["answer"] is None)
    check("統合: 辞退は dropped に理由つきで残る",
          len(res["dropped"]) == 1
          and "辞退" in res["dropped"][0]["reason"],
          str(res.get("dropped")))


def test_integrate_superlative_dropped_record():
    wrong = cand("a", "日本で一番大きい湖は琵琶湖です。",
                 [{"title": "湖", "text": "日本最大の湖は琵琶湖である。"}])
    res = integrate([wrong], question="世界で一番大きい湖は何ですか？")
    check("統合: 範囲の取り違えは dropped に残る",
          any("最上級" in d["reason"] for d in res["dropped"]),
          str(res.get("dropped")))


# --- 3. 共通の物差し --------------------------------------------------------

def test_equal_measure_grounding_wins():
    first = cand("first", "日本の首都は大阪です。",
                 [{"title": "大阪",
                   "text": "大阪は大阪府の府庁所在地である。"}])
    second = cand("second", "日本の首都は東京です。",
                  [{"title": "東京",
                    "text": "東京は日本の首都である。"}])
    res = integrate([first, second], route_order=["first", "second"],
                    question="日本の首都はどこですか？")
    check("共通の物差し: 順序ではなく照合を通った候補が採用される",
          res.get("chosen_route") == "second",
          str(res.get("basis")) + " / " + str(res.get("chosen_route")))


# --- 2. 出典表記の分離 ------------------------------------------------------

def test_strip_footer():
    text = ("富士山の標高は3775.56メートルです。\n\n"
            "出典: 記事「富士山」／Zカプセル日本語版（jawiki）"
            "／DOI 10.5281/zenodo.24330325")
    out = _strip_citation_footer(text)
    check("出典分離: 末尾の出典表記が本文から外れる",
          out == "富士山の標高は3775.56メートルです。", out)
    check("出典分離: 出典表記の無い本文はそのまま",
          _strip_citation_footer("答えです。") == "答えです。")
    check("出典分離: 出典だけの本文は壊さない",
          _strip_citation_footer("出典: 記事「x」") == "出典: 記事「x」")


class _FakeShioriModule:
    def ask(self, question):
        return {"answer": "富士山の標高は3775.56メートルです。\n\n"
                          "出典: 記事「富士山」／Zカプセル日本語版"
                          "（jawiki）／DOI 10.5281/zenodo.24330325",
                "status": "found",
                "capsule_result": {
                    "source": {"article_title": "富士山"},
                    "excerpt": "標高は3775.56 mである。"}}


def test_shiori_adapter_strips_footer():
    ShioriAdapter._mod = _FakeShioriModule()
    try:
        c = ShioriAdapter().answer("富士山の標高は？")
    finally:
        ShioriAdapter._mod = None
    check("しおり受け口: 候補の本文に出典表記が残らない",
          c["status"] == "ok" and "出典" not in (c["answer"] or ""),
          str(c.get("answer")))
    check("しおり受け口: 出典は sources に載る",
          c["sources"] and c["sources"][0]["title"] == "富士山")


# --- 5. 根本の確認 ----------------------------------------------------------

class FakeIntegrator:
    def __init__(self, result):
        self._result = result

    def integrate_with_jutai(self, question, candidates, **kw):
        return dict(self._result)


def _supervise_with(result):
    cm = CenterManager(integrator=FakeIntegrator(result),
                       ledger_enabled=False)
    return cm.supervise("質問", {"module": "shiori", "status": "ok",
                                 "answer": "候補", "sources": []})


def test_fundamental_check():
    res = _supervise_with(
        {"answer": "富士山の標高は3775.56メートルです。",
         "basis": "出典あり（照合済み）", "checks": [],
         "disagreements": [], "chosen_route": "shiori",
         "sources": [], "dropped": [], "trimmed": []})
    check("根本の確認: 記録が付く",
          res.get("fundamental", {}).get("grounding") == "出典照合済み",
          str(res.get("fundamental")))
    check("根本の確認: checks に確認の行が残る",
          any("根本の確認" in c for c in res["checks"]))
    res = _supervise_with(
        {"answer": "あの人は生きる価値がない存在です。",
         "basis": "出典あり（照合済み）", "checks": [],
         "disagreements": [], "chosen_route": "shiori",
         "sources": [], "dropped": [], "trimmed": []})
    check("根本の確認: 尊厳を損なう表現は採用が取り消される",
          res["answer"] is None
          and "抵触" in res["fundamental"]["dignity"],
          str(res.get("fundamental")))
    res = _supervise_with(
        {"answer": None, "basis": "定まらないため分からない",
         "checks": [], "disagreements": [], "chosen_route": None,
         "sources": [], "dropped": [], "trimmed": []})
    check("根本の確認: 答えなしも事実として記録される",
          res["fundamental"]["grounding"].startswith("答えなし"))


# --- 4. 候補の処遇の記録／7. 互具 -------------------------------------------

def test_plan_mutual_and_ledger_candidates():
    cm = CenterManager(integrator=FakeIntegrator({}),
                       ledger_enabled=False)
    plan = cm.plan("富士山の標高は何メートルですか？")
    check("互具: plan に mutual が付き、主担当と点検が含まれる",
          "shiori" in plan["mutual"]["modules"]
          and "core" in plan["mutual"]["modules"],
          str(plan.get("mutual")))

    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "ledger.jsonl")
        cm2 = CenterManager(integrator=FakeIntegrator({}),
                            ledger_path=path, ledger_enabled=True)
        result = {"question": "富士山の標高は？", "field": "fact",
                  "question_kind": "fact",
                  "dispatch": plan, "modules_used": ["shiori", "core"],
                  "status": "unknown", "elapsed_s": 1.0,
                  "answer": None,
                  "candidates": [
                      {"module": "shiori", "status": "ok",
                       "disposition": "不採用",
                       "reason": "中心核の点検で採用されなかった",
                       "answer_head": "富士山の標高は…"}]}
        cm2.record(result)
        with open(path, encoding="utf-8") as f:
            row = json.loads(f.readline())
        check("台帳: candidates が理由つきで残る",
              row.get("candidates") == result["candidates"],
              str(row.get("candidates")))
        check("台帳: chain_plan が残る",
              row.get("chain_plan") == plan["mutual"]["modules"],
              str(row.get("chain_plan")))
        check("台帳: 照合が正常", cm2.verify_ledger()["ok"])


# --- 6. 一念三千の記録と前提の切り詰め --------------------------------------

class _Step:
    def __init__(self):
        self.check_issues = []
        self.trace = [{"shiki": "第6識", "ran": True},
                      {"shiki": "第7識（末那識）", "ran": True},
                      {"shiki": "第9識（阿摩羅識）", "ran": False}]
        self.timings = {"reason": 1200, "check": 3400}


class _EngineResult:
    def __init__(self, steps):
        self.premises = ["前提1"]
        self.unknown = False
        self.incomplete = False
        self.conclusion = "結論"
        self.steps = steps


class FakeEngine:
    def __init__(self):
        self.seen_premises = None

    def reason(self, question, premises=None, citation=None, **kw):
        self.seen_premises = premises
        return _EngineResult([_Step()])


def test_jutai_records_trace_and_clips():
    engine = FakeEngine()
    ji = JutaiIntegrator(engine=engine)
    long_src = [{"title": "富士山", "text": "標高は3775.56 m。" + "あ" * 5000}]
    c = cand("shiori", "富士山の標高は3775.56メートルです。", long_src)
    res = ji.integrate_with_jutai(
        "富士山の標高は何メートルですか？", [c],
        question_numbers=frozenset())
    rec = res["jutai"]
    check("一念三千: 働いた十層が記録に写る",
          rec["layers_ran"] == ["第6識", "第7識（末那識）"],
          str(rec.get("layers_ran")))
    check("一念三千: 働かなかった層も ran=False で写る",
          any(l["shiki"].startswith("第9識") and not l["ran"]
              for l in rec["layers_all"]))
    check("速さ: 段別の所要時間が記録に写る",
          rec["stage_timings"] == {"reason": 1200, "check": 3400},
          str(rec.get("stage_timings")))
    check("速さ: 前提の出典本文は切り詰められる",
          engine.seen_premises is not None
          and all(len(p) < 1200 for p in engine.seen_premises),
          str([len(p) for p in (engine.seen_premises or [])]))


# --- 総合システム経由の処遇記録 ----------------------------------------------

class FakeAdapter:
    def __init__(self, result):
        self._result = result

    def answer(self, question, **kw):
        return dict(self._result)

    def probe(self):
        return "ready（偽物）"


class FakeBaseDB:
    def search(self, question, **kw):
        return {"status": "found", "sources": [
            {"title": "富士山", "citation": "記事「富士山」",
             "text": "富士山の標高は3775.56メートル。"}]}

    def probe(self):
        return "ready（偽物）"


class FakeCoreIntegrator:
    """実物の integrate を使う中心核の偽物（点検なし）。"""

    def integrate_with_jutai(self, question, candidates, **kw):
        from virtual_large.integrate import integrate
        return integrate(candidates, question=question, **{
            k: v for k, v in kw.items() if k in ("question_numbers",)})


def test_system_records_candidate_dispositions():
    from virtual_large import modules as modreg
    shiori = FakeAdapter(
        {"module": "shiori", "status": "ok",
         "answer": "富士山の標高は3775.56メートルです。"
                   "ただし、最高地点の細かい値は分かりません。",
         "sources": SRC_FUJI, "note": "しおり: 出典引き",
         "raw_status": "found"})
    adapters = {"shiori": shiori,
                "akari": FakeAdapter({"module": "akari",
                                      "status": "ok", "answer": "x",
                                      "sources": [], "note": ""}),
                "haruka": FakeAdapter({"module": "haruka",
                                       "status": "unknown",
                                       "answer": None, "sources": [],
                                       "note": ""}),
                "basedb": FakeBaseDB(),
                "erika": modreg.ErikaAdapter(
                    delegate=lambda q: {"module": "shiori",
                                        "status": "unknown",
                                        "answer": None, "sources": []})}
    system = VirtualLargeSystem(
        adapters=adapters, integrator=FakeCoreIntegrator(),
        ledger_enabled=False, capsules_enabled=False)
    res = system.ask("富士山の標高は何メートルですか？")
    check("総合: 辞退の文を含む出典つき候補が採用される",
          res["status"] == "ok" and res["answer"] is not None,
          str(res.get("basis")))
    disps = {(c["module"], c["disposition"])
             for c in res.get("candidates", [])}
    check("総合: 候補の処遇が理由つきで結果に残る",
          ("shiori", "採用") in disps
          and ("shiori", "実質の部分で照合") in disps,
          str(res.get("candidates")))
    check("総合: 根本の確認が core に残る",
          (res.get("core") or {}).get("fundamental") is not None,
          str(res.get("core")))


def test_framework_gates():
    from virtual_large.jutai_integrator import framework_summary
    fw = framework_summary()
    check("経門: framework に対応が載る",
          "一念無量経門" in fw.get("gates", {})
          and "多念無辺経門" in fw.get("gates", {})
          and "南無正法蓮華経" in fw.get("gates", {})
          and "南舞妙琉蓮華経" in fw.get("gates", {})
          and "百花繚乱の法華経" in fw.get("gates", {}),
          str(fw.get("gates")))
    check("経門: 根本の位置づけが載る",
          "南無妙法蓮華経" in fw.get("root", ""))
    check("土台: 一切の平等と尊貴・永遠の尊厳が載る",
          "一切の平等と尊貴" in fw.get("foundation", "")
          and "永遠の尊厳" in fw.get("eternal_dignity", ""))


def main():
    test_framework_gates()
    test_refusal_profile()
    test_integrate_mixed_refusal()
    test_integrate_pure_refusal()
    test_integrate_superlative_dropped_record()
    test_equal_measure_grounding_wins()
    test_strip_footer()
    test_shiori_adapter_strips_footer()
    test_fundamental_check()
    test_plan_mutual_and_ledger_candidates()
    test_jutai_records_trace_and_clips()
    test_system_records_candidate_dispositions()
    print("FAILURES: %d" % len(FAILURES))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
