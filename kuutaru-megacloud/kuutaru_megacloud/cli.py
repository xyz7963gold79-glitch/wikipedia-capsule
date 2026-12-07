# -*- coding: utf-8 -*-
"""コマンドライン入口: python3 -m kuutaru_megacloud <command> ..."""
import argparse
import json
import sys

from .megacloud import MegaCloud, MegaCloudError

def main(argv=None):
    ap = argparse.ArgumentParser(prog="kuutaru_megacloud",
                                 description="クウタル・メガクラウド")
    ap.add_argument("--base", default="megacloud-data", help="データの置き場所")
    ap.add_argument("--nodes", type=int, default=4)
    ap.add_argument("--replication", type=int, default=2)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("put", help="ファイルを格納する")
    p.add_argument("name")
    p.add_argument("path")
    p.add_argument("--source", default="")

    p = sub.add_parser("get", help="取り出してファイルに書く")
    p.add_argument("name")
    p.add_argument("out")

    p = sub.add_parser("verify", help="全複製を照合する")
    p.add_argument("name")

    p = sub.add_parser("prove", help="証明書（JSON）を出す")
    p.add_argument("name")

    sub.add_parser("list", help="格納済みの一覧")

    p = sub.add_parser("compute", help="多連装メガモジュールで演算する")
    p.add_argument("questions", nargs="+", help="質問（複数可）")
    p.add_argument("--provider", default=None,
                   help="エンジンの土台（例: fake / gemini）")
    p.add_argument("--config", default=None, help="エンジンの設定ファイル")
    p.add_argument("--modules", type=int, default=None,
                   help="搭載するモジュール数（既定はノード数）")
    p.add_argument("--timeout", type=float, default=300.0)
    p.add_argument("--goun", action="store_true", help="五蘊の段を有効にする")
    p.add_argument("--store", action="store_true",
                   help="結果をクラウドへ格納する")

    args = ap.parse_args(argv)
    mc = MegaCloud(args.base, n_nodes=args.nodes, replication=args.replication)
    try:
        if args.cmd == "put":
            m = mc.put_file(args.name, args.path, source=args.source)
            print(json.dumps({"name": m["name"], "size": m["size"],
                              "sha256": m["sha256"],
                              "capsules": len(m["capsules"]),
                              "grand_total": m["grand_total"]},
                             ensure_ascii=False, indent=1))
        elif args.cmd == "get":
            data, report = mc.get(args.name)
            with open(args.out, "wb") as f:
                f.write(data)
            print(json.dumps(report, ensure_ascii=False, indent=1))
        elif args.cmd == "verify":
            print(json.dumps(mc.verify(args.name), ensure_ascii=False, indent=1))
        elif args.cmd == "prove":
            print(json.dumps(mc.prove(args.name), ensure_ascii=False, indent=1))
        elif args.cmd == "list":
            print(json.dumps(mc.list_objects(), ensure_ascii=False, indent=1))
        elif args.cmd == "compute":
            fleet = mc.attach_compute(provider=args.provider,
                                      config_path=args.config,
                                      n_modules=args.modules,
                                      timeout=args.timeout)
            try:
                kw = {"goun": True} if args.goun else {}
                if args.store:
                    batch = fleet.compute_and_store(args.questions, **kw)
                else:
                    batch = fleet.compute_many(args.questions, **kw)
                print(json.dumps(batch, ensure_ascii=False, indent=1))
            finally:
                fleet.close()
    except MegaCloudError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())
