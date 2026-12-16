# -*- coding: utf-8 -*-
"""思考推論エンジン第5段の自動テスト。

対象：コアごとの所要時間の記録（timings）／複数社の無料枠への
振り分けの既定の組（fleet_stage_providers）／世界カプセル引き
（AIS API）への再試行（間を置いて1回）。
土台は疑似モデルと差し替え口で、ネットワークは使わない。
実行: python3 -m unittest discover -s tests -v  （jutai-large/ の中で）
"""
import json
import os
import sys
import time
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import pipeline
import providers
from jutai_engine import ReasoningEngine, fleet_stage_providers


def make_engine(**kw):
    kw.setdefault("provider_factory", providers.get_provider)
    return ReasoningEngine(config={"default_provider": "fake"}, **kw)


class SlowFakeProvider(providers.FakeProvider):
    """応答に少し時間をかける疑似の土台（所要の記録の確認用）。"""

    def generate(self, prompt, model=None):
        time.sleep(0.01)
        return super().generate(prompt, model=model)


def slow_factory(name):
    return SlowFakeProvider(name)


class TestCoreTimings(unittest.TestCase):
    def test_timings_cover_six_cores(self):
        engine = make_engine(provider_factory=slow_factory,
                             premise_source=lambda q: ["材料テキスト"])
        result = engine.reason("問い", steps=["小問い1", "小問い2"])
        data = result.to_dict()
        json.dumps(data, ensure_ascii=False)
        timings = data["timings"]
        self.assertEqual(timings["total_ms"], data["elapsed_ms"])
        cores = timings["cores"]
        self.assertEqual(len(cores), 6)
        # コアは、土台を呼ぶ段（pipeline の STAGES）に1つずつ対応する
        self.assertEqual([c["stage"] for c in cores],
                         list(pipeline.STAGES))
        for c in cores:
            self.assertIsInstance(c["ms"], int)
            self.assertGreaterEqual(c["ms"], 0)
            self.assertEqual(c["provider"], "fake")
        # 後半の段（reason／check／purify／root）は実際に土台を
        # 呼ぶため、コア合計は正の値になる
        by_stage = {c["stage"]: c for c in cores}
        for stage in ("reason", "check", "purify", "root"):
            self.assertGreater(by_stage[stage]["ms"], 0)

    def test_step_timings_breakdown(self):
        engine = make_engine(premise_source=lambda q: ["材料テキスト"])
        result = engine.reason("問い", steps=["小問い1", "小問い2"])
        self.assertEqual(len(result.timings["steps"]), 2)
        for s in result.steps:
            self.assertIsNotNone(s.timings)
            for stage in ("goun", "kura", "reason", "check",
                          "purify", "root"):
                self.assertIn(stage, s.timings)
        # コア合計は、段ごとの内訳の合計と一致する（段立て・仕上げ
        # を使わない通常の2段では、差は出ない）
        totals = {c["stage"]: c["ms"]
                  for c in result.timings["cores"]}
        for stage in ("goun", "kura", "reason", "check",
                      "purify", "root"):
            summed = sum(s.timings.get(stage, 0) for s in result.steps)
            self.assertEqual(totals[stage], summed)

    def test_timings_on_unknown_step(self):
        engine = make_engine(premise_source=lambda q: [])
        result = engine.reason("前提の無い問い")
        self.assertTrue(result.unknown)
        step = result.steps[0]
        self.assertIn("goun", step.timings)
        self.assertIn("kura", step.timings)


