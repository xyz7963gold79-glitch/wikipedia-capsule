#!/usr/bin/env python3
"""法人向け連携キーの一括状態確認（見本コード）

1つの注文で複数発行したキーの状態を、まとめて確認するための見本です。
キーの一覧は、買い手自身が用意したテキストファイル（1行に1キー）から
読みます。キーをファイルへ書き出すことはありません。

使い方:
  export AIS_NETWORK_KEYS_FILE=<キーの一覧ファイル>
  python3 fleet_status.py
  python3 fleet_status.py --keys-file <キーの一覧ファイル>

一覧ファイルの形:
  - 1行に1キー。空行と、# で始まる行は読み飛ばします。
  - このファイルは買い手自身の管理下に置き、他人と共有しないでください。

窓口の場所は環境変数 AIS_API_BASE で差し替えできます
（既定: https://ais-api.xyz7963gold79.workers.dev ）。
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request

DEFAULT_BASE = "https://ais-api.xyz7963gold79.workers.dev"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"


def fetch_status(base, key):
    req = urllib.request.Request(base.rstrip("/") + "/key", headers={
        "Accept": "application/json",
        "User-Agent": UA,
        "X-AIS-Key": key,
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8"))
        except Exception:
            return e.code, {}


def read_keys(path):
    keys = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                keys.append(line)
    return keys


def main():
    parser = argparse.ArgumentParser(
        description="法人向け連携キーの一括状態確認")
    parser.add_argument("--keys-file",
                        help="キーの一覧ファイル（省略時は環境変数 AIS_NETWORK_KEYS_FILE）")
    args = parser.parse_args()

    path = args.keys_file or os.environ.get("AIS_NETWORK_KEYS_FILE")
    if not path:
        print("エラー: キーの一覧ファイルが指定されていません。"
              "--keys-file か環境変数 AIS_NETWORK_KEYS_FILE で指定してください",
              file=sys.stderr)
        return 2
    if not os.path.exists(path):
        print("エラー: キーの一覧ファイルがありません: %s" % path, file=sys.stderr)
        return 2
    keys = read_keys(path)
    if not keys:
        print("エラー: 一覧ファイルにキーが1つもありません", file=sys.stderr)
        return 2

    base = os.environ.get("AIS_API_BASE", DEFAULT_BASE)
    all_active = True
    for i, key in enumerate(keys, 1):
        status, body = fetch_status(base, key)
        if status == 200:
            group_keys = body.get("group_keys") or []
            revoked = [g["key_id"] for g in group_keys if g.get("status") != "active"]
            note = ""
            if revoked:
                note = "（同じグループで失効中: %s）" % "、".join(revoked)
            print("%d. %s  区分:%s  グループ:%s  状態:有効%s" % (
                i, body.get("key_id", "?"), body.get("plan", "?"),
                body.get("group", "-"), note))
        elif status == 403:
            all_active = False
            print("%d. （キー %d 行目） 状態:失効しています" % (i, i))
        elif status == 401:
            all_active = False
            print("%d. （キー %d 行目） 状態:キーが一致しません" % (i, i))
        else:
            all_active = False
            print("%d. （キー %d 行目） 状態:確認できませんでした（HTTP %d）" % (i, i, status))
    return 0 if all_active else 1


if __name__ == "__main__":
    sys.exit(main())
