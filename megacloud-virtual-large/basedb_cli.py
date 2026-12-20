#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
基盤DBの接続点CLI（2026-12-20、基盤DB 第1段で新設）。

bridge_server.py の POST /basedb/search は、このCLIの常駐
プロセス（--serve、1行1要求のJSON取り決め）へ橋渡しする。
vlm_cli.py --serve と同じ作りに揃え、基盤DBの読み込み
（世界カプセルの窓口・要点層・教科書群の索引）を、ブリッジ
本体のプロセスとは分けて持つ。

要求（JSON）:
  {"op": "search", "question": "質問文", "layers": ["capsule", ...],
   "excerpt_chars": 200}
  {"op": "capsule", "question": "質問文"}
  {"op": "status"}
  {"op": "dict", "title": "題名", "lang": "ja", "direction": "to-en"}

応答（JSON）: {"ok": true, ...} または {"ok": false, "code": ...}
起動時は、先に索引の読み込み（warmup）を試みてから
{"ready": true, ...} の1行を出す。

1回だけの使い方（点検・SNS受け口の下調べ用）:
  python3 basedb_cli.py search "富士山の高さはどのくらいですか？"
  python3 basedb_cli.py status
  python3 basedb_cli.py dict ja 富士山
"""
import json
import sys
import time

from virtual_large import basedb


def handle(req):
    op = req.get("op")
    started = time.time()
    if op == "search":
        layers = req.get("layers") or list(basedb.LAYERS)
        layers = tuple(x for x in layers if x in basedb.LAYERS)
        excerpt_chars = req.get("excerpt_chars")
        if not isinstance(excerpt_chars, int) or excerpt_chars <= 0:
            excerpt_chars = None
        res = basedb.search(req.get("question", ""),
                            layers=layers or basedb.LAYERS,
                            excerpt_chars=excerpt_chars)
        return {"ok": True, "elapsed_s": round(time.time() - started, 2),
                **res}
    if op == "capsule":
        hit = basedb.capsule_search(req.get("question", ""))
        return {"ok": True, "elapsed_s": round(time.time() - started, 2),
                "hit": hit}
    if op == "status":
        return {"ok": True, "status": basedb.status()}
    if op == "dict":
        res = basedb.dict_lookup(req.get("title", ""),
                                 lang=req.get("lang", "ja"),
                                 direction=req.get("direction", "to-en"))
        return {"ok": True, "elapsed_s": round(time.time() - started, 2),
                "result": res}
    return {"ok": False, "code": "bad_op"}


def serve():
    warm = basedb.warmup()
    print(json.dumps({"ready": True, "version": basedb.VERSION,
                      "warm": warm}, ensure_ascii=False), flush=True)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:  # noqa: BLE001
            print(json.dumps({"ok": False, "code": "bad_json"}),
                  flush=True)
            continue
        try:
            res = handle(req)
        except Exception as e:  # noqa: BLE001
            res = {"ok": False, "code": "basedb_error",
                   "reason": str(e)[:200]}
        print(json.dumps(res, ensure_ascii=False), flush=True)
    return 0


def main(argv):
    if "--serve" in argv:
        return serve()
    if len(argv) >= 2 and argv[1] == "status":
        print(json.dumps({"ok": True, "status": basedb.status()},
                         ensure_ascii=False, indent=2))
        return 0
    if len(argv) >= 3 and argv[1] == "search":
        res = handle({"op": "search", "question": argv[2]})
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if len(argv) >= 4 and argv[1] == "dict":
        res = handle({"op": "dict", "lang": argv[2], "title": argv[3]})
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    print("usage: basedb_cli.py --serve | search <question> | status | "
          "dict <lang> <title>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
