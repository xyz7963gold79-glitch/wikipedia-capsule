# -*- coding: utf-8 -*-
"""
クウタル保存アプリのテスト

サーバーを実際に起動し、ブラウザの代わりに HTTP で
「保存する → 一覧に出る → 取り出す（中身が同じか）→ 確かめる」
の一巡を確認します。

実行: python3 run_tests.py
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = 18765
BASE = f"http://127.0.0.1:{PORT}"

results = []


def check(label, cond, extra=""):
    results.append((label, bool(cond), extra))
    print(("合格" if cond else "不合格"), "-", label, extra)


def http(method, path, data=None, headers=None):
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def http_json(method, path, data=None):
    st, body = http(method, path, data=data)
    return st, json.loads(body.decode("utf-8"))


def main():
    tmp = tempfile.mkdtemp(prefix="kuutaru-hozon-test-")
    data_dir = os.path.join(tmp, "data")
    env = dict(os.environ)
    proc = subprocess.Popen(
        [sys.executable, os.path.join(HERE, "app", "server.py"),
         "--port", str(PORT), "--data", data_dir],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    try:
        # 起動待ち
        up = False
        for _ in range(50):
            try:
                st, _ = http("GET", "/api/list")
                if st == 200:
                    up = True
                    break
            except Exception:
                pass
            time.sleep(0.2)
        check("サーバーが起動する", up)
        if not up:
            return finish()

        # 画面が出る
        st, body = http("GET", "/")
        check("画面（HTML）が出る", st == 200 and "クウタル保存アプリ" in body.decode("utf-8"))

        # 保存する（テキスト）
        payload = "こんにちは、クウタル保存アプリのテストです。\n".encode("utf-8") * 50
        name = "テスト文書.txt"
        q = urllib.parse.quote(name)
        st, j = http_json("POST", f"/api/put?name={q}&source=" + urllib.parse.quote("テスト出典"),
                          data=payload)
        check("保存できる", st == 200 and j.get("ok") and j.get("size") == len(payload),
              f"(size={j.get('size')})")

        # 保存する（バイナリ・大きめ）
        import random
        random.seed(42)
        binpayload = bytes(random.randrange(256) for _ in range(300_000))
        st, j = http_json("POST", "/api/put?name=" + urllib.parse.quote("写真もどき.bin"),
                          data=binpayload)
        check("大きなバイナリも保存できる", st == 200 and j.get("ok"))

        # 一覧に出る
        st, j = http_json("GET", "/api/list")
        names = [i["name"] for i in j.get("items", [])]
        check("一覧に両方出る", name in names and "写真もどき.bin" in names, f"({names})")

        # 取り出して中身が同じか
        st, body = http("GET", f"/api/get?name={q}")
        check("取り出した中身が元のとおり", st == 200 and body == payload)
        st, body = http("GET", "/api/get?name=" + urllib.parse.quote("写真もどき.bin"))
        check("バイナリも元のとおり取り出せる", st == 200 and body == binpayload)

        # 確かめる
        st, j = http_json("GET", f"/api/verify?name={q}")
        check("確かめる：全部正常と出る", st == 200 and j.get("all_ok") is True,
              f"({j.get('message')})")

        # 証明書
        st, j = http_json("GET", f"/api/prove?name={q}")
        cert = j.get("certificate", {})
        check("証明書に 出典と照合結果が入っている",
              cert.get("source") == "テスト出典" and
              cert.get("verification", {}).get("all_replicas_ok") is True)

        # 無いファイルは正直にエラー
        st, j = http_json("GET", "/api/get?name=" + urllib.parse.quote("ありません.txt"))
        check("無いファイルはエラーで返る", st == 404 and j.get("ok") is False)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()
    return finish()


def finish():
    ng = [r for r in results if not r[1]]
    print()
    print(f"結果: {len(results) - len(ng)}/{len(results)} 合格")
    return 1 if ng else 0


if __name__ == "__main__":
    import urllib.parse  # noqa: E402  (main 内の利用のため末尾でも読み込む)
    sys.exit(main())
