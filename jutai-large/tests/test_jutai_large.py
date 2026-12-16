# -*- coding: utf-8 -*-
"""十諦論・大規模AI（第1段）の自動テスト。

土台は疑似モデル（FakeProvider）で置き換え、ネットワークを使わない。
実行: python3 -m unittest discover -s tests -v  （jutai-large/ の中で）
"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pipeline
import providers
from layers import kura


def fake_factory(name):
    if name == "fake-a":
        return providers.FakeProvider("fake-a")
    if name == "fake-b":
        return providers.FakeProvider("fake-b")
    return providers.get_provider(name)


class TestProviders(unittest.TestCase):
    def test_known_providers(self):
        for name in ("gemini", "groq", "openrouter", "nvidia", "cloudflare", "fake"):
            self.assertIn(name, providers.KNOWN_PROVIDERS)

    def test_unknown_provider_raises(self):
        with self.assertRaises(providers.ProviderError):
            providers.get_provider("sonna-no-nai")

    def test_cloudflare_is_honestly_unavailable(self):
        p = providers.get_provider("cloudflare")
        with self.assertRaises(providers.ProviderUnavailable):
            p.generate("テスト")

    def test_parse_gemini(self):
        raw = json.dumps({"candidates": [{"content": {"parts": [{"text": " 答え "}]}}]})
        self.assertEqual(providers._parse_gemini(raw), "答え")

    def test_parse_openai(self):
        raw = json.dumps({"choices": [{"message": {"content": " 答え "}}]})
        self.assertEqual(providers._parse_openai(raw), "答え")


class TestKura(unittest.TestCase):
    def test_hit(self):
        hits = kura.search_local("石や道具にも尊厳はありますか")
        self.assertTrue(hits, "蔵から引けるはず")
        self.assertTrue(any("尊厳" in h for h in hits))

    def test_miss_returns_empty(self):
        hits = kura.search_local("来週の天気予報を教えてください、傘が要りますか")
        self.assertEqual(hits, [])


class TestPipeline(unittest.TestCase):
    def test_full_run_with_fake(self):
        cfg = {"default_provider": "fake", "stages": {}}
        ctx = pipeline.run("AIは心があるの？", config=cfg)
        self.assertIn("最終の答えです", ctx["answer"])
        for key in ("入力（第1〜5識）", "蔵（第8識）", "三諦（第6識）",
                    "点検（第7識）", "清浄（第9識）", "根本（第10識）", "回答"):
            self.assertIn(key, ctx["log"])

    def test_stage_provider_switching(self):
        cfg = {"default_provider": "fake-a",
               "stages": {"check": {"provider": "fake-b"}}}
        ctx = pipeline.run("友達とけんかしたらどうすればいい？",
                           config=cfg, provider_factory=fake_factory)
        self.assertEqual(ctx["log"]["三諦（第6識）の土台"], "fake-a")
        self.assertEqual(ctx["log"]["点検（第7識）の土台"], "fake-b")
        self.assertEqual(ctx["log"]["清浄（第9識）の土台"], "fake-a")
        self.assertEqual(ctx["log"]["根本（第10識）の土台"], "fake-a")

    def test_empty_question_rejected(self):
        with self.assertRaises(ValueError):
            pipeline.run("  ", config={"default_provider": "fake", "stages": {}})

    def test_load_config_merges(self):
        cfg = pipeline.load_config()
        self.assertEqual(cfg["default_provider"], "gemini")
        self.assertEqual(cfg["stages"], {})


if __name__ == "__main__":
    unittest.main()
