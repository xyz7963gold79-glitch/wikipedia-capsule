# -*- coding: utf-8 -*-
"""ミネルバ・ゲートタウンの自動テスト。
index.html の組み立て直しと、Node による一巡プレイテストを行う。
使い方: python3 run_tests.py
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    r = subprocess.run([sys.executable, os.path.join(HERE, "build_game.py")],
                       capture_output=True, text=True)
    print(r.stdout.strip())
    if r.returncode != 0:
        print(r.stderr)
        return 1
    html = open(os.path.join(HERE, "index.html"), encoding="utf-8").read()
    checks = [
        ("__GATES__" not in html and "__ENGINE_DATA__" not in html, "置換の残りがない"),
        ("ミネルバ・ゲートタウン" in html, "題名がある"),
        ("十諦論演算エンジン" in html, "エンジンの明記がある"),
        (html.count("根本（第10識）") >= 1, "エンジン生成の根本の言葉が入っている"),
    ]
    ok = True
    for cond, label in checks:
        print(("ok   " if cond else "FAIL ") + label)
        ok = ok and cond
    r = subprocess.run(["node", os.path.join(HERE, "test_playthrough.js")],
                       capture_output=True, text=True)
    print(r.stdout)
    if r.returncode != 0:
        print(r.stderr)
        ok = False
    print("run_tests:", "ALL PASS" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
