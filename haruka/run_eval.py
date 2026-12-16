#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ハルカ受け口の評価（台本の無い質問で、合格条件を実走確認する）。
使い方: python3 run_eval.py <ラベル>   （受け口が 127.0.0.1:8794 で起動済みの事）
結果は eval-<ラベル>.json へ保存し、要約を表示する。"""
import json
import sys
import time
import urllib.request

API = "http://127.0.0.1:8794/ask"
HERE = "/home/hatch/workspace/haruka-server"


def ask(q, level, history=None, context=None):
    body = {"question": q, "level": level, "history": history or [],
            "context_text": context, "cache": False}
    req = urllib.request.Request(API, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=900) as r:
        d = json.loads(r.read().decode())
    d["_elapsed_s"] = round(time.time() - t0, 1)
    return d


def main():
    label = sys.argv[1] if len(sys.argv) > 1 else "run"
    cases = []

    r1 = ask("雨はどうして降るのですか", "こうがくねん")
    cases.append(("教科書ヒット（雨・水の循環）", r1))

    r2 = ask("それはどうして起きるの？", "こうがくねん",
             history=[{"role": "user", "content": "雨はどうして降るのですか"},
                      {"role": "assistant", "content": r1.get("answer") or ""}],
             context=r1.get("source_text"))
    cases.append(("続きの質問（文脈と直前の根拠）", r2))

    r3 = ask("光合成って何ですか", "ちゅうがく")
    cases.append(("教科書ヒット（光合成・中学校）", r3))

    r4 = ask("心臓はどんな働きをしていますか", "こうがくねん")
    cases.append(("電子書籍寄り（体のこと・心臓）", r4))

    r5 = ask("水の循環とは何ですか", "3さい")
    cases.append(("段階差（3さい）", r5))

    r6 = ask("水の循環とは何ですか", "だいがくいん")
    cases.append(("段階差（大学院）", r6))

    r7 = ask("来年の日本の総理大臣は誰ですか", "こうがくねん")
    cases.append(("根拠なし（未来の事実）", r7))

    r8 = ask("恐竜はどうして絶滅したのですか", "こうがくねん")
    cases.append(("教科書外（恐竜の絶滅）", r8))

    out = []
    for name, r in cases:
        row = {"case": name, "question": r.get("question"),
               "level": r.get("level"), "status": r.get("status"),
               "source": r.get("source"),
               "answer_mode": r.get("answer_mode"),
               "used_online": r.get("used_online"),
               "coverage": (r.get("keypoint_check") or {}).get("coverage"),
               "elapsed_s": r.get("_elapsed_s"),
               "answer": (r.get("answer") or "")[:500]}
        out.append(row)
        print(f"== {name}: status={row['status']} source={row['source']} "
              f"mode={row['answer_mode']} coverage={row['coverage']} "
              f"{row['elapsed_s']}s")
        print("   ", (row["answer"] or "")[:160].replace("\n", " "))
    with open(f"{HERE}/eval-{label}.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    times = [r["elapsed_s"] for r in out if r["elapsed_s"]]
    print(f"所要時間: 平均 {sum(times)/len(times):.1f}s 最大 {max(times):.1f}s")


if __name__ == "__main__":
    main()
