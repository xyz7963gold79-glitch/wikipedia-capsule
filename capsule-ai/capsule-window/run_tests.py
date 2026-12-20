# -*- coding: utf-8 -*-
"""蔵の窓口・第1段階の動作確認。実物のカプセルに対して行う。"""
import json
import subprocess
import sys
import time
import urllib.request

HERE = __file__.rsplit("/", 1)[0]
PROG = HERE + "/capsule_window.py"
fails = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (" " + extra if extra else ""))
    if not cond:
        fails.append(name)


def cli(title):
    r = subprocess.run([sys.executable, PROG, title],
                       capture_output=True, text=True, timeout=120)
    return json.loads(r.stdout)


# 1. 実在するタイトルが引ける事（出典つき）
d = cli("日本")
check("found: 日本", d.get("status") == "found")
check("source title", d.get("source", {}).get("article_title") == "日本")
check("source doi", d.get("source", {}).get("doi") == "10.5281/zenodo.24330325")
check("excerpt has content", len(d.get("excerpt", "")) > 100)

# 2. 実在する別のタイトル
d = cli("東京")
check("found: 東京", d.get("status") == "found" and d["source"]["article_title"] == "東京")

# 3. 無いタイトルは「分からない」と返る事（答えを作らない）
d = cli("存在しない題名テストxyz")
check("not_found", d.get("status") == "not_found")
check("answer is 分からない", d.get("answer") == "分からない")
check("no excerpt on miss", "excerpt" not in d)

# 4. 状態表示（記事数がカプセルの実数と合う事）
r = subprocess.run([sys.executable, PROG, "--status"],
                   capture_output=True, text=True, timeout=120)
d = json.loads(r.stdout)
check("status ok", d.get("ok") is True)
check("articles = 1515389", d.get("articles") == 1515389, str(d.get("articles")))

# 5. HTTP窓口（読み取り）の実働
port = 8791
p = subprocess.Popen([sys.executable, PROG, "--serve", str(port)],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    ok = False
    for _ in range(30):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=3) as r:
                d = json.loads(r.read().decode("utf-8"))
            ok = d.get("ok") is True
            break
        except Exception:
            time.sleep(0.5)
    check("http status", ok)
    from urllib.parse import quote
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/lookup?title=" + quote("日本"), timeout=30) as r:
        d = json.loads(r.read().decode("utf-8"))
    check("http lookup found", d.get("status") == "found" and d["source"]["article_title"] == "日本")
finally:
    p.terminate()

print("RESULT:", "ALL PASS" if not fails else f"FAIL {fails}")
sys.exit(1 if fails else 0)
