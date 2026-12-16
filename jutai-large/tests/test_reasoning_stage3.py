# -*- coding: utf-8 -*-
"""思考推論エンジン第3段（jutai_engine.reasoning）の自動テスト。

対象：小問いの重なり寄せ／世界カプセル引きの問い全体で1回化／
軽い土台の設定（点検・清浄）／最終結論の完結性の仕上げ／点検の
指摘を次の試行へ渡すやり直し（同じ指摘の繰り返しで止める判断）。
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


class TestMergeOverlaps(unittest.TestCase):
    def test_containment_merge(self):
        engine = make_engine(
            premise_source=lambda q: ["材料テキスト"],
            decomposer=lambda q: [
                "世界カプセルとは何ですか",
                "世界カプセルとは何ですか、仕組みも教えてください",
                "学校のない子どもにどう役立ちますか"])
        result = engine.reason("全体の問い", decompose=True)
        self.assertEqual([s.question for s in result.steps],
                         ["世界カプセルとは何ですか",
                          "学校のない子どもにどう役立ちますか"])
        self.assertEqual(result.decomposition["raw_count"], 3)
        self.assertEqual(result.decomposition["count"], 2)
        merged = result.decomposition["merged"]
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["dropped"],
                         "世界カプセルとは何ですか、仕組みも教えてください")
        self.assertEqual(merged[0]["kept"], "世界カプセルとは何ですか")
        self.assertEqual(merged[0]["similarity"], 1.0)

    def test_bigram_merge(self):
        engine = make_engine(
            premise_source=lambda q: ["材料テキスト"],
            decomposer=lambda q: [
                "富士山の高さはどれくらいですか",
                "富士山の高さはどのくらいですか",
                "富士山はどこにありますか"])
        result = engine.reason("全体の問い", decompose=True)
        self.assertEqual([s.question for s in result.steps],
                         ["富士山の高さはどれくらいですか",
                          "富士山はどこにありますか"])
        self.assertEqual(len(result.decomposition["merged"]), 1)

    def test_merge_to_single_falls_back(self):
        engine = make_engine(
            premise_source=lambda q: ["材料テキスト"],
            decomposer=lambda q: [
                "世界カプセルとは何ですか",
                "世界カプセルとは何ですか、仕組みも教えてください"])
        result = engine.reason("全体の問い", decompose=True)
        self.assertEqual(result.decomposition["mode"], "single")
        self.assertEqual(len(result.steps), 1)
        self.assertEqual(result.steps[0].question, "全体の問い")

    def test_short_distinct_steps_not_merged(self):
        # 短い小問いは、共通の言い回しだけで寄せない（閾値の実測調整）
        engine = make_engine(
            premise_source=lambda q: ["材料テキスト"],
            decomposer=lambda q: ["小問いA", "小問いB"])
        result = engine.reason("全体の問い", decompose=True)
        self.assertEqual([s.question for s in result.steps],
                         ["小問いA", "小問いB"])
        self.assertEqual(result.decomposition["merged"], [])


class CountingTitleProvider:
    """カプセルのタイトル候補だけを出す土台（呼び出し回数を数える）。"""

    name = "titles"
    default_model = "titles-model"

    def __init__(self):
        self.title_calls = 0

    def generate(self, prompt, model=None):
        if "記事タイトル" in prompt:
            self.title_calls += 1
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


class TestCapsuleOnce(unittest.TestCase):
    def test_capsule_fetched_once_for_whole_question(self):
        titles = CountingTitleProvider()
        fetch_calls = []

        def counting_fetch(title):
            fetch_calls.append(title)
            return found_fetch(title)

        engine = make_engine(
            premise_source=lambda q: ["内の蔵の材料"],
            capsule_provider=titles,
            capsule_fetch=counting_fetch)
        result = engine.reason(
            "富士山について教えてください",
            steps=["第1の小問い", "第2の小問い", "第3の小問い"],
            use_capsule=True)
        self.assertFalse(result.incomplete)
        # タイトル候補の生成も、API引きも、問い全体で1回だけ
        self.assertEqual(titles.title_calls, 1)
        self.assertEqual(len(fetch_calls), 1)
        # カプセルの前提は第1段にだけ配られる
        capsule_entries = [p for p in result.premises
                           if p["source"] == "世界カプセル（第8識）"]
        self.assertEqual(len(capsule_entries), 1)
        self.assertEqual(capsule_entries[0]["step"], 1)
        # 引きの記録と出典
        self.assertTrue(result.capsule["found"])
        self.assertEqual(result.capsule["fetched_for"], "question")
        self.assertEqual(result.citation, capsule_entries[0]["citation"])


class LightProvider:
    """点検・清浄の軽い土台。受けたプロンプトを記録する。"""

    name = "light"
    default_model = "light-model"

    def __init__(self):
        self.calls = []

    def generate(self, prompt, model=None):
        self.calls.append(prompt)
        if "点検してください" in prompt:
            return "指摘：なし"
        if "尊厳の物差しで確かめて" in prompt:
            return "清浄済みの下書き：すべての存在を尊いものとして扱う下書きです。"
        return "（軽い土台の応答）"


class TestLightStages(unittest.TestCase):
    def _factory(self, holder):
        def factory(name):
            if name not in holder:
                holder[name] = (LightProvider() if name == "light"
                                else providers.FakeProvider())
            return holder[name]
        return factory

    def test_light_provider_used_for_check_and_purify(self):
        holder = {}
        engine = ReasoningEngine(
            config={"default_provider": "fake"},
            provider_factory=self._factory(holder),
            premise_source=lambda q: ["材料テキスト"],
            light_provider="light")
        result = engine.reason("問い")
        light = holder["light"]
        fake = holder["fake"]
        self.assertTrue(any("点検してください" in c for c in light.calls))
        self.assertTrue(any("尊厳の物差しで確かめて" in c
                            for c in light.calls))
        # 重い段（三諦・根本）は従来の土台のまま
        self.assertTrue(any("三諦で考える" in c for c in fake.calls))
        self.assertTrue(any("最終の答えを作ってください" in c
                            for c in fake.calls))
        self.assertFalse(any("点検してください" in c for c in fake.calls))
        self.assertEqual(result.stage_overrides,
                         {"check": "light", "purify": "light"})
        # エンジンの設定その物は書き換わっていない
        self.assertFalse(engine._engine.config.get("stages"))

    def test_no_light_by_default(self):
        holder = {}
        engine = ReasoningEngine(
            config={"default_provider": "fake"},
            provider_factory=self._factory(holder),
            premise_source=lambda q: ["材料テキスト"])
        result = engine.reason("問い")
        self.assertIsNone(result.stage_overrides)
        self.assertNotIn("light", holder)

    def test_light_provider_per_call(self):
        holder = {}
        engine = ReasoningEngine(
            config={"default_provider": "fake"},
            provider_factory=self._factory(holder),
            premise_source=lambda q: ["材料テキスト"])
        result = engine.reason("問い", light_provider="light")
        self.assertEqual(result.stage_overrides,
                         {"check": "light", "purify": "light"})


class TruncatedRootProvider(providers.FakeProvider):
    """根本層で、文の途中で終わる答えを返す土台。"""

    def generate(self, prompt, model=None):
        if "文として完結させてください" in prompt:
            return "最終の答えです。すべての存在は、事実としてある一点で同じです。"
        if "最終の答えを作ってください" in prompt:
            return "最終の答えです。すべての存在は、事実としてある一点で"
        return super().generate(prompt, model=model)


class AlwaysTruncatedProvider(providers.FakeProvider):
    """仕上げでも、文の途中で終わる文しか返さない土台。"""

    def generate(self, prompt, model=None):
        if "最終の答えを作ってください" in prompt:
            return "最終の答えです。すべての存在は、事実としてある一点で"
        if "文として完結させてください" in prompt:
            return "最終の答えです。すべての存在は、事実としてある"
        return super().generate(prompt, model=model)


class TestCompletion(unittest.TestCase):
    def test_truncated_conclusion_repaired(self):
        engine = ReasoningEngine(
            config={"default_provider": "trunc"},
            provider_factory=lambda name: TruncatedRootProvider(),
            premise_source=lambda q: ["材料テキスト"])
        result = engine.reason("問い")
        self.assertEqual(
            result.conclusion,
            "最終の答えです。すべての存在は、事実としてある一点で同じです。")
        self.assertEqual(result.completion,
                         {"checked": True, "truncated": True,
                          "repaired": True})

    def test_complete_conclusion_untouched(self):
        holder = {}

        def factory(name):
            holder.setdefault("p", providers.FakeProvider())
            return holder["p"]

        engine = ReasoningEngine(
            config={"default_provider": "fake"},
            provider_factory=factory,
            premise_source=lambda q: ["材料テキスト"])
        result = engine.reason("問い")
        self.assertEqual(result.completion,
                         {"checked": True, "truncated": False,
                          "repaired": False})
        root_calls = [c for c in holder["p"].calls
                      if "最終の答えを作ってください" in c]
        self.assertEqual(len(root_calls), 1)  # 仕上げの追加呼び出しなし

    def test_repair_failure_keeps_original(self):
        engine = ReasoningEngine(
            config={"default_provider": "trunc"},
            provider_factory=lambda name: AlwaysTruncatedProvider(),
            premise_source=lambda q: ["材料テキスト"])
        result = engine.reason("問い")
        self.assertEqual(
            result.conclusion,
            "最終の答えです。すべての存在は、事実としてある一点で")
        self.assertEqual(result.completion,
                         {"checked": True, "truncated": True,
                          "repaired": False})

    def test_unknown_has_no_completion(self):
        engine = make_engine(premise_source=lambda q: [])
        result = engine.reason("何も引けない問い")
        self.assertTrue(result.unknown)
        self.assertIsNone(result.completion)


class FeedbackProvider(providers.FakeProvider):
    """点検で最初の1回だけ指摘を返し、受けたプロンプトを記録する土台。"""

    def __init__(self):
        super().__init__(name="feedback")
        self.check_calls = 0

    def generate(self, prompt, model=None):
        if "点検してください" in prompt:
            self.calls.append(prompt)
            self.check_calls += 1
            if self.check_calls == 1:
                return "指摘：決めつけた言い方になっている"
            return "指摘：なし"
        return super().generate(prompt, model=model)


class SameIssueProvider(providers.FakeProvider):
    """点検で、毎回同じ指摘を返す土台。"""

    def generate(self, prompt, model=None):
        if "点検してください" in prompt:
            return "指摘：偏りが残っている"
        return super().generate(prompt, model=model)


class ChangingIssueProvider(providers.FakeProvider):
    """点検で、毎回違う指摘を返す土台。"""

    def __init__(self):
        super().__init__(name="changing")
        self.check_calls = 0

    def generate(self, prompt, model=None):
        if "点検してください" in prompt:
            self.check_calls += 1
            return f"指摘：指摘その{self.check_calls}"
        return super().generate(prompt, model=model)


class TestCheckFeedbackRetry(unittest.TestCase):
    def test_issues_passed_to_next_attempt(self):
        holder = {}

        def factory(name):
            holder.setdefault("p", FeedbackProvider())
            return holder["p"]

        engine = ReasoningEngine(
            config={"default_provider": "feedback"},
            provider_factory=factory,
            premise_source=lambda q: ["材料テキスト"])
        result = engine.reason("問い")
        step = result.steps[0]
        self.assertEqual(step.check_retries, 1)
        self.assertEqual(step.check_issues, [])
        self.assertEqual(step.check_history,
                         [["決めつけた言い方になっている"], []])
        self.assertFalse(step.check_repeated_stop)
        # 2回目の試行の下書きには、指摘が材料として渡っている
        draft_prompts = [c for c in holder["p"].calls
                         if "三諦で考える" in c]
        self.assertEqual(len(draft_prompts), 2)
        self.assertIn("点検（第7識）からの指摘", draft_prompts[1])
        self.assertIn("決めつけた言い方になっている", draft_prompts[1])
        # 台帳にも、出どころを明示して記録される
        feedback_entries = [p for p in result.premises
                            if p["source"] == "点検（第7識）の指摘"]
        self.assertEqual(len(feedback_entries), 1)
        self.assertIn("決めつけた言い方になっている",
                      feedback_entries[0]["text"])

    def test_repeated_issue_stops_retry(self):
        engine = ReasoningEngine(
            config={"default_provider": "same"},
            provider_factory=lambda name: SameIssueProvider(),
            premise_source=lambda q: ["材料テキスト"])
        result = engine.reason("問い")
        step = result.steps[0]
        # 上限（2回）を待たず、同じ指摘の繰り返しで止める
        self.assertEqual(step.check_retries, 1)
        self.assertTrue(step.check_repeated_stop)
        self.assertEqual(step.check_history,
                         [["偏りが残っている"], ["偏りが残っている"]])
        self.assertEqual(step.check_issues, ["偏りが残っている"])
        self.assertFalse(result.incomplete)

    def _changing_engine(self):
        holder = {}

        def factory(name):
            holder.setdefault("p", ChangingIssueProvider())
            return holder["p"]

        return ReasoningEngine(
            config={"default_provider": "changing"},
            provider_factory=factory,
            premise_source=lambda q: ["材料テキスト"])

    def test_changing_issues_reach_cap(self):
        result = self._changing_engine().reason("問い")
        step = result.steps[0]
        self.assertEqual(step.check_retries, 2)  # 既定の上限
        self.assertFalse(step.check_repeated_stop)
        self.assertEqual(len(step.check_history), 3)
        self.assertEqual(step.check_issues, ["指摘その3"])

    def test_max_check_retries_param(self):
        result = self._changing_engine().reason("問い", max_check_retries=1)
        self.assertEqual(result.steps[0].check_retries, 1)
        self.assertEqual(len(result.steps[0].check_history), 2)


if __name__ == "__main__":
    unittest.main()
