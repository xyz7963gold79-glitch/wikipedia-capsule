# -*- coding: utf-8 -*-
"""演算管理係（fleet-ops-tool）の自動テスト。

一時フォルダの台帳・社内台帳・記録で CLI を実地に呼び、管理の決め
（社内だけに発行／期限か上限が必須／NVIDIAは試用だけ）と、状態の集約、
異常検出、発行→無効化の流れを確認する。ネットワークは使わない
（演算リソースの状態は fake の土台で起動して見る）。
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "fleet_ops.py")
sys.path.insert(0, HERE)
import fleet_ops  # noqa: E402


def run_cli(args, expect_ok=True):
    r = subprocess.run([sys.executable, TOOL] + args,
                       capture_output=True, text=True, timeout=300)
    try:
        data = json.loads(r.stdout)
    except ValueError:
        raise AssertionError(f"JSONが返りませんでした: rc={r.returncode}\n{r.stdout}\n{r.stderr}")
    if expect_ok and not data.get("ok"):
        raise AssertionError(f"失敗が返りました: {data}")
    return r, data


class CliBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="fleetops-test-")
        self.ledger = os.path.join(self.tmp, "vkeys.json")
        self.usage = os.path.join(self.tmp, "usage.jsonl")
        self.holders = os.path.join(self.tmp, "holders.json")
        self.log = os.path.join(self.tmp, "manage_log.jsonl")
        with open(self.holders, "w", encoding="utf-8") as f:
            json.dump({"holders": [
                {"name": "せな", "role": "管理統括", "kind": "manager"},
                {"name": "しおり", "role": "秘書", "kind": "ai"},
            ]}, f, ensure_ascii=False)

    def common(self):
        return ["--ledger", self.ledger, "--usage", self.usage,
                "--holders", self.holders, "--log", self.log]

    def issue(self, extra, expect_ok=True):
        return run_cli(["issue", "--json"] + self.common() + extra, expect_ok)


class TestIssueGuards(CliBase):
    def test_unregistered_holder_rejected(self):
        _r, data = self.issue(["--holder", "外部の誰か", "--providers", "gemini",
                               "--expires", "+7d"], expect_ok=False)
        self.assertEqual(data["error"]["code"], "holder_not_registered")

    def test_limit_required(self):
        _r, data = self.issue(["--holder", "しおり", "--providers", "gemini"],
                              expect_ok=False)
        self.assertEqual(data["error"]["code"], "no_limit_set")

    def test_nvidia_requires_trial_purpose(self):
        _r, data = self.issue(["--holder", "しおり", "--providers", "nvidia",
                               "--expires", "+1d", "--purpose", "本番の演算"],
                              expect_ok=False)
        self.assertEqual(data["error"]["code"], "nvidia_production_forbidden")
        _r, data = self.issue(["--holder", "しおり", "--providers", "nvidia",
                               "--expires", "+1d", "--purpose", "試用の確認"])
        self.assertTrue(data["result"]["key"].startswith("aisvk_"))

    def test_personal_data_holder_rejected(self):
        # 社内台帳へ個人データらしい名前は登録できない（仮キー係の歯止め）
        _r, data = run_cli(["register-holder", "--json"] + self.common() +
                           ["--name", "090-1234-5678"], expect_ok=False)
        self.assertEqual(data["error"]["code"], "personal_data_like")


class TestIssueRevokeFlow(CliBase):
    def test_issue_list_revoke_and_log(self):
        _r, data = self.issue(["--holder", "しおり", "--providers", "gemini",
                               "--expires", "+7d", "--max-calls", "50",
                               "--by", "せな"])
        key_id = data["result"]["id"]
        self.assertEqual(data["result"]["status"], "active")

        _r, data = run_cli(["keys", "--json"] + self.common())
        self.assertEqual(data["result"]["count"], 1)

        _r, data = run_cli(["revoke", "--json"] + self.common() +
                           ["--id", key_id, "--by", "せな", "--reason", "テストの終了"])
        self.assertTrue(data["result"]["changed"])

        _r, data = run_cli(["keys", "--json"] + self.common())
        self.assertEqual(data["result"]["keys"][0]["status"], "revoked")

        _r, data = run_cli(["log", "--json"] + self.common())
        actions = [e["action"] for e in data["result"]["entries"]]
        self.assertEqual(actions, ["issue", "revoke"])
        self.assertEqual(data["result"]["entries"][0]["by"], "せな")

    def test_register_holder_then_issue(self):
        _r, data = run_cli(["register-holder", "--json"] + self.common() +
                           ["--name", "新しい社内AI", "--role", "演算用"])
        self.assertTrue(data["ok"])
        _r, data = self.issue(["--holder", "新しい社内AI", "--providers", "groq",
                               "--max-calls", "10"])
        self.assertEqual(data["result"]["holder"], "新しい社内AI")


class TestStatus(CliBase):
    def test_status_skip_fleet(self):
        self.issue(["--holder", "しおり", "--providers", "gemini",
                    "--expires", "+7d"])
        _r, data = run_cli(["status", "--json", "--skip-fleet"] + self.common())
        self.assertTrue(data["result"]["fleet"]["skipped"])
        self.assertEqual(data["result"]["vkeys"]["keys_total"], 1)
        self.assertEqual(data["result"]["vkeys"]["by_status"].get("active"), 1)

    def test_check_no_anomaly_skip_fleet(self):
        r, data = run_cli(["check", "--json", "--skip-fleet"] + self.common())
        self.assertEqual(r.returncode, 0)
        self.assertEqual(data["result"]["anomalies"], [])


class TestAnomalyLogic(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 7, 12, 0, 0)
        self.fmt = "%Y-%m-%d %H:%M:%S"

    def _ledger(self, rec):
        return {"keys": {rec["id"]: rec}, "seq": 1}

    def _rec(self, **kw):
        base = {"id": "VK-0001", "holder": "しおり", "status": "active",
                "providers": ["gemini"], "models": [], "calls": 0,
                "max_calls": None,
                "expires_at": (self.now + timedelta(days=30)).strftime(self.fmt),
                "created_at": self.now.strftime(self.fmt), "revoked_at": None}
        base.update(kw)
        return base

    def test_module_down_is_anomaly(self):
        fleet = {"modules": [{"module_id": "engine-00", "node_id": "n1",
                              "state": "down", "last_error": "x"}],
                 "up": 0, "total": 1}
        found = fleet_ops.evaluate_anomalies(fleet, {"keys": {}}, [], None, at=self.now)
        self.assertEqual([a["type"] for a in found["anomalies"]], ["module_not_up"])

    def test_expired_but_active_is_anomaly(self):
        rec = self._rec(expires_at=(self.now - timedelta(hours=1)).strftime(self.fmt))
        found = fleet_ops.evaluate_anomalies(None, self._ledger(rec), [], None, at=self.now)
        self.assertIn("key_expired_but_active", [a["type"] for a in found["anomalies"]])

    def test_expiring_soon_is_warning(self):
        rec = self._rec(expires_at=(self.now + timedelta(hours=24)).strftime(self.fmt))
        found = fleet_ops.evaluate_anomalies(None, self._ledger(rec), [], None, at=self.now)
        self.assertIn("key_expiring_soon", [w["type"] for w in found["warnings"]])
        self.assertEqual(found["anomalies"], [])

    def test_near_limit_and_limit(self):
        rec = self._rec(calls=85, max_calls=100)
        found = fleet_ops.evaluate_anomalies(None, self._ledger(rec), [], None, at=self.now)
        self.assertIn("key_near_limit", [w["type"] for w in found["warnings"]])
        rec = self._rec(calls=100, max_calls=100)
        found = fleet_ops.evaluate_anomalies(None, self._ledger(rec), [], None, at=self.now)
        self.assertIn("key_limit_reached", [a["type"] for a in found["anomalies"]])

    def test_denied_spike_and_revoked_attempt(self):
        ts = self.now.strftime(self.fmt)
        entries = [{"ts": ts, "result": "denied_key_revoked", "key_id": "VK-0009"}]
        entries += [{"ts": ts, "result": "denied_unknown_key", "key_id": None}
                    for _ in range(5)]
        found = fleet_ops.evaluate_anomalies(None, {"keys": {}}, entries, None, at=self.now)
        types = [w["type"] for w in found["warnings"]]
        self.assertIn("revoked_key_attempted", types)
        self.assertIn("denied_spike", types)


class TestFleetReal(unittest.TestCase):
    def test_fleet_status_real(self):
        st = fleet_ops.fetch_fleet_status(n_modules=3, timeout=180.0)
        self.assertEqual(st["total"], 3)
        self.assertEqual(st["up"], 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
