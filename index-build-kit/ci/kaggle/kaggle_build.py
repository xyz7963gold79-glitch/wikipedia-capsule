# -*- coding: utf-8 -*-
"""Kaggle 無料枠での遠隔建造（候補の形）。

Kaggle カーネルの中で、GitHub リポジトリに置いた建造キット
（index-build-kit/）を取り寄せ、言語ごとに remote_build_one.py を回す。
成果物（索引）は /kaggle/working/kit/out/ に残り、カーネルの出力として
ダウンロードできる。この機械側では collect_results.py と同じ考え方で、
result-<db>.json の照合が全て一致した物だけを取り込む。

使い方:
  1. 下の LANGS に、このカーネルで作る言語を書く（1回で1〜3言語が目安）
  2. カーネルの設定でインターネットを有効にする
  3. 実行する（CPUカーネル、セッション上限は約12時間）

前提: リポジトリ xyz7963gold79-glitch/wikipedia-capsule の main に
      index-build-kit/ が置いてある事。
開始条件: frwiki の照合が一致するまでは実行しない（運用ルール）。
"""
import json
import os
import subprocess
import sys
import urllib.request

LANGS = ["examplewiki"]  # ← ここに言語コードを書く（例: "kowiki"）

RAW = ("https://raw.githubusercontent.com/xyz7963gold79-glitch/"
       "wikipedia-capsule/main/index-build-kit/")
KIT_FILES = ["zdot.py", "world_build.py", "build_index_remote.py",
             "remote_build_one.py", "remote_records.json"]
WORK = "/kaggle/working/kit"


def fetch(name):
    url = RAW + name
    dest = os.path.join(WORK, name)
    print(f"取得 {url}", flush=True)
    urllib.request.urlretrieve(url, dest)


def main():
    os.makedirs(WORK, exist_ok=True)
    subprocess.call([sys.executable, "-m", "pip", "install", "-q",
                     "zstandard"])
    for name in KIT_FILES:
        fetch(name)
    results = {}
    for db in LANGS:
        print(f"===== {db} =====", flush=True)
        rc = subprocess.call([sys.executable,
                              os.path.join(WORK, "remote_build_one.py"), db],
                             cwd=WORK)
        results[db] = rc
        # ディスクを空けるため、その言語の材料は消す（索引は out/ にある）
        for suf in (".zdot", ".sougou.zdot", ".body.xz",
                    ".body.xz.manifest.json", ".buildstate.json",
                    ".titles.tmp"):
            p = os.path.join(WORK, "langs", db + suf)
            if os.path.exists(p):
                os.remove(p)
    print(json.dumps(results, ensure_ascii=False), flush=True)
    print("成果物: /kaggle/working/kit/out/", flush=True)


if __name__ == "__main__":
    main()
