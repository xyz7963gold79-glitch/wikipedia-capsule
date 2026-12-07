# -*- coding: utf-8 -*-
"""仮キー係（vkey-tool）の自動テスト。

ネットワークは使わない（中継先は fake を使う）。
ゲートウェイのHTTPも、実際にポートを開けて確かめる。
実行: python3 run_tests.py
"""
import importlib.util
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

spec = importlib.util.spec_from_file_location("vkey", os.path.join(HERE, "vkey.py"))
vkey = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vkey)

from jutai_vkey_provider import VKeyProvider, VKeyDenied  # noqa: E402


class LedgerCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.ledger_path = os.path.join(self.tmp, "vkeys.json")
        self.usage_path = os.path.join(self.tmp, "usage.jsonl")
        self.ledger, _ = vkey.load_ledger(self.ledger_path)

    def issue(self, **kw):
        kw.setdefault("holder", "テストAI")
        kw.setdefault("providers", ["fake"])
        rec, plain = vkey.issue_key(self.ledger, **kw)
        vkey.save_ledger(self.ledger_path, self.ledger)
        return rec, plain


class TestIssueAndStore(LedgerCase):
    def test_issue_returns_plain_once_and_stores_hash_only(self):
        rec, plain = self.issue()
        self.assertTrue(plain.startswith("aisvk_"))
        self.assertEqual(rec["hash"], vkey.hash_key(plain))
        with open(self.ledger_path, encoding="utf-8") as f:
            content = f.read()
        self.assertNotIn(plain, content)  # 台帳に平文は残らない
        self.assertNotIn("hash", vkey.public_record(rec))  # 公開形にハッシュは出ない

    def test_unknown_provider_rejected(self):
        with self.assertRaises(vkey.VKeyError):
            vkey.issue_key(self.ledger, "テストAI", ["nosuch"])

    def test_label_guard_rejects_personal_data(self):
        with self.assertRaises(vkey.VKeyError):
            vkey.issue_key(self.ledger, "someone@example.com", ["fake"])
        with self.assertRaises(vkey.VKeyError):
            vkey.issue_key(self.ledger, "09012345678", ["fake"])


class TestCheck(LedgerCase):
    def test_valid_key_passes(self):
        rec, _ = self.issue()
        ok, code = vkey.check_record(rec, "fake", None)
        self.assertTrue(ok)
        self.assertIsNone(code)

    def test_revoked_key_denied(self):
        rec, _ = self.issue()
        rec["status"] = "revoked"
        ok, code = vkey.check_record(rec, "fake", None)
        self.assertFalse(ok)
        self.assertEqual(code, "key_revoked")

    def test_expired_key_denied(self):
        rec, _ = self.issue(expires_spec="2020-01-01")
        ok, code = vkey.check_record(rec, "fake", None)
        self.assertFalse(ok)
        self.assertEqual(code, "key_expired")

    def test_provider_out_of_scope(self):
        rec, _ = self.issue(providers=["gemini"])
        ok, code = vkey.check_record(rec, "fake", None)
        self.assertFalse(ok)
        self.assertEqual(code, "out_of_scope")

    def test_model_out_of_scope(self):
        rec, _ = self.issue(models=["fake-model-a"])
        ok, code = vkey.check_record(rec, "fake", "fake-model-b")
        self.assertFalse(ok)
        self.assertEqual(code, "out_of_scope")
        ok, _ = vkey.check_record(rec, "fake", "fake-model-a")
        self.assertTrue(ok)

    def test_limit_exceeded(self):
        rec, _ = self.issue(max_calls=1)
        rec["calls"] = 1
        ok, code = vkey.check_record(rec, "fake", None)
        self.assertFalse(ok)
        self.assertEqual(code, "limit_exceeded")

    def test_expires_relative(self):
        dt = vkey.parse_expires("+7d", base=vkey.parse_dt("2026-12-07 00:00:00"))
        self.assertEqual(vkey.fmt(dt), "2026-12-14 00:00:00")


class GatewayCase(LedgerCase):
    def setUp(self):
        super().setUp()
        self.gateway = vkey.Gateway(self.ledger_path, self.usage_path)
        self.server = vkey.serve("127.0.0.1", 0, self.ledger_path, self.usage_path)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def call(self, plain, provider="fake", model=None, prompt="こんにちは"):
        return vkey.call_gateway(self.url, plain, provider, model, prompt)


class TestGateway(GatewayCase):
    def test_health(self):
        with urllib.request.urlopen(self.url + "/health", timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        self.assertTrue(data["ok"])

    def test_generate_ok_then_revoke_then_denied(self):
        rec, plain = self.issue()
        status, obj = self.call(plain)
        self.assertEqual(status, 200)
        self.assertTrue(obj["ok"])
        self.assertIn("こんにちは", obj["text"])
        # 無効化すると、次の1回から止まる
        ledger, _ = vkey.load_ledger(self.ledger_path)
        ledger["keys"][rec["id"]]["status"] = "revoked"
        vkey.save_ledger(self.ledger_path, ledger)
        status, obj = self.call(plain)
        self.assertEqual(status, 403)
        self.assertEqual(obj["error"]["code"], "key_revoked")

    def test_unknown_key_401(self):
        status, obj = self.call("aisvk_" + "0" * 32)
        self.assertEqual(status, 401)
        self.assertEqual(obj["error"]["code"], "unknown_key")

    def test_max_calls_enforced_over_http(self):
        rec, plain = self.issue(max_calls=1)
        status, _ = self.call(plain)
        self.assertEqual(status, 200)
        status, obj = self.call(plain)
        self.assertEqual(status, 403)
        self.assertEqual(obj["error"]["code"], "limit_exceeded")

    def test_usage_log_has_no_key_material(self):
        rec, plain = self.issue()
        self.call(plain)
        self.call("aisvk_" + "f" * 32)
        entries = vkey.read_usage(self.usage_path)
        self.assertEqual(len(entries), 2)
        with open(self.usage_path, encoding="utf-8") as f:
            content = f.read()
        self.assertNotIn(plain, content)
        self.assertNotIn(vkey.hash_key(plain), content)
        results = sorted(e["result"] for e in entries)
        self.assertEqual(results, ["denied_unknown_key", "ok"])

    def test_jutai_adapter_works_and_stops_after_revoke(self):
        rec, plain = self.issue()
        provider = VKeyProvider(plain, provider="fake", gateway_url=self.url)
        text = provider.generate("テストの問い")
        self.assertIn("テストの問い", text)
        ledger, _ = vkey.load_ledger(self.ledger_path)
        ledger["keys"][rec["id"]]["status"] = "revoked"
        vkey.save_ledger(self.ledger_path, ledger)
        with self.assertRaises(VKeyDenied):
            provider.generate("テストの問い")


class TestRevokeAll(LedgerCase):
    def test_revoke_all_by_holder(self):
        r1, _ = self.issue(holder="AI甲")
        r2, _ = self.issue(holder="AI甲")
        r3, _ = self.issue(holder="AI乙")
        changed = 0
        for rec in self.ledger["keys"].values():
            if rec["holder"] == "AI甲" and rec["status"] == "active":
                rec["status"] = "revoked"
                changed += 1
        self.assertEqual(changed, 2)
        self.assertEqual(self.ledger["keys"][r3["id"]]["status"], "active")


if __name__ == "__main__":
    unittest.main(verbosity=2)
