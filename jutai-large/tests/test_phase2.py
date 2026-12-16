# -*- coding: utf-8 -*-
"""十諦論・大規模AI（第2段）の自動テスト。

土台は疑似モデル、カプセルの取得は疑似 fetch で置き換え、
ネットワークを使わない。
実行: python3 -m unittest discover -s tests -v  （jutai-large/ の中で）
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import evolution
import pipeline
import providers
from layers import capsule, kura


class TitleProvider:
    """タイトル候補の質問にだけ決まった候補を返す疑似の土台。"""

    def __init__(self, name="titles", titles=("富士山",)):
        self.name = name
        self.default_model = "fake-model"
        self.titles = titles
        self.calls = []

    def generate(self, prompt, model=None):
        self.calls.append(prompt)
        if "記事タイトルの候補" in prompt:
            return "\n".join(self.titles)
        return providers.FakeProvider(self.name).generate(prompt, model=model)


class CountingFake:
    """呼ばれた回数を数える疑似の土台（モデル段が呼ばれない事の確認用）。"""

    def __init__(self, name="counting"):
        self.name = name
        self.default_model = "fake-model"
        self.calls = 0
        self._inner = providers.FakeProvider(name)

    def generate(self, prompt, model=None):
        self.calls += 1
        return self._inner.generate(prompt, model=model)


def fake_fetch_found(title):
    if title == "富士山":
        return {
            "status": "found",
            "source": {"database": "Zカプセル日本語版（jawiki）",
                       "article_title": "富士山",
                       "doi": "10.5281/zenodo.24330325"},
            "excerpt": "富士山（ふじさん）は、日本の活火山である。標高は3775.56 m。",
        }
    return {"status": "not_found", "query": title}


def fake_fetch_miss(title):
    return {"status": "not_found", "query": title}


class TestCapsule(unittest.TestCase):
    def test_extract_titles(self):
        p = TitleProvider(titles=("富士山", "富士山の地質"))
        titles = capsule.extract_titles("富士山の高さは？", p)
        self.assertEqual(titles, ["富士山", "富士山の地質"])

    def test_search_found(self):
        p = TitleProvider()
        res = capsule.search_capsule("富士山の高さは？", p, fetch=fake_fetch_found)
        self.assertEqual(res["status"], "found")
        self.assertEqual(res["title"], "富士山")
        self.assertIn("3775.56", res["excerpt"])
        self.assertIn("出典: 記事「富士山」", res["citation"])
        self.assertIn("DOI 10.5281/zenodo.24330325", res["citation"])

    def test_search_not_found(self):
        p = TitleProvider(titles=("存在しない記事",))
        res = capsule.search_capsule("何か教えて", p, fetch=fake_fetch_miss)
        self.assertEqual(res["status"], "not_found")
        self.assertEqual(res["tried"][0]["status"], "not_found")

    def test_fetch_error_is_recorded_not_raised(self):
        def boom(title):
            raise RuntimeError("network down")
        p = TitleProvider()
        res = capsule.search_capsule("富士山は？", p, fetch=boom)
        self.assertEqual(res["status"], "not_found")
        self.assertEqual(res["tried"][0]["status"], "error")

    def test_format_hit_has_citation(self):
        res = capsule.search_capsule("富士山の高さは？", TitleProvider(),
                                     fetch=fake_fetch_found)
        text = capsule.format_hit(res)
        self.assertIn("富士山", text)
        self.assertIn("出典:", text)


class TestKuraCombined(unittest.TestCase):
    def _ctx(self, q):
        return {"question": q, "log": {}}

    def test_capsule_hit_adds_citation(self):
        ctx = self._ctx("富士山の高さはどのくらいですか")
        kura.search_with_capsule(ctx, provider=TitleProvider(),
                                 fetch=fake_fetch_found)
        self.assertFalse(ctx.get("unknown"))
        self.assertIn("出典: 記事「富士山」", ctx["citation"])
        self.assertTrue(any("出典:" in h for h in ctx["kura"]))

    def test_both_miss_marks_unknown(self):
        ctx = self._ctx("ズルトラ星の首都の人口は何人ですか")
        kura.search_with_capsule(ctx, provider=TitleProvider(titles=("ズルトラ星",)),
                                 fetch=fake_fetch_miss)
        self.assertTrue(ctx.get("unknown"))
        self.assertEqual(ctx["kura"], [])

    def test_local_hit_alone_is_not_unknown(self):
        ctx = self._ctx("石や道具にも尊厳はありますか")
        kura.search_with_capsule(ctx, provider=TitleProvider(titles=("尊厳",)),
                                 fetch=fake_fetch_miss)
        self.assertFalse(ctx.get("unknown"))
        self.assertTrue(ctx["kura"])


def capsule_cfg(**kw):
    cfg = {"default_provider": "fake", "stages": {},
           "capsule": {"enabled": True}}
    cfg.update(kw)
    return cfg


class TestPipelinePhase2(unittest.TestCase):
    def test_found_answer_carries_citation(self):
        def factory(name):
            return TitleProvider(name)
        ctx = pipeline.run("富士山の高さはどのくらいですか",
                           config=capsule_cfg(), provider_factory=factory,
                           capsule_fetch=fake_fetch_found)
        self.assertIn("出典: 記事「富士山」", ctx["answer"])
        self.assertIn("出典: 記事「富士山」", ctx["log"]["出典"])
        self.assertEqual(ctx["capsule"]["status"], "found")

    def test_unknown_returns_wakaranai_without_models(self):
        counting = CountingFake()

        def factory(name):
            if name == "titles":
                return TitleProvider("titles", titles=("ズルトラ星",))
            return counting
        cfg = capsule_cfg()
        cfg["stages"] = {"kura": {"provider": "titles"}}
        ctx = pipeline.run("ズルトラ星の首都の人口は何人ですか",
                           config=cfg, provider_factory=factory,
                           capsule_fetch=fake_fetch_miss)
        self.assertEqual(ctx["answer"], "分からない")
        self.assertEqual(counting.calls, 0, "モデル段は呼ばれないはず")

    def test_capsule_disabled_keeps_phase1_behavior(self):
        cfg = {"default_provider": "fake", "stages": {}}
        ctx = pipeline.run("来週の天気予報を教えてください",
                           config=cfg, capsule_fetch=fake_fetch_miss)
        self.assertNotEqual(ctx["answer"], "分からない")
        self.assertIsNone(ctx.get("capsule"))

    def test_multistage_from_config_file(self):
        cfg_data = {
            "default_provider": "fake-a",
            "capsule": {"enabled": True},
            "stages": {
                "kura": {"provider": "titles"},
                "reason": {"provider": "fake-a"},
                "check": {"provider": "fake-b"},
                "purify": {"provider": "fake-c"},
                "root": {"provider": "fake-a"},
            },
        }
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False,
                                         encoding="utf-8") as f:
            json.dump(cfg_data, f)
            path = f.name
        try:
            cfg = pipeline.load_config(path)
        finally:
            os.unlink(path)

        def factory(name):
            if name == "titles":
                return TitleProvider("titles")
            return providers.FakeProvider(name)
        ctx = pipeline.run("富士山の高さはどのくらいですか", config=cfg,
                           provider_factory=factory,
                           capsule_fetch=fake_fetch_found)
        self.assertEqual(ctx["log"]["三諦（第6識）の土台"], "fake-a")
        self.assertEqual(ctx["log"]["点検（第7識）の土台"], "fake-b")
        self.assertEqual(ctx["log"]["清浄（第9識）の土台"], "fake-c")
        self.assertEqual(ctx["log"]["根本（第10識）の土台"], "fake-a")
        self.assertIn("出典: 記事「富士山」", ctx["answer"])


class TestEvolution(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
        self.tmp.close()
        os.unlink(self.tmp.name)
        self.path = self.tmp.name

    def tearDown(self):
        if os.path.exists(self.path):
            os.unlink(self.path)

    def _seed(self):
        ctx_found = {"question": "富士山の高さは？", "unknown": False,
                     "capsule": {"status": "found", "title": "富士山",
                                 "candidates": ["富士山"]},
                     "citation": "出典: 記事「富士山」",
                     "log": {"三諦（第6識）の土台": "gemini",
                             "点検（第7識）の土台": "groq"}}
        ctx_miss = {"question": "ズルトラ星の人口は？", "unknown": True,
                    "capsule": {"status": "not_found",
                                "candidates": ["ズルトラ星"]},
                    "citation": None, "log": {}}
        evolution.record_run(ctx_found, path=self.path)
        evolution.record_run(ctx_miss, path=self.path)
        return evolution.load_ledger(self.path)

    def test_record_and_analyze(self):
        ledger = self._seed()
        self.assertEqual(len(ledger["records"]), 2)
        a = evolution.analyze(ledger["records"])
        self.assertEqual(a["counts"].get("found"), 1)
        self.assertEqual(a["counts"].get("not_found"), 1)
        self.assertIn("弱点の一覧", evolution.review_text(ledger["records"]))

    def test_propose_submit_check_adopt_flow(self):
        ledger = self._seed()
        made = evolution.make_proposals(ledger)
        evolution.save_ledger(ledger, self.path)
        self.assertTrue(made, "改良案の候補ができるはず")
        prop = made[0]
        # 点検を通す前は採用できない
        ledger = evolution.load_ledger(self.path)
        p = evolution.find(ledger["proposals"], prop["id"])
        p["status"] = "点検待ち"
        result = evolution.check_proposal(ledger, p)
        self.assertTrue(result["passed"], result["details"])
        p["check"] = result
        evolution.save_ledger(ledger, self.path)

    def test_adopt_requires_passed_check(self):
        # CLI の cmd_decide と同じ条件を、関数レベルでも確認する
        ledger = self._seed()
        made = evolution.make_proposals(ledger)
        prop = made[0]
        chk = prop.get("check") or {}
        adoptable = prop["status"] == "点検待ち" and chk.get("passed")
        self.assertFalse(adoptable, "候補の段階では採用できないはず")

    def test_check_rejects_forbidden_phrase(self):
        ledger = self._seed()
        prop = {"id": "prop-999", "kind": "悪い案", "basis": "run-002",
                "proposal": "引けない時は、本体が自分で書き換えるようにする案です。これは長い文章にしています。",
                "status": "点検待ち"}
        result = evolution.check_proposal(ledger, prop)
        self.assertFalse(result["passed"])

    def test_check_rejects_missing_basis(self):
        ledger = self._seed()
        prop = {"id": "prop-998", "kind": "根拠なし", "basis": "run-777",
                "proposal": "根拠の記録が存在しないのに作られた、長さだけは十分にある改良案の文章です。",
                "status": "点検待ち"}
        result = evolution.check_proposal(ledger, prop)
        self.assertFalse(result["passed"])


if __name__ == "__main__":
    unittest.main()
