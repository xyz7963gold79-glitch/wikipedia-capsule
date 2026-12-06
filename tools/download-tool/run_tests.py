#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ダウンロード係 v0.1.0 の自動テスト。
手元の小さい対象だけで行います（外部ネットワークへ大きな取得はしません）。
ローカル HTTP サーバー（Range 対応の簡易ハンドラ）をテスト内に用意し、
download.py のコピーとテスト用台帳で実施します。
正本の downloads.json は一切触りません。
  python3 run_tests.py
"""
import hashlib
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT_SRC = os.path.join(HERE, "download.py")
REAL_LEDGER = os.path.join(HERE, "downloads.json")
results = []


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s - %s" % ("PASS" if cond else "FAIL", name, evidence))


def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


CONTENT = (b"DownloadTool test content. " * 200) + bytes(range(256)) * 4
CONTENT2 = b"second file for list mode\n" * 40
FILES = {"/hello.bin": CONTENT, "/second.bin": CONTENT2}


class RangeHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        data = FILES.get(self.path)
        if data is None:
            self.send_response(404)
            self.end_headers()
            return
        total = len(data)
        rng = self.headers.get("Range")
        if rng:
            m = re.match(r"bytes=(\d+)-(\d*)", rng)
            if m:
                start = int(m.group(1))
                end = int(m.group(2)) if m.group(2) else total - 1
                end = min(end, total - 1)
                if start >= total:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{total}")
                    self.end_headers()
                    return
                chunk = data[start:end + 1]
                self.send_response(206)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
                self.send_header("Content-Length", str(len(chunk)))
                self.end_headers()
                self.wfile.write(chunk)
                return
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(total))
        self.end_headers()
        self.wfile.write(data)


def main():
    real_hash_before = file_hash(REAL_LEDGER) if os.path.exists(REAL_LEDGER) else None
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), RangeHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    tmp = tempfile.mkdtemp(prefix="download-test-")
    script = os.path.join(tmp, "download.py")
    shutil.copy(SCRIPT_SRC, script)
    ledger = os.path.join(tmp, "downloads-test.json")

    def run_cli(*args):
        cmd = [sys.executable, script, "--ledger", ledger] + list(args)
        proc = subprocess.run(cmd, capture_output=True, text=True)
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()

    def load_ledger():
        with open(ledger, encoding="utf-8") as f:
            return json.load(f)

    sha = hashlib.sha256(CONTENT).hexdigest()
    sha2 = hashlib.sha256(CONTENT2).hexdigest()
    url = base + "/hello.bin"
    try:
        dest1 = os.path.join(tmp, "hello.bin")
        code, out, _ = run_cli("get", url, "--out", dest1, "--size", str(len(CONTENT)), "--sha256", sha, "--retries", "0")
        ok_content = os.path.exists(dest1) and open(dest1, "rb").read() == CONTENT
        check("get（サイズとSHA-256が一致）", code == 0 and ok_content and "OK" in out,
              "exit=%d, 内容一致=%s" % (code, ok_content))

        dest2 = os.path.join(tmp, "resume.bin")
        with open(dest2, "wb") as f:
            f.write(CONTENT[:1000])
        code, out, _ = run_cli("get", url, "--out", dest2, "--size", str(len(CONTENT)), "--sha256", sha, "--retries", "0")
        ok_resume = os.path.exists(dest2) and open(dest2, "rb").read() == CONTENT
        check("再開（部分ファイルから完成）", code == 0 and ok_resume,
              "exit=%d, 完成=%s, サイズ=%s" % (code, ok_resume, os.path.getsize(dest2) if os.path.exists(dest2) else None))

        dest3 = os.path.join(tmp, "badsha.bin")
        code, out, _ = run_cli("get", url, "--out", dest3, "--sha256", "0" * 64, "--retries", "0")
        check("SHA-256不一致の検出（NG・ファイルは残る）", code == 1 and "NG" in out and os.path.exists(dest3),
              "exit=%d, ファイル残存=%s" % (code, os.path.exists(dest3)))

        dest4 = os.path.join(tmp, "badsize.bin")
        code, out, _ = run_cli("get", url, "--out", dest4, "--size", str(len(CONTENT) + 10), "--retries", "0")
        check("サイズ不一致の検出（NG）", code == 1 and "NG" in out and "サイズ不一致" in out,
              "exit=%d, サイズ不一致表示=%s" % (code, "サイズ不一致" in out))

        dest5a = os.path.join(tmp, "list-a.bin")
        dest5b = os.path.join(tmp, "list-b.bin")
        listfile = os.path.join(tmp, "jobs.tsv")
        with open(listfile, "w", encoding="utf-8") as f:
            f.write("# テスト用仕事リスト\n")
            f.write(f"{url}\t{dest5a}\t{len(CONTENT)}\t{sha}\n")
            f.write(f"{base}/second.bin\t{dest5b}\t{len(CONTENT2)}\t{sha2}\n")
        code, out, _ = run_cli("list", listfile, "--retries", "0")
        ok_list = (os.path.exists(dest5a) and open(dest5a, "rb").read() == CONTENT
                   and os.path.exists(dest5b) and open(dest5b, "rb").read() == CONTENT2)
        check("list（複数件の処理）", code == 0 and ok_list and "2/2" in out,
              "exit=%d, 両方完成=%s" % (code, ok_list))

        data = load_ledger()
        items = data.get("downloads", [])
        statuses = [e.get("status") for e in items]
        has_history = all(e.get("history") for e in items) if items else False
        sample = items[0] if items else {}
        check("台帳（記録が残る）", len(items) >= 5 and "完了" in statuses and "NG" in statuses and has_history and bool(sample.get("url")) and bool(sample.get("dest")),
              "件数=%d, 状態=%s, 履歴あり=%s" % (len(items), statuses, has_history))

        real_hash_after = file_hash(REAL_LEDGER) if os.path.exists(REAL_LEDGER) else None
        check("正本の台帳は不変", real_hash_before == real_hash_after, "前後一致=%s" % (real_hash_before == real_hash_after))
    finally:
        server.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    passed = sum(1 for _, ok in results if ok)
    print("")
    print("結果：%d/%d PASS" % (passed, len(results)))
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
