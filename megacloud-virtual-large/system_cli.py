#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
複数システムモジュール型 ― 総合システムの入口（v0.9.1）。

使い方:
  python3 system_cli.py "質問文"              # 総合システムへ質問
  python3 system_cli.py "質問文" --json       # JSONで出す
  python3 system_cli.py "質問文" --external   # 外部対応として扱う
  python3 system_cli.py --status              # モジュール台帳の表示
  python3 system_cli.py --write-ledger        # モジュール台帳.md を
                                              # 現在の稼働状態で更新
  python3 system_cli.py --verify-ledger       # 呼び出し台帳の
                                              # ハッシュチェーン照合
  python3 system_cli.py --prove-ledger        # 台帳をクウタル Vault
                                              # へ格納し証明書を出す
                                              # （v0.9.1、Z方程式）

役割の正本は モジュール役割定義.md、台帳は モジュール台帳.md。
各AIの単独の入口（vlm_cli.py 等）は従来どおり残っている。
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from virtual_large import modules as modreg  # noqa: E402
from virtual_large.system import VirtualLargeSystem  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))


def cmd_status(system):
    st = system.status()
    print("総合システム: %s v%s" % (st["system"], st["version"]))
    print(modreg.render_ledger(
        {m["key"]: m["probe"] for m in st["modules"]}))
    return 0


def write_ledger_doc(system):
    st = system.status()
    probes = {m["key"]: m["probe"] for m in st["modules"]}
    body = ("# モジュール台帳（複数システムモジュール型）\n\n"
            "総合システムの状態（各モジュールの稼働・役割・版）の"
            "一覧。\n役割の定義の正本は モジュール役割定義.md。"
            "この台帳は system_cli.py --write-ledger で、実際の"
            "稼働状態を\n確認して更新する。\n\n"
            + modreg.render_ledger(probes) + "\n")
    path = os.path.join(ROOT, "モジュール台帳.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(body)
    print("台帳を更新しました: %s" % path)
    return 0


def cmd_verify_ledger(system):
    v = system.center.verify_ledger()
    print("台帳の照合: 全%d行／chain %d行／導入前 %d行／壊れ %s"
          % (v["total"], v["chained"], v["legacy"],
             v["broken"] if v["broken"] else "なし"))
    print("結果: %s" % ("正常" if v["ok"] else "異常あり"))
    return 0 if v["ok"] else 2


def cmd_prove_ledger(system):
    from datetime import datetime, timedelta, timezone
    jst = timezone(timedelta(hours=9))
    out = system.center.prove_ledger()
    cert = out["certificate"]
    stamp = datetime.now(jst).strftime("%Y%m%dT%H%M%S")
    path = os.path.join(ROOT, "data", "ledger-proof-%s.json" % stamp)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("台帳を Vault へ格納しました: %s" % cert["name"])
    print("証明: grand_total=%s" % cert["grand_total"])
    print("照合: 全複製ok=%s／grand_total ok=%s"
          % (cert["verification"]["all_replicas_ok"],
             cert["verification"]["grand_total_ok"]))
    print("チェーン照合: %s（壊れ %s）"
          % ("正常" if out["chain"]["ok"] else "異常あり",
             out["chain"]["broken"] or "なし"))
    print("大きさ: 元 %d バイト → 格納ブロック合計 %d バイト（比 %s）"
          % (out["size"], out["stored_payload_bytes"],
             out["stored_ratio"]))
    print("証明書の記録: %s" % path)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="複数システムモジュール型")
    ap.add_argument("question", nargs="?", default="")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--external", action="store_true",
                    help="外部対応（エリカ受け口）として扱う")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--write-ledger", action="store_true")
    ap.add_argument("--verify-ledger", action="store_true")
    ap.add_argument("--prove-ledger", action="store_true")
    args = ap.parse_args(argv)

    system = VirtualLargeSystem()
    if args.status:
        return cmd_status(system)
    if args.write_ledger:
        return write_ledger_doc(system)
    if args.verify_ledger:
        return cmd_verify_ledger(system)
    if args.prove_ledger:
        return cmd_prove_ledger(system)
    if not args.question:
        ap.print_help()
        return 2
    ctx = {"channel": "external"} if args.external else None
    res = system.ask(args.question, context=ctx)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(res["display_answer"])
        print("（担当: %s／状態: %s／%.1f秒）"
              % ("・".join(res["modules_used"]), res["status"],
                 res["elapsed_s"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
