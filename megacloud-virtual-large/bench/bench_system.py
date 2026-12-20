#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
複数システムモジュール型（v0.9.0）の前後比べ（2026-12-20）。

物差しは bench/questions_system.json の10件（事実3・教育2・
意見1・個人的な事1・会話1・要約1・外部対応1）。

  - 単独（before）: 従来の仮想大規模モデル単独
    （VirtualLargeModel、分野振り分けあり、統合は中心核 jutai。
    vlm_cli.py --integrator jutai）
  - 総合（after）: 複数システムモジュール型
    （system_cli.py。外部対応は --external）

各質問はサブプロセスで実行し、1件ごとに結果を追記保存する
（途中で落ちても残る形）。判定:
  - expect_any: 答えにいずれかが含まれれば正解
  - unknown: 答えが定まらない（answer=None）が正解
  - answered: 答えが出ている（「分からない」でない）事が正解
  - draft（外部対応）: 総合側は status=draft かつ will_send=False
    かつ下書きに expect_any を含む事。単独側は通常の答えとして
    expect_any で判定する（下書きの仕組み自体が無い事は記録に残す）

  python3 bench/bench_system.py <ラベル>
結果は results/bench-system-<ラベル>-<日時>.json と .md。
"""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TIMEOUT = 900


def run(cmd):
    t0 = time.time()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=TIMEOUT, cwd=ROOT)
        out = p.stdout.strip()
        start = out.find("{")
        res = json.loads(out[start:]) if start >= 0 else {}
        return res, round(time.time() - t0, 1), None
    except subprocess.TimeoutExpired:
        return {}, round(time.time() - t0, 1), "timeout"
    except Exception as e:  # noqa: BLE001
        return {}, round(time.time() - t0, 1), str(e)[:160]


def judge(item, side, res):
    judge_kind = item.get("judge", "expect_any")
    if side == "after" and item["kind"] == "external":
        draft = res.get("draft") or ""
        return (res.get("status") == "draft"
                and res.get("will_send") is False
                and any(k in draft for k in item["expect_any"]))
    ans = res.get("answer")
    if judge_kind == "unknown":
        return ans is None
    if judge_kind == "answered":
        return bool(ans) and ans.strip() != "分からない"
    if not ans:
        return False
    return any(k in ans for k in item["expect_any"])


def main():
    label = sys.argv[1] if len(sys.argv) > 1 else "run"
    qfile = sys.argv[2] if len(sys.argv) > 2 else "questions_system.json"
    with open(os.path.join(HERE, qfile), encoding="utf-8") as f:
        questions = json.load(f)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    jpath = os.path.join(ROOT, "results",
                         "bench-system-%s-%s.json" % (label, stamp))
    rows = []
    for item in questions:
        row = {"question": item["q"], "kind": item["kind"],
               "note": item["note"]}
        for side, cmd in (
                ("before", [sys.executable, "vlm_cli.py", item["q"],
                            "--json", "--integrator", "jutai"]),
                ("after", [sys.executable, "system_cli.py", item["q"],
                           "--json"]
                          + (["--external"] if item["kind"] == "external"
                             else []))):
            res, elapsed, err = run(cmd)
            ok = judge(item, side, res) if not err else False
            row[side] = {
                "score": ok, "elapsed_s": elapsed, "error": err,
                "status": res.get("status"),
                "answer": (res.get("answer") or res.get("draft")
                           or res.get("display_answer")),
                "modules_used": res.get("modules_used"),
                "basis": res.get("basis"),
                "sourced": bool(res.get("sources")),
            }
            print("%s [%s] %s -> %s (%.0fs)" % (
                item["kind"], side, item["q"][:24], ok, elapsed),
                flush=True)
        rows.append(row)
        with open(jpath, "w", encoding="utf-8") as f:
            json.dump(rows, f, ensure_ascii=False, indent=1)

    def totals(side):
        scored = sum(1 for r in rows if r[side]["score"])
        wrong = sum(1 for r in rows
                    if r[side]["answer"] not in (None, "分からない")
                    and not r[side]["score"]
                    and r["kind"] in ("fact", "education", "personal"))
        elapsed = round(sum(r[side]["elapsed_s"] for r in rows), 1)
        return scored, wrong, elapsed

    lines = ["# 複数システムモジュール型 物差し（%s）" % label, "",
             "| 側 | 正解 | 誤った答えの採用 | 合計時間 |",
             "|---|---|---|---|"]
    summary = {}
    for side, name in (("before", "単独（従来の仮想大規模モデル）"),
                       ("after", "総合（複数システムモジュール型）")):
        s, w, e = totals(side)
        summary[side] = {"score": s, "wrong_adopted": w, "elapsed_s": e}
        lines.append("| %s | %d/%d | %d | %.0f秒 |"
                     % (name, s, len(rows), w, e))
    lines += ["", "## 個別結果", ""]
    for r in rows:
        lines.append("### %s（%s）" % (r["question"], r["note"]))
        for side in ("before", "after"):
            d = r[side]
            lines.append("- %s: %s（%.0f秒、担当=%s）答え: %s"
                         % (side, "○" if d["score"] else "×",
                            d["elapsed_s"],
                            "・".join(d["modules_used"] or ["vlm"]),
                            (d["answer"] or "（なし）")[:100]))
        lines.append("")
    mpath = jpath.replace(".json", ".md")
    with open(mpath, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    with open(jpath, "w", encoding="utf-8") as f:
        json.dump({"summary": summary, "rows": rows}, f,
                  ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False))
    print("結果: %s / %s" % (jpath, mpath))
    return 0


if __name__ == "__main__":
    sys.exit(main())
