# -*- coding: utf-8 -*-
"""
多連装メガモジュールの実演

クウタル・メガクラウドのノード群へ十諦論演算エンジン（jutai_engine）を
3基搭載し、次を実際に動かして確認する。

  1. 複数の演算の仕事を流し、モジュール群へ振り分けられて並行に処理され、
     結果が集約されて返る事
  2. モジュール1基を止めた状態でも、仕事が残りのモジュールへ回って
     完走する事（縮退運転）
  3. 演算結果をメガクラウド自身へ格納し、証明が出せる事

土台は疑似モデル（fake）を使うため、ネットワークは使わない。
演算の中身（十層と三諦の処理）はエンジン本体の物で、エンジン側の
実地確認は jutai-large の results/ に別途記録がある。

実行: python3 demo_compute.py [--engine-home ~/workspace/jutai-large]
結果の記録は results/compute-fleet-demo-2026-12-07.json へ残す。
"""
import json
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from kuutaru_megacloud import MegaCloud

QUESTIONS = [
    "すべての存在の尊厳について教えてください",
    "尊厳とは何ですか",
    "事実とは何ですか",
    "すべての存在に尊厳があるとは、どういう事ですか",
    "空と仮と中とは何ですか",
    "点検はなぜ必要ですか",
]


def main():
    engine_home = os.path.expanduser("~/workspace/jutai-large")
    if "--engine-home" in sys.argv:
        engine_home = sys.argv[sys.argv.index("--engine-home") + 1]
    tmp = tempfile.mkdtemp(prefix="kuutaru-megacloud-demo-")
    record = {"demo": "kuutaru-megacloud-compute-fleet/1",
              "engine_home": engine_home,
              "provider": "fake（疑似モデル。ネットワーク不使用）"}
    try:
        mc = MegaCloud(os.path.join(tmp, "cloud"), n_nodes=4, replication=2)
        fleet = mc.attach_compute(provider="fake", n_modules=3,
                                  engine_home=engine_home, timeout=60)
        try:
            record["fleet_at_start"] = fleet.start()

            t0 = time.time()
            batch = fleet.compute_many(QUESTIONS)
            record["batch1"] = {
                "elapsed_sec": round(time.time() - t0, 2),
                "count": batch["count"], "ok": batch["ok"],
                "failed": batch["failed"],
                "per_module": batch["per_module"],
                "answers_head": [ (r["answer"] or "")[:40] for r in batch["results"] ],
                "modules_used": sorted({r["module_id"] for r in batch["results"]}),
            }
            print(f"バッチ1: {batch['ok']}/{batch['count']} 成功 "
                  f"振り分け={batch['per_module']} "
                  f"({record['batch1']['elapsed_sec']}s)")

            fleet.stop_module("engine-00")
            t0 = time.time()
            batch2 = fleet.compute_many(QUESTIONS[:4])
            record["batch2_module_stopped"] = {
                "stopped": "engine-00",
                "elapsed_sec": round(time.time() - t0, 2),
                "count": batch2["count"], "ok": batch2["ok"],
                "failed": batch2["failed"],
                "per_module": batch2["per_module"],
                "fleet_status": batch2["fleet_status"],
            }
            print(f"バッチ2（engine-00 停止中）: {batch2['ok']}/{batch2['count']} 成功 "
                  f"振り分け={batch2['per_module']}")

            batch3 = fleet.compute_and_store(QUESTIONS[:2])
            record["stored"] = batch3["stored"]
            cert = mc.prove(batch3["stored"][0]["name"])
            record["proof_of_stored_result"] = {
                "name": cert["name"], "source": cert["source"],
                "sha256": cert["sha256"],
                "all_replicas_ok": cert["verification"]["all_replicas_ok"],
            }
            print(f"格納: {batch3['stored']}")
            print(f"証明: {cert['name']} source={cert['source']} "
                  f"all_replicas_ok={cert['verification']['all_replicas_ok']}")
        finally:
            fleet.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    out = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "results", "compute-fleet-demo-2026-12-07.json")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=1)
    print("記録:", out)
    ok = (record["batch1"]["ok"] == record["batch1"]["count"]
          and record["batch2_module_stopped"]["ok"]
              == record["batch2_module_stopped"]["count"]
          and all(s["stored"] for s in record["stored"]))
    print("DEMO", "PASSED" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
