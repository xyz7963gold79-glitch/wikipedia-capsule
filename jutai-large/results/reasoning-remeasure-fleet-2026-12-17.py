# -*- coding: utf-8 -*-
"""思考推論エンジン A_fleet 測り直し (2026-12-17, NVIDIA不具合修正後).

背景: 2026-12-17 05:00 の測り直しで A_fleet が NVIDIA ヘルパーの
ProviderError で停止した。原因は既定モデル google/gemma-3-12b-it が
chat completions で HTTP 404 を返す事であり、providers の既定を
qwen/qwen4-35b-a3b へ変更して修正した。本スクリプトは、その修正後に
第3段(A)と同条件で A_fleet を1回だけ測り直す。

条件 (reasoning-remeasure-2026-12-18.py と同一):
  question = "富士山について教えてください"
  steps = ["富士山とはどんな山ですか", "富士山の特徴を教えてください"]
  use_capsule=True, capsule_provider=True
  config={"default_provider": "gemini"}
  stage_providers=fleet_stage_providers()
基準: 第3段(A) = 25.7秒
429・例外のいずれでも繰り返さない。
実行: python3 results/reasoning-remeasure-fleet-2026-12-17.py  (作業dir: jutai-large/)
"""
import json
import os
import sys
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.chdir(BASE)

from jutai_engine import ReasoningEngine, fleet_stage_providers  # noqa: E402
import providers  # noqa: E402

QUESTION = "富士山について教えてください"
STEPS = ["富士山とはどんな山ですか", "富士山の特徴を教えてください"]
CONFIG = {"default_provider": "gemini"}
OUT = os.path.join(BASE, "results", "reasoning-remeasure-fleet-2026-12-17.json")


def is_rate_limited(exc):
    if isinstance(exc, providers.RateLimited):
        return True
    text = f"{type(exc).__name__}: {exc}"
    return "RateLimited" in text or "429" in text or "無料枠の制限" in text


def summarize_success(result, elapsed):
    data = result.to_dict()
    premise_sources = []
    for p in data.get("premises") or []:
        src = p.get("source")
        if src and src not in premise_sources:
            premise_sources.append(src)
    timings = data.get("timings")
    if timings is not None:
        timings = {
            "total_ms": timings.get("total_ms"),
            "cores": [
                {"stage": c.get("stage"), "name": c.get("name"),
                 "provider": c.get("provider"), "ms": c.get("ms")}
                for c in (timings.get("cores") or [])
            ],
        }
    return {
        "status": "success",
        "error": None,
        "elapsed_s": round(elapsed, 1),
        "elapsed_ms": data.get("elapsed_ms"),
        "unknown": data.get("unknown"),
        "incomplete": data.get("incomplete"),
        "stop_reason": data.get("stop_reason"),
        "steps": [
            {"question": s.get("question"),
             "check_retries": s.get("check_retries"),
             "check_issues": s.get("check_issues"),
             "conclusion": s.get("conclusion")}
            for s in (data.get("steps") or [])
        ],
        "premise_sources": premise_sources,
        "premises": data.get("premises"),
        "citation": data.get("citation"),
        "conclusion": data.get("conclusion"),
        "decomposition": data.get("decomposition"),
        "capsule": data.get("capsule"),
        "completion": data.get("completion"),
        "stage_overrides": data.get("stage_overrides"),
        "fleet": data.get("fleet"),
        "timings": timings,
    }


def summarize_failure(exc, elapsed):
    return {
        "status": "failed",
        "error_type": type(exc).__name__,
        "is_rate_limited": bool(is_rate_limited(exc)),
        "error": f"{type(exc).__name__}: {exc}"[:1000],
        "elapsed_s": round(elapsed, 1),
        "unknown": None,
        "incomplete": None,
        "stop_reason": None,
        "steps": [],
        "premise_sources": [],
        "citation": None,
        "conclusion": None,
        "decomposition": None,
        "capsule": None,
        "completion": None,
        "stage_overrides": None,
        "fleet": None,
        "timings": None,
    }


def main():
    notes = [
        "NVIDIA不具合の修正: providers の nvidia 既定モデルを "
        "google/gemma-3-12b-it (chat で HTTP 404) から "
        "qwen/qwen4-35b-a3b (実経路で応答確認済み) へ変更した。",
        "測定は1回だけ実施し、429・例外のいずれでも繰り返していない。",
    ]
    engine = ReasoningEngine(config=dict(CONFIG), capsule_provider=True)
    t0 = time.time()
    try:
        result = engine.reason(QUESTION, steps=list(STEPS), use_capsule=True,
                               stage_providers=fleet_stage_providers())
    except Exception as exc:
        elapsed = time.time() - t0
        entry = summarize_failure(exc, elapsed)
        notes.append(
            f"A_fleet: 測定できなかった (elapsed_s={entry['elapsed_s']}, "
            f"error={entry['error'][:200]})。基準25.7秒との比較はできない。")
        print(f"[A_fleet] failed elapsed={elapsed:.1f}s "
              f"rate_limited={entry['is_rate_limited']}", flush=True)
    else:
        elapsed = time.time() - t0
        entry = summarize_success(result, elapsed)
        base = 25.7
        verdict = ("速い" if entry["elapsed_s"] < base else
                   "同等" if entry["elapsed_s"] == base else "遅い")
        notes.append(
            f"A_fleet: 完走して測定できた (elapsed_s={entry['elapsed_s']})。"
            f"第3段(A)基準 {base}秒と比べて {verdict}。")
        print(f"[A_fleet] success elapsed={elapsed:.1f}s "
              f"unknown={entry['unknown']} incomplete={entry['incomplete']}",
              flush=True)
    out = {
        "date": "2026-12-17",
        "timezone": "Asia/Tokyo (JST)",
        "purpose": "NVIDIA既定モデル修正後の A_fleet 測り直し",
        "baseline_stage3_A_s": 25.7,
        "baseline_source": "results/reasoning-stage3-measurement.json A_capsule_2steps",
        "question": QUESTION,
        "steps": STEPS,
        "config": CONFIG,
        "use_capsule": True,
        "capsule_provider": True,
        "fleet_stage_providers": fleet_stage_providers(),
        "nvidia_default_model": providers.get_provider("nvidia").default_model,
        "A_fleet": entry,
        "notes": notes,
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"wrote {OUT}", flush=True)
    print(json.dumps({"A_fleet_status": entry["status"],
                      "A_fleet_elapsed_s": entry["elapsed_s"]},
                     ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
