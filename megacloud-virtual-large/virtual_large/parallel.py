# -*- coding: utf-8 -*-
"""
並列分担モジュール。

計画された経路へ同時に投げ、各経路の答え（候補）と失敗を集める部品。
判断はしない。集めるだけ（判断は統合・点検モジュールの仕事）。

候補の形:
  {"route", "status": "ok"/"rate_limited"/"error", "text", "model",
   "sources": [...], "elapsed_s", "detail"}
"""
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutTimeout

from .routes import ProviderError, RateLimited, default_backend

DEFAULT_TIMEOUT = 240  # 1経路あたりの上限（秒）。手元モデルは遅い事がある


def _call_one(backend, route_key, messages):
    started = time.time()
    try:
        text, model, sources = backend(route_key, messages)
    except RateLimited as e:
        return {"route": route_key, "status": "rate_limited", "text": "",
                "model": "", "sources": [],
                "elapsed_s": round(time.time() - started, 2),
                "detail": str(e)[:200]}
    except ProviderError as e:
        return {"route": route_key, "status": "error", "text": "",
                "model": "", "sources": [],
                "elapsed_s": round(time.time() - started, 2),
                "detail": str(e)[:200]}
    except Exception as e:  # 経路側の想定外でも全体は止めない
        return {"route": route_key, "status": "error", "text": "",
                "model": "", "sources": [],
                "elapsed_s": round(time.time() - started, 2),
                "detail": "想定外: %s" % str(e)[:180]}
    return {"route": route_key, "status": "ok", "text": text or "",
            "model": model or "", "sources": list(sources or []),
            "elapsed_s": round(time.time() - started, 2), "detail": ""}


def run_parallel(routes, messages, backend=None, timeout=DEFAULT_TIMEOUT):
    """経路へ同時に投げ、候補の列を経路の順序どおりに返す。"""
    backend = backend or default_backend
    if not routes:
        return []
    results = {}
    with ThreadPoolExecutor(max_workers=len(routes)) as ex:
        futures = {ex.submit(_call_one, backend, key, messages): key
                   for key in routes}
        for fut, key in futures.items():
            try:
                results[key] = fut.result(timeout=timeout)
            except FutTimeout:
                results[key] = {
                    "route": key, "status": "error", "text": "",
                    "model": "", "sources": [], "elapsed_s": float(timeout),
                    "detail": "時間切れ（%d秒）" % timeout}
    return [results[key] for key in routes]


def run_sequential(routes, messages, backend=None):
    """順に試し、最初に成功した候補だけを返す（失敗も記録に残す）。"""
    backend = backend or default_backend
    out = []
    for key in routes:
        cand = _call_one(backend, key, messages)
        out.append(cand)
        if cand["status"] == "ok" and cand["text"]:
            break
    return out


__all__ = ["run_parallel", "run_sequential", "DEFAULT_TIMEOUT"]
