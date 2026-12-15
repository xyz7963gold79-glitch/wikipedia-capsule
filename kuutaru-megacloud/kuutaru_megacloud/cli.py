# -*- coding: utf-8 -*-
"""コマンドライン入口: python3 -m kuutaru_megacloud <command> ..."""
import argparse
import hmac
import json
import os
import secrets
import sys

from .megacloud import MegaCloud, MegaCloudError
from . import crypto as crypto_mod
from .auth import KeyStore, PresentedKey

KEY_FILE_NAME = "access.key"
ENC_KEY_ENV = "KUUTARU_MEGACLOUD_ENC_KEY"
VKEY_ENV = "KUUTARU_MEGACLOUD_VKEY"


def _configured_key(base):
    """設定されているアクセスキーを返す（無ければ None）。

    優先順位: 環境変数 KUUTARU_MEGACLOUD_KEY ＞ <base>/access.key。
    鍵の値は表示・記録しない。
    """
    env = os.environ.get("KUUTARU_MEGACLOUD_KEY", "").strip()
    if env:
        return env
    path = os.path.join(base, KEY_FILE_NAME)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            value = f.read().strip()
        return value or None
    return None


def _check_auth(base, given):
    """アクセスキーが設定されていれば照合する。問題なければ None、
    拒否すべき場合は理由の文字列を返す。"""
    configured = _configured_key(base)
    if configured is None:
        return None
    if not given:
        return ("アクセスキーが必要です（--key か環境変数 "
                "KUUTARU_MEGACLOUD_KEY で渡してください）")
    if not hmac.compare_digest(given.strip(), configured):
        return "アクセスキーが合いません"
    return None


