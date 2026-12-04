#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
第三者検証ツール（verify_public.py）

成立点認証システム・法人向けの認証書を、発行した組織の秘密鍵なしで
検証するための、独立した道具。Python標準ライブラリだけで動く。

用意する物:
  - 認証書ファイル（CERT-*.json）
  - 公開用バンドル（public_bundle.json。発行した組織から受け取る）
  - （任意）成果物のファイルまたはフォルダ

確かめる事:
  1. 認証書の内容ハッシュが、認証書に書かれた cert_hash と一致する
  2. 公開用バンドルの台帳チェーンを最初から計算し直し、
     root がバンドルの root と一致する（台帳が書き換えられていない）
  3. 認証書が台帳の記録（certify）と一致し、チェーンの中にある
  4. その認証書が失効していない
  5. （成果物がある場合）成果物のファイル一覧とハッシュが認証書と一致する

使い方:
  python3 verify_public.py --cert CERT-2026-0001.json --bundle public_bundle.json \
      [--artifact PATH ...]
  python3 verify_public.py --bundle public_bundle.json \
      --cert-no CERT-2026-0001 --code XXXX-XXXX-XXXX   （検証コードだけの簡易確認）

注意:
  - この検証が示すのは「認証書が、その組織の改ざん検出つき台帳に記録され、
    成果物と一致し、失効していない」事です。組織その物の実在や身元を
    保証する物ではありません。台帳の root が、組織の公式な場所
    （ウェブサイト等）で公開されている値と一致するかも、あわせて
    確認することを勧めます。
"""

import argparse
import hashlib
import json
import os
import sys

GENESIS = "0" * 64


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode("utf-8")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def collect_artifact(paths):
    files = []
    for p in paths:
        if os.path.isdir(p):
            base = os.path.abspath(p)
            for root, dirs, names in os.walk(base):
                dirs.sort()
                for name in sorted(names):
                    full = os.path.join(root, name)
                    rel = os.path.relpath(full, base).replace(os.sep, "/")
                    files.append({"path": rel, "size": os.path.getsize(full),
                                  "sha256": sha256_file(full)})
        elif os.path.isfile(p):
            files.append({"path": os.path.basename(p),
                          "size": os.path.getsize(p),
                          "sha256": sha256_file(p)})
        else:
            return None
    files.sort(key=lambda x: x["path"])
    manifest = hashlib.sha256(canonical(files)).hexdigest()
    return {"file_count": len(files), "manifest_sha256": manifest, "files": files}


def record_hash(prev, body):
    return hashlib.sha256(prev.encode("ascii") + canonical(body)).hexdigest()


def verify_chain(records):
    prev = GENESIS
    for i, rec in enumerate(records):
        if rec.get("seq") != i or rec.get("prev") != prev:
            return False, i, prev
        body = {k: rec[k] for k in
                ("seq", "ts", "event", "cert_no", "product_id", "cert_hash", "prev")}
        if record_hash(prev, body) != rec.get("hash"):
            return False, i, prev
        prev = rec["hash"]
    return True, None, prev


def main(argv=None):
    parser = argparse.ArgumentParser(description="成立点認証・第三者検証ツール")
    parser.add_argument("--bundle", required=True, help="公開用バンドル（public_bundle.json）")
    parser.add_argument("--cert", default="", help="認証書ファイル")
    parser.add_argument("--cert-no", default="", help="認証書番号（簡易確認用）")
    parser.add_argument("--code", default="", help="検証コードの後半（簡易確認用）")
    parser.add_argument("--artifact", action="append", default=None,
                        help="成果物のパス（任意）")
    args = parser.parse_args(argv)

    try:
        with open(args.bundle, "r", encoding="utf-8") as f:
            bundle = json.load(f)
    except Exception:
        print("不成立：公開用バンドルが読めません")
        return 1
    if bundle.get("kind") != "seiritsu-corp-public-bundle":
        print("不成立：公開用バンドルの形式が違います")
        return 1

    records = bundle.get("records", [])
    ok, broken, root = verify_chain(records)
    if not ok:
        print("不成立：台帳チェーンの照合が異常です（seq=%d）" % broken)
        return 1
    if root != bundle.get("root"):
        print("不成立：台帳の root がバンドルの表示と一致しません")
        return 1
    print("台帳チェーンの照合：正常（%d レコード、root 一致）" % len(records))

    revoked = {r["cert_no"] for r in records
               if r["event"] == "revoke" and r["cert_no"]}

    # --- 簡易確認（検証コード） ---
    if not args.cert:
        if not args.cert_no or not args.code:
            print("不成立：--cert か、--cert-no と --code の組が必要です")
            return 1
        index = {e["cert_no"]: e for e in bundle.get("cert_index", [])}
        entry = index.get(args.cert_no)
        if entry is None:
            print("不成立：%s は台帳に記録されていません" % args.cert_no)
            return 1
        expect = "%s-%s" % (args.cert_no, entry["cert_hash"][:12].upper())
        given = "%s-%s" % (args.cert_no, args.code.strip().upper())
        if given != expect:
            print("不成立：検証コードが一致しません")
            return 1
        if args.cert_no in revoked:
            print("不成立：%s は失効しています" % args.cert_no)
            return 1
        print("成立：%s は台帳に記録され、有効です（製品 %s 版 %s）" % (
            args.cert_no, entry.get("product_name", "?"), entry.get("version", "?")))
        return 0

    # --- 認証書ファイルの検証 ---
    try:
        with open(args.cert, "r", encoding="utf-8") as f:
            cert = json.load(f)
    except Exception:
        print("不成立：認証書ファイルが読めません")
        return 1
    if cert.get("kind") != "seiritsu-corp-certificate":
        print("不成立：認証書の形式が違います")
        return 1
    body = {k: v for k, v in cert.items()
            if k not in ("cert_hash", "verify_code", "sig")}
    cert_hash = hashlib.sha256(canonical(body)).hexdigest()
    if cert_hash != cert.get("cert_hash"):
        print("不成立：認証書の内容が書き換えられています（ハッシュ不一致）")
        return 1
    print("認証書の内容ハッシュ：一致")

    seq = cert.get("ledger_seq")
    if not isinstance(seq, int) or seq >= len(records):
        print("不成立：台帳に記録が見当たりません")
        return 1
    rec = records[seq]
    if rec["event"] != "certify" or rec["cert_no"] != cert["cert_no"] \
            or rec["cert_hash"] != cert["cert_hash"]:
        print("不成立：台帳の記録と認証書が一致しません")
        return 1
    print("台帳への記録：一致（seq=%d）" % seq)

    if cert["cert_no"] in revoked:
        print("不成立：%s は失効しています" % cert["cert_no"])
        return 1
    print("失効の確認：失効していません")

    if args.artifact:
        artifact = collect_artifact(args.artifact)
        if artifact is None:
            print("不成立：成果物のパスが見つかりません")
            return 1
        if artifact["manifest_sha256"] != cert["artifact"]["manifest_sha256"]:
            print("不成立：成果物が認証書と一致しません")
            return 1
        print("成果物の照合：一致（%d ファイル）" % artifact["file_count"])

    print("成立：%s は %s の台帳に記録された有効な認証書です（製品 %s 版 %s）" % (
        cert["cert_no"], bundle.get("org", "?"),
        cert["product_name"], cert["version"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
