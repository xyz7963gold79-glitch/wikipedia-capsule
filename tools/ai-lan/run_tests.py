#!/usr/bin/env python3
# ソフトウェアLAN のテスト（0.2.0）
# 既存の表示の回帰（ノード一覧・集計・確認方法）と、0.2.0 で足した
# 分業体制の担い手一覧・受け渡し封筒の照合を確かめる。
# 公開URLの確認（ネットワーク）はテストに含めない。
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import lan  # noqa: E402


def sample_book():
    return {
        "name": "テスト台帳",
        "version": "0.2.0",
        "author_idea": "テスト",
        "worker_roles": {"取得": "集める係", "照合": "確かめる係"},
        "nodes": [
            {"id": "a", "name": "ノードA", "kind": "端末", "role": "役割A",
             "check": "none", "status_note": "確認の範囲外（台帳のみ）",
             "roles": ["取得"]},
            {"id": "b", "name": "ノードB", "kind": "道具", "role": "役割B",
             "check": "none", "status_note": "確認の範囲外（台帳のみ）",
             "roles": ["取得", "照合"]},
            {"id": "c", "name": "ノードC", "kind": "端末", "role": "役割C",
             "check": "none", "status_note": "確認の範囲外（台帳のみ）"},
        ],
    }


class TestBookAndStatus(unittest.TestCase):
    def test_real_book_loads_and_version(self):
        book = lan.load_book()
        self.assertEqual(book["version"], "0.2.0")
        self.assertEqual(lan.VERSION, "0.2.0")
        self.assertTrue(book["nodes"])

    def test_every_node_has_roles_field(self):
        book = lan.load_book()
        for node in book["nodes"]:
            self.assertIn("roles", node, node["id"])
            for r in node["roles"]:
                self.assertIn(r, lan.ROLES, node["id"])

    def test_existing_fields_preserved(self):
        book = lan.load_book()
        for node in book["nodes"]:
            for key in ("id", "name", "kind", "role", "check"):
                self.assertIn(key, node, node["id"])

    def test_node_status_none_is_out_of_scope(self):
        status, detail = lan.node_status(sample_book()["nodes"][0])
        self.assertEqual(status, "確認の範囲外")
        self.assertIn("台帳のみ", detail)

    def test_node_status_vm_manifest(self):
        node = {"check": "vm-manifest", "target": "ai-lan/nodes.json"}
        status, _ = lan.node_status(node)
        self.assertEqual(status, "確認できました")
        node2 = {"check": "vm-manifest", "target": "ai-lan/no-such-file.json"}
        status2, _ = lan.node_status(node2)
        self.assertEqual(status2, "見当たりません")

    def test_print_status_regression(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            lan.print_status(sample_book())
        out = buf.getvalue()
        self.assertIn("テスト台帳", out)
        self.assertIn("版：0.2.0", out)
        self.assertIn("ノードA", out)
        self.assertIn("合計：3 件中、確認できました 0 件", out)
        self.assertIn("確認の範囲外 3 件", out)


class TestRoles(unittest.TestCase):
    def test_roles_overview_grouping(self):
        ov = lan.roles_overview(sample_book())
        self.assertEqual(ov["by_role"]["取得"], ["ノードA", "ノードB"])
        self.assertEqual(ov["by_role"]["照合"], ["ノードB"])
        self.assertEqual(ov["by_role"]["回収"], [])
        self.assertEqual(ov["undeclared"], ["ノードC"])
        self.assertEqual(ov["unknown"], [])

    def test_roles_unknown_detected(self):
        book = sample_book()
        book["nodes"][0]["roles"] = ["掃除"]
        ov = lan.roles_overview(book)
        self.assertEqual(ov["unknown"], [("ノードA", "掃除")])

    def test_print_roles_honest_wording(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            lan.print_roles(sample_book())
        out = buf.getvalue()
        self.assertIn("分業体制の担い手一覧（台帳上の申告）", out)
        self.assertIn("実際にその係が", out)
        self.assertIn("確認していません", out)
        self.assertIn("担い手の申告がないノード：1 件", out)


class TestEnvelope(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.folder = os.path.join(self.tmp, "pkg")
        os.makedirs(os.path.join(self.folder, "sub"))
        with open(os.path.join(self.folder, "a.txt"), "w", encoding="utf-8") as f:
            f.write("hello")
        with open(os.path.join(self.folder, "sub", "b.txt"), "wb") as f:
            f.write(b"\x00\x01\x02")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_make_and_check_ok(self):
        env = lan.make_envelope(self.folder, from_node="a", to_node="b")
        self.assertEqual(env["type"], "ais-lan-envelope")
        self.assertEqual(env["version"], "0.2.0")
        self.assertEqual(env["files"], ["a.txt", "sub/b.txt"])
        self.assertEqual(env["proof"]["count"], 2)
        self.assertEqual(env["proof"]["total_bytes"], 8)
        ok, diffs = lan.check_envelope(env, self.folder)
        self.assertTrue(ok, diffs)
        self.assertEqual(diffs, [])

    def test_check_detects_tamper(self):
        env = lan.make_envelope(self.folder)
        with open(os.path.join(self.folder, "a.txt"), "w", encoding="utf-8") as f:
            f.write("HELLO")  # 同じ長さでも中身が違えば Merkle が変わる
        ok, diffs = lan.check_envelope(env, self.folder)
        self.assertFalse(ok)
        self.assertTrue(any("Merkle" in d for d in diffs), diffs)

    def test_check_detects_missing_and_extra(self):
        env = lan.make_envelope(self.folder)
        os.remove(os.path.join(self.folder, "a.txt"))
        with open(os.path.join(self.folder, "c.txt"), "w", encoding="utf-8") as f:
            f.write("new")
        ok, diffs = lan.check_envelope(env, self.folder)
        self.assertFalse(ok)
        self.assertTrue(any("ありません" in d for d in diffs), diffs)
        self.assertTrue(any("無いファイル" in d for d in diffs), diffs)

    def test_check_rejects_wrong_type(self):
        ok, diffs = lan.check_envelope({"type": "other"}, self.folder)
        self.assertFalse(ok)
        self.assertTrue(diffs)

    def test_make_missing_folder_raises(self):
        with self.assertRaises(FileNotFoundError):
            lan.make_envelope(os.path.join(self.tmp, "nope"))


class TestCli(unittest.TestCase):
    """lan.py を別フォルダ構成で実際に動かす回帰（作業場＝1つ上の決め事も含む）。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.ws = os.path.join(self.tmp, "ws")
        self.lan_dir = os.path.join(self.ws, "ai-lan")
        os.makedirs(self.lan_dir)
        for name in ("lan.py", "ais_pipeline.py"):
            shutil.copy(os.path.join(BASE, name), os.path.join(self.lan_dir, name))
        book = sample_book()
        book["nodes"].append(
            {"id": "d", "name": "ノードD", "kind": "作業場", "role": "役割D",
             "check": "vm-manifest", "target": "ai-lan/nodes.json",
             "status_note": "", "roles": []})
        with open(os.path.join(self.lan_dir, "nodes.json"), "w", encoding="utf-8") as f:
            json.dump(book, f, ensure_ascii=False)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, os.path.join(self.lan_dir, "lan.py"), *args],
            capture_output=True, text=True, encoding="utf-8")

    def test_cli_default_shows_status_and_roles(self):
        r = self.run_cli()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ノードD", r.stdout)
        self.assertIn("確認できました 1 件", r.stdout)
        self.assertIn("分業体制の担い手一覧（台帳上の申告）", r.stdout)

    def test_cli_roles_only(self):
        r = self.run_cli("roles")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("担い手一覧", r.stdout)
        self.assertNotIn("ノード（結ぶ相手）の一覧", r.stdout)

    def test_cli_envelope_roundtrip(self):
        pkg = os.path.join(self.tmp, "pkg")
        os.makedirs(pkg)
        with open(os.path.join(pkg, "x.txt"), "w", encoding="utf-8") as f:
            f.write("data")
        env_path = os.path.join(self.tmp, "env.json")
        r = self.run_cli("envelope", "make", pkg, "--out", env_path,
                         "--from", "a", "--to", "b")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("受け渡し封筒を作りました", r.stdout)
        r = self.run_cli("envelope", "check", env_path, pkg)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("照合できました", r.stdout)
        with open(os.path.join(pkg, "x.txt"), "a", encoding="utf-8") as f:
            f.write("!")
        r = self.run_cli("envelope", "check", env_path, pkg)
        self.assertEqual(r.returncode, 1)
        self.assertIn("照合できませんでした", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
