# -*- coding: utf-8 -*-
"""思考推論エンジン第7段の自動テスト。

対象：フェイルオーバー（自前土台設計書 第4節）。土台が制限
（RateLimited）・接続不能（ProviderUnavailable）で失敗した時に、
段の試行を候補の列の次の土台で回し直す事、切り替えの記録が
結果の fleet["failover"] に残る事、尽きた土台が次の呼び出しで
候補から外れる事、無効の時は従来どおり失敗が伝わる事を固定する。
土台は疑似モデルへ差し替え、ネットワークは使わない。
実行: python3 -m unittest discover -s tests -v  （jutai-large/ の中で）
"""
import os
import sys
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import providers
from jutai_engine import ReasoningEngine, fleet_stage_providers
from jutai_engine.reasoning import FAILOVER_CHAINS, FailoverProvider


class FlakyProvider:
    """常に指定の例外で失敗する疑似の土台。呼ばれた回数を数える。"""

    def __init__(self, name, error):
        self.name = name
        self.default_model = f"{name}-model"
        self.error = error
        self.calls = 0

    def generate(self, prompt, model=None):
        self.calls += 1
        raise self.error


def make_factory(flaky):
    """flaky（名前→例外）の土台は失敗させ、それ以外は疑似応答。"""
    instances = {}

    def factory(name):
        if name not in instances:
            if name in flaky:
                instances[name] = FlakyProvider(name, flaky[name])
            else:
                instances[name] = providers.FakeProvider(name)
        return instances[name]

    factory.instances = instances
    return factory


def make_engine(factory, **kw):
    kw.setdefault("provider_factory", factory)
    kw.setdefault("premise_source", lambda q: ["材料テキスト"])
    return ReasoningEngine(config={"default_provider": "fake"}, **kw)


class TestFailoverProviderUnit(unittest.TestCase):
    def test_rate_limited_switches_to_next(self):
        factory = make_factory({"groq": providers.RateLimited("枠")})
        shared = {"exhausted": {}, "switches": [], "cooldown": 3600}
        p = FailoverProvider(FAILOVER_CHAINS["groq"], factory, shared)
        out = p.generate("三諦で考える")
        self.assertTrue(out)
        self.assertGreaterEqual(factory.instances["groq"].calls, 1)
        self.assertTrue(shared["switches"])
        self.assertIn("groq", shared["exhausted"])

    def test_unavailable_switches_to_next(self):
        factory = make_factory(
            {"nvidia": providers.ProviderUnavailable("未接続")})
        shared = {"exhausted": {}, "switches": [], "cooldown": 3600}
        p = FailoverProvider(FAILOVER_CHAINS["nvidia"], factory, shared)
        out = p.generate("三諦で考える")
        self.assertTrue(out)
        self.assertIn("nvidia", shared["exhausted"])

    def test_all_candidates_fail_raises_last(self):
        errors = {n: providers.RateLimited("枠")
                  for n in FAILOVER_CHAINS["groq"]}
        factory = make_factory(errors)
        shared = {"exhausted": {}, "switches": [], "cooldown": 3600}
        p = FailoverProvider(FAILOVER_CHAINS["groq"], factory, shared)
        with self.assertRaises(providers.RateLimited):
            p.generate("三諦で考える")

    def test_exhausted_provider_is_skipped(self):
        factory = make_factory({"groq": providers.RateLimited("枠")})
        shared = {"exhausted": {}, "switches": [], "cooldown": 3600}
        p = FailoverProvider(FAILOVER_CHAINS["groq"], factory, shared)
        p.generate("三諦で考える")
        calls_after_first = factory.instances["groq"].calls
        p.generate("三諦で考える")
        # 尽きた groq は2回目では呼ばれない（候補から外れる）
        self.assertEqual(factory.instances["groq"].calls,
                         calls_after_first)


class TestFailoverIntegration(unittest.TestCase):
    def test_reason_completes_via_failover_and_records(self):
        # 蔵・三諦の第1候補 Groq が常に制限にかかる条件
        factory = make_factory({"groq": providers.RateLimited("枠")})
        engine = make_engine(factory)
        result = engine.reason(
            "問い", steps=["問い"],
            stage_providers=fleet_stage_providers(), failover=True)
        self.assertIsNotNone(result.conclusion)
        self.assertFalse(result.unknown)
        fo = result.fleet["failover"]
        self.assertTrue(fo["enabled"])
        self.assertTrue(fo["switches"])
        self.assertIn("groq", fo["exhausted"])
        froms = {s["from"] for s in fo["switches"]}
        self.assertIn("groq", froms)

    def test_failover_off_keeps_old_behavior(self):
        factory = make_factory({"groq": providers.RateLimited("枠")})
        engine = make_engine(factory)
        with self.assertRaises(providers.RateLimited):
            engine.reason(
                "問い", steps=["問い"],
                stage_providers=fleet_stage_providers(), failover=False)

    def test_exhausted_skipped_on_next_reason(self):
        factory = make_factory({"groq": providers.RateLimited("枠")})
        engine = make_engine(factory)
        engine.reason("問い", steps=["問い"],
                      stage_providers=fleet_stage_providers(),
                      failover=True)
        calls_after_first = factory.instances["groq"].calls
        result = engine.reason("問い", steps=["問い"],
                               stage_providers=fleet_stage_providers(),
                               failover=True)
        self.assertIsNotNone(result.conclusion)
        # 2回目の推論では、尽きた Groq は呼ばれない
        self.assertEqual(factory.instances["groq"].calls,
                         calls_after_first)


if __name__ == "__main__":
    unittest.main()
