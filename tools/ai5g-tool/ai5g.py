# -*- coding: utf-8 -*-
"""ソフトウェアAI 5G (ai5g-tool) v0.1.0

4G回線の「使い方」を最適化して、体感速度と安定性を5Gに近づける道具です。

正直な線引き（大事な事）:
- 電波その物（4Gの無線規格）を、ソフトウェアだけで本物の5Gに変える事は
  技術的に出来ません。この道具で電波の規格が変わる事はありません。
- この道具が出来るのは、回線の使い方の最適化です:
  計測（遅延・速度・DNSの速さ）→ 判断（回線の状態に合った設定の選択）
  → 適用（圧縮・同時接続数・分割サイズ・再試行の調整を、この道具の
  転送エンジンと状態ファイルへ反映）→ 記録（何を測り、何を適用したか）。
- 端末や機械の無線設定・システム設定は変更しません（管理者権限も使いません）。

使い方:
  python3 ai5g.py measure [--json]        回線を計測して記録する
  python3 ai5g.py optimize [--json]       計測→判断→適用を一巡する（自動調整）
  python3 ai5g.py apply <profile> [--json] 設定（turbo/balance/eco）を手動で適用
  python3 ai5g.py fetch <url> [url...] [--json]  現在の設定で転送し、実績を記録
  python3 ai5g.py status [--json]         現在の設定と直近の計測を見る
  python3 ai5g.py report [--json]         直近の記録を見る
  python3 ai5g.py check [--json]          設定の健全性を確認する

終了コード: 0=正常 / 2=異常あり
"""
import argparse
import gzip
import http.client
import json
import os
import socket
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import urlparse

VERSION = "0.1.0"
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.join(HERE, "config.json")
DEFAULT_STATE = os.path.join(HERE, "ai5g_state.json")
DEFAULT_LOG = os.path.join(HERE, "ai5g_log.jsonl")

DISCLAIMER = ("電波その物（4Gの無線規格）は変わりません。"
              "この道具は回線の使い方（圧縮・同時接続・再試行・分割）を"
              "最適化して、体感速度と安定性を5Gに近づける物です。")

PROFILE_NAMES = ("turbo", "balance", "eco")


