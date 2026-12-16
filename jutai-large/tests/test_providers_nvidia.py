# -*- coding: utf-8 -*-
"""NVIDIA土台の既定モデルの回帰テスト。

2026-12-17 の測り直しで、既定モデル google/gemma-3-12b-it が
/v1/models の一覧に載りながら chat completions で HTTP 404 を
返し、A_fleet が ProviderError で止まった。その再発防止として、
既定モデルの差し替えと、ヘルパー呼び出しの配線（subprocess は
モック、ネットワークは使わない）を固定する。
実行: python3 -m unittest discover -s tests -v  （jutai-large/ の中で）
"""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import providers


class _Completed:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


class NvidiaDefaultModelTest(unittest.TestCase):
    def test_default_model_is_not_the_404_gemma(self):
        p = providers.get_provider("nvidia")
        self.assertNotEqual(p.default_model, "google/gemma-3-12b-it")
        self.assertEqual(p.default_model, "qwen/qwen4-35b-a3b")

    def test_generate_calls_helper_with_default_model_and_parses(self):
        p = providers.get_provider("nvidia")
        payload = json.dumps(
            {"choices": [{"message": {"content": " 応答です "}}]})
        with mock.patch.object(providers.subprocess, "run",
                               return_value=_Completed(0, payload)) as run:
            out = p.generate("問い", attempts=1)
        self.assertEqual(out, "応答です")
        argv = run.call_args[0][0]
        self.assertTrue(argv[1].endswith("custom.nvidia/bin/nvidia_api.py"))
        self.assertEqual(argv[2], "chat")
        self.assertEqual(argv[3], "qwen/qwen4-35b-a3b")
        self.assertEqual(argv[4], "問い")

    def test_http_404_failure_is_provider_error_not_rate_limited(self):
        p = providers.get_provider("nvidia")
        stderr = "urllib.error.HTTPError: HTTP Error 404: Not Found"
        with mock.patch.object(providers.subprocess, "run",
                               return_value=_Completed(1, "", stderr)):
            with self.assertRaises(providers.ProviderError) as ctx:
                p.generate("問い", attempts=1)
        self.assertNotIsInstance(ctx.exception, providers.RateLimited)
        self.assertIn("404", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
