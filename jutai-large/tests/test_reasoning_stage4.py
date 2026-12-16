# -*- coding: utf-8 -*-
"""思考推論エンジン第4段（多連装型）の自動テスト。

対象：段ごとの土台の振り分け（stage_providers、light_provider との
優先順位）／独立処理の並列実行（世界カプセル引き∥自動分解、
受け取り∥前提集め）／連装の記録（fleet）／カプセル引きの失敗の
記録。
土台は疑似モデルと差し替え口で、ネットワークは使わない。
実行: python3 -m unittest discover -s tests -v  （jutai-large/ の中で）
"""
import json
import os
import sys
import threading
import time
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import providers
from jutai_engine import ReasoningEngine


class RecordingProvider(providers.FakeProvider):
    """受けたプロンプトを記録する土台（名前を変えて使う）。"""

    def __init__(self, name):
        super().__init__(name=name)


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


def make_factory(holder):
    def factory(name):
        if name not in holder:
            if name == "light":
                holder[name] = LightProvider()
            else:
                holder[name] = RecordingProvider(name)
        return holder[name]
    return factory


class TestStageProviders(unittest.TestCase):
    def test_distribution_by_stage_providers(self):
        holder = {}
        engine = ReasoningEngine(
            config={"default_provider": "fake"},
            provider_factory=make_factory(holder),
            premise_source=lambda q: ["材料テキスト"])
        result = engine.reason("問い", stage_providers={"check": "light"})
        self.assertEqual(result.stage_overrides, {"check": "light"})
        self.assertEqual(result.fleet["stage_providers"],
                         {"check": "light"})
        light = holder["light"]
        fake = holder["fake"]
        # 点検だけが軽い土台へ振り分けられ、清浄は従来の土台のまま
        self.assertTrue(any("点検してください" in c for c in light.calls))
        self.assertFalse(any("尊厳の物差しで確かめて" in c
                             for c in light.calls))
        self.assertTrue(any("尊厳の物差しで確かめて" in c
                            for c in fake.calls))

    def test_stage_providers_beat_light_provider(self):
        holder = {}
        engine = ReasoningEngine(
            config={"default_provider": "fake"},
            provider_factory=make_factory(holder),
            premise_source=lambda q: ["材料テキスト"],
            light_provider="light")
        result = engine.reason(
            "問い", stage_providers={"check": "other"})
        self.assertEqual(result.stage_overrides,
                         {"check": "other", "purify": "light"})
        # 点検は明示の振り分け先、清浄は軽い土台が担う
        self.assertTrue(any("点検してください" in c
                            for c in holder["other"].calls))
        self.assertTrue(any("尊厳の物差しで確かめて" in c
                            for c in holder["light"].calls))

    def test_fleet_record_shape(self):
        engine = ReasoningEngine(
            config={"default_provider": "fake"},
            provider_factory=providers.get_provider,
            premise_source=lambda q: ["材料テキスト"])
        result = engine.reason("問い")
        data = result.to_dict()
        json.dumps(data, ensure_ascii=False)
        self.assertEqual(data["fleet"]["stage_providers"], {})
        self.assertIn("受け取り∥前提集め", data["fleet"]["parallel"])


class TitleOnlyProvider:
    """カプセルのタイトル候補だけを出す土台。"""

    name = "titles"
    default_model = "titles-model"

    def generate(self, prompt, model=None):
        if "記事タイトル" in prompt:
            return "富士山"
        return "（応答）"


def found_payload():
    return {
        "status": "found",
        "excerpt": "富士山は標高3,776メートルの山である。",
        "source": {"article_title": "富士山",
                   "database": "Zカプセル日本語版（jawiki）",
                   "doi": "10.0000/test"},
    }


class TestParallelFleet(unittest.TestCase):
    def test_capsule_parallel_with_decompose(self):
        # 分解器が動くまでカプセル引きを待たせる。並列でなければ
        # 引きは制限時間（5秒）まで止まるため、所要で並列を確かめる
        gate = threading.Event()

        def decomposer(q):
            gate.set()
            return ["第1の小問い", "第2の小問い"]

        def waiting_fetch(title):
            gate.wait(timeout=5)
            return found_payload()

        engine = ReasoningEngine(
            config={"default_provider": "fake"},
            provider_factory=providers.get_provider,
            premise_source=lambda q: ["材料テキスト"],
            capsule_provider=TitleOnlyProvider(),
            capsule_fetch=waiting_fetch,
            decomposer=decomposer)
        t0 = time.time()
        result = engine.reason("全体の問い", decompose=True,
                               use_capsule=True)
        elapsed = time.time() - t0
        self.assertLess(elapsed, 4)
        self.assertTrue(result.capsule["found"])
        self.assertEqual([s.question for s in result.steps],
                         ["第1の小問い", "第2の小問い"])
        self.assertIn("世界カプセル引き∥小問いの自動分解",
                      result.fleet["parallel"])
        self.assertIn("受け取り∥前提集め", result.fleet["parallel"])

    def test_capsule_error_recorded_not_raised(self):
        class BrokenTitleProvider:
            name = "broken"
            default_model = "broken-model"

            def generate(self, prompt, model=None):
                raise RuntimeError("土台の接続不良")

        engine = ReasoningEngine(
            config={"default_provider": "fake"},
            provider_factory=providers.get_provider,
            premise_source=lambda q: ["内の蔵の材料"],
            capsule_provider=BrokenTitleProvider(),
            capsule_fetch=lambda title: found_payload())
        result = engine.reason("富士山について教えてください",
                               use_capsule=True)
        # カプセル引きの失敗で推論全体は止まらず、失敗が記録される
        self.assertFalse(result.incomplete)
        self.assertFalse(result.capsule["found"])
        self.assertIn("土台の接続不良", result.capsule["error"])
        sources = [p["source"] for p in result.premises]
        self.assertEqual(sources, ["蔵（第8識）"])


class TestSixCores(unittest.TestCase):
    def test_cores_metadata(self):
        import pipeline
        from jutai_engine.reasoning import CORES, cores
        table = cores()
        self.assertEqual(len(table), 6)
        self.assertEqual([c["core"] for c in table], [1, 2, 3, 4, 5, 6])
        # コアは、土台を呼ぶ段（pipeline の STAGES）に1つずつ対応する
        self.assertEqual([c["stage"] for c in table],
                         list(pipeline.STAGES))
        for c in table:
            self.assertTrue(c["name"])
            self.assertTrue(c["layer"])
            self.assertTrue(c["role"])
        self.assertEqual(ReasoningEngine.cores(), table)
        self.assertEqual(CORES[3]["stage"], "check")  # 第7識＝点検コア

    def test_fleet_cores_record_assignments(self):
        holder = {}
        engine = ReasoningEngine(
            config={"default_provider": "fake"},
            provider_factory=make_factory(holder),
            premise_source=lambda q: ["材料テキスト"])
        result = engine.reason("問い", stage_providers={"check": "light"})
        cores_rec = result.fleet["cores"]
        self.assertEqual(len(cores_rec), 6)
        by_stage = {c["stage"]: c for c in cores_rec}
        self.assertEqual(by_stage["check"]["provider"], "light")
        self.assertEqual(by_stage["check"]["core"], 4)
        self.assertEqual(by_stage["reason"]["provider"], "fake")
        self.assertEqual(by_stage["root"]["provider"], "fake")


if __name__ == "__main__":
    unittest.main()