class TestFleetPreset(unittest.TestCase):
    def test_preset_spreads_across_providers(self):
        preset = fleet_stage_providers()
        self.assertEqual(set(preset.keys()), set(pipeline.STAGES))
        names = set(preset.values())
        # 1社の制限に当たりにくくするため、複数社へ分散している
        self.assertGreaterEqual(len(names), 3)
        for name in names:
            self.assertIn(name, providers.KNOWN_PROVIDERS)

    def test_preset_applied_and_recorded(self):
        # 土台の工場は名前ごとに疑似モデルを返す物に差し替え、
        # 実モデルは呼ばない
        def any_fake_factory(name):
            return providers.FakeProvider(name)

        engine = make_engine(provider_factory=any_fake_factory,
                             premise_source=lambda q: ["材料テキスト"])
        preset = fleet_stage_providers()
        result = engine.reason("問い", stage_providers=preset)
        self.assertEqual(result.stage_overrides, preset)
        by_stage = {c["stage"]: c for c in result.timings["cores"]}
        for stage, name in preset.items():
            self.assertEqual(by_stage[stage]["provider"], name)
        cores_rec = {c["stage"]: c for c in result.fleet["cores"]}
        for stage, name in preset.items():
            self.assertEqual(cores_rec[stage]["provider"], name)


class TitleOnlyProvider:
    """カプセルのタイトル候補だけを出す土台（答えは作らない側）。"""

    name = "titles"
    default_model = "titles-model"

    def generate(self, prompt, model=None):
        if "記事タイトル" in prompt:
            return "富士山"
        return "（応答）"


def found_payload(title):
    return {
        "status": "found",
        "excerpt": "富士山は標高3,776メートルの山である。",
        "source": {"article_title": "富士山",
                   "database": "Zカプセル日本語版（jawiki）",
                   "doi": "10.0000/test"},
    }


class TestCapsuleRetry(unittest.TestCase):
    def test_retry_once_on_fetch_error(self):
        calls = {"n": 0}

        def flaky_fetch(title):
            calls["n"] += 1
            if calls["n"] == 1:
                raise ConnectionError("AIS APIへの接続の一時不良")
            return found_payload(title)

        engine = make_engine(
            premise_source=lambda q: [],
            capsule_provider=TitleOnlyProvider(),
            capsule_fetch=flaky_fetch,
            capsule_retry_delay=0)
        result = engine.reason("富士山について教えてください",
                               use_capsule=True)
        self.assertTrue(result.capsule["found"])
        self.assertEqual(result.capsule["attempts"], 2)
        self.assertTrue(result.capsule["retried"])
        self.assertEqual(calls["n"], 2)
        self.assertIn("ms", result.capsule)

    def test_no_retry_on_genuine_not_found(self):
        calls = {"n": 0}

        def notfound_fetch(title):
            calls["n"] += 1
            return {"status": "not_found"}

        engine = make_engine(
            premise_source=lambda q: ["内の蔵の材料"],
            capsule_provider=TitleOnlyProvider(),
            capsule_fetch=notfound_fetch,
            capsule_retry_delay=0)
        result = engine.reason("何かの問い", use_capsule=True)
        self.assertFalse(result.capsule["found"])
        # 記事が無い（知識の不足）場合は、引き直しても変わらない
        self.assertEqual(result.capsule["attempts"], 1)
        self.assertFalse(result.capsule["retried"])
        self.assertIn("知識の不足", result.capsule["diagnosis"])
        self.assertEqual(calls["n"], 1)

    def test_retry_gives_up_after_one(self):
        calls = {"n": 0}

        def always_broken(title):
            calls["n"] += 1
            raise ConnectionError("接続不良")

        engine = make_engine(
            premise_source=lambda q: ["内の蔵の材料"],
            capsule_provider=TitleOnlyProvider(),
            capsule_fetch=always_broken,
            capsule_retry_delay=0)
        result = engine.reason("富士山について教えてください",
                               use_capsule=True)
        # 再試行は1回まで。それ以上は繰り返さず、内の蔵で進む
        self.assertFalse(result.capsule["found"])
        self.assertEqual(result.capsule["attempts"], 2)
        self.assertTrue(result.capsule["retried"])
        self.assertIn("取得エラー", result.capsule["diagnosis"])
        self.assertEqual(calls["n"], 2)
        self.assertFalse(result.incomplete)


if __name__ == "__main__":
    unittest.main()
