# -*- coding: utf-8 -*-
"""思考推論エンジン（jutai_engine.reasoning）の自動テスト。

土台は疑似モデル（FakeProvider）で、ネットワークを使わない。
実行: python3 -m unittest discover -s tests -v  （jutai-large/ の中で）
"""
import json
import os
import sys
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import providers
from jutai_engine import REASONING_VERSION, ReasoningEngine
from jutai_engine.reasoning import protocol


def make_engine(**kw):
    kw.setdefault("provider_factory", providers.get_provider)
    return ReasoningEngine(config={"default_provider": "fake"}, **kw)


def by_index(trace):
    return {rec["index"]: rec for rec in trace}


class UnknownAtRootProvider:
    """根本層で「分からない」を返す土台（途中で止まる段の試験用）。"""

    name = "stub"
    default_model = "stub-model"

    def generate(self, prompt, model=None):
        if "最終の答えを作ってください" in prompt:
            return "分からない"
        if "五蘊の順で受け止めてください" in prompt:
            return ("色：問いの文面。\n受：事実を求める調子。\n"
                    "想：主題は事実。\n行：根拠を示す向き。\n"
                    "識：事実についての問いとして受け取られた。")
        return "（下書き・点検・清浄の応答）"


class TestProtocol(unittest.TestCase):
    def test_protocol_table(self):
        table = protocol()
        self.assertEqual(len(table), 7)
        for entry in table:
            self.assertTrue(entry["role"])
            self.assertTrue(entry["layer"])
        layers = [e["layer"] for e in table]
        self.assertTrue(any("第8識" in x for x in layers))   # 前提集め＝蔵
        self.assertTrue(any("第6識" in x for x in layers))   # 段の推論＝三諦
        self.assertTrue(any("第10識" in x for x in layers))  # 段の結論＝根本

    def test_version_exported(self):
        self.assertEqual(REASONING_VERSION, "0.8.0")


class TestSingleStep(unittest.TestCase):
    def test_single_step_with_local_kura(self):
        engine = make_engine()
        result = engine.reason("すべての存在の尊厳について教えてください")
        self.assertFalse(result.unknown)
        self.assertFalse(result.incomplete)
        self.assertIn("最終の答え", result.conclusion)
        self.assertEqual(len(result.steps), 1)
        # 前提は蔵から引かれ、台帳に記録される
        self.assertTrue(result.premises)
        self.assertTrue(
            all(p["source"] == "蔵（第8識）" for p in result.premises))
        # その段の十層トレース：判断の層が働いている
        recs = by_index(result.steps[0].trace)
        for idx in (6, 7, 8, 9, 10):
            self.assertTrue(recs[idx]["ran"], f"第{idx}識が働いていない")

    def test_caller_premises(self):
        engine = make_engine(premise_source=lambda q: [])
        result = engine.reason(
            "材料について考えてください",
            premises=["材料：すべての存在は事実として存在する。"])
        self.assertFalse(result.unknown)
        self.assertFalse(result.incomplete)
        self.assertEqual(result.premises[0]["source"], "呼び出し側")


class TestUnknownLine(unittest.TestCase):
    def test_no_premises_means_unknown(self):
        engine = make_engine(premise_source=lambda q: [])
        result = engine.reason("何も引けない問い")
        self.assertTrue(result.unknown)
        self.assertEqual(result.conclusion, "分からない")
        self.assertEqual(result.premises, [])  # 台帳は空
        self.assertEqual(len(result.steps), 1)
        self.assertTrue(result.steps[0].unknown)
        recs = by_index(result.steps[0].trace)
        self.assertFalse(recs[6]["ran"])   # 推論は始まっていない
        self.assertFalse(recs[10]["ran"])


class TestChaining(unittest.TestCase):
    def test_steps_chain_conclusions(self):
        engine = make_engine(premise_source=lambda q: ["材料テキスト"])
        result = engine.reason(
            "全体の問い", steps=["第1の小問い", "第2の小問い"])
        self.assertFalse(result.incomplete)
        self.assertEqual(len(result.steps), 2)
        step2_sources = [p["source"] for p in result.steps[1].premises]
        self.assertIn("前段の結論（第1段）", step2_sources)
        self.assertIn("蔵（第8識）", step2_sources)
        self.assertEqual(result.conclusion, result.steps[1].conclusion)

    def test_citation_only_on_final_conclusion(self):
        engine = make_engine(premise_source=lambda q: ["材料テキスト"])
        result = engine.reason(
            "全体の問い", steps=["第1の小問い", "第2の小問い"],
            citation="出典: テスト材料")
        self.assertIn("出典: テスト材料", result.conclusion)
        self.assertEqual(result.citation, "出典: テスト材料")
        # 中間の段の結論（次の段の前提になる文）には出典を混ぜない
        chained = [p for p in result.steps[1].premises
                   if p["source"] == "前段の結論（第1段）"]
        self.assertTrue(chained)
        self.assertNotIn("出典", chained[0]["text"])


class TestStopConditions(unittest.TestCase):
    def test_max_steps_truncation(self):
        engine = make_engine(premise_source=lambda q: ["材料テキスト"])
        result = engine.reason(
            "全体の問い", steps=["小問い1", "小問い2", "小問い3"],
            max_steps=2)
        self.assertTrue(result.incomplete)
        self.assertEqual(len(result.steps), 2)
        self.assertIn("上限", result.stop_reason)
        self.assertIsNone(result.conclusion)
        # 途中までの結論は、全体の結論と区別して残る
        self.assertEqual(result.last_conclusion,
                         result.steps[1].conclusion)

    def test_step_unknown_stops_chain(self):
        engine = ReasoningEngine(
            config={"default_provider": "stub"},
            provider_factory=lambda name: UnknownAtRootProvider(),
            premise_source=lambda q: ["材料テキスト"])
        result = engine.reason(
            "すべての存在の尊厳について教えてください",
            steps=["第1の小問い", "第2の小問い"])
        self.assertTrue(result.incomplete)
        self.assertFalse(result.unknown)  # 前提は引けていた
        self.assertIsNone(result.conclusion)
        self.assertEqual(len(result.steps), 1)  # 第2段には進まない
        self.assertIn("第1段", result.stop_reason)


class TestResultShape(unittest.TestCase):
    def test_to_dict_is_json_serializable(self):
        engine = make_engine(premise_source=lambda q: ["材料テキスト"])
        result = engine.reason("問い", steps=["小問い"])
        data = result.to_dict()
        json.dumps(data, ensure_ascii=False)
        for key in ("question", "conclusion", "steps", "premises",
                    "unknown", "incomplete", "stop_reason",
                    "last_conclusion", "citation", "elapsed_ms"):
            self.assertIn(key, data)
        self.assertIsNotNone(data["elapsed_ms"])


if __name__ == "__main__":
    unittest.main()