def now_iso():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def append_log(log_path, record):
    record = dict(record)
    record.setdefault("at", now_iso())
    record.setdefault("version", VERSION)
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def read_log(log_path, limit=20):
    if not os.path.exists(log_path):
        return []
    rows = []
    with open(log_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except Exception:
                    pass
    return rows[-limit:]


# ---------------- 計測 ----------------

def measure_latency(host, port, samples=3, timeout=3.0):
    """TCP接続にかかる時間を複数回測る。失敗した回は数えない。"""
    times = []
    for _ in range(samples):
        t0 = time.perf_counter()
        try:
            with socket.create_connection((host, port), timeout=timeout):
                pass
            times.append((time.perf_counter() - t0) * 1000.0)
        except Exception:
            pass
    if not times:
        return {"host": host, "port": port, "ok": False, "samples": 0}
    avg = sum(times) / len(times)
    jitter = (max(times) - min(times)) if len(times) > 1 else 0.0
    return {"host": host, "port": port, "ok": True, "samples": len(times),
            "avg_ms": round(avg, 2), "min_ms": round(min(times), 2),
            "jitter_ms": round(jitter, 2)}


def measure_dns(name, timeout=3.0):
    old = socket.getdefaulttimeout()
    socket.setdefaulttimeout(timeout)
    try:
        t0 = time.perf_counter()
        infos = socket.getaddrinfo(name, 443, proto=socket.IPPROTO_TCP)
        ms = (time.perf_counter() - t0) * 1000.0
        addrs = sorted({i[4][0] for i in infos})
        return {"name": name, "ok": True, "ms": round(ms, 2), "addrs": addrs[:4]}
    except Exception as e:
        return {"name": name, "ok": False, "error": str(e)[:120]}
    finally:
        socket.setdefaulttimeout(old)


def _proxy_for(target_host, scheme):
    """環境変数（http_proxy/https_proxy/no_proxy）から、この宛先に使う
    プロキシを返す。プロキシの資格情報は、この戻り値にも記録にも残しません。"""
    no_proxy = os.environ.get("no_proxy") or os.environ.get("NO_PROXY") or ""
    for item in no_proxy.split(","):
        item = item.strip().strip("[]")
        if item and (target_host == item or target_host.endswith("." + item) or item == "*"):
            return None
    raw = None
    if scheme == "https":
        raw = os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY")
    if not raw:
        raw = os.environ.get("http_proxy") or os.environ.get("HTTP_PROXY")
    if not raw:
        return None
    p = urlparse(raw)
    if not p.hostname:
        return None
    auth = None
    if p.username:
        import base64
        from urllib.parse import unquote
        token = base64.b64encode(
            ("%s:%s" % (unquote(p.username), unquote(p.password or ""))).encode()).decode()
        auth = "Basic " + token
    return {"host": p.hostname, "port": p.port or 3128, "auth": auth}


def _request_parts(url, timeout):
    """URLへの接続とリクエスト先パスと追加ヘッダを返す。
    プロキシ環境ではプロキシ経由にする（HTTPSはCONNECTトンネル、
    HTTPは絶対URI）。プロキシの資格情報はヘッダ内だけで使い、記録しません。"""
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("URLの形が正しくありません: %s" % url[:80])
    port = u.port or (443 if u.scheme == "https" else 80)
    path = u.path or "/"
    if u.query:
        path += "?" + u.query
    proxy = _proxy_for(u.hostname, u.scheme)
    extra = {}
    if proxy and u.scheme == "https":
        conn = http.client.HTTPSConnection(proxy["host"], proxy["port"], timeout=timeout)
        theaders = {}
        if proxy["auth"]:
            theaders["Proxy-Authorization"] = proxy["auth"]
        conn.set_tunnel(u.hostname, port, headers=theaders)
        return conn, path, extra
    if proxy:
        conn = http.client.HTTPConnection(proxy["host"], proxy["port"], timeout=timeout)
        if proxy["auth"]:
            extra["Proxy-Authorization"] = proxy["auth"]
        return conn, url, extra
    conn_cls = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
    return conn_cls(u.hostname, port, timeout=timeout), path, extra


def _http_get(url, timeout=15.0, want_gzip=False, max_bytes=None):
    """HTTP(S)で1回GETし、転送バイト数・中身バイト数・秒・圧縮の有無を返す。"""
    conn, path, extra = _request_parts(url, timeout)
    headers = {"User-Agent": "software-ai-5g/%s" % VERSION,
               "Accept-Encoding": "gzip" if want_gzip else "identity"}
    headers.update(extra)
    t0 = time.perf_counter()
    conn.request("GET", path, headers=headers)
    resp = conn.getresponse()
    if resp.status >= 400:
        conn.close()
        raise IOError("HTTP %d" % resp.status)
    wire = 0
    chunks = []
    while True:
        chunk = resp.read(65536)
        if not chunk:
            break
        wire += len(chunk)
        chunks.append(chunk)
        if max_bytes and wire >= max_bytes:
            break
    elapsed = time.perf_counter() - t0
    conn.close()
    raw = b"".join(chunks)
    gzipped = (resp.getheader("Content-Encoding") or "").lower() == "gzip"
    content = len(gzip.decompress(raw)) if gzipped else len(raw)
    return {"wire_bytes": wire, "content_bytes": content, "seconds": elapsed,
            "gzipped": gzipped, "status": resp.status}

def measure_throughput(url, timeout=20.0):
    try:
        r = _http_get(url, timeout=timeout, want_gzip=False)
        mbps = (r["wire_bytes"] * 8 / r["seconds"] / 1e6) if r["seconds"] > 0 else 0.0
        return {"url": url, "ok": True, "bytes": r["wire_bytes"],
                "seconds": round(r["seconds"], 3), "mbps": round(mbps, 2)}
    except Exception as e:
        return {"url": url, "ok": False, "error": str(e)[:160]}


def measure_compression(url, timeout=20.0):
    """同じURLを圧縮なし／ありで取り、圧縮でどれだけ減るかを測る。"""
    try:
        plain = _http_get(url, timeout=timeout, want_gzip=False)
        gz = _http_get(url, timeout=timeout, want_gzip=True)
        saved = plain["wire_bytes"] - gz["wire_bytes"]
        ratio = (saved / plain["wire_bytes"]) if plain["wire_bytes"] else 0.0
        return {"url": url, "ok": True, "gzipped": gz["gzipped"],
                "plain_bytes": plain["wire_bytes"], "gzip_bytes": gz["wire_bytes"],
                "saved_bytes": saved, "saved_ratio": round(ratio, 3)}
    except Exception as e:
        return {"url": url, "ok": False, "error": str(e)[:160]}


def measure_all(config):
    lat = []
    for ep in config.get("latency_endpoints", []):
        host, _, port = ep.partition(":")
        lat.append(measure_latency(host, int(port or 443),
                                   samples=int(config.get("latency_samples", 3))))
    ok_lat = [x for x in lat if x.get("ok")]
    latency_avg = round(sum(x["avg_ms"] for x in ok_lat) / len(ok_lat), 2) if ok_lat else None
    dns = measure_dns(config.get("dns_name", "zenodo.org")) if config.get("dns_name") else None
    thr = measure_throughput(config["throughput_url"]) if config.get("throughput_url") else None
    comp = measure_compression(config["compression_url"]) if config.get("compression_url") else None
    return {"latency": lat, "latency_avg_ms": latency_avg, "dns": dns,
            "throughput": thr, "compression": comp}


# ---------------- 判断 ----------------

def judge(measurement, config):
    """計測結果から回線の状態と、適用する設定（プロファイル）を決める。"""
    th = config.get("thresholds", {})
    good_lat = float(th.get("good_latency_ms", 80))
    fair_lat = float(th.get("fair_latency_ms", 200))
    good_mbps = float(th.get("good_mbps", 20))
    fair_mbps = float(th.get("fair_mbps", 5))
    lat = measurement.get("latency_avg_ms")
    thr = measurement.get("throughput") or {}
    mbps = thr.get("mbps") if thr.get("ok") else None
    reasons = []
    if lat is None and mbps is None:
        return {"profile": "eco", "grade": "unknown",
                "reasons": ["計測が取れなかったため、安全側の設定（eco）にします"]}
    score = 0  # 0=良い, 1=普通, 2=悪い（大きい方を採る）
    if lat is not None:
        if lat <= good_lat:
            reasons.append("遅延 %.1fms は良好の目安以下" % lat)
        elif lat <= fair_lat:
            score = max(score, 1)
            reasons.append("遅延 %.1fms は普通の範囲" % lat)
        else:
            score = max(score, 2)
            reasons.append("遅延 %.1fms が大きい" % lat)
    if mbps is not None:
        if mbps >= good_mbps:
            reasons.append("速度 %.2fMbps は良好の目安以上" % mbps)
        elif mbps >= fair_mbps:
            score = max(score, 1)
            reasons.append("速度 %.2fMbps は普通の範囲" % mbps)
        else:
            score = max(score, 2)
            reasons.append("速度 %.2fMbps が小さい" % mbps)
    else:
        reasons.append("速度は取れなかったため、遅延だけで判断しました")
    profile = ("turbo", "balance", "eco")[score]
    grade = ("good", "fair", "poor")[score]
    return {"profile": profile, "grade": grade, "reasons": reasons}


# ---------------- 適用 ----------------

def apply_profile(profile, config, state_path, log_path, source, judgement=None):
    if profile not in PROFILE_NAMES:
        raise ValueError("設定の名前が違います: %s（turbo/balance/eco のいずれか）" % profile)
    settings = config["profiles"][profile]
    state = {"profile": profile, "settings": settings, "applied_at": now_iso(),
             "source": source, "disclaimer": DISCLAIMER}
    if judgement:
        state["judgement"] = judgement
    save_json(state_path, state)
    append_log(log_path, {"kind": "apply", "profile": profile, "source": source,
                          "settings": settings,
                          "judgement": judgement})
    return state


def load_state(state_path):
    if os.path.exists(state_path):
        try:
            return load_json(state_path)
        except Exception:
            return None
    return None


# ---------------- 転送エンジン（適用した設定で実際に運ぶ） ----------------

class TransferEngine:
    """適用済みプロファイルの設定（圧縮・同時接続・分割・再試行・DNS一括解決）で
    URL群を取りに行く、小さな転送エンジン。最適化の実体はここです。"""

    def __init__(self, settings):
        self.s = settings
        self._dns_cache = {}
        self._dns_lock = threading.Lock()
        self.dns_resolutions = 0

    def resolve(self, host):
        with self._dns_lock:
            if host in self._dns_cache:
                return self._dns_cache[host]
            self.dns_resolutions += 1
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
        addrs = [i[4][0] for i in infos]
        with self._dns_lock:
            self._dns_cache[host] = addrs
        return addrs

    def fetch_one(self, url):
        s = self.s
        attempts = int(s.get("retries", 2)) + 1
        last_err = None
        for i in range(attempts):
            try:
                return self._fetch_once(url)
            except Exception as e:
                last_err = e
                if i + 1 < attempts:
                    time.sleep(float(s.get("backoff_sec", 0.5)) * (i + 1))
        return {"url": url, "ok": False, "error": str(last_err)[:160],
                "attempts": attempts}

    def _fetch_once(self, url):
        s = self.s
        u = urlparse(url)
        if u.scheme not in ("http", "https") or not u.hostname:
            raise ValueError("URLの形が正しくありません")
        self.resolve(u.hostname)  # ホストごとに1回だけ解決し、使い回す
        conn, path, extra = _request_parts(url, float(s.get("timeout_sec", 20)))
        headers = {"User-Agent": "software-ai-5g/%s" % VERSION}
        if s.get("gzip", True):
            headers["Accept-Encoding"] = "gzip"
        headers.update(extra)
        t0 = time.perf_counter()
        conn.request("GET", path, headers=headers)
        resp = conn.getresponse()
        if resp.status >= 400:
            conn.close()
            raise IOError("HTTP %d" % resp.status)
        chunk = int(s.get("chunk_bytes", 65536))
        wire = 0
        parts = []
        while True:
            data = resp.read(chunk)
            if not data:
                break
            wire += len(data)
            parts.append(data)
        elapsed = time.perf_counter() - t0
        conn.close()
        raw = b"".join(parts)
        gzipped = (resp.getheader("Content-Encoding") or "").lower() == "gzip"
        content = len(gzip.decompress(raw)) if gzipped else len(raw)
        return {"url": url, "ok": True, "status": resp.status,
                "wire_bytes": wire, "content_bytes": content,
                "saved_bytes": content - wire if gzipped else 0,
                "gzipped": gzipped, "seconds": round(elapsed, 3)}

    def fetch_all(self, urls):
        conc = max(1, int(self.s.get("concurrency", 1)))
        t0 = time.perf_counter()
        if conc == 1 or len(urls) == 1:
            results = [self.fetch_one(u) for u in urls]
        else:
            with ThreadPoolExecutor(max_workers=conc) as ex:
                results = list(ex.map(self.fetch_one, urls))
        elapsed = time.perf_counter() - t0
        ok = [r for r in results if r.get("ok")]
        wire = sum(r.get("wire_bytes", 0) for r in ok)
        content = sum(r.get("content_bytes", 0) for r in ok)
        saved = sum(r.get("saved_bytes", 0) for r in ok)
        mbps = (wire * 8 / elapsed / 1e6) if elapsed > 0 else 0.0
        return {"results": results, "summary": {
            "urls": len(urls), "ok": len(ok), "failed": len(urls) - len(ok),
            "wire_bytes": wire, "content_bytes": content, "saved_bytes": saved,
            "seconds": round(elapsed, 3), "effective_mbps": round(mbps, 2),
            "dns_resolutions": self.dns_resolutions}}


# ---------------- 命令 ----------------

def cmd_measure(args, config):
    m = measure_all(config)
    append_log(args.log, {"kind": "measure", "measurement": m})
    return {"ok": True, "measurement": m, "disclaimer": DISCLAIMER}


def cmd_optimize(args, config):
    m = measure_all(config)
    append_log(args.log, {"kind": "measure", "measurement": m})
    j = judge(m, config)
    state = apply_profile(j["profile"], config, args.state, args.log,
                          source="optimize", judgement=j)
    return {"ok": True, "measurement": m, "judgement": j,
            "applied": {"profile": state["profile"], "settings": state["settings"]},
            "disclaimer": DISCLAIMER}


def cmd_apply(args, config):
    state = apply_profile(args.profile, config, args.state, args.log, source="manual")
    return {"ok": True, "applied": {"profile": state["profile"],
                                    "settings": state["settings"]},
            "disclaimer": DISCLAIMER}


def cmd_fetch(args, config):
    state = load_state(args.state)
    if not state:
        state = apply_profile("balance", config, args.state, args.log, source="default")
    engine = TransferEngine(state["settings"])
    out = engine.fetch_all(args.urls)
    append_log(args.log, {"kind": "fetch", "profile": state["profile"],
                          "summary": out["summary"]})
    return {"ok": out["summary"]["failed"] == 0, "profile": state["profile"],
            "transfer": out, "disclaimer": DISCLAIMER}


def cmd_status(args, config):
    state = load_state(args.state)
    rows = read_log(args.log, limit=200)
    last_measure = next((r for r in reversed(rows) if r.get("kind") == "measure"), None)
    last_fetch = next((r for r in reversed(rows) if r.get("kind") == "fetch"), None)
    return {"ok": True, "version": VERSION,
            "current": state, "last_measure": last_measure,
            "last_fetch": last_fetch, "disclaimer": DISCLAIMER}


def cmd_report(args, config):
    rows = read_log(args.log, limit=args.limit)
    return {"ok": True, "records": rows, "count": len(rows)}


def cmd_check(args, config):
    problems = []
    for name in PROFILE_NAMES:
        p = config.get("profiles", {}).get(name)
        if not p:
            problems.append("プロファイル %s が設定にありません" % name)
            continue
        for key in ("concurrency", "chunk_bytes", "timeout_sec", "retries"):
            if key not in p:
                problems.append("プロファイル %s に %s がありません" % (name, key))
    if not config.get("latency_endpoints"):
        problems.append("遅延の計測先（latency_endpoints）が空です")
    return {"ok": not problems, "problems": problems, "disclaimer": DISCLAIMER}


def main(argv=None):
    ap = argparse.ArgumentParser(description="ソフトウェアAI 5G ― 4G回線の使い方を最適化する道具")
    ap.add_argument("--config", default=DEFAULT_CONFIG)
    ap.add_argument("--state", default=DEFAULT_STATE)
    ap.add_argument("--log", default=DEFAULT_LOG)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("measure", "optimize", "status", "check"):
        p = sub.add_parser(name)
        p.add_argument("--json", action="store_true")
    p = sub.add_parser("apply")
    p.add_argument("profile", choices=list(PROFILE_NAMES))
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("fetch")
    p.add_argument("urls", nargs="+")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("report")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        config = load_json(args.config)
    except Exception as e:
        print(json.dumps({"ok": False, "error": {"code": "CONFIG",
                                                 "message": str(e)[:200],
                                                 "next": "設定ファイルを確認してください"}},
                         ensure_ascii=False))
        return 2
    handlers = {"measure": cmd_measure, "optimize": cmd_optimize,
                "apply": cmd_apply, "fetch": cmd_fetch, "status": cmd_status,
                "report": cmd_report, "check": cmd_check}
    try:
        out = handlers[args.cmd](args, config)
    except Exception as e:
        out = {"ok": False, "error": {"code": "FAILED", "message": str(e)[:200],
                                      "next": "設定と回線の状態を確認してください"}}
    if getattr(args, "json", False):
        print(json.dumps(out, ensure_ascii=False))
    else:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out.get("ok") else 2


if __name__ == "__main__":
    sys.exit(main())