def _load_enc_key(args):
    """暗号化の鍵を読む（鍵ファイル → 環境変数の順）。無ければ None。
    鍵の値は表示・記録しない。読み取りに失敗したら MegaCloudError。"""
    path = getattr(args, "enc_key_file", None)
    if path:
        try:
            with open(path, encoding="utf-8") as f:
                return crypto_mod.key_from_text(f.read())
        except OSError as e:
            raise MegaCloudError(f"暗号化の鍵ファイルが読めません: {e}")
    env = os.environ.get(ENC_KEY_ENV, "").strip()
    if env:
        return crypto_mod.key_from_text(env)
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(prog="kuutaru_megacloud",
                                 description="クウタル・メガクラウド")
    ap.add_argument("--base", default="megacloud-data", help="データの置き場所")
    ap.add_argument("--nodes", type=int, default=4)
    ap.add_argument("--replication", type=int, default=2)
    ap.add_argument("--node", action="append", default=[],
                    help="外部ノードの追加（dir:/path または s3://bucket/prefix）。"
                         "複数指定可")
    ap.add_argument("--key", default=None,
                    help="アクセスキー（鍵ファイルがある場合に必要）")
    ap.add_argument("--vkey", default=None,
                    help="仮キー（台帳がある場合に必要。環境変数 "
                         "KUUTARU_MEGACLOUD_VKEY でも渡せる）")
    ap.add_argument("--enc-key-file", default=None,
                    help="暗号化の鍵ファイル（enckeygen で作った物）。"
                         "環境変数 KUUTARU_MEGACLOUD_ENC_KEY でも渡せる")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("keygen", help="アクセスキーを作り <base>/access.key に置く")

    p = sub.add_parser("enckeygen", help="暗号化の鍵を作り、指定のファイルへ置く")
    p.add_argument("--out", required=True,
                   help="鍵の置き場所（データの置き場所の外に置く事）")

    p = sub.add_parser("vkey-issue", help="仮キーを発行する")
    p.add_argument("--holder", required=True, help="持ち主の表示名")
    p.add_argument("--scopes", required=True,
                   help="使える操作（カンマ区切り: put,get,verify,prove,list,compute）")
    p.add_argument("--expires", default=None,
                   help="期限（YYYY-MM-DD か +7d / +24h / +30m、任意）")
    p.add_argument("--max-calls", type=int, default=None, help="回数上限（任意）")

    p = sub.add_parser("vkey-revoke", help="仮キーを無効化する（次の操作から効く）")
    p.add_argument("--id", required=True)

    sub.add_parser("vkey-list", help="仮キーの一覧")

    p = sub.add_parser("serve", help="HTTP 受け口を起動する")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8792)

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

    if args.cmd == "keygen":
        path = os.path.join(args.base, KEY_FILE_NAME)
        if os.path.exists(path):
            print(f"error: アクセスキーは既にあります: {path}"
                  "（作り直す場合は、先にこのファイルを消してください）",
                  file=sys.stderr)
            return 1
        os.makedirs(args.base, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(secrets.token_urlsafe(32) + "\n")
        print(json.dumps(
            {"created": path,
             "note": "鍵の値はこのファイルの中にあります（表示はしません）。"
                     "使う時は --key か環境変数 KUUTARU_MEGACLOUD_KEY で"
                     "渡してください"},
            ensure_ascii=False, indent=1))
        return 0

    # ---- 暗号化の鍵の生成（値は表示しない。利用者が管理する場所へ置く） ----
    if args.cmd == "enckeygen":
        if os.path.exists(args.out):
            print(f"error: 鍵ファイルが既にあります: {args.out}"
                  "（作り直す場合は、先にこのファイルを消してください）",
                  file=sys.stderr)
            return 1
        parent = os.path.dirname(os.path.abspath(args.out))
        os.makedirs(parent, exist_ok=True)
        fd = os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(crypto_mod.key_to_text(crypto_mod.generate_key()) + "\n")
        print(json.dumps(
            {"created": args.out,
             "note": "暗号化の鍵はこのファイルの中にあります（表示はしません）。"
                     "データの置き場所（--base の中）には置かないでください。"
                     "使う時は --enc-key-file か環境変数 "
                     "KUUTARU_MEGACLOUD_ENC_KEY で渡してください。"
                     "この鍵を失うと、暗号化したデータは取り出せなくなります"},
            ensure_ascii=False, indent=1))
        return 0

    # ---- 仮キーの管理（この機械でのローカル操作） ----
    if args.cmd in ("vkey-issue", "vkey-revoke", "vkey-list"):
        store = KeyStore.for_base(args.base)
        try:
            if args.cmd == "vkey-issue":
                rec, plain = store.issue(
                    args.holder,
                    [s for s in args.scopes.split(",") if s.strip()],
                    expires_spec=args.expires, max_calls=args.max_calls)
                rec = dict(rec)
                rec["key"] = plain
                rec["note"] = ("仮キーの平文が分かるのは発行時の今回だけです。"
                               "台帳にはハッシュだけが残ります")
                print(json.dumps(rec, ensure_ascii=False, indent=1))
            elif args.cmd == "vkey-revoke":
                rec = store.revoke(args.id)
                print(json.dumps(
                    {"revoked": rec,
                     "note": "無効化は次の操作から即時に効きます"},
                    ensure_ascii=False, indent=1))
            else:
                print(json.dumps(store.list_records(),
                                 ensure_ascii=False, indent=1))
        except MegaCloudError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        return 0

    # ---- HTTP 受け口（認証はリクエストごとに行う） ----
    if args.cmd == "serve":
        from .server import serve as http_serve
        from .store import StoreError
        try:
            enc_key = _load_enc_key(args)
            mc = MegaCloud(args.base, n_nodes=args.nodes,
                           replication=args.replication, node_specs=args.node,
                           encryption_key=enc_key)
        except (MegaCloudError, StoreError, ValueError,
                crypto_mod.CryptoError) as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        store = KeyStore.for_base(args.base)
        key_store = store if store.exists() else None
        static_key = _configured_key(args.base)
        auth_mode = ("仮キー（台帳あり）" if key_store is not None
                     else "アクセスキー" if static_key else "認証なし")
        print(f"HTTP 受け口を起動しました: http://{args.host}:{args.port} "
              f"（認証: {auth_mode}／暗号化: "
              f"{'あり' if enc_key is not None else 'なし'}）", flush=True)
        try:
            http_serve(mc, host=args.host, port=args.port,
                       key_store=key_store, static_key=static_key)
        except KeyboardInterrupt:
            pass
        return 0

    reason = _check_auth(args.base, args.key
                         or os.environ.get("KUUTARU_MEGACLOUD_KEY"))
    if reason is not None:
        print(f"error: 認証に失敗しました: {reason}", file=sys.stderr)
        return 2

    # ---- 仮キー認証（台帳がある時だけ有効） ----
    store = KeyStore.for_base(args.base)
    authorizer = None
    if store.exists():
        plain = args.vkey or os.environ.get(VKEY_ENV, "").strip() or None
        if not plain:
            print("error: 認証に失敗しました: 仮キーが必要です"
                  "（--vkey か環境変数 KUUTARU_MEGACLOUD_VKEY で"
                  "渡してください）", file=sys.stderr)
            return 2
        op = {"put": "put", "get": "get", "verify": "verify",
              "prove": "prove", "list": "list",
              "compute": "compute"}.get(args.cmd)
        ok, code = store.check(plain, op) if op else (False, "unknown_op")
        if not ok:
            print(f"error: 認証に失敗しました: {code}", file=sys.stderr)
            return 2
        authorizer = PresentedKey(store, plain)

    from .store import StoreError
    try:
        enc_key = _load_enc_key(args)
        mc = MegaCloud(args.base, n_nodes=args.nodes,
                       replication=args.replication, node_specs=args.node,
                       encryption_key=enc_key, authorizer=authorizer)
    except (MegaCloudError, StoreError, ValueError,
            crypto_mod.CryptoError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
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
