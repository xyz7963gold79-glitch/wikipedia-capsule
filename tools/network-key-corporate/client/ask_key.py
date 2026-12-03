#!/usr/bin/env python3
"""連携キーの道具（AIエージェント向け橋渡し・見本コード）

AIエージェントに「道具（function calling）」として渡すための定義と、
道具が選ばれた時に実際にキー版の窓口を呼ぶ実行部です。
今夜のブリッジ類（ais-api-bridge の ask.py、system-api の ask_system.py）と
同じ流儀で、そのまま組み込めます。

キーは環境変数 AIS_NETWORK_KEY から読み、ファイルには書きません。
モデルへ渡す道具の定義に、キーの値その物は含まれません。

使い方（組み込み側）:
  from ask_key import TOOLS, execute_tool
  # モデルに TOOLS を渡し、道具の呼び出しが返ってきたら
  result = execute_tool("key_sales_detail", {})
"""
import json
import os
import urllib.error
import urllib.request

DEFAULT_BASE = "https://ais-api.xyz7963gold79.workers.dev"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"

TOOLS = [
    {
        "name": "key_meeting_minutes_full",
        "description": "AI連携会議の議事録の全文（発言録を含む）を、連携キーで取得する。"
                       "会議IDは、まず無料の GET /system/meetings で履歴を引いて選ぶ。"
                       "会議によっては、公開できない言葉が混ざるため全文が出ず、"
                       "status が withheld になることがある。その場合はまとめ版"
                       "（GET /system/meetings/<会議ID>、無料）を使う。",
        "parameters": {
            "type": "object",
            "properties": {
                "meeting_id": {"type": "string", "description": "会議ID（例: M20261203-185835）"},
            },
            "required": ["meeting_id"],
        },
    },
    {
        "name": "key_sales_detail",
        "description": "営業本部台帳の詳細版（各件の状態文・根拠・備考）を、連携キーで取得する。"
                       "無料版（GET /system/sales）は集計だけ。詳しい中身が要る時に使う。",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "key_catalog_extended",
        "description": "システムネットワークAPI目録の拡張版を、連携キーで取得する。"
                       "橋渡しの版と公開先（GitHub・Zenodo）の明細、写しの生成日時、"
                       "キーの範囲の明細が入る。無料版は GET /network。",
        "parameters": {"type": "object", "properties": {}},
    },
]

_PATHS = {
    "key_sales_detail": "/key/sales",
    "key_catalog_extended": "/key/catalog",
}


def _fetch(path, key, base):
    req = urllib.request.Request(base.rstrip("/") + path, headers={
        "Accept": "application/json",
        "User-Agent": UA,
        "X-AIS-Key": key,
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return json.loads(e.read().decode("utf-8"))


def execute_tool(name, args, key=None, base=None):
    """道具の実行部。モデルが選んだ道具名と引数を受けて、実際に窓口を呼ぶ。"""
    key = key or os.environ.get("AIS_NETWORK_KEY")
    if not key:
        return {"status": "key_required",
                "answer": "分からない",
                "reason": "環境変数 AIS_NETWORK_KEY にキーがありません"}
    base = base or os.environ.get("AIS_API_BASE", DEFAULT_BASE)
    if name == "key_meeting_minutes_full":
        meeting_id = (args or {}).get("meeting_id", "")
        path = "/key/meetings/" + urllib.request.quote(meeting_id)
    elif name in _PATHS:
        path = _PATHS[name]
    else:
        return {"status": "not_found", "answer": "分からない",
                "reason": "その道具はありません"}
    return _fetch(path, key, base)


if __name__ == "__main__":
    # 動作の見本: 道具の一覧と、キーがある場合の状態確認
    print(json.dumps({"tools": [t["name"] for t in TOOLS]}, ensure_ascii=False))
    if os.environ.get("AIS_NETWORK_KEY"):
        print(json.dumps(execute_tool("key_sales_detail", {}), ensure_ascii=False)[:200])
