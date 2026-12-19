#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
実測: あかり単体／仮想大規模モデル vs 他社の同じ位（小型）モデル（2026-12-19）。

同じ質問群（bench/questions.json の9件）を全対象へ出し、答えの全文・
所要時間・参考スコア（期待キーワードの有無）・出典の有無を記録する。

対象:
  - single       : あかりの手元小モデル単体（Qwen2.5-1.5B、ローカル）
  - vlm_field    : 仮想大規模モデル（分野毎・v0.2.0）
  - ext_groq     : Groq / allam-2-7b（7B、他社・小型）
  - ext_cf       : Cloudflare Workers AI / @cf/meta/llama-3.2-3b-instruct（3B、他社・小型）
  - ext_openrouter: OpenRouter / liquid/lfm-3-1.7b:free（1.7B、他社・小型）

注意: 他社モデルは相手のサーバーで動くため、所要時間は手元モデルと
単純比較できない。比べの中心は答えの確かさに置く。

  python3 bench/bench_external.py
結果は results/bench-external-<日時>.json に残す。
"""
import importlib.util
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from virtual_large import VirtualLargeModel  # noqa: E402

MC_CONV = os.path.expanduser(
    "~/workspace/kuutaru-megacloud/kuutaru_megacloud/conversation.py")
CONNECTORS = os.path.expanduser("~/workspace/custom-connectors")
GROQ_HELPER = os.path.join(CONNECTORS, "custom.groq", "bin", "groq_api.py")
OR_HELPER = os.path.join(CONNECTORS, "custom.openrouter", "bin",
                         "openrouter_api.py")
CF_ACCT = "5c74d8ec6e4a269bced37b82fdf6ac8a"
CF_MODEL = "@cf/meta/llama-3.2-3b-instruct"


def load_single():
    spec = importlib.util.spec_from_file_location("bench_ext_mc_conv", MC_CONV)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.ConversationEngine(routes=["local"])


def score(text, item):
    if item.get("unknown_is_correct"):
        if text is None:
            return True
        t = text or ""
        return any(w in t for w in ("分からない", "分かりません",
                                    "知らない", "知りません"))
    if not text:
        return False
    return any(k in text for k in item["expect_any"])


def _helper_chat(helper, model, prompt, timeout=90):
    """コネクタのヘルパーCLIで chat し、本文を取り出す。"""
    proc = subprocess.run(
        [sys.executable, helper, "chat", model, prompt],
        capture_output=True, text=True, timeout=timeout)
    out = proc.stdout or ""
    try:
        data = json.loads(out)
        return data["choices"][0]["message"]["content"], None
    except Exception:
        err = (proc.stderr or out or "").strip().splitlines()
        tail = err[-1] if err else "応答を解釈できなかった"
        if "429" in tail or "429" in out:
            return None, "429（無料枠の上限／混雑）"
        return None, tail[:200]


_cf_mod = None


def cf_chat(prompt, timeout=90):
    global _cf_mod
    if _cf_mod is None:
        sys.path.insert(0, os.path.join(CONNECTORS, "custom.cloudflare", "bin"))
        import cf as mod
        _cf_mod = mod
    status, data = _cf_mod.call(
        "POST", "/accounts/%s/ai/run/%s" % (CF_ACCT, CF_MODEL),
        body={"messages": [{"role": "user", "content": prompt}],
              "max_tokens": 512})
    if status != 200:
        errs = data.get("errors") or [{}]
        return None, "HTTP %s: %s" % (status, str(errs[0].get("message"))[:160])
    result = data.get("result") or {}
    text = result.get("response")
    if not text:
        try:
            text = result["choices"][0]["message"]["content"]
        except Exception:
            return None, "応答の形が想定と違う"
    return str(text).strip(), None


def run_external(kind, q):
    t0 = time.time()
    err = None
    if kind == "ext_groq":
        text, err = _helper_chat(GROQ_HELPER, "allam-2-7b", q)
    elif kind == "ext_openrouter":
        text, err = _helper_chat(OR_HELPER, "liquid/lfm-3-1.7b:free", q)
    elif kind == "ext_cf":
        try:
            text, err = cf_chat(q)
        except Exception as e:
            text, err = None, str(e)[:200]
    else:
        raise ValueError(kind)
    return text, round(time.time() - t0, 2), err


TARGETS = [
    ("single", "あかり手元小モデル単体（Qwen2.5-1.5B・手元）"),
    ("vlm_field", "仮想大規模モデル（分野毎 v0.2.0）"),
    ("ext_groq", "Groq / allam-2-7b（7B）"),
    ("ext_cf", "Cloudflare / Meta Llama 3.2 3B Instruct"),
    ("ext_openrouter", "OpenRouter / Liquid LFM 1.7B（:free）"),
]


def main():
    with open(os.path.join(HERE, "questions.json"), encoding="utf-8") as f:
        questions = json.load(f)
    single = load_single()
    vlm = VirtualLargeModel(field_routing=True)

    rows = []
    for item in questions:
        q = item["q"]
        row = {"question": q, "note": item["note"],
               "expected_field": item.get("field"), "targets": {}}

        t0 = time.time()
        sres = single.chat([{"role": "user", "content": q}])
        s_text = sres.get("answer") if sres.get("ok") else None
        row["targets"]["single"] = {
            "answer": s_text, "elapsed_s": round(time.time() - t0, 2),
            "has_source": False, "error": None if s_text else "応答失敗",
            "score": score(s_text, item)}

        t0 = time.time()
        res = vlm.ask(q)
        row["targets"]["vlm_field"] = {
            "answer": res["answer"], "display_answer": res["display_answer"],
            "elapsed_s": round(time.time() - t0, 2),
            "has_source": bool(res["sources"]),
            "sources": [s.get("citation", "") for s in res["sources"]],
            "basis": res["basis"], "chosen_route": res["chosen_route"],
            "field": res.get("field"), "error": None,
            "score": (res["answer"] is None) if item.get("unknown_is_correct")
                     else score(res["answer"], item)}

        for kind in ("ext_groq", "ext_cf", "ext_openrouter"):
            text, elapsed, err = run_external(kind, q)
            row["targets"][kind] = {
                "answer": text, "elapsed_s": elapsed, "has_source": False,
                "error": err, "score": score(text, item)}
            if kind == "ext_groq":
                time.sleep(3)  # Groq無料枠（10回/分）に配慮

        rows.append(row)
        print("Q: %s" % q)
        for key, label in TARGETS:
            t = row["targets"][key]
            head = (t.get("display_answer") or t["answer"] or
                    "（失敗: %s）" % t["error"])
            print("  %-14s ○×=%s 出典=%s %.1f秒 %s"
                  % (key, t["score"], t["has_source"], t["elapsed_s"],
                     str(head)[:45].replace("\n", " ")))
        sys.stdout.flush()

    stamp = time.strftime("%Y%m%d-%H%M%S")
    out_json = os.path.join(ROOT, "results",
                            "bench-external-%s.json" % stamp)
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump({"targets": dict(TARGETS), "rows": rows},
                  f, ensure_ascii=False, indent=1)
    print("----")
    for key, label in TARGETS:
        ok = sum(1 for r in rows if r["targets"][key]["score"])
        tm = round(sum(r["targets"][key]["elapsed_s"] for r in rows), 1)
        print("%s: スコア %d/%d、合計 %.1f秒" % (label, ok, len(rows), tm))
    print("結果: %s" % out_json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
