# -*- coding: utf-8 -*-
"""思考推論エンジン第2段（jutai_engine.reasoning）の自動テスト。

対象：世界カプセル併用の前提集め／小問いの自動分解／点検の指摘に
よる段のやり直し／台帳の抜粋形。
土台は疑似モデルと差し替え口で、ネットワークは使わない。
実行: python3 -m unittest discover -s tests -v  （jutai-large/ の中で）
"""
import os
import sys
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import providers
from jutai_engine import ReasoningEngine


def make_engine(**kw):
    kw.setdefault("provider_factory", providers.get_provider)
    return ReasoningEngine(config={"default_provider": "fake"}, **kw)


class TitleOnlyProvider:
    """カプセルのタイトル候補だけを出す土台（答えは作らない側）。"""

    name = "titles"
    default_model = "titles-model"

    def generate(self, prompt, model=None):
        if "記事タイトル" in prompt:
            return "富士山"
        return "（応答）"


def found_fetch(title):
    return {
        "status": "found",
        "excerpt": "富士山は標高3,776メートルの山である。",
        "source": {"article_title": "富士山",
                   "database": "Zカプセル日本語版（jawiki）",
                   "doi": "10.0000/test"},
    }


def notfound_fetch(title):
    return {"status": "not_found"}


class TestCapsulePremises(unittest.TestCase):
    def test_capsule_premise_recorded_with_citation(self):
        engine = make_engine(
            premise_source=lambda q: [],
            capsule_provider=TitleOnlyProvider(),
            capsule_fetch=found_fetch)
        result = engine.reason("富士山について教えてください",
                               use_capsule=True)
        self.assertFalse(result.unknown)
        self.assertFalse(result.incomplete)
        capsule_entries = [p for p in result.premises
                           if p["source"] == "世界カプセル（第8識）"]
        self.assertEqual(len(capsule_entries), 1)
        self.assertIn("出典: 記事「富士山」", capsule_entries[0]["citation"])
        self.assertIn("富士山", capsule_entries[0]["text"])
        # 呼び出し側が出典を渡さなくても、カプセルの出典が結論に付く
        self.assertEqual(result.citation, capsule_entries[0]["citation"])
        self.assertIn("出典: 記事「富士山」", result.conclusion)

    def test_capsule_not_found_falls_back(self):
        engine = make_engine(
            premise_source=lambda q: ["内の蔵の材料"],
            capsule_provider=TitleOnlyProvider(),
            capsule_fetch=notfound_fetch)
        result = engine.reason("何かの問い", use_capsule=True)
        self.assertFalse(result.incomplete)
        sources = [p["source"] for p in result.premises]
        self.assertEqual(sources, ["蔵（第8識）"])
        self.assertIsNone(result.citation)

    def test_capsule_off_by_default(self):
        engine = make_engine(
            premise_source=lambda q: ["内の蔵の材料"],
            capsule_provider=TitleOnlyProvider(),
            capsule_fetch=found_fetch)
        result = engine.reason("富士山について教えてください")
        sources = [p["source"] for p in result.premises]
        self.assertEqual(sources, ["蔵（第8識）"])


class DecomposeProvider(providers.FakeProvider):
    """段立ての応答を返す疑似の土台。"""

    def generate(self, prompt, model=None):
        if "小問い" in prompt and "分けてください" in prompt:
            return "小問い：第1の小問い\n小問い：第2の小問い"
        return super().generate(prompt, model=model)


