# -*- coding: utf-8 -*-
"""端末管理係（device-control-tool）の自動テスト。

ネットワークはモックAPI（このファイル内の簡易実装、127.0.0.1）だけを
使い、本番API・実機には触りません。端末役は megacloud-device パッケージ
の写しを一時フォルダに展開して演じます（fleet は fake の土台）。

実行: python3 run_tests.py
"""
import contextlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
PKG_SRC = os.path.expanduser("~/workspace/megacloud-device-pkg/megacloud-device")
TEST_KEY = "test-key-123"
WORKER = "simdevice"

RESULTS = []


def record(name, ok, detail=""):
    RESULTS.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}: {name}" + (f" — {detail}" if detail and not ok else ""))


# ---------------- モックAPI（worker.js と同じ意味論の簡易版） ----------------

class MockState:
    def __init__(self):
        self.commands = {}
        self.results = []
        self.modules = {}
        self.lock = threading.Lock()


def make_handler(state):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, obj):
            raw = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _auth(self):
            return self.headers.get("X-Booster-Key") == TEST_KEY

        def do_POST(self):
            if not self._auth():
                return self._send(401, {"ok": False, "error": "unauthorized"})
            length = int(self.headers.get("Content-Length") or 0)
            try:
                data = json.loads(self.rfile.read(length) or b"{}")
            except ValueError:
                data = {}
            with state.lock:
                if self.path == "/modules":
                    import base64
                    import hashlib
                    blob = bytearray()
                    for c in data.get("chunks") or []:
                        blob += base64.b64decode(c)
                    if len(blob) != data.get("size_bytes") or \
                            hashlib.sha256(bytes(blob)).hexdigest() != data.get("sha256"):
                        return self._send(400, {"ok": False, "error": "sha256_mismatch"})
                    key = (data["name"], data["version"])
                    if key in state.modules and data.get("replace") is not True:
                        return self._send(409, {"ok": False, "error": "module_already_exists"})
                    state.modules[key] = {
                        "name": data["name"], "version": data["version"],
                        "description": data.get("description") or "",
                        "sha256": data["sha256"], "size_bytes": data["size_bytes"],
                        "chunk_bytes": data["chunk_bytes"],
                        "chunk_count": len(data["chunks"]),
                        "created_at": int(time.time()),
                        "chunks": list(data["chunks"])}
                    return self._send(200, {"ok": True, "name": data["name"],
                                            "version": data["version"]})
                if self.path == "/commands":
                    kinds = ("ping", "fleet_start", "fleet_stop", "fleet_status",
                             "compute", "link_status", "link_install",
                             "engine_install", "engine_status")
                    if data.get("kind") not in kinds:
                        return self._send(400, {"ok": False, "error": "unknown_kind"})
                    if data["cmd_id"] in state.commands:
                        return self._send(409, {"ok": False, "error": "command_already_exists"})
                    state.commands[data["cmd_id"]] = {
                        "cmd_id": data["cmd_id"], "target": data["target"],
                        "kind": data["kind"], "payload": data.get("payload") or {},
                        "status": "queued", "worker": None,
                        "created_at": int(time.time()), "claimed_at": None}
                    return self._send(200, {"ok": True})
                if self.path == "/claim":
                    worker = data.get("worker")
                    now = int(time.time())
                    for cmd in sorted(state.commands.values(),
                                       key=lambda c: c["created_at"]):
                        if cmd["target"] != worker:
                            continue
                        if cmd["status"] == "queued" or (
                                cmd["status"] == "claimed"
                                and (cmd["claimed_at"] or 0) <= now - 600):
                            cmd["status"] = "claimed"
                            cmd["worker"] = worker
                            cmd["claimed_at"] = now
                            return self._send(200, {"command": dict(cmd)})
                    return self._send(200, {"command": None})
                if self.path == "/result":
                    cmd = state.commands.get(data.get("cmd_id"))
                    if cmd is None:
                        return self._send(404, {"ok": False, "error": "command_not_found"})
                    state.results.append({
                        "cmd_id": cmd["cmd_id"], "target": cmd["target"],
                        "kind": cmd["kind"], "worker": data.get("worker"),
                        "status": data.get("status"), "detail": data.get("detail") or {},
                        "elapsed_sec": data.get("elapsed_sec"),
                        "finished_at": data.get("finished_at"),
                        "received_at": int(time.time())})
                    cmd["status"] = "done"
                    return self._send(200, {"ok": True})
            return self._send(404, {"ok": False, "error": "not_found"})

        def do_GET(self):
            if not self._auth():
                return self._send(401, {"ok": False, "error": "unauthorized"})
            from urllib.parse import urlparse, parse_qs
            u = urlparse(self.path)
            q = parse_qs(u.query)
            with state.lock:
                if u.path == "/modules":
                    rows = sorted(state.modules.values(),
                                  key=lambda m: (m["name"], -m["created_at"]))
                    seen = set()
                    out = []
                    for m in rows:
                        e = {k: m[k] for k in ("name", "version", "description",
                                               "sha256", "size_bytes",
                                               "chunk_bytes", "chunk_count",
                                               "created_at")}
                        e["latest"] = m["name"] not in seen
                        seen.add(m["name"])
                        out.append(e)
                    return self._send(200, {"ok": True, "modules": out})
                if u.path == "/module":
                    name = q.get("name", [None])[0]
                    ver = q.get("version", [None])[0]
                    cand = [m for m in state.modules.values()
                            if m["name"] == name
                            and (ver is None or m["version"] == ver)]
                    if not cand:
                        return self._send(404, {"ok": False, "error": "module_not_found"})
                    m = sorted(cand, key=lambda x: -x["created_at"])[0]
                    meta = {k: m[k] for k in ("name", "version", "description",
                                              "sha256", "size_bytes",
                                              "chunk_bytes", "chunk_count",
                                              "created_at")}
                    return self._send(200, {"ok": True, "module": meta})
                if u.path == "/module/chunk":
                    name = q.get("name", [None])[0]
                    ver = q.get("version", [None])[0]
                    idx = int(q.get("idx", ["-1"])[0])
                    m = state.modules.get((name, ver))
                    if m is None:
                        cand = [x for x in state.modules.values()
                                if x["name"] == name]
                        m = sorted(cand, key=lambda x: -x["created_at"])[0] \
                            if cand else None
                    if m is None or idx < 0 or idx >= m["chunk_count"]:
                        return self._send(404, {"ok": False, "error": "chunk_not_found"})
                    return self._send(200, {"ok": True, "name": m["name"],
                                            "version": m["version"], "idx": idx,
                                            "data_b64": m["chunks"][idx]})
                if u.path == "/status":
                    counts = {"queued": 0, "claimed": 0, "done": 0}
                    for c in state.commands.values():
                        counts[c["status"]] += 1
                    last_seen = {}
                    for r in state.results:
                        w = r.get("worker")
                        if w:
                            cur = last_seen.get(w, {"last_received_at": 0, "results": 0})
                            cur["last_received_at"] = max(cur["last_received_at"], r["received_at"])
                            cur["results"] += 1
                            last_seen[w] = cur
                    pending = []
                    agg = {}
                    for c in state.commands.values():
                        if c["status"] in ("queued", "claimed"):
                            k = (c["target"], c["kind"])
                            a = agg.setdefault(k, {"target": c["target"], "kind": c["kind"],
                                                   "n": 0, "oldest_at": c["created_at"]})
                            a["n"] += 1
                            a["oldest_at"] = min(a["oldest_at"], c["created_at"])
                    pending = list(agg.values())
                    recent = [{k: r.get(k) for k in
                               ("cmd_id", "target", "kind", "worker", "status",
                                "finished_at", "received_at")}
                              for r in state.results[-20:]][::-1]
                    return self._send(200, {"ok": True, "counts": counts,
                                            "last_seen": last_seen,
                                            "pending": pending,
                                            "recent_results": recent})
                if u.path == "/results":
                    out = list(state.results)
                    if "cmd_id" in q:
                        out = [r for r in out if r["cmd_id"] == q["cmd_id"][0]]
                    if "target" in q:
                        out = [r for r in out if r["target"] == q["target"][0]]
                    limit = int(q.get("limit", ["20"])[0])
                    out = out[::-1][:limit]
                    out = [dict(r, id=i + 1) for i, r in enumerate(out)]
                    return self._send(200, {"ok": True, "results": out})
            return self._send(404, {"ok": False, "error": "not_found"})

    return H


