# -*- coding: utf-8 -*-
"""試用キー係の自動テスト。

一時フォルダの中だけで行い、実運用の台帳は作らない。
使うキーは全てテストの中で発行するダミーで、外部へは一切出ない。
実行: python3 run_tests.py
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import trialkey as tk  # noqa: E402

BASE = datetime(2026, 12, 12, 12, 0, 0)
EP = "/capsule/lookup"


class TrialKeyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ledger_path = os.path.join(self.tmp.name, "trialkeys.json")
        self.usage_path = os.path.join(self.tmp.name, "trial_usage.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def issue(self, holder="テスト相手先A", days=7, **kw):
        ledger, _ = tk.load_ledger(self.ledger_path)
        rec, plain = tk.issue_key(ledger, holder, days, at=BASE, **kw)
        tk.save_ledger(self.ledger_path, ledger)
        return rec, plain

    def verify(self, plain, endpoint=EP, at=BASE):
        return tk.verify_and_record(self.ledger_path, self.usage_path,
                                    plain, endpoint, at=at)

    # 1) 発行→照合OK
    def test_issue_then_verify_ok(self):
        rec, plain = self.issue()
        ok, code, key_id = self.verify(plain)
        self.assertTrue(ok)
        self.assertEqual(code, "ok")
        self.assertEqual(key_id, rec["id"])

    # 2) 期限切れ拒否
    def test_expired_rejected(self):
        _rec, plain = self.issue(days=7)
        ok, code, _ = self.verify(plain, at=BASE + timedelta(days=7, seconds=1))
        self.assertFalse(ok)
        self.assertEqual(code, "key_expired")

    # 3) 回数上限到達で拒否
    def test_max_calls_rejected(self):
        _rec, plain = self.issue(max_calls=2, rate_per_minute=100)
        self.assertTrue(self.verify(plain, at=BASE)[0])
        self.assertTrue(self.verify(plain, at=BASE + timedelta(seconds=1))[0])
        ok, code, _ = self.verify(plain, at=BASE + timedelta(seconds=2))
        self.assertFalse(ok)
        self.assertEqual(code, "limit_exceeded")

    # 4) 頻度上限で拒否（窓が過ぎれば再び通る事も確かめる）
    def test_rate_limit_rejected(self):
        _rec, plain = self.issue(max_calls=100, rate_per_minute=2)
        self.assertTrue(self.verify(plain, at=BASE)[0])
        self.assertTrue(self.verify(plain, at=BASE + timedelta(seconds=10))[0])
        ok, code, _ = self.verify(plain, at=BASE + timedelta(seconds=20))
        self.assertFalse(ok)
        self.assertEqual(code, "rate_limited")
        ok2, code2, _ = self.verify(plain, at=BASE + timedelta(seconds=61))
        self.assertTrue(ok2, code2)

    # 5) 無効化後に拒否
    def test_revoked_rejected(self):
        rec, plain = self.issue()
        self.assertTrue(self.verify(plain)[0])
        ledger, _ = tk.load_ledger(self.ledger_path)
        tk.revoke_key(ledger, rec["id"], at=BASE)
        tk.save_ledger(self.ledger_path, ledger)
        ok, code, _ = self.verify(plain)
        self.assertFalse(ok)
        self.assertEqual(code, "key_revoked")

    # 6) 未知キー拒否
    def test_unknown_key_rejected(self):
        self.issue()
        ok, code, key_id = self.verify("aistk_0000000000000000000000000000ffff")
        self.assertFalse(ok)
        self.assertEqual(code, "unknown_key")
        self.assertIsNone(key_id)

    # 7) 範囲外エンドポイント拒否（社内向け経路・書込系・未許可の公開経路）
    def test_out_of_scope_endpoint_rejected(self):
        _rec, plain = self.issue(endpoints=["/capsule/lookup"])
        for ep in ("/system/sales", "/key/sales", "/admin", "/products"):
            ok, code, _ = self.verify(plain, endpoint=ep)
            self.assertFalse(ok, ep)
            self.assertEqual(code, "out_of_scope", ep)

    # 8) 個人データらしい持ち主名の登録拒否
    def test_personal_data_holder_rejected(self):
        for holder in ("担当者 someone@example.com",
                       "連絡先 090-1234-5678",
                       "電話 09012345678"):
            ledger, _ = tk.load_ledger(self.ledger_path)
            with self.assertRaises(tk.TrialKeyError) as cm:
                tk.issue_key(ledger, holder, 7, at=BASE)
            self.assertEqual(cm.exception.code, "personal_data_like", holder)

    # 9) 利用記録が残る事（日時・キーID・エンドポイント・結果）
    def test_usage_log_recorded(self):
        rec, plain = self.issue()
        self.verify(plain)
        self.verify("aistk_ffffffffffffffffffffffffffffffff")
        entries = tk.read_usage(self.usage_path)
        self.assertEqual(len(entries), 2)
        first = entries[0]
        self.assertEqual(first["key_id"], rec["id"])
        self.assertEqual(first["endpoint"], EP)
        self.assertEqual(first["result"], "ok")
        self.assertTrue(first["ts"])
        self.assertEqual(entries[1]["result"], "denied_unknown_key")
        self.assertIsNone(entries[1]["key_id"])

    # 10) 台帳に平文が無い事（利用記録にも無い事）
    def test_no_plaintext_in_ledger(self):
        _rec, plain = self.issue()
        self.verify(plain)
        with open(self.ledger_path, encoding="utf-8") as f:
            ledger_text = f.read()
        self.assertNotIn(plain, ledger_text)
        self.assertIn(tk.hash_key(plain), ledger_text)
        with open(self.usage_path, encoding="utf-8") as f:
            usage_text = f.read()
        self.assertNotIn(plain, usage_text)
        self.assertNotIn(tk.hash_key(plain), usage_text)

    # 11) 相手先ごとに1キー（同じ持ち主への追加発行を拒否）
    def test_one_key_per_holder(self):
        self.issue()
        ledger, _ = tk.load_ledger(self.ledger_path)
        with self.assertRaises(tk.TrialKeyError) as cm:
            tk.issue_key(ledger, "テスト相手先A", 7, at=BASE)
        self.assertEqual(cm.exception.code, "duplicate_holder")

    # 12) 発行時に公開範囲外エンドポイントを指定したら拒否
    def test_issue_rejects_non_public_endpoint(self):
        ledger, _ = tk.load_ledger(self.ledger_path)
        with self.assertRaises(tk.TrialKeyError) as cm:
            tk.issue_key(ledger, "テスト相手先B", 7,
                         endpoints=["/key/sales"], at=BASE)
        self.assertEqual(cm.exception.code, "endpoint_not_public")

    # 13) CLIの一巡（issue→verify→list→usage→revoke→verify拒否→status）
    def test_cli_roundtrip(self):
        def run(*argv):
            return subprocess.run(
                [sys.executable, os.path.join(HERE, "trialkey.py"), *argv],
                capture_output=True, text=True)

        r = run("issue", "--json", "--ledger", self.ledger_path,
                "--usage", self.usage_path, "--holder", "CLIテスト相手先",
                "--days", "3", "--max-calls", "5", "--rate-per-minute", "5")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        issued = json.loads(r.stdout)["result"]
        plain = issued["key"]
        key_id = issued["id"]
        self.assertTrue(plain.startswith("aistk_"))

        r = run("verify", "--json", "--ledger", self.ledger_path,
                "--usage", self.usage_path, "--key", plain, "--endpoint", EP)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(json.loads(r.stdout)["result"]["ok_key"])

        r = run("list", "--json", "--ledger", self.ledger_path,
                "--usage", self.usage_path)
        self.assertEqual(json.loads(r.stdout)["result"]["count"], 1)
        self.assertNotIn(plain, r.stdout)

        r = run("usage", "--json", "--ledger", self.ledger_path,
                "--usage", self.usage_path)
        self.assertEqual(json.loads(r.stdout)["result"]["count"], 1)

        r = run("revoke", "--json", "--ledger", self.ledger_path,
                "--usage", self.usage_path, "--id", key_id)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(json.loads(r.stdout)["result"]["changed"])

        r = run("verify", "--json", "--ledger", self.ledger_path,
                "--usage", self.usage_path, "--key", plain, "--endpoint", EP)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(json.loads(r.stdout)["result"]["code"], "key_revoked")

        r = run("status", "--json", "--ledger", self.ledger_path,
                "--usage", self.usage_path)
        st = json.loads(r.stdout)["result"]
        self.assertEqual(st["keys_total"], 1)
        self.assertEqual(st["by_status"].get("revoked"), 1)


class TrialKeyKitDistProfileTest(unittest.TestCase):
    """v0.1.0製品化で足した、キット・配布台帳・汎用プロファイル・アダプタのテスト。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="trialkey2-test-")
        self.ledger_path = os.path.join(self.tmp, "trialkeys.json")
        self.usage_path = os.path.join(self.tmp, "usage.jsonl")
        self.dist_path = os.path.join(self.tmp, "distributions.json")
        ledger = tk.empty_ledger()
        self.rec, self.plain = tk.issue_key(ledger, "キットテスト相手先", 14, at=BASE)
        tk.save_ledger(self.ledger_path, ledger)

    # 14) キットにキーの値が含まれない
    def test_kit_has_no_key_value(self):
        kit = tk.build_kit(self.rec)
        self.assertNotIn(self.plain, kit)
        self.assertIn("X-AIS-Trial-Key", kit)
        self.assertIn("試用の条件", kit)
        self.assertIn("問い合わせ先", kit)

    # 15) 配布台帳の記録と状態遷移
    def test_distribution_states(self):
        dist = tk.empty_dist()
        d = tk.distribute(dist, self.rec, "メールで個別送付", at=BASE)
        self.assertEqual(d["state"], "未開始")
        self.assertNotIn(self.plain, json.dumps(dist, ensure_ascii=False))
        tk.set_dist_state(dist, self.rec["id"], "試用中", at=BASE)
        tk.set_dist_state(dist, self.rec["id"], "評価済み", at=BASE)
        rec_d = dist["records"][self.rec["id"]]
        self.assertEqual(rec_d["state"], "評価済み")
        self.assertEqual(len(rec_d["history"]), 3)
        with self.assertRaises(tk.TrialKeyError) as cm:
            tk.distribute(dist, self.rec, "再送")
        self.assertEqual(cm.exception.code, "already_distributed")
        with self.assertRaises(tk.TrialKeyError) as cm:
            tk.set_dist_state(dist, self.rec["id"], "不明な状態")
        self.assertEqual(cm.exception.code, "bad_state")

    # 16) 汎用プロファイル（設定例）で対象を差し替えられる
    def test_generic_profile(self):
        prof = tk.get_profile("demo-license-example")
        ledger = tk.empty_ledger()
        rec, plain = tk.issue_key(ledger, "提携先D", 30, profile=prof, at=BASE)
        self.assertEqual(rec["target_api"], "https://example.invalid/demo")
        path = os.path.join(self.tmp, "l4.json")
        tk.save_ledger(path, ledger)
        ok, code, _ = tk.verify_and_record(path, self.usage_path, plain,
                                           "/demo/report", at=BASE)
        self.assertTrue(ok)
        ok, code, _ = tk.verify_and_record(path, self.usage_path, plain,
                                           "/capsule", at=BASE)
        self.assertFalse(ok)
        self.assertEqual(code, "out_of_scope")
        self.assertIn("ソフトウェア デモ版", tk.build_kit(rec, prof))

    # 17) AIS API側アダプタ（参照実装）の状態コード
    def test_adapter_status_codes(self):
        import ais_api_adapter as adapter
        st, body = adapter.handle_request({"X-AIS-Trial-Key": self.plain},
                                          EP, ledger_path=self.ledger_path,
                                          usage_path=self.usage_path)
        self.assertEqual(st, 200)
        self.assertTrue(body["ok"])
        st, body = adapter.handle_request({}, EP,
                                          ledger_path=self.ledger_path,
                                          usage_path=self.usage_path)
        self.assertEqual(st, 401)
        st, body = adapter.handle_request({"X-AIS-Trial-Key": "aistk_不明"},
                                          EP, ledger_path=self.ledger_path,
                                          usage_path=self.usage_path)
        self.assertEqual(st, 401)
        self.assertEqual(body["code"], "unknown_key")

    # 18) CLI: kit と distribute と dist-state の一巡
    def test_cli_kit_and_dist(self):
        def run(*argv):
            return subprocess.run(
                [sys.executable, os.path.join(HERE, "trialkey.py"), *argv],
                capture_output=True, text=True)

        r = run("kit", "--ledger", self.ledger_path, "--id", self.rec["id"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn(self.plain, r.stdout)
        r = run("distribute", "--json", "--ledger", self.ledger_path,
                "--dist", self.dist_path, "--id", self.rec["id"],
                "--channel", "メールで個別送付")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = run("dist-state", "--json", "--dist", self.dist_path,
                "--id", self.rec["id"], "--state", "試用中")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = run("dist-list", "--json", "--dist", self.dist_path)
        recs = json.loads(r.stdout)["result"]["records"]
        self.assertEqual(recs[0]["state"], "試用中")




class TrialKeyRotationTests(unittest.TestCase):
    """v0.2.0で足した、自動ローテーション（交代）のテスト。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ledger_path = os.path.join(self.tmp.name, "trialkeys.json")
        self.usage_path = os.path.join(self.tmp.name, "trial_usage.jsonl")
        self.rotation_log_path = os.path.join(self.tmp.name, "rotation_log.jsonl")

    def tearDown(self):
        self.tmp.cleanup()

    def issue_rot(self, holder="交代テスト相手先", days=7, rotate_days=3, grace_hours=24, **kw):
        ledger, _ = tk.load_ledger(self.ledger_path)
        rec, plain = tk.issue_key(ledger, holder, days, at=BASE,
                                  rotate_days=rotate_days, grace_hours=grace_hours, **kw)
        tk.save_ledger(self.ledger_path, ledger)
        return rec, plain

    def verify(self, plain, endpoint=EP, at=BASE):
        return tk.verify_and_record(self.ledger_path, self.usage_path,
                                    plain, endpoint, at=at)

    def rotate(self, key_id, at):
        ledger, _ = tk.load_ledger(self.ledger_path)
        old, new_rec, plain = tk.rotate_key(
            ledger, key_id, at=at, rotation_log_path=self.rotation_log_path)
        tk.save_ledger(self.ledger_path, ledger)
        return old, new_rec, plain

    # 19) 交代で後継が発行される（同じ持ち主・範囲・上限・有効日数、世代+1）
    def test_rotate_issues_successor(self):
        rec, plain = self.issue_rot(max_calls=50, rate_per_minute=5)
        rot_at = BASE + timedelta(days=3)
        old, new_rec, new_plain = self.rotate(rec["id"], rot_at)
        self.assertNotEqual(new_plain, plain)
        self.assertTrue(new_plain.startswith("aistk_"))
        self.assertEqual(new_rec["holder"], rec["holder"])
        self.assertEqual(new_rec["profile"], rec["profile"])
        self.assertEqual(new_rec["endpoints"], rec["endpoints"])
        self.assertEqual(new_rec["max_calls"], 50)
        self.assertEqual(new_rec["rate_per_minute"], 5)
        self.assertEqual(new_rec["validity_days"], 7)
        self.assertEqual(new_rec["expires_at"], tk.fmt(rot_at + timedelta(days=7)))
        self.assertEqual(tk.rotation_info(new_rec)["generation"], 2)
        self.assertEqual(tk.rotation_info(new_rec)["previous_id"], rec["id"])
        self.assertEqual(tk.rotation_info(old)["next_id"], new_rec["id"])
        self.assertEqual(tk.rotation_info(new_rec)["next_rotation_at"],
                         tk.fmt(rot_at + timedelta(days=3)))

    # 20) 猶予内は旧キーが通る
    def test_old_key_passes_within_grace(self):
        rec, plain = self.issue_rot()
        rot_at = BASE + timedelta(days=3)
        self.rotate(rec["id"], rot_at)
        ok, code, key_id = self.verify(plain, at=rot_at + timedelta(hours=23))
        self.assertTrue(ok, code)
        self.assertEqual(key_id, rec["id"])

    # 21) 猶予後は key_rotated で拒否
    def test_old_key_rejected_after_grace(self):
        rec, plain = self.issue_rot()
        rot_at = BASE + timedelta(days=3)
        self.rotate(rec["id"], rot_at)
        ok, code, _ = self.verify(plain, at=rot_at + timedelta(hours=25))
        self.assertFalse(ok)
        self.assertEqual(code, "key_rotated")

    # 22) 後継キーは通常どおり照合できる
    def test_successor_verifies_normally(self):
        rec, _plain = self.issue_rot()
        rot_at = BASE + timedelta(days=3)
        _old, new_rec, new_plain = self.rotate(rec["id"], rot_at)
        ok, code, key_id = self.verify(new_plain, at=rot_at + timedelta(days=1))
        self.assertTrue(ok, code)
        self.assertEqual(key_id, new_rec["id"])
        ok, code, _ = self.verify(new_plain, endpoint="/system/sales",
                                  at=rot_at + timedelta(days=1))
        self.assertFalse(ok)
        self.assertEqual(code, "out_of_scope")

    # 23) rotate-due の対象判定と一括交代
    def test_rotate_due_selection_and_apply(self):
        rec, _ = self.issue_rot()
        other, _ = self.issue_rot(holder="交代しない相手先", rotate_days=None)
        ledger, _ = tk.load_ledger(self.ledger_path)
        self.assertEqual(tk.find_due_rotations(ledger, at=BASE + timedelta(days=2)), [])
        due = tk.find_due_rotations(ledger, at=BASE + timedelta(days=3))
        self.assertEqual([r["id"] for r in due], [rec["id"]])
        done = tk.rotate_due(ledger, at=BASE + timedelta(days=3),
                             rotation_log_path=self.rotation_log_path)
        tk.save_ledger(self.ledger_path, ledger)
        self.assertEqual(len(done), 1)
        self.assertEqual(done[0][0]["id"], rec["id"])
        ledger, _ = tk.load_ledger(self.ledger_path)
        self.assertEqual(tk.find_due_rotations(ledger, at=BASE + timedelta(days=3)), [])
        self.assertIsNotNone(tk.rotation_info(ledger["keys"][other["id"]]))

    # 24) 交代履歴にキーの値とハッシュが残らない
    def test_rotation_log_has_no_key_or_hash(self):
        rec, plain = self.issue_rot()
        _old, new_rec, new_plain = self.rotate(rec["id"], BASE + timedelta(days=3))
        entries = tk.read_rotation_log(self.rotation_log_path)
        self.assertEqual(len(entries), 1)
        e = entries[0]
        self.assertEqual(e["old_key_id"], rec["id"])
        self.assertEqual(e["new_key_id"], new_rec["id"])
        self.assertEqual(e["holder"], rec["holder"])
        with open(self.rotation_log_path, encoding="utf-8") as f:
            text = f.read()
        self.assertNotIn(plain, text)
        self.assertNotIn(new_plain, text)
        self.assertNotIn(tk.hash_key(plain), text)
        self.assertNotIn(tk.hash_key(new_plain), text)

    # 25) CLI の rotate 一巡（issue --rotate-days → rotate → verify後継 → rotate-due）
    def test_cli_rotate_roundtrip(self):
        def run(*argv):
            return subprocess.run(
                [sys.executable, os.path.join(HERE, "trialkey.py"), *argv],
                capture_output=True, text=True)

        common = ("--ledger", self.ledger_path, "--usage", self.usage_path,
                  "--rotation-log", self.rotation_log_path)
        r = run("issue", "--json", *common, "--holder", "CLI交代相手先",
                "--days", "7", "--rotate-days", "3", "--grace-hours", "24")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        issued = json.loads(r.stdout)["result"]
        self.assertEqual(issued["rotation"]["rotate_days"], 3)
        self.assertEqual(issued["rotation"]["generation"], 1)
        self.assertIsNotNone(issued["rotation"]["next_rotation_at"])

        r = run("rotate", "--json", *common, "--id", issued["id"])
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rotated = json.loads(r.stdout)["result"]
        new_plain = rotated["key"]
        new_id = rotated["new_key"]["id"]
        self.assertEqual(rotated["new_key"]["rotation"]["generation"], 2)
        self.assertEqual(rotated["old_key"]["rotation"]["next_id"], new_id)

        r = run("verify", "--json", *common, "--key", new_plain, "--endpoint", EP)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue(json.loads(r.stdout)["result"]["ok_key"])

        r = run("list", "--json", *common)
        self.assertEqual(json.loads(r.stdout)["result"]["count"], 2)
        r = run("list", *common)
        self.assertIn("世代:2", r.stdout)
        self.assertIn("次回交代予定:", r.stdout)

        r = run("status", "--json", *common)
        st = json.loads(r.stdout)["result"]
        gens = {d["id"]: d["generation"] for d in st["keys"]}
        self.assertEqual(gens[new_id], 2)

        r = run("rotate-due", "--json", *common)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        due_res = json.loads(r.stdout)["result"]
        self.assertFalse(due_res["applied"])
        self.assertEqual(due_res["rotated"], [])

    # 26) キットにローテーション方針が載る
    def test_kit_mentions_rotation(self):
        rec, plain = self.issue_rot()
        kit = tk.build_kit(rec)
        self.assertNotIn(plain, kit)
        self.assertIn("ローテーション", kit)
        self.assertIn("3日ごと", kit)
        self.assertIn("24時間", kit)
        self.assertIn("key_rotated", kit)


if __name__ == "__main__":
    unittest.main(verbosity=2)
