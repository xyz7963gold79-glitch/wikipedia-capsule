#!/usr/bin/env python3
"""システムネットワークAPI連携キーの接続クライアント（見本コード）

連携キーを使って、キー保有者向けの窓口（/key 配下）を呼ぶための
最小のクライアントです。キーは環境変数 AIS_NETWORK_KEY から読み、
ファイルには一切書きません。

使い方:
  export AIS_NETWORK_KEY=<受け取ったキー>
  python3 key_client.py status            # キーの状態確認
  python3 key_client.py minutes <会議ID>   # 議事録の全文
  python3 key_client.py sales             # 営業の詳細版
  python3 key_client.py catalog           # 目録の拡張版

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


def fetch(base, path, key):
    req = urllib.request.Request(base.rstrip("/") + path, headers={
        "Accept": "application/json",
        "User-Agent": UA,
        "X-AIS-Key": key,
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def main():
    parser = argparse.ArgumentParser(description="システムネットワークAPI連携キーの接続クライアント")
    parser.add_argument("command", choices=["status", "minutes", "sales", "catalog"],
                        help="status=キーの状態 / minutes=議事録の全文 / sales=営業の詳細版 / catalog=目録の拡張版")
    parser.add_argument("meeting_id", nargs="?", help="minutes の時に会議IDを指定")
    parser.add_argument("--key", help="キー（省略時は環境変数 AIS_NETWORK_KEY）")
    args = parser.parse_args()

    key = args.key or os.environ.get("AIS_NETWORK_KEY")
    if not key:
        print("エラー: キーがありません。環境変数 AIS_NETWORK_KEY に受け取ったキーを入れてください",
              file=sys.stderr)
        return 2
    base = os.environ.get("AIS_API_BASE", DEFAULT_BASE)

    if args.command == "status":
        path = "/key"
    elif args.command == "minutes":
        if not args.meeting_id:
            print("エラー: minutes には会議IDが必要です", file=sys.stderr)
            return 2
        path = "/key/meetings/" + urllib.request.quote(args.meeting_id)
    elif args.command == "sales":
        path = "/key/sales"
    else:
        path = "/key/catalog"

    status, body = fetch(base, path, key)
    print(json.dumps(body, ensure_ascii=False, indent=2))
    return 0 if status == 200 else 1


if __name__ == "__main__":
    sys.exit(main())