class TestAutoDecompose(unittest.TestCase):
    def test_decomposer_port(self):
        engine = make_engine(
            premise_source=lambda q: ["材料テキスト"],
            decomposer=lambda q: ["小問いA", "小問いB"])
        result = engine.reason("全体の問い", decompose=True)
        self.assertFalse(result.incomplete)
        self.assertEqual([s.question for s in result.steps],
                         ["小問いA", "小問いB"])
        self.assertEqual(result.decomposition["mode"], "auto")

    def test_default_decomposer_uses_model(self):
        factory = lambda name: DecomposeProvider()
        engine = ReasoningEngine(
            config={"default_provider": "decomp"},
            provider_factory=factory,
            premise_source=lambda q: ["材料テキスト"])
        result = engine.reason("全体の問い", decompose=True)
        self.assertEqual([s.question for s in result.steps],
                         ["第1の小問い", "第2の小問い"])
        self.assertEqual(result.decomposition["mode"], "auto")
        self.assertIn("行", result.decomposition["method"])

    def test_decompose_failure_falls_back_to_single(self):
        engine = make_engine(
            premise_source=lambda q: ["材料テキスト"],
            decomposer=lambda q: [])
        result = engine.reason("全体の問い", decompose=True)
        self.assertEqual(len(result.steps), 1)
        self.assertEqual(result.steps[0].question, "全体の問い")
        self.assertEqual(result.decomposition["mode"], "single")

    def test_caller_steps_win_over_decompose(self):
        engine = make_engine(
            premise_source=lambda q: ["材料テキスト"],
            decomposer=lambda q: ["小問いA", "小問いB"])
        result = engine.reason("全体の問い", steps=["指定の小問い"],
                               decompose=True)
        self.assertEqual([s.question for s in result.steps],
                         ["指定の小問い"])
        self.assertEqual(result.decomposition["mode"], "caller")


class FlakyCheckProvider(providers.FakeProvider):
    """点検で、最初の1回だけ指摘を返す土台。"""

    def __init__(self):
        super().__init__(name="flaky")
        self.check_calls = 0

    def generate(self, prompt, model=None):
        if "点検してください" in prompt:
            self.check_calls += 1
            if self.check_calls == 1:
                return "指摘：決めつけた言い方になっている"
            return "指摘：なし"
        return super().generate(prompt, model=model)


class AlwaysIssueProvider(providers.FakeProvider):
    """点検で、毎回指摘を返す土台。"""

    def generate(self, prompt, model=None):
        if "点検してください" in prompt:
            return "指摘：偏りが残っている"
        return super().generate(prompt, model=model)


class TestCheckRetry(unittest.TestCase):
    def test_retry_clears_issue(self):
        holder = {}

        def factory(name):
            holder.setdefault("p", FlakyCheckProvider())
            return holder["p"]

        engine = ReasoningEngine(
            config={"default_provider": "flaky"},
            provider_factory=factory,
            premise_source=lambda q: ["材料テキスト"])
        result = engine.reason("問い")
        step = result.steps[0]
        self.assertEqual(step.check_retries, 1)
        self.assertEqual(step.check_issues, [])
        self.assertEqual(step.first_check_issues,
                         ["決めつけた言い方になっている"])
        self.assertFalse(result.incomplete)

    def test_retry_exhausted_records_issue(self):
        engine = ReasoningEngine(
            config={"default_provider": "always"},
            provider_factory=lambda name: AlwaysIssueProvider(),
            premise_source=lambda q: ["材料テキスト"])
        result = engine.reason("問い")
        step = result.steps[0]
        self.assertEqual(step.check_retries, 1)  # やり直しは1回まで
        self.assertEqual(step.check_issues, ["偏りが残っている"])
        # 指摘が残っても、結論が出ていれば段は完走として記録する
        self.assertFalse(result.incomplete)

    def test_retry_disabled(self):
        engine = ReasoningEngine(
            config={"default_provider": "always"},
            provider_factory=lambda name: AlwaysIssueProvider(),
            premise_source=lambda q: ["材料テキスト"])
        result = engine.reason("問い", retry_on_check=False)
        self.assertEqual(result.steps[0].check_retries, 0)
        self.assertEqual(result.steps[0].check_issues, ["偏りが残っている"])


class TestLedgerShape(unittest.TestCase):
    LONG = "あ" * 500

    def test_excerpt_ledger(self):
        engine = make_engine(premise_source=lambda q: [self.LONG])
        result = engine.reason("問い", ledger="excerpt",
                               ledger_excerpt_chars=100)
        entry = result.premises[0]
        self.assertTrue(entry["excerpt"])
        self.assertEqual(entry["full_chars"], 500)
        self.assertEqual(len(entry["text"]), 101)  # 100字＋「…」
        # 材料が引けた事自体は変わらず、段は完走する
        self.assertFalse(result.incomplete)

    def test_full_ledger_by_default(self):
        engine = make_engine(premise_source=lambda q: [self.LONG])
        result = engine.reason("問い")
        entry = result.premises[0]
        self.assertEqual(entry["text"], self.LONG)
        self.assertNotIn("excerpt", entry)


if __name__ == "__main__":
    unittest.main()
