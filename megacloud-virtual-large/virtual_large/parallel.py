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
from concurrent.futures import (ThreadPoolExecutor,
                                TimeoutError as FutTimeout, as_completed)

from .routes import ProviderError, RateLimited, default_backend

DEFAULT_TIMEOUT = 240  # 1経路あたりの上限（秒）。手元モデルは遅い事がある
DEFAULT_DEADLINE = 120  # 全体の上限（秒、v0.7.0）。最も遅い経路に
# 全体が引きずられる事への歯止め。間に合わなかった経路は
# 「時間切れ」として候補から外し、残った経路で統合する。


def _call_one(backend, route_key, messages):
    started = time.time()
    try:
        result = backend(route_key, messages)
        text, model, sources = result[0], result[1], result[2]
        # 4番目の要素（任意）: 経路カプセルの参照など、候補へ
        # そのまま添える追加情報（経路の再解釈、2026-12-19）。
        extra = result[3] if len(result) > 3 and isinstance(
            result[3], dict) else {}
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
    cand = {"route": route_key, "status": "ok", "text": text or "",
            "model": model or "", "sources": list(sources or []),
            "elapsed_s": round(time.time() - started, 2), "detail": ""}
    if extra:
        cand.update(extra)
    return cand


def _timeout_candidate(route_key, seconds, note):
    return {"route": route_key, "status": "error", "text": "",
            "model": "", "sources": [], "elapsed_s": float(seconds),
            "detail": note}


def run_parallel(routes, messages, backend=None, timeout=DEFAULT_TIMEOUT,
                 deadline=DEFAULT_DEADLINE):
    """経路へ同時に投げ、候補の列を経路の順序どおりに返す。

    timeout: 1経路あたりの上限（秒）。
    deadline: 全体の上限（秒、v0.7.0）。None の時は全体の上限
    なし（従来どおり、経路ごとの timeout だけが効く）。全体の
    上限までに終わらなかった経路は「時間切れ（全体の上限）」
    として候補に残し（status=error）、残った経路で統合させる。
    呼び出し自体は止められないため、裏で走り続ける事がある
    （結果は使わない）。
    """
    backend = backend or default_backend
    if not routes:
        return []
    results = {}
    ex = ThreadPoolExecutor(max_workers=len(routes))
    try:
        futures = {ex.submit(_call_one, backend, key, messages): key
                   for key in routes}
        if deadline is None:
            for fut, key in futures.items():
                try:
                    results[key] = fut.result(timeout=timeout)
                except FutTimeout:
                    results[key] = _timeout_candidate(
                        key, timeout, "時間切れ（%d秒）" % timeout)
        else:
            try:
                for fut in as_completed(futures, timeout=deadline):
                    results[futures[fut]] = fut.result()
            except FutTimeout:
                pass  # 残りは下で時間切れとして埋める
            for fut, key in futures.items():
                if key not in results:
                    results[key] = _timeout_candidate(
                        key, deadline,
                        "時間切れ（全体の上限%d秒）" % deadline)
    finally:
        # 時間切れの経路の裏側の呼び出しは待たない（結果は使わない）
        ex.shutdown(wait=False)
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


__all__ = ["run_parallel", "run_sequential", "DEFAULT_TIMEOUT",
           "DEFAULT_DEADLINE"]
