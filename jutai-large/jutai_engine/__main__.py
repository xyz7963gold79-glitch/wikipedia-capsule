# -*- coding: utf-8 -*-
"""十諦論・演算エンジンのコマンドライン入口。

使い方:
  python3 -m jutai_engine "質問" [--config config.json] [--provider gemini]
                                  [--capsule] [--goun] [--record]
  python3 -m jutai_engine serve [--config config.json] [--provider gemini]
                                  [--token-file 鍵ファイル] [--require-auth]

通常モードは一巡の演算を1回行い、結果を JSON で出す。
--record を付けると、実行の記録を進化の台帳（evolution-ledger.json）へ残す
（jutai_large.py と同じ扱い。既定では残さない）。

serve モードは、標準入力から JSON 行を1行ずつ読み、1行ごとに JSON 行で
結果を返す（プロセス間の API）。入力の形：
  {"question": "…", "capsule": true, "goun": false}
出力の形：
  {"status": "ok", "question": …, "answer": …, "log": …, "unknown": false, …}
  失敗時は {"status": "rate_limited" | "provider_error" | "bad_request"
            | "unauthorized", "reason": …}

serve モードの認証（v0.5.0で追加。スナップショット係 v0.2.0 と同じ方式）：
鍵（トークン）を、環境変数 JUTAI_SERVE_TOKEN、環境変数
JUTAI_SERVE_TOKEN_FILE（鍵ファイルの場所）、または --token-file で渡す。
鍵が設定されている場合、各リクエスト行に "auth": "鍵" を含める必要があり、
鍵が無い・合わないリクエストには演算を行わず
{"status": "unauthorized"} を返す。--require-auth を付けると、鍵が
設定されていなければ起動しない。鍵も --require-auth も無い場合は従来どおり
認証なしで動く（同一機械内での利用が前提。標準エラーへ警告を出す）。
簡易認証は鍵の照合だけで、通信その物は暗号化されない。外部へ公開する
形で使う場合は、暗号化された通信の後ろに置く事。

終了コード: 0=成功 / 2=無料枠の制限（429） / 3=土台の失敗（通常モード）
            / 4=--require-auth で鍵が未設定のため起動を拒否。
"""
import hmac
import json
import os
import sys

from jutai_engine import JutaiEngine
from providers import ProviderError, RateLimited

try:
    import evolution as _evolution
except Exception:
    _evolution = None


def _record(ctx):
    """進化の台帳へ記録する。記録の失敗で答えを止めない。"""
    if _evolution is None or ctx is None:
        return
    try:
        _evolution.record_run(ctx)
    except Exception:
        pass


def _parse_opts(rest):
    opts = {"config": None, "provider": None, "capsule": False,
            "goun": False, "record": False, "token_file": None,
            "require_auth": False}
    args = []
    i = 0
    while i < len(rest):
        a = rest[i]
        if a == "--config" and i + 1 < len(rest):
            opts["config"] = rest[i + 1]
            i += 2
        elif a == "--provider" and i + 1 < len(rest):
            opts["provider"] = rest[i + 1]
            i += 2
        elif a == "--token-file" and i + 1 < len(rest):
            opts["token_file"] = rest[i + 1]
            i += 2
        elif a == "--require-auth":
            opts["require_auth"] = True
            i += 1
        elif a == "--capsule":
            opts["capsule"] = True
            i += 1
        elif a == "--goun":
            opts["goun"] = True
            i += 1
        elif a == "--record":
            opts["record"] = True
            i += 1
        elif a.startswith("--"):
            i += 1
        else:
            args.append(a)
            i += 1
    return opts, args


def _serve_token(opts):
    """serve モードの鍵を取り出す。取れなければ None。

    優先順位: --token-file ＞ 環境変数 JUTAI_SERVE_TOKEN_FILE ＞
    環境変数 JUTAI_SERVE_TOKEN。鍵の値は記録・表示しない。
    """
    path = opts.get("token_file") or os.environ.get("JUTAI_SERVE_TOKEN_FILE")
    if path:
        try:
            with open(path, encoding="utf-8") as f:
                token = f.read().strip()
            return token or None
        except Exception:
            return None
    token = os.environ.get("JUTAI_SERVE_TOKEN", "").strip()
    return token or None


def _make_engine(opts):
    engine = JutaiEngine(config_path=opts["config"])
    if opts["provider"]:
        engine.config["default_provider"] = opts["provider"]
    return engine


def _serve(engine, opts):
    """JSON 行 API：標準入力を1行ずつ読み、1行ずつ結果を返す。"""
    token = _serve_token(opts)
    if token is None and opts.get("require_auth"):
        print("serve: --require-auth が指定されましたが、鍵が設定されて"
              "いません（環境変数 JUTAI_SERVE_TOKEN、JUTAI_SERVE_TOKEN_FILE、"
              "または --token-file で渡してください）。起動を中止します。",
              file=sys.stderr)
        return 4
    if token is None:
        print("serve: 認証なしで起動しました（同一機械内での利用が前提です）。"
              "鍵を使う場合は環境変数 JUTAI_SERVE_TOKEN 等で渡してください。",
              file=sys.stderr)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            question = req["question"]
        except Exception as e:
            print(json.dumps({"status": "bad_request", "reason": str(e)},
                             ensure_ascii=False), flush=True)
            continue
        if token is not None:
            given = req.get("auth")
            if not isinstance(given, str) or \
                    not hmac.compare_digest(given, token):
                print(json.dumps(
                    {"status": "unauthorized",
                     "reason": "認証が必要です（リクエストに auth を含めてください）"},
                    ensure_ascii=False), flush=True)
                continue
        try:
            result = engine.compute(
                question,
                capsule=req.get("capsule") if "capsule" in req else (True if opts["capsule"] else None),
                goun=req.get("goun") if "goun" in req else (True if opts["goun"] else None))
        except RateLimited as e:
            print(json.dumps({"status": "rate_limited", "reason": str(e)},
                             ensure_ascii=False), flush=True)
            continue
        except ProviderError as e:
            print(json.dumps({"status": "provider_error", "reason": str(e)},
                             ensure_ascii=False), flush=True)
            continue
        if opts["record"]:
            _record(result.ctx)
        out = {"status": "ok"}
        out.update(result.to_dict())
        print(json.dumps(out, ensure_ascii=False), flush=True)
    return 0


def main(argv):
    rest = argv[1:]
    if rest and rest[0] == "serve":
        opts, _ = _parse_opts(rest[1:])
        return _serve(_make_engine(opts), opts)
    opts, args = _parse_opts(rest)
    if len(args) != 1:
        print(__doc__)
        return 2
    engine = _make_engine(opts)
    try:
        result = engine.compute(args[0],
                                capsule=True if opts["capsule"] else None,
                                goun=True if opts["goun"] else None)
    except RateLimited as e:
        print(json.dumps({"status": "rate_limited", "reason": str(e)},
                         ensure_ascii=False, indent=2))
        return 2
    except ProviderError as e:
        print(json.dumps({"status": "provider_error", "reason": str(e)},
                         ensure_ascii=False, indent=2))
        return 3
    if opts["record"]:
        _record(result.ctx)
    out = {"status": "ok"}
    out.update(result.to_dict())
    # 従来の実行入口（jutai_large.py）と同じ読み口も残す
    out["回答"] = result.answer
    out["層の記録"] = result.log
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
