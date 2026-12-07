#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""連携導入係（renkei-install-tool）の自動テスト。

実行: python3 run_tests.py
ネットワークはモックAPI（この機械内）だけを使い、先方APIや
実機には触りません。鍵の値は扱いません。
"""
import ast
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import link_install as li

STAGE = os.path.join(li.DIST, li.PKG_NAME)
ZIP = os.path.join(li.DIST, li.ZIP_NAME)


def run_installer(home, device="pixel8a", src=STAGE):
    proc = subprocess.run(
        [sys.executable, os.path.join(src, "device_link_install.py"),
         "--from-dir", src, "--device", device, "--home", home],
        capture_output=True, text=True, timeout=900)
    out = json.loads(proc.stdout.strip().splitlines()[-1])
    return proc.returncode, out


class TestBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.info = li.build_package()

    def test_zip_and_manifest(self):
        self.assertTrue(os.path.exists(ZIP))
        self.assertGreater(self.info["size"], 10000)
        manifest = json.load(open(os.path.join(STAGE, "manifest.json"),
                                  encoding="utf-8"))
        self.assertEqual(manifest["version"], li.VERSION)
        for rel, want in manifest["files"].items():
            p = os.path.join(STAGE, rel)
            self.assertTrue(os.path.exists(p), rel)
            self.assertEqual(li.sha256_of(p), want, rel)
        with zipfile.ZipFile(ZIP) as z:
            names = z.namelist()
        for need in ("device_link_install.py", "device_control.py",
                     "fleet_pass.py", "install_on_device.sh",
                     "engine/jutai_engine/__init__.py",
                     "megacloud/kuutaru_megacloud/compute.py",
                     "manifest.json"):
            self.assertIn(need, names)

    def test_receiver_patched(self):
        src = open(os.path.join(STAGE, "device_control.py"),
                   encoding="utf-8").read()
        ast.parse(src)
        self.assertIn("link_status", src)
        self.assertIn("link_install", src)
        self.assertIn("do_link_install", src)

    def test_patch_anchor_missing_is_error(self):
        with self.assertRaises(li.BuildError):
            li.patch_receiver("何も無いテキスト")


class TestDeviceInstall(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.path.isdir(STAGE):
            li.build_package()
        cls.tmp = tempfile.mkdtemp(prefix="ais-link-test-")
        cls.home = os.path.join(cls.tmp, "ais-link")

    def test_install_twice_idempotent(self):
        rc1, out1 = run_installer(self.home)
        self.assertEqual(rc1, 0, out1)
        self.assertEqual(out1["status"], "ok")
        self.assertEqual(out1["steps"]["place"]["status"], "ok")
        for name in ("engine", "fleet", "receiver"):
            self.assertEqual(out1["smoke"][name]["status"], "ok",
                             f"smoke {name}: {out1['smoke'][name]}")
        result_path = os.path.join(self.home, "link_install_result.json")
        self.assertTrue(os.path.exists(result_path))
        rc2, out2 = run_installer(self.home)
        self.assertEqual(rc2, 0, out2)
        self.assertEqual(out2["status"], "ok")
        self.assertEqual(out2["steps"]["place"]["status"], "skipped")
        self.assertEqual(out2["steps"]["config"]["status"], "skipped")

    def test_install_from_zip(self):
        home2 = os.path.join(self.tmp, "ais-link-zip")
        proc = subprocess.run(
            [sys.executable, os.path.join(STAGE, "device_link_install.py"),
             "--zip", ZIP, "--device", "tablet", "--home", home2,
             "--stage-dir", os.path.join(self.tmp, "stage")],
            capture_output=True, text=True, timeout=900)
        out = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(proc.returncode, 0, out)
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["device"], "tablet")

    def test_bad_device_name(self):
        proc = subprocess.run(
            [sys.executable, os.path.join(STAGE, "device_link_install.py"),
             "--from-dir", STAGE, "--device", "unknown",
             "--home", os.path.join(self.tmp, "x")],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 2)


class TestReceiverLinkKinds(unittest.TestCase):
    """拡張した受け手の link_status / link_install の判定。"""

    @classmethod
    def setUpClass(cls):
        if not os.path.isdir(STAGE):
            li.build_package()
        cls.tmp = tempfile.mkdtemp(prefix="ais-link-recv-")
        cls.home = os.path.join(cls.tmp, "ais-link")
        run_installer(cls.home, src=STAGE)

    def _execute(self, kind, payload=None):
        code = (
            "import json, os, sys\n"
            "sys.path.insert(0, sys.argv[1])\n"
            "import device_control as dc\n"
            "cmd = {'kind': sys.argv[2], 'payload': json.loads(sys.argv[3])}\n"
            "out = dc.execute(cmd, 'pixel8a', 'pixel8a')\n"
            "print(json.dumps(out, ensure_ascii=False))\n")
        env = dict(os.environ)
        env["HOME"] = self.tmp  # ais-link は tmp の下に作ってある
        proc = subprocess.run(
            [sys.executable, "-c", code, STAGE, kind,
             json.dumps(payload or {})],
            capture_output=True, text=True, timeout=120, env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr[-500:])
        return json.loads(proc.stdout.strip().splitlines()[-1])

    def test_link_status_ok(self):
        out = self._execute("link_status")
        self.assertEqual(out["status"], "ok")
        self.assertTrue(out["detail"]["installed"])
        self.assertEqual(out["detail"]["package_version"], li.VERSION)

    def test_link_install_no_zip_is_ng(self):
        out = self._execute("link_install")
        self.assertEqual(out["status"], "ng")
        self.assertIn("zip", out["detail"]["reason"])


class _MockHandler(BaseHTTPRequestHandler):
    commands = []

    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path == "/commands":
            n = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(n) or b"{}")
            if data.get("kind") not in (
                    "ping", "fleet_start", "fleet_stop", "fleet_status",
                    "compute", "link_status", "link_install"):
                return self._json(400, {"ok": False,
                                        "error": "unknown_kind"})
            type(self).commands.append(data)
            return self._json(200, {"ok": True})
        return self._json(404, {"ok": False, "error": "not_found"})

    def do_GET(self):
        if self.path.startswith("/status"):
            return self._json(200, {"ok": True, "counts": {"queued": 1},
                                    "last_seen": {}, "pending": []})
        if self.path.startswith("/results"):
            return self._json(200, {"ok": True, "results": []})
        return self._json(404, {"ok": False, "error": "not_found"})


class TestDispatchMock(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), _MockHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever,
                                      daemon=True)
        cls.thread.start()
        os.environ["DEVICE_CONTROL_URL"] = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("DEVICE_CONTROL_URL", None)
        cls.server.shutdown()

    def test_dispatch_link_status(self):
        _MockHandler.commands = []
        out = li.dispatch("link_status", ["pixel8a"])
        self.assertTrue(out[0]["queued"], out)
        self.assertTrue(out[0]["cmd_id"].startswith("cmd-"))
        self.assertEqual(_MockHandler.commands[0]["kind"], "link_status")
        self.assertEqual(_MockHandler.commands[0]["target"], "pixel8a")


if __name__ == "__main__":
    unittest.main(verbosity=2)