def start_mock():
    state = MockState()
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(state))
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return server, f"http://127.0.0.1:{port}", state


def raw_post(url, path, body, key=TEST_KEY):
    req = urllib.request.Request(url + path,
                                 data=json.dumps(body).encode("utf-8"),
                                 method="POST")
    req.add_header("Content-Type", "application/json")
    if key is not None:
        req.add_header("X-Booster-Key", key)
    req.add_header("User-Agent", "booster-worker/1.0")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8") or "{}")


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def call_console(console, argv):
    """device_console.main を呼び、(終了コード, JSON出力) を返す。"""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = console.main(argv)
    text = buf.getvalue().strip()
    try:
        payload = json.loads(text)
    except ValueError:
        payload = {"raw": text}
    return rc, payload


def main():
    os.environ["DEVICE_CONTROL_KEY"] = TEST_KEY
    server, api_url, state = start_mock()
    tmp = tempfile.mkdtemp(prefix="device-control-test-")
    # 受け手の ~/ais-link 等が実ホームへ出ないよう、HOME を砂場へ向ける
    # （device_control のモジュール定数は読み込み時点の HOME で決まる）
    os.makedirs(os.path.join(tmp, "home"), exist_ok=True)
    os.environ["HOME"] = os.path.join(tmp, "home")
    try:
        # --- API の契約 ---
        code, _ = raw_post(api_url, "/commands",
                           {"cmd_id": "x1", "target": WORKER, "kind": "ping"},
                           key=None)
        record("鍵なしは401", code == 401, f"got {code}")
        code, _ = raw_post(api_url, "/commands",
                           {"cmd_id": "x1", "target": WORKER, "kind": "ping"},
                           key="wrong")
        record("誤った鍵は401", code == 401, f"got {code}")
        code, body = raw_post(api_url, "/commands",
                              {"cmd_id": "dup-1", "target": WORKER, "kind": "ping"})
        record("指示の投入", code == 200 and body.get("ok") is True)
        code, _ = raw_post(api_url, "/commands",
                           {"cmd_id": "dup-1", "target": WORKER, "kind": "ping"})
        record("同じ cmd_id は409", code == 409, f"got {code}")
        code, _ = raw_post(api_url, "/commands",
                           {"cmd_id": "bad-1", "target": WORKER, "kind": "bogus"})
        record("知らない kind は400", code == 400, f"got {code}")
        code, body = raw_post(api_url, "/claim", {"worker": "someone-else"})
        record("宛先が違う端末には渡らない",
               code == 200 and body.get("command") is None)
        # dup-1 を片付ける（以降のループの邪魔にしない）
        code, body = raw_post(api_url, "/claim", {"worker": WORKER})
        claimed = body.get("command") or {}
        record("宛先の端末は claim できる", claimed.get("cmd_id") == "dup-1")
        raw_post(api_url, "/result", {"cmd_id": "dup-1", "worker": WORKER,
                                      "status": "ok", "detail": {}})

        # --- 端末パッケージの写し＋受け手 ---
        pkg = os.path.join(tmp, "megacloud-device")
        shutil.copytree(PKG_SRC, pkg)
        shutil.copy(os.path.join(HERE, "device_control.py"),
                    os.path.join(pkg, "device_control.py"))
        dc = load_module("device_control", os.path.join(pkg, "device_control.py"))
        console = load_module("device_console",
                              os.path.join(HERE, "device_console.py"))

        def receiver_once():
            return dc.run_once(api_url, TEST_KEY, WORKER, WORKER)

        def send(kind, extra=None):
            argv = ["send", "--device", WORKER, "--kind", kind,
                    "--api-url", api_url, "--json"]
            if extra:
                argv += extra
            rc, payload = call_console(console, argv)
            assert rc == 0 and payload.get("ok"), payload
            return payload["result"]["cmd_id"]

        def wait_result(cmd_id):
            rc, payload = call_console(
                console, ["wait", "--cmd", cmd_id, "--timeout", "10",
                          "--interval", "1", "--api-url", api_url, "--json"])
            return payload.get("result", {})

        # ping
        cid = send("ping")
        record("ping: 受け手が処理した", receiver_once() is True)
        w = wait_result(cid)
        record("ping: 結果が返り detail にノード名がある",
               w.get("arrived") is True
               and w["result"]["detail"].get("node_id") == WORKER)

        # compute（fleet 停止中＝その場で1巡）
        cid = send("compute", ["--question", "すべての存在に尊厳があるとは、どういう事ですか"])
        record("compute: 受け手が処理した", receiver_once() is True)
        w = wait_result(cid)
        job = (w.get("result", {}).get("detail") or {}).get("job") or {}
        record("compute: 演算の結果が返る（status ok）",
               w.get("arrived") is True and job.get("status") == "ok",
               json.dumps(w)[:200])

        # fleet_start → fleet_status → fleet_stop
        cid = send("fleet_start")
        receiver_once()
        w = wait_result(cid)
        det = w.get("result", {}).get("detail") or {}
        record("fleet_start: 起動が返る",
               det.get("status") == "ok" and (det.get("fleet") or {}).get("running") is True,
               json.dumps(det)[:200])
        cid = send("fleet_status")
        receiver_once()
        w = wait_result(cid)
        det = w.get("result", {}).get("detail") or {}
        mods = det.get("modules") or {}
        record("fleet_status: モジュール群の状態が返る",
               det.get("fleet", {}).get("running") is True
               and mods.get("status") == "ok",
               json.dumps(det)[:200])
        cid = send("fleet_stop")
        receiver_once()
        w = wait_result(cid)
        det = w.get("result", {}).get("detail") or {}
        record("fleet_stop: 停止が返る",
               det.get("status") == "ok" and (det.get("fleet") or {}).get("running") is False,
               json.dumps(det)[:200])

        # --- DB内蔵モジュール（engine_install / engine_status） ---
        import base64
        import hashlib
        import zipfile
        stub = (
            "import json, os, sys\n"
            "a = sys.argv[1:]\n"
            "home = a[a.index('--home') + 1]\n"
            "os.makedirs(home, exist_ok=True)\n"
            "r = {'status': 'ok', 'steps': {'place': {'status': 'ok'}},"
            " 'smoke': {}, 'package_version': '9.9.9'}\n"
            "open(os.path.join(home, 'link_install_result.json'), 'w',"
            " encoding='utf-8').write(json.dumps(r))\n"
            "print(json.dumps(r))\n")
        mod_src = os.path.join(tmp, "modsrc")
        os.makedirs(mod_src)
        with open(os.path.join(mod_src, "device_link_install.py"), "w",
                  encoding="utf-8") as f:
            f.write(stub)
        mod_zip = os.path.join(tmp, "engine-module.zip")
        with zipfile.ZipFile(mod_zip, "w") as z:
            z.write(os.path.join(mod_src, "device_link_install.py"),
                    "device_link_install.py")
        blob = open(mod_zip, "rb").read()
        sha = hashlib.sha256(blob).hexdigest()
        CH = 64
        chunks = [base64.b64encode(blob[i:i + CH]).decode("ascii")
                  for i in range(0, len(blob), CH)]
        code, body = raw_post(api_url, "/modules", {
            "name": "jutai-mega-engine", "version": "9.9.9",
            "description": "テスト用", "sha256": sha,
            "size_bytes": len(blob), "chunk_bytes": CH, "chunks": chunks})
        record("モジュール登録（分割・照合つき）",
               code == 200 and body.get("ok") is True, f"got {code} {body}")
        record("モジュールは分割が複数件になる",
               len(chunks) > 1, f"chunks={len(chunks)}")
        rc, payload = call_console(console, ["modules", "--api-url", api_url,
                                             "--json"])
        mods = (payload.get("result") or {}).get("modules") or []
        record("コンソールの目録にモジュールが出る",
               rc == 0 and any(m["name"] == "jutai-mega-engine"
                               and m["version"] == "9.9.9" for m in mods))

        cid = send("engine_status")
        receiver_once()
        w = wait_result(cid)
        record("engine_status: 未組み込みは ng で返る",
               (w.get("result") or {}).get("status") == "ng",
               json.dumps(w)[:200])
        cid = send("engine_install")
        record("engine_install: 受け手が処理した", receiver_once() is True)
        w = wait_result(cid)
        det = (w.get("result") or {}).get("detail") or {}
        record("engine_install: DBから取得し組み込める",
               (w.get("result") or {}).get("status") == "ok"
               and (det.get("module") or {}).get("version") == "9.9.9",
               json.dumps(w)[:300])
        record("engine_install: 組み込みの記録が残る",
               os.path.exists(os.path.join(pkg, "engine_module_state.json")))
        cid = send("engine_status")
        receiver_once()
        w = wait_result(cid)
        det = (w.get("result") or {}).get("detail") or {}
        record("engine_status: 組み込み済みは ok で返る",
               (w.get("result") or {}).get("status") == "ok"
               and det.get("installed") is True, json.dumps(w)[:200])
        cid = send("engine_install")
        receiver_once()
        w = wait_result(cid)
        det = (w.get("result") or {}).get("detail") or {}
        record("engine_install: 同じ版は省かれる（冪等）",
               det.get("note") == "already_installed",
               json.dumps(w)[:200])
        # 実物を壊してから別版として取りに行くと、照合で止まる
        blob2 = blob + b"x"
        sha2 = hashlib.sha256(blob2).hexdigest()
        chunks2 = [base64.b64encode(blob2[i:i + CH]).decode("ascii")
                   for i in range(0, len(blob2), CH)]
        raw_post(api_url, "/modules", {
            "name": "jutai-mega-engine", "version": "9.9.11",
            "description": "テスト用（破損）", "sha256": sha2,
            "size_bytes": len(blob2), "chunk_bytes": CH, "chunks": chunks2})
        state.modules[("jutai-mega-engine", "9.9.11")]["chunks"][0] = \
            base64.b64encode(b"g" * CH).decode("ascii")
        cid = send("engine_install", ["--module-version", "9.9.11"])
        receiver_once()
        w = wait_result(cid)
        det = (w.get("result") or {}).get("detail") or {}
        record("engine_install: 実物が壊れていたら照合で止まる",
               (w.get("result") or {}).get("status") == "ng"
               and "SHA-256" in str(det.get("reason", "")),
               json.dumps(w)[:300])

        # 結果 POST 失敗時の控え（outbox）
        outbox_path = os.path.join(pkg, "control_outbox.jsonl")
        dc.save_outbox({"cmd_id": "lost-1", "worker": WORKER, "status": "ok",
                        "detail": {}, "elapsed_sec": 0.1, "finished_at": "x"})
        # 存在しない cmd_id はモックが404にするため、まず指示を作る
        raw_post(api_url, "/commands",
                 {"cmd_id": "lost-1", "target": WORKER, "kind": "ping"})
        sent = dc.flush_outbox(api_url, TEST_KEY, WORKER)
        record("控えの結果が再送され、控えが空になる",
               sent == 1 and os.path.getsize(outbox_path) == 0)

        # check の純粋関数
        devices = [{"device": "pixel8a", "name": "Pixel 8a"},
                   {"device": "tablet", "name": "TCLタブレット"}]
        fake_status = {"counts": {"queued": 0, "claimed": 0, "done": 0},
                       "last_seen": {}, "pending": [], "recent_results": []}
        found = console.evaluate_check(fake_status, devices,
                                       at_epoch=int(time.time()))
        record("check: 応答が無い端末は注意になる",
               len(found["warnings"]) == 2
               and all(w["type"] == "device_never_responded"
                       for w in found["warnings"]))
        record("check: 異常は無い（応答なしは故障と断定しない）",
               found["anomalies"] == [])
    finally:
        server.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)

    failed = [r for r in RESULTS if not r[1]]
    print(f"\n合計 {len(RESULTS)} 件／合格 {len(RESULTS) - len(failed)} 件"
          f"／失敗 {len(failed)} 件")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
