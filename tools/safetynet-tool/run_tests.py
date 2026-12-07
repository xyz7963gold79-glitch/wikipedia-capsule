# -*- coding: utf-8 -*-
"""セーフティネット係（safetynet-tool）の自動テスト。

実際に子プロセスを監督付きで実行し、/proc 監視・自動一時停止・
再開・停止・Webhook通知を確かめる。外部ネットワークは使わない
（Webhookはローカルの受信サーバで受ける）。
実行: python3 run_tests.py
"""
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "safetynet.py")
PY = sys.executable

BUSY = "import time\nt=time.time()\nwhile time.time()-t < 60:\n    pass\n"
ALLOC = ("import time, sys\n"
         "b = bytearray(300 * 1024 * 1024)\n"
         "for i in range(0, len(b), 4096):\n    b[i] = 1\n"
         "time.sleep(60)\n")


def cli(runs_dir, *argv):
    cmd = [PY, SCRIPT, "--json", argv[0], "--runs-dir", runs_dir] + list(argv[1:])
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    try:
        return json.loads(r.stdout)
    except ValueError:
        raise AssertionError(f"CLI出力がJSONではありません: {r.stdout} / {r.stderr}")


def wait_state(runs_dir, name, want, timeout=20):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        obj = cli(runs_dir, "status", "--name", name)
        last = obj["run"]["state"]
        if last == want:
            return obj["run"]
        time.sleep(0.2)
    raise AssertionError(f"状態が {want} になりませんでした（最後: {last}）")


def proc_state(pid):
    with open(f"/proc/{pid}/stat", "rb") as f:
        raw = f.read().decode("utf-8", "replace")
    return raw[raw.rindex(")") + 2:].split()[0]


class SafetyNetCase(unittest.TestCase):
    def setUp(self):
        self.runs = tempfile.mkdtemp()
        self.names = []

    def tearDown(self):
        for name in self.names:
            try:
                cli(self.runs, "stop", "--name", name)
            except Exception:
                pass
        time.sleep(0.3)

    def run_it(self, name, code, *extra):
        self.names.append(name)
        return cli(self.runs, "run", "--name", name, "--poll", "0.1",
                   *extra, "--", PY, "-c", code)


class TestNormalExit(SafetyNetCase):
    def test_short_command_exits_cleanly(self):
        obj = self.run_it("t-exit", "print('hello')")
        self.assertTrue(obj["ok"])
        st = wait_state(self.runs, "t-exit", "exited")
        self.assertEqual(st["exit_code"], 0)
        evs = cli(self.runs, "events", "--name", "t-exit")["events"]
        kinds = [e["event"] for e in evs]
        self.assertIn("started", kinds)
        self.assertIn("exited", kinds)


class TestCpuBreach(SafetyNetCase):
    def test_busy_loop_paused_then_resumed_then_stopped(self):
        self.run_it("t-cpu", BUSY, "--cpu-seconds", "1")
        st = wait_state(self.runs, "t-cpu", "paused")
        self.assertEqual(st["last_breach"]["kind"], "cpu")
        # 子プロセスが実際に停止（T状態）している
        self.assertEqual(proc_state(st["child_pid"]), "T")
        # 再開すると動き出す
        cli(self.runs, "resume", "--name", "t-cpu")
        st = wait_state(self.runs, "t-cpu", "running")
        self.assertNotEqual(proc_state(st["child_pid"]), "T")
        # 停止すると killed になる
        cli(self.runs, "stop", "--name", "t-cpu")
        wait_state(self.runs, "t-cpu", "killed")
        evs = cli(self.runs, "events", "--name", "t-cpu")["events"]
        kinds = [e["event"] for e in evs]
        for want in ("started", "breach", "paused", "resumed", "stopped_by_request"):
            self.assertIn(want, kinds)

    def test_on_breach_kill(self):
        self.run_it("t-kill", BUSY, "--cpu-seconds", "1", "--on-breach", "kill")
        st = wait_state(self.runs, "t-kill", "killed")
        self.assertGreaterEqual(st["pauses"], 1)

    def test_max_pauses_zero_kills_on_first_breach(self):
        self.run_it("t-maxp", BUSY, "--cpu-seconds", "1", "--max-pauses", "0")
        wait_state(self.runs, "t-maxp", "killed")


class TestMemoryBreach(SafetyNetCase):
    def test_memory_hog_paused(self):
        self.run_it("t-mem", ALLOC, "--mem-mb", "100")
        st = wait_state(self.runs, "t-mem", "paused", timeout=30)
        self.assertEqual(st["last_breach"]["kind"], "memory")
        self.assertGreater(st["mem_mb"], 100)


class TestWebhook(SafetyNetCase):
    def test_webhook_notified_on_breach(self):
        received = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                received.append(json.loads(body.decode("utf-8")))
                self.send_response(200)
                self.end_headers()

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        th = threading.Thread(target=server.serve_forever, daemon=True)
        th.start()
        try:
            self.run_it("t-hook", BUSY, "--cpu-seconds", "1",
                        "--webhook", f"http://127.0.0.1:{port}/hook")
            wait_state(self.runs, "t-hook", "paused")
            deadline = time.time() + 10
            while time.time() < deadline and not received:
                time.sleep(0.2)
            self.assertTrue(received, "Webhook通知が届きませんでした")
            events = [e["event"] for e in received]
            self.assertIn("safetynet_breach", events)
        finally:
            server.shutdown()


class TestGuards(SafetyNetCase):
    def test_bad_name_rejected(self):
        obj = cli(self.runs, "run", "--name", "../evil", "--", PY, "-c", "pass")
        self.assertFalse(obj["ok"])
        self.assertEqual(obj["error"]["code"], "bad_name")

    def test_duplicate_running_name_rejected(self):
        self.run_it("t-dup", BUSY, "--cpu-seconds", "100")
        obj = cli(self.runs, "run", "--name", "t-dup", "--poll", "0.1",
                  "--", PY, "-c", "pass")
        self.assertFalse(obj["ok"])
        self.assertEqual(obj["error"]["code"], "already_running")


if __name__ == "__main__":
    unittest.main(verbosity=2)
