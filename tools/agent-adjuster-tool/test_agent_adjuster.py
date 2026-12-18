# -*- coding: utf-8 -*-
"""エージェント調整係の自動テスト。

台帳の基本動作（登録・受領・完了）、点検（重なり・抜け）、
約束台帳係への書き出し、kuutaruカプセルへの格納と取り出し
（照合つき）を確かめる。
"""
import importlib.util
import json
import os
import shutil
import tempfile
import unittest
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location(
    "agent_adjuster", os.path.join(HERE, "agent_adjuster.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class TestLedger(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.ledger = os.path.join(self.tmpdir, "台帳.json")

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_add_and_load(self):
        item = mod.add_item(self.ledger, "第2話の脚本を作る", "軍師", "脚本係",
                            "2026-12-25", deliverable="脚本ファイル",
                            today=date(2026, 12, 19))
        self.assertEqual(item["id"], 1)
        self.assertEqual(item["status"], "未受領")
        items = mod.load(self.ledger)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["to"], "脚本係")
        self.assertEqual(items[0]["deliverable"], "脚本ファイル")

    def test_status_flow(self):
        mod.add_item(self.ledger, "仕事A", "軍師", "係A", "2026-12-25",
                     today=date(2026, 12, 19))
        got = mod.mark_received(self.ledger, 1, today=date(2026, 12, 20))
        self.assertEqual(got["status"], "受領済")
        self.assertEqual(got["received"], "2026-12-20")
        got = mod.mark_done(self.ledger, 1, today=date(2026, 12, 24))
        self.assertEqual(got["status"], "完了")
        self.assertEqual(got["completed"], "2026-12-24")
        self.assertIsNone(mod.mark_done(self.ledger, 99))

    def test_check_gaps(self):
        # 期限切れ・未受領（抜け）
        mod.add_item(self.ledger, "過ぎた仕事", "軍師", "係A", "2026-12-10",
                     deliverable="報告書", today=date(2026, 12, 1))
        # 受け取る物が未記入（抜け）
        mod.add_item(self.ledger, "未記入の仕事", "軍師", "係B", "2026-12-28",
                     today=date(2026, 12, 1))
        # 正常な物
        mod.add_item(self.ledger, "普通の仕事", "軍師", "係C", "2026-12-28",
                     deliverable="成果物", today=date(2026, 12, 1))
        result = mod.check_items(self.ledger, today=date(2026, 12, 19), within=3)
        self.assertEqual(result["open_count"], 3)
        self.assertEqual(len(result["overdue"]), 1)
        self.assertEqual(len(result["unreceived_overdue"]), 1)
        self.assertEqual(result["unreceived_overdue"][0]["task"], "過ぎた仕事")
        self.assertEqual(len(result["no_deliverable"]), 1)
        self.assertEqual(result["no_deliverable"][0]["task"], "未記入の仕事")
        self.assertTrue(mod.has_issues(result))

    def test_check_overlap(self):
        mod.add_item(self.ledger, "同じ仕事", "軍師", "係A", "2026-12-25",
                     deliverable="成果物", today=date(2026, 12, 19))
        mod.add_item(self.ledger, "同じ仕事", "軍師", "係B", "2026-12-25",
                     deliverable="成果物", today=date(2026, 12, 19))
        result = mod.check_items(self.ledger, today=date(2026, 12, 19), within=3)
        self.assertEqual(len(result["overlaps"]), 1)
        self.assertEqual(sorted(result["overlaps"][0]["tos"]), ["係A", "係B"])
        # 片方を完了にすると重なりは解ける
        mod.mark_done(self.ledger, 2, today=date(2026, 12, 20))
        result = mod.check_items(self.ledger, today=date(2026, 12, 19), within=3)
        self.assertEqual(len(result["overlaps"]), 0)

    def test_check_clean(self):
        mod.add_item(self.ledger, "普通の仕事", "軍師", "係A", "2026-12-28",
                     deliverable="成果物", today=date(2026, 12, 19))
        result = mod.check_items(self.ledger, today=date(2026, 12, 19), within=3)
        self.assertFalse(mod.has_issues(result))

    def test_export_promises(self):
        mod.add_item(self.ledger, "仕事A", "軍師", "係A", "2026-12-25",
                     deliverable="報告書", today=date(2026, 12, 19))
        mod.add_item(self.ledger, "仕事B", "軍師", "係B", "2026-12-26",
                     deliverable="成果物", today=date(2026, 12, 19))
        mod.mark_done(self.ledger, 2, today=date(2026, 12, 20))
        out = mod.export_promises(self.ledger)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["title"], "仕事A")
        self.assertEqual(out[0]["due"], "2026-12-25")
        self.assertEqual(out[0]["report"], "報告書")
        self.assertEqual(out[0]["owner"], "係A")
        self.assertEqual(out[0]["id"], 1)


class TestCapsule(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.ledger = os.path.join(self.tmpdir, "台帳.json")
        self.vault = os.path.join(self.tmpdir, "vault")
        mod.add_item(self.ledger, "仕事A", "軍師", "係A", "2026-12-25",
                     deliverable="報告書", today=date(2026, 12, 19))
        mod.add_item(self.ledger, "仕事B", "軍師", "係B", "2026-12-26",
                     deliverable="成果物", today=date(2026, 12, 19))

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_pack_unpack_roundtrip(self):
        index = mod.pack_ledger(self.ledger, self.vault, "2026-12-19分")
        self.assertEqual(index["records"], 2)
        out_path = os.path.join(self.tmpdir, "復元.json")
        result = mod.unpack_ledger(self.vault, "2026-12-19分", out_path)
        self.assertTrue(result["verified"])
        self.assertTrue(result["same_bytes"])
        with open(self.ledger, "rb") as f:
            original = f.read()
        with open(out_path, "rb") as f:
            restored = f.read()
        self.assertEqual(original, restored)
        self.assertEqual(len(json.loads(restored.decode("utf-8"))), 2)

    def test_list_packs(self):
        mod.pack_ledger(self.ledger, self.vault, "2026-12-19分")
        packs = mod.list_packs(self.vault)
        self.assertEqual(len(packs), 1)
        self.assertEqual(packs[0]["name"], "2026-12-19分")
        self.assertTrue(packs[0]["index_verified"])
        self.assertTrue(packs[0]["index_source"])

    def test_unpack_missing(self):
        with self.assertRaises(mod.AdjusterError):
            mod.unpack_ledger(self.vault, "無い登録", os.path.join(self.tmpdir, "x.json"))

    def test_pack_bad_name(self):
        with self.assertRaises(mod.AdjusterError):
            mod.pack_ledger(self.ledger, self.vault, "悪い/名前")


if __name__ == "__main__":
    unittest.main()
