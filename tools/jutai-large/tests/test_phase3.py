# -*- coding: utf-8 -*-
"""十諦論・大規模AI（第3段：五蘊の段）の自動テスト。

土台は疑似モデルで置き換え、ネットワークを使わない。
実行: python3 -m unittest discover -s tests -v  （jutai-large/ の中で）
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import evolution
import pipeline
import providers
from layers import capsule, check, goun, input_layer, kura


class RecordingProvider:
    """応答は疑似の土台に任せ、渡された指示文を全部記録する土台。"""

    def __init__(self, name="rec"):
        self.name = name
        self.default_model = "fake-model"
        self.prompts = []
        self._inner = providers.FakeProvider(name)

    def generate(self, prompt, model=None):
        self.prompts.append(prompt)
        return self._inner.generate(prompt, model=model)


class FixedProvider:
    """決まった文字列だけを返す土台（取り出しの確認用）。"""

    def __init__(self, text, name="fixed"):
        self.name = name
        self.default_model = "fake-model"
        self.text = text

    def generate(self, prompt, model=None):
        return self.text


def goun_cfg(**kw):
    cfg = {"default_provider": "fake", "stages": {},
           "goun": {"enabled": True}}
    cfg.update(kw)
    return cfg


class TestGounModule(unittest.TestCase):
    def _ctx(self, q="石や道具にも尊厳はありますか"):
        return input_layer.receive(q)

    def test_parse_all_five_stages(self):
        ctx = goun.perceive(self._ctx(), providers.FakeProvider())
        stages = ctx["goun_stages"]
        for name in goun.STAGE_NAMES:
            self.assertIn(name, stages)
        self.assertIn("尊厳", ctx["goun_topic"])
        self.assertIn("受け取られた", ctx["perceived"])
        self.assertIn("五蘊（色・受・想・行・識）", ctx["log"])
        self.assertEqual(ctx["log"]["五蘊の土台"], "fake")

    def test_parse_is_tolerant_of_unstructured_text(self):
        ctx = goun.perceive(self._ctx(), FixedProvider("ただの文章です"))
        self.assertEqual(ctx["goun_stages"], {})
        self.assertEqual(ctx["goun"], "ただの文章です")
        self.assertNotIn("goun_topic", ctx)
        self.assertNotIn("perceived", ctx)

    def test_parse_partial_stages(self):
        text = "色：文面そのもの。\n想：主題は事実。\n"
        ctx = goun.perceive(self._ctx(), FixedProvider(text))
        self.assertEqual(ctx["goun_stages"].get("想"), "主題は事実。")
        self.assertNotIn("受", ctx["goun_stages"])
        self.assertEqual(ctx["goun_topic"], "主題は事実。")


class TestKuraQuery(unittest.TestCase):
    def test_query_override_is_used(self):
        seen = {}

        def spy(q):
            seen["q"] = q
            return ["引けた材料"]

        ctx = {"question": "元の質問", "log": {}}
        kura.search(ctx, source=spy, query="上書きした引き方")
        self.assertEqual(seen["q"], "上書きした引き方")
        self.assertEqual(ctx["kura"], ["引けた材料"])

    def test_default_query_is_question(self):
        seen = {}

        def spy(q):
            seen["q"] = q
            return []

        ctx = {"question": "元の質問", "log": {}}
        kura.search(ctx, source=spy)
        self.assertEqual(seen["q"], "元の質問")


class TestPipelinePhase3(unittest.TestCase):
    def test_goun_disabled_by_default(self):
        cfg = {"default_provider": "fake", "stages": {}}
        ctx = pipeline.run("AIは心があるの？", config=cfg)
        self.assertNotIn("五蘊（色・受・想・行・識）", ctx["log"])
        self.assertNotIn("goun", ctx)
        self.assertIn("最終の答えです", ctx["answer"])

    def test_goun_enabled_full_run_and_order(self):
        rec = RecordingProvider()

        def factory(name):
            return rec
        ctx = pipeline.run("石や道具にも尊厳はありますか",
                           config=goun_cfg(), provider_factory=factory)
        self.assertIn("五蘊（色・受・想・行・識）", ctx["log"])
        keys = list(ctx["log"].keys())
        # 五蘊は入力の直後、三諦より前に来る
        self.assertLess(keys.index("入力（第1〜5識）"),
                        keys.index("五蘊（色・受・想・行・識）"))
        self.assertLess(keys.index("五蘊（色・受・想・行・識）"),
                        keys.index("三諦（第6識）"))
        self.assertIn("最終の答えです", ctx["answer"])

    def test_reason_prompt_carries_goun(self):
        rec = RecordingProvider()

        def factory(name):
            return rec
        pipeline.run("石や道具にも尊厳はありますか",
                     config=goun_cfg(), provider_factory=factory)
        reason_prompts = [p for p in rec.prompts if "三諦で考える" in p]
        self.assertTrue(reason_prompts)
        self.assertIn("五蘊の受け止め", reason_prompts[0])
        self.assertIn("受け取られた問い", reason_prompts[0])

    def test_reason_prompt_without_goun_has_no_block(self):
        rec = RecordingProvider()

        def factory(name):
            return rec
        cfg = {"default_provider": "fake", "stages": {}}
        pipeline.run("AIは心があるの？", config=cfg, provider_factory=factory)
        reason_prompts = [p for p in rec.prompts if "三諦で考える" in p]
        self.assertTrue(reason_prompts)
        self.assertNotIn("五蘊の受け止め", reason_prompts[0])

    def test_goun_stage_provider_switching(self):
        cfg = goun_cfg()
        cfg["default_provider"] = "fake-a"
        cfg["stages"] = {"goun": {"provider": "fake-b"}}

        def factory(name):
            return providers.FakeProvider(name)
        ctx = pipeline.run("友達とけんかしたらどうすればいい？",
                           config=cfg, provider_factory=factory)
        self.assertEqual(ctx["log"]["五蘊の土台"], "fake-b")
        self.assertEqual(ctx["log"]["三諦（第6識）の土台"], "fake-a")

    def test_goun_topic_enriches_local_kura_query(self):
        seen = {}
        real = kura.search_local

        def spy(question, **kw):
            seen["q"] = question
            return real(question, **kw)
        kura.search_local = spy
        try:
            ctx = pipeline.run("石や道具にも尊厳はありますか",
                               config=goun_cfg())
        finally:
            kura.search_local = real
        self.assertIn("主題は尊厳と事実", seen["q"])
        self.assertEqual(ctx["log"]["蔵引きの手がかり（五蘊・想）"],
                         "主題は尊厳と事実。")
        self.assertTrue(ctx["kura"], "蔵から引けるはず")


class TestImprovements(unittest.TestCase):
    """第3段の全体改良（進化の台帳 prop-002〜005 の適用分）のテスト。"""

    def test_record_run_records_goun_stage(self):
        # prop-003：台帳の実行記録に五蘊の段の土台が残る
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
            path = f.name
        os.unlink(path)
        try:
            ctx = pipeline.run("石や道具にも尊厳はありますか",
                               config=goun_cfg())
            rec = evolution.record_run(ctx, path=path)
            self.assertIsNotNone(rec)
            self.assertEqual(rec["stages"].get("goun"), "fake")
            self.assertEqual(rec["stages"].get("reason"), "fake")
        finally:
            if os.path.exists(path):
                os.unlink(path)

    def test_check_parse_issues(self):
        # prop-004：指摘の取り出し
        self.assertEqual(check.parse_issues("指摘：なし"), [])
        self.assertEqual(check.parse_issues("指摘：決めつけがあります"),
                         ["決めつけがあります"])
        self.assertEqual(check.parse_issues("ただの文章"), [])

    def test_check_stage_logs_result(self):
        ctx = pipeline.run("AIは心があるの？",
                           config={"default_provider": "fake", "stages": {}})
        self.assertEqual(ctx["check_issues"], [])
        self.assertEqual(ctx["log"]["点検（第7識）の結果"], "指摘なし")

    def test_check_stage_logs_issues(self):
        class IssueProvider:
            name = "issue"
            default_model = "fake-model"

            def __init__(self):
                self._inner = providers.FakeProvider("issue")

            def generate(self, prompt, model=None):
                if "点検してください" in prompt:
                    return "指摘：決めつけがあります"
                return self._inner.generate(prompt, model=model)

        def factory(name):
            return IssueProvider()
        ctx = pipeline.run("AIは心があるの？",
                           config={"default_provider": "fake", "stages": {}},
                           provider_factory=factory)
        self.assertEqual(ctx["check_issues"], ["決めつけがあります"])
        self.assertEqual(ctx["log"]["点検（第7識）の結果"], "指摘あり（1件）")

    def test_proposals_include_error_kind(self):
        # prop-005：エラーの記録から改良案の候補が出る
        ledger = {"records": [
            {"id": "run-101", "status": "error", "question": "q",
             "capsule_candidates": []}],
            "proposals": []}
        made = evolution.make_proposals(ledger)
        kinds = [p["kind"] for p in made]
        self.assertIn("エラーの切り分け", kinds)

    def test_capsule_diagnosis_knowledge_gap(self):
        # prop-002：全候補が記事なし → 知識の不足
        class TitleProvider:
            name = "titles"
            default_model = "fake-model"

            def generate(self, prompt, model=None):
                if "記事タイトルの候補" in prompt:
                    return "存在しない記事"
                return "（疑似の応答）"

        res = capsule.search_capsule(
            "何か教えて", TitleProvider(),
            fetch=lambda t: {"status": "not_found", "query": t})
        self.assertEqual(res["status"], "not_found")
        self.assertIn("知識の不足", res["diagnosis"])

    def test_capsule_diagnosis_fetch_error(self):
        # prop-002：取得エラーが混ざる → エラー側の切り分け
        class TitleProvider:
            name = "titles"
            default_model = "fake-model"

            def generate(self, prompt, model=None):
                if "記事タイトルの候補" in prompt:
                    return "富士山"
                return "（疑似の応答）"

        def boom(title):
            raise RuntimeError("network down")
        res = capsule.search_capsule("富士山は？", TitleProvider(), fetch=boom)
        self.assertEqual(res["status"], "not_found")
        self.assertIn("取得エラー", res["diagnosis"])


if __name__ == "__main__":
    unittest.main()
