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
    except MegaCloudError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())
