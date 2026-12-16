# -*- coding: utf-8 -*-
"""思考推論エンジン第6段の自動テスト。

対象：振り分けの既定の組（fleet_stage_providers）の振り分け直し。
第5段の組で Gemini に寄っていた3コア（五蘊・蔵・根本）を、
Groq・OpenRouter・NVIDIA へ振り分け直し、既定の組から Gemini を
外した事を固定する。土台は名前ごとに疑似モデルを返す工場へ
差し替え、ネットワークは使わない。実モデルでの測定は行わない
（明朝に別途実施）。
実行: python3 -m unittest discover -s tests -v  （jutai-large/ の中で）
"""
import os
import sys
import unittest
from collections import Counter

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import pipeline
import providers
from jutai_engine import ReasoningEngine, fleet_stage_providers


def make_engine(**kw):
    kw.setdefault("provider_factory", providers.get_provider)
    return ReasoningEngine(config={"default_provider": "fake"}, **kw)


class TestFleetPresetStage6(unittest.TestCase):
    def test_preset_has_no_gemini(self):
        preset = fleet_stage_providers()
        self.assertEqual(set(preset.keys()), set(pipeline.STAGES))
        # 第6段の振り分け直し：既定の組から Gemini を外した
        self.assertNotIn("gemini", preset.values())

    def test_preset_balanced_two_cores_each(self):
        preset = fleet_stage_providers()
        counts = Counter(preset.values())
        # 3社へ各2コアずつ。1社に3コア以上寄せない
        self.assertEqual(set(counts.keys()),
                         {"groq", "openrouter", "nvidia"})
        for name, n in counts.items():
            self.assertEqual(n, 2, f"{name} に {n} コア寄っている")
        for name in counts:
            self.assertIn(name, providers.KNOWN_PROVIDERS)

    def test_moved_cores_went_to_expected_providers(self):
        preset = fleet_stage_providers()
        # 第5段で Gemini だった3コアの行き先
        self.assertEqual(preset["goun"], "nvidia")
        self.assertEqual(preset["kura"], "groq")
        self.assertEqual(preset["root"], "openrouter")
        # 第5段から動かしていない3コア
        self.assertEqual(preset["reason"], "groq")
        self.assertEqual(preset["check"], "openrouter")
        self.assertEqual(preset["purify"], "nvidia")

    def test_preset_applied_and_recorded(self):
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
        # 根本コア（仕上げ）の担い手が OpenRouter として記録される
        self.assertEqual(cores_rec["root"]["provider"], "openrouter")


if __name__ == "__main__":
    unittest.main()
