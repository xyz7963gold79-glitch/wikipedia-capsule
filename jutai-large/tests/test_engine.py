# -*- coding: utf-8 -*-
"""十諦論・演算エンジン（第4段）の自動テスト。

土台は疑似モデル（FakeProvider）、カプセルの取得は疑似 fetch で置き換え、
ネットワークを使わない。
実行: python3 -m unittest discover -s tests -v  （jutai-large/ の中で）
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import providers
from jutai_engine import EngineResult, JutaiEngine


def make_engine(**kw):
    kw.setdefault("provider_factory", providers.get_provider)
    return JutaiEngine(config={"default_provider": "fake"}, **kw)


class TestCompute(unittest.TestCase):
    def test_full_run(self):
        engine = make_engine()
        result = engine.compute("すべての存在の尊厳について教えてください")
        self.assertIsInstance(result, EngineResult)
        self.assertFalse(result.unknown)
        self.assertIn("最終の答えです", result.answer)
        for key in ("三諦（第6識）", "点検（第7識）", "清浄（第9識）", "根本（第10識）"):
            self.assertIn(key, result.log)

    def test_result_to_dict_is_json(self):
        engine = make_engine()
        result = engine.compute("尊厳とは何ですか")
        data = result.to_dict()
        text = json.dumps(data, ensure_ascii=False)
        self.assertIn("最終の答えです", text)
        self.assertEqual(data["question"], "尊厳とは何ですか")
        self.assertFalse(data["unknown"])
        # 文脈その物は dict に含めない
        self.assertNotIn("ctx", data)

    def test_goun_override_per_call(self):
        engine = make_engine()
        result = engine.compute("尊厳とは何ですか", goun=True)
        self.assertIn("五蘊（色・受・想・行・識）", result.log)
        # エンジン本体の設定は書き換わらない
        self.assertFalse((engine.config.get("goun") or {}).get("enabled", False))

    def test_unknown_when_no_material(self):
        def fetch_not_found(title):
            return {"status": "not_found"}

        engine = make_engine(capsule_fetch=fetch_not_found)
        result = engine.compute("xyzzy plugh quux", capsule=True)
        self.assertTrue(result.unknown)
        self.assertEqual(result.answer, "分からない")


class TestPerceiveAnswer(unittest.TestCase):
    def test_perceive_returns_topic(self):
        engine = make_engine()
        ctx = engine.perceive("すべての存在の尊厳について教えてください")
        self.assertEqual(ctx["question"], "すべての存在の尊厳について教えてください")
        self.assertTrue(ctx.get("goun_topic"))
        self.assertIn("五蘊（色・受・想・行・識）", ctx["log"])

    def test_answer_with_material_and_citation(self):
        engine = make_engine()
        ctx = engine.perceive("尊厳とは何ですか")
        result = engine.answer(
            ctx, "世界カプセルから引いた記事「尊厳」の抜粋:\n抜粋の本文",
            citation="出典: 記事「尊厳」／テスト用データベース",
            capsule_info={"status": "found", "title": "尊厳"})
        self.assertIn("最終の答えです", result.answer)
        self.assertTrue(result.answer.rstrip().endswith(
            "出典: 記事「尊厳」／テスト用データベース"))
        self.assertEqual(result.citation, "出典: 記事「尊厳」／テスト用データベース")
        for key in ("三諦（第6識）", "点検（第7識）", "清浄（第9識）", "根本（第10識）"):
            self.assertIn(key, result.log)

    def test_answer_accepts_single_string(self):
        engine = make_engine()
        ctx = engine.perceive("尊厳とは何ですか")
        result = engine.answer(ctx, "材料は一つの文字列でもよい")
        self.assertIn("最終の答えです", result.answer)
        self.assertEqual(result.ctx["kura"], ["材料は一つの文字列でもよい"])


class TestStagesMetadata(unittest.TestCase):
    def test_stages_cover_ten_layers(self):
        stages = JutaiEngine.stages()
        names = " ".join(s["layer"] + s["name"] for s in stages)
        for token in ("第1〜5識", "第6識", "第7識", "第8識", "第9識", "第10識", "三諦"):
            self.assertIn(token, names)
        # 写しが返る（本体を書き換えても壊れない）
        stages[0]["name"] = "書き換え"
        self.assertNotEqual(JutaiEngine.stages()[0]["name"], "書き換え")


class TestCommandLine(unittest.TestCase):
    def run_cli(self, args, stdin_text=None, env_extra=None, env_drop=()):
        env = dict(os.environ)
        for k in env_drop:
            env.pop(k, None)
        if env_extra:
            env.update(env_extra)
        return subprocess.run(
            [sys.executable, "-m", "jutai_engine"] + args,
            input=stdin_text, capture_output=True, text=True,
            cwd=BASE, timeout=60, env=env)

    def test_single_question(self):
        r = self.run_cli(["尊厳とは何ですか", "--provider", "fake"])
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual(data["status"], "ok")
        self.assertIn("最終の答えです", data["answer"])
        self.assertIn("最終の答えです", data["回答"])

    def test_serve_mode_json_lines(self):
        req = "\n".join([
            json.dumps({"question": "尊厳とは何ですか"}),
            json.dumps({"question": "事実とは何ですか", "goun": True}),
            "これはJSONではない",
        ]) + "\n"
        r = self.run_cli(["serve", "--provider", "fake"], stdin_text=req)
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = [json.loads(x) for x in r.stdout.splitlines() if x.strip()]
        self.assertEqual(len(lines), 3)
        self.assertEqual(lines[0]["status"], "ok")
        self.assertIn("最終の答えです", lines[0]["answer"])
        self.assertEqual(lines[1]["status"], "ok")
        self.assertIn("五蘊（色・受・想・行・識）", lines[1]["log"])
        self.assertEqual(lines[2]["status"], "bad_request")

    def test_serve_auth_token(self):
        # 鍵が設定されている場合：鍵なし・誤った鍵は unauthorized、
        # 正しい鍵は ok（v0.5.0で追加した簡易トークン認証）
        token = "test-token-for-serve-auth"
        req = "\n".join([
            json.dumps({"question": "尊厳とは何ですか"}),
            json.dumps({"question": "尊厳とは何ですか", "auth": "wrong"}),
            json.dumps({"question": "尊厳とは何ですか", "auth": token}),
        ]) + "\n"
        r = self.run_cli(["serve", "--provider", "fake"], stdin_text=req,
                         env_extra={"JUTAI_SERVE_TOKEN": token},
                         env_drop=("JUTAI_SERVE_TOKEN_FILE",))
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = [json.loads(x) for x in r.stdout.splitlines() if x.strip()]
        self.assertEqual(len(lines), 3)
        self.assertEqual(lines[0]["status"], "unauthorized")
        self.assertEqual(lines[1]["status"], "unauthorized")
        self.assertEqual(lines[2]["status"], "ok")
        self.assertIn("最終の答えです", lines[2]["answer"])

    def test_serve_auth_token_file(self):
        # 鍵ファイル（--token-file）でも照合できる
        token = "test-token-from-file"
        fd, path = tempfile.mkstemp()
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(token + "\n")
            req = json.dumps({"question": "尊厳とは何ですか",
                              "auth": token}) + "\n"
            r = self.run_cli(["serve", "--provider", "fake",
                              "--token-file", path], stdin_text=req,
                             env_drop=("JUTAI_SERVE_TOKEN",
                                       "JUTAI_SERVE_TOKEN_FILE"))
            self.assertEqual(r.returncode, 0, r.stderr)
            lines = [json.loads(x) for x in r.stdout.splitlines() if x.strip()]
            self.assertEqual(len(lines), 1)
            self.assertEqual(lines[0]["status"], "ok")
        finally:
            os.unlink(path)

    def test_serve_require_auth_without_token_refuses(self):
        # --require-auth で鍵が無ければ起動しない（終了コード4）
        r = self.run_cli(["serve", "--provider", "fake", "--require-auth"],
                         stdin_text="",
                         env_drop=("JUTAI_SERVE_TOKEN",
                                   "JUTAI_SERVE_TOKEN_FILE"))
        self.assertEqual(r.returncode, 4, r.stderr)
        self.assertIn("鍵が設定されていません", r.stderr)


if __name__ == "__main__":
    unittest.main()
