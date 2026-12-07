# -*- coding: utf-8 -*-
"""ソフトウェアAI 5G (ai5g-tool) の自動テスト。

外部の回線には出ません。この機械の中で小さなHTTPサーバを立てて、
計測・判断・適用・転送（圧縮／再試行／DNS一括解決）を確かめます。
"""
import gzip
import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ai5g  # noqa: E402

BODY = ("ソフトウェアAI 5G のテスト本文です。圧縮の効きを見るため、"
        "同じ文を繰り返します。0123456789 ") * 60
FLAKY = {"count": 0, "fail_first": 2}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/flaky":
            FLAKY["count"] += 1
            if FLAKY["count"] <= FLAKY["fail_first"]:
                self.send_response(500)
                self.end_headers()
                self.wfile.write(b"err")
                return
        body = BODY.encode("utf-8")
        self.send_response(200)
        if "gzip" in (self.headers.get("Accept-Encoding") or ""):
            body = gzip.compress(body)
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


RESULTS = []


def test(name):
    def deco(fn):
        try:
            fn()
            RESULTS.append((name, True, ""))
        except Exception as e:
            RESULTS.append((name, False, str(e)[:200]))
        return fn
    return deco


def base_config(port):
    return {
        "latency_endpoints": ["127.0.0.1:%d" % port],
        "latency_samples": 2,
        "dns_name": "localhost",
        "throughput_url": "http://127.0.0.1:%d/body" % port,
        "compression_url": "http://127.0.0.1:%d/body" % port,
        "thresholds": {"good_latency_ms": 80, "fair_latency_ms": 200,
                       "good_mbps": 20, "fair_mbps": 5},
        "profiles": {
            "turbo": {"concurrency": 6, "chunk_bytes": 262144, "gzip": True,
                      "timeout_sec": 15, "retries": 2, "backoff_sec": 0.1,
                      "dns_cache_sec": 300},
            "balance": {"concurrency": 3, "chunk_bytes": 131072, "gzip": True,
                        "timeout_sec": 20, "retries": 3, "backoff_sec": 0.1,
                        "dns_cache_sec": 600},
            "eco": {"concurrency": 1, "chunk_bytes": 32768, "gzip": True,
                    "timeout_sec": 30, "retries": 4, "backoff_sec": 0.1,
                    "dns_cache_sec": 1800},
        },
    }


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()
    tmp = tempfile.mkdtemp(prefix="ai5g-test-")
    state = os.path.join(tmp, "state.json")
    log = os.path.join(tmp, "log.jsonl")
    cfg = base_config(port)
    base = "http://127.0.0.1:%d" % port

    @test("判断: 良い回線は turbo")
    def _():
        m = {"latency_avg_ms": 30.0, "throughput": {"ok": True, "mbps": 50.0}}
        j = ai5g.judge(m, cfg)
        assert j["profile"] == "turbo", j

    @test("判断: 普通の回線は balance")
    def _():
        m = {"latency_avg_ms": 120.0, "throughput": {"ok": True, "mbps": 10.0}}
        assert ai5g.judge(m, cfg)["profile"] == "balance"

    @test("判断: 悪い回線は eco")
    def _():
        m = {"latency_avg_ms": 450.0, "throughput": {"ok": True, "mbps": 1.0}}
        assert ai5g.judge(m, cfg)["profile"] == "eco"

    @test("判断: 速度が取れない時は遅延だけで判断")
    def _():
        m = {"latency_avg_ms": 40.0, "throughput": {"ok": False}}
        j = ai5g.judge(m, cfg)
        assert j["profile"] == "turbo" and any("遅延だけ" in r for r in j["reasons"]), j

    @test("判断: 何も取れない時は安全側の eco")
    def _():
        m = {"latency_avg_ms": None, "throughput": {"ok": False}}
        assert ai5g.judge(m, cfg)["profile"] == "eco"

    @test("計測: 遅延が測れる")
    def _():
        r = ai5g.measure_latency("127.0.0.1", port, samples=2)
        assert r["ok"] and r["avg_ms"] is not None, r

    @test("計測: 速度が測れる")
    def _():
        r = ai5g.measure_throughput(base + "/body")
        assert r["ok"] and r["mbps"] > 0, r

    @test("計測: 圧縮の効果が測れる")
    def _():
        r = ai5g.measure_compression(base + "/body")
        assert r["ok"] and r["gzipped"] and r["saved_bytes"] > 0, r

    @test("適用: 状態ファイルに書けて読み戻せる")
    def _():
        st = ai5g.apply_profile("eco", cfg, state, log, source="test")
        assert st["profile"] == "eco"
        back = ai5g.load_state(state)
        assert back and back["profile"] == "eco"
        assert "電波" in back["disclaimer"]

    @test("適用: 違う名前の設定は断る")
    def _():
        try:
            ai5g.apply_profile("5g-true", cfg, state, log, source="test")
        except ValueError:
            return
        raise AssertionError("断るはずが通ってしまいました")

    @test("自動調整: 計測→判断→適用が一巡する")
    def _():
        class A:  # noqa: D401 - 簡易引数
            pass
        a = A()
        a.log, a.state = log, state
        out = ai5g.cmd_optimize(a, cfg)
        assert out["ok"] and out["applied"]["profile"] in ai5g.PROFILE_NAMES, out
        assert ai5g.load_state(state)["profile"] == out["applied"]["profile"]

    @test("転送: 圧縮で運ぶ量が減る")
    def _():
        eng = ai5g.TransferEngine(cfg["profiles"]["balance"])
        out = eng.fetch_all([base + "/body"])
        s = out["summary"]
        assert s["ok"] == 1 and s["saved_bytes"] > 0, s
        assert s["content_bytes"] > s["wire_bytes"], s

    @test("転送: 失敗しても再試行で届く")
    def _():
        FLAKY["count"] = 0
        FLAKY["fail_first"] = 2
        eng = ai5g.TransferEngine(cfg["profiles"]["eco"])
        out = eng.fetch_all([base + "/flaky"])
        assert out["summary"]["ok"] == 1, out

    @test("転送: 同じホストの名前解決は1回だけ")
    def _():
        eng = ai5g.TransferEngine(cfg["profiles"]["turbo"])
        out = eng.fetch_all([base + "/body", base + "/body", base + "/body"])
        assert out["summary"]["ok"] == 3, out
        assert eng.dns_resolutions == 1, eng.dns_resolutions

    @test("点検: 既定の設定は健全")
    def _():
        class A:
            pass
        out = ai5g.cmd_check(A(), cfg)
        assert out["ok"], out

    @test("点検: 設定の欠けを検出する")
    def _():
        class A:
            pass
        bad = json.loads(json.dumps(cfg))
        del bad["profiles"]["eco"]
        out = ai5g.cmd_check(A(), bad)
        assert not out["ok"] and out["problems"], out

    @test("記録: 計測・適用・転送が記録に残る")
    def _():
        rows = ai5g.read_log(log, limit=100)
        kinds = {r.get("kind") for r in rows}
        assert "apply" in kinds and "measure" in kinds, kinds

    @test("正直な線引き: 注意書きが常に入る")
    def _():
        assert "電波その物" in ai5g.DISCLAIMER
        assert "無線規格）は変わりません" in ai5g.DISCLAIMER
        assert "最適化" in ai5g.DISCLAIMER

    @test("CLI: check が終了コード0で返る")
    def _():
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        cfgp = os.path.join(tmp, "config.json")
        with open(cfgp, "w", encoding="utf-8") as f:
            json.dump(cfg, f)
        with redirect_stdout(buf):
            rc = ai5g.main(["--config", cfgp, "--state", state, "--log", log,
                            "check", "--json"])
        assert rc == 0, rc
        assert json.loads(buf.getvalue())["ok"]

    server.shutdown()
    passed = sum(1 for _, ok, _ in RESULTS if ok)
    for name, ok, err in RESULTS:
        print(("合格" if ok else "不合格"), name, ("― " + err) if err else "")
    print("テスト %d/%d 合格" % (passed, len(RESULTS)))
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
