# -*- coding: utf-8 -*-
"""思考推論エンジン 速度測り直し (2026-12-18, 第3段測定Aと同条件).

基準: 第3段(A) reasoning-stage3-measurement.json の A_capsule_2steps = 25.7秒
条件:
  question = "富士山について教えてください"
  steps (caller, 2段) = ["富士山とはどんな山ですか", "富士山の特徴を教えてください"]
  use_capsule=True, capsule_provider=True (蔵段の土台を使う既存の形)
  config={"default_provider": "gemini"} (第3段/第5段の A_single と同じ単一土台の想定。
    config.example.json の stages 上書きは使わない: 第5段の記録が単一土台前提であり、
    本測り直しの指示もこの config を明示しているため、この dict を根拠とする)
測定 (各1回だけ, 429 では繰り返さない):
  1. A_single: stage_providers なし
  2. A_fleet:  stage_providers=fleet_stage_providers()
実行: python3 results/reasoning-remeasure-2026-12-18.py  (作業dir: jutai-large/)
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
OUT = os.path.join(BASE, "results", "reasoning-remeasure-2026-12-18.json")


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
        "error": f"{type(exc).__name__}: {exc}"[:300],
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


def measure(label, stage_providers=None):
    print(f"[{label}] start", flush=True)
    engine = ReasoningEngine(config=dict(CONFIG), capsule_provider=True)
    kwargs = {}
    if stage_providers is not None:
        kwargs["stage_providers"] = stage_providers
    t0 = time.time()
    try:
        result = engine.reason(QUESTION, steps=list(STEPS),
                               use_capsule=True, **kwargs)
    except Exception as exc:  # 例外は握りつぶさず記録する
        elapsed = time.time() - t0
        entry = summarize_failure(exc, elapsed)
        print(f"[{label}] failed elapsed={elapsed:.1f}s "
              f"rate_limited={entry['is_rate_limited']} "
              f"error={entry['error'][:120]}", flush=True)
        return entry
    elapsed = time.time() - t0
    entry = summarize_success(result, elapsed)
    print(f"[{label}] success elapsed={elapsed:.1f}s "
          f"unknown={entry['unknown']} incomplete={entry['incomplete']}",
          flush=True)
    return entry


def main():
    notes = []
    results = {"A_single": None, "A_fleet": None}

    single = measure("A_single")
    results["A_single"] = single
    if single.get("is_rate_limited"):
        notes.append(
            "A_single は無料枠の制限 (429 / RateLimited) に当たり、そこで測定を止めた"
            " (繰り返していない)。この制限は単一土台 gemini 固有であり、"
            "A_fleet は gemini を使わない組 (nvidia/groq/openrouter) のため、"
            "同じ429を繰り返すことにはならないと判断し、A_fleet は実施した。")
    elif single["status"] == "failed":
        notes.append(
            "A_single は 429 以外の例外で失敗したため記録のみとし、繰り返していない。"
            "A_fleet は別の土台の組のため実施した。")

    fleet = measure("A_fleet", stage_providers=fleet_stage_providers())
    results["A_fleet"] = fleet
    if fleet.get("is_rate_limited"):
        notes.append(
            "A_fleet は無料枠の制限 (429 / RateLimited) に当たり、そこで測定を止めた"
            " (繰り返していない)。")
    elif fleet["status"] == "failed":
        notes.append("A_fleet は 429 以外の例外で失敗したため記録のみとし、繰り返していない。")

    for label, entry in results.items():
        if entry["status"] == "success":
            notes.append(
                f"{label}: 完走して測定できた (elapsed_s={entry['elapsed_s']}, "
                f"unknown={entry['unknown']}, incomplete={entry['incomplete']})。"
                "基準25.7秒との比較は最終報告で行う。")
        else:
            notes.append(
                f"{label}: 測定できなかった (status=failed, elapsed_s={entry['elapsed_s']}, "
                f"error={entry['error'][:120]})。この測定については基準25.7秒との速度比較はできない。")
    notes.append(
        "config は指示どおり {\"default_provider\": \"gemini\"} を使用した。"
        "config.example.json には stages の個別指定があるが、第3段/第5段の A_single が"
        "単一土台前提の記録であること、および本測り直しの指示がこの config を明示している"
        "ことを根拠に、ファイル側の stages 上書きは使っていない。")
    notes.append(
        "A_fleet の失敗について: これは nvidia ヘルパー側の内部試行 "
        "(providers.HelperProvider の attempts=3、土台側の既存仕様) を含む ProviderError であり、"
        "本測定側で A_fleet を繰り返したものではない。記録した error は例外文字列の先頭300字で、"
        "ヘルパーは失敗出力の末尾500字を例外文に含めるため、この範囲からは HTTP 状況コードは特定できない。"
        "なお 429 であれば HelperProvider が RateLimited として投げる仕様のため、429 ではない失敗として記録した。")
    notes.append("各測定は1回だけ実施し、429・例外のいずれでも自動再試行はしていない"
                 " (エンジン内部のカプセル引き再試行は既存仕様どおり)。")

    out = {
        "date": "2026-12-18",
        "timezone": "Asia/Tokyo (JST)",
        "baseline_stage3_A_s": 25.7,
        "baseline_source": "results/reasoning-stage3-measurement.json A_capsule_2steps",
        "question": QUESTION,
        "steps": STEPS,
        "config": CONFIG,
        "use_capsule": True,
        "capsule_provider": True,
        "fleet_stage_providers": fleet_stage_providers(),
        "A_single": results["A_single"],
        "A_fleet": results["A_fleet"],
        "notes": notes,
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print(f"wrote {OUT}", flush=True)
    print(json.dumps({"A_single_status": results["A_single"]["status"],
                      "A_single_elapsed_s": results["A_single"]["elapsed_s"],
                      "A_fleet_status": results["A_fleet"]["status"],
                      "A_fleet_elapsed_s": results["A_fleet"]["elapsed_s"]},
                     ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
