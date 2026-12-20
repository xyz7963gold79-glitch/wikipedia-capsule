#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
仮想大規模モデル CLI。

使い方:
  python3 vlm_cli.py "質問文"
  python3 vlm_cli.py "質問文" --offline        # 手元経路だけ
  python3 vlm_cli.py "質問文" --mode sequential # 逐次連装
  python3 vlm_cli.py "質問文" --field fact     # 分野の明示指定
  python3 vlm_cli.py "質問文" --json           # JSONで出す
  python3 vlm_cli.py --status                  # 構成の表示
  python3 vlm_cli.py --serve                   # 常駐モード（標準入力
                                               # から1行1質問で受ける）
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from virtual_large import VirtualLargeModel  # noqa: E402
from virtual_large.routes import warmup  # noqa: E402


def serve(model, field=None):
    """常駐モード（2026-12-19、速さ対策の1つ）。

    プロセスを起動したままにし、モジュールの読み込みと出典引きの
    索引の読み込みを初回だけに済ませる。標準入力から1行1質問を
    受け、1行JSONで返す。空行で終了。

    なお、API経路のヘルパーは各コネクタの単発CLIのため、この
    プロセス側では常駐化できない（呼び出しごとに起動する）。
    常駐化できるのは自前の読み込み分だけである。
    """
    warmup()
    print(json.dumps({"ready": True}, ensure_ascii=False), flush=True)
    for line in sys.stdin:
        q = line.strip()
        if not q:
            break
        res = model.ask(q, field=field)
        print(json.dumps(res, ensure_ascii=False), flush=True)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="仮想大規模モデル")
    ap.add_argument("question", nargs="?", default="")
    ap.add_argument("--offline", action="store_true",
                    help="手元経路だけにする")
    ap.add_argument("--mode", default="parallel",
                    choices=["parallel", "sequential"])
    ap.add_argument("--integrator", default="rules",
                    choices=["rules", "jutai"],
                    help="統合と点検の担い手（jutai は十諦論の"
                         "思考推論エンジンへ接続）")
    ap.add_argument("--routes", default="",
                    help="経路をカンマ区切りで指定")
    ap.add_argument("--field", default="",
                    help="分野の明示指定（education/fact/conversation/"
                         "summary/personal/general）")
    ap.add_argument("--no-record", action="store_true",
                    help="記録しない")
    ap.add_argument("--no-capsule-grounding", action="store_true",
                    help="世界カプセルからの材料引き（標準）を止める")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--serve", action="store_true",
                    help="常駐モード: 起動したまま標準入力から"
                         "1行1質問を受け、1行JSONで返す")
    args = ap.parse_args(argv)

    routes = [r.strip() for r in args.routes.split(",") if r.strip()] or None
    model = VirtualLargeModel(routes=routes, offline=args.offline,
                              mode=args.mode, integrator=args.integrator,
                              record_enabled=not args.no_record,
                              capsule_grounding=not args.no_capsule_grounding)
    if args.status:
        print(json.dumps(model.status(), ensure_ascii=False, indent=1))
        return 0
    if args.serve:
        return serve(model, field=args.field or None)
    if not args.question:
        ap.print_help()
        return 2
    res = model.ask(args.question, field=args.field or None)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0
    print(res["display_answer"])
    print("----")
    if res.get("field"):
        print("分野: %s（%s）" % (res["field_name"],
                                  "、".join(res["field_reasons"])))
    print("根拠: %s" % res["basis"])
    if res["chosen_route"]:
        print("採用した経路: %s" % res["chosen_route"])
    for s in res["sources"]:
        if s.get("citation"):
            print(s["citation"])
    if res["disagreements"]:
        print("食い違いの記録: %d 件" % len(res["disagreements"]))
    if res.get("jutai"):
        jt = res["jutai"]
        if jt.get("used"):
            print("思考推論エンジンの点検: 前提%d件・指摘%d件"
                  % (jt.get("premises", 0), len(jt.get("check_issues") or [])))
        else:
            print("思考推論エンジンの点検: 規則側の決定を使用")
    print("所要: %.2f 秒" % res["elapsed_s"])
    if res.get("record"):
        print("記録: %s（%s）" % (res["record"].get("via"),
                                  res["record"].get("name")))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
