#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""十諦論・大規模AI（第3段）実行入口。

使い方:
  python3 jutai_large.py "質問" [--config config.json] [--provider gemini] [--capsule] [--goun]

--capsule を付けると、蔵層が世界カプセル（AIS API）を併用して引く。
材料が引けない質問には「分からない」と返る。
--goun を付けると、五蘊の段（色・受・想・行・識）を入力層の直後に置く。
実行の記録は、進化の台帳（evolution-ledger.json）へ自動で残る。

出力: JSON（回答／層の記録／使った土台の設定）。
無料枠の制限（429）にかかった場合は、その旨を JSON で返して終了コード 2。
"""
import json
import sys

import pipeline
from providers import ProviderError, RateLimited

try:
    import evolution as _evolution
except Exception:
    _evolution = None


def _record(ctx):
    """進化の台帳へ記録する。記録の失敗で答えを止めない。"""
    if _evolution is None:
        return
    try:
        _evolution.record_run(ctx)
    except Exception:
        pass


def _record_event(question, status, note=""):
    if _evolution is None:
        return
    try:
        _evolution.record_event(question, status, note=note)
    except Exception:
        pass


def main(argv):
    rest = argv[1:]
    args = []
    config_path = None
    cfg_provider = None
    use_capsule = False
    use_goun = False
    i = 0
    while i < len(rest):
        a = rest[i]
        if a == "--config" and i + 1 < len(rest):
            config_path = rest[i + 1]
            i += 2
        elif a == "--provider" and i + 1 < len(rest):
            cfg_provider = rest[i + 1]  # 既定の土台だけ差し替える
            i += 2
        elif a == "--capsule":
            use_capsule = True
            i += 1
        elif a == "--goun":
            use_goun = True
            i += 1
        elif a.startswith("--"):
            i += 1
        else:
            args.append(a)
            i += 1
    if len(args) != 1:
        print(__doc__)
        return 2
    cfg = pipeline.load_config(config_path)
    if cfg_provider:
        cfg["default_provider"] = cfg_provider
    if use_capsule:
        cap = dict(cfg.get("capsule") or {})
        cap["enabled"] = True
        cfg["capsule"] = cap
    if use_goun:
        gn = dict(cfg.get("goun") or {})
        gn["enabled"] = True
        cfg["goun"] = gn
    try:
        ctx = pipeline.run(args[0], config=cfg)
    except RateLimited as e:
        _record_event(args[0], "rate_limited", note=str(e)[:200])
        print(json.dumps({"status": "rate_limited", "reason": str(e)},
                         ensure_ascii=False, indent=2))
        return 2
    except ProviderError as e:
        _record_event(args[0], "error", note=str(e)[:200])
        print(json.dumps({"status": "provider_error", "reason": str(e)},
                         ensure_ascii=False, indent=2))
        return 3
    _record(ctx)
    print(json.dumps({"回答": ctx["answer"], "層の記録": ctx["log"], "設定": ctx["config"]},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
