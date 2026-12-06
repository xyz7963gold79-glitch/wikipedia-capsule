# -*- coding: utf-8 -*-
"""
クウタル・メガクラウド テスト一式

実行: python3 run_tests.py
全て合格すると "ALL TESTS PASSED" と出し、終了コード 0 を返す。
"""
import hashlib
import os
import random
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from kuutaru_megacloud import MegaCloud, MegaCloudError
from kuutaru_megacloud import capsule as capsule_mod

RESULTS = []

def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(f"  [{'OK' if cond else 'FAIL'}] {name} {detail}")

def corrupt_capsule_file(node_root, capsule_id_hex, offset_from_end=40):
    """カプセルファイルの payload 領域の1バイトを反転させる（改ざんの模擬）。"""
    p = os.path.join(node_root, "capsules", capsule_id_hex + ".kcap")
    with open(p, "r+b") as f:
        f.seek(-offset_from_end, os.SEEK_END)
        b = f.read(1)
        f.seek(-offset_from_end, os.SEEK_END)
        f.write(bytes([b[0] ^ 0xFF]))
    return p

def main():
    tmp = tempfile.mkdtemp(prefix="kuutaru-megacloud-test-")
    try:
        # ---------- 1. 小規模の往復 ----------
        print("== 1. 小規模の往復（テキスト／ランダム／空／1バイト） ==")
        base = os.path.join(tmp, "small")
        mc = MegaCloud(base, n_nodes=4, replication=2)
        rng = random.Random(1234)
        cases = {
            "text": "クウタル・メガクラウドの試験。".encode() * 500,
            "random": bytes(rng.randrange(256) for _ in range(100000)),
            "empty": b"",
            "one": b"\xAB",
        }
        all_ok = True
        for name, data in cases.items():
            mc.put(name, data, source=f"test:{name}")
            back, report = mc.get(name)
            all_ok &= (back == data) and report["verified"]
        check("往復一致（4種）", all_ok)

        objs = {o["name"] for o in mc.list_objects()}
        check("一覧に4件", objs == set(cases.keys()), f"({sorted(objs)})")

        # ---------- 2. 証明書 ----------
        print("== 2. 証明書 ==")
        cert = mc.prove("text")
        check("証明書の形", cert["certificate"] == "kuutaru-megacloud-proof/1"
              and cert["source"] == "test:text"
              and cert["verification"]["all_replicas_ok"]
              and cert["verification"]["grand_total_ok"],
              f"(capsules={cert['capsule_count']})")

        # ---------- 3. 改ざん検出と複製による復旧 ----------
        print("== 3. 改ざん検出（1複製を壊す → 取り出しは健全な複製で成功） ==")
        base2 = os.path.join(tmp, "tamper")
        mc2 = MegaCloud(base2, n_nodes=4, replication=2)
        data = bytes(rng.randrange(256) for _ in range(300000))
        m = mc2.put("victim", data, source="test:tamper")
        entry = m["capsules"][0]
        first_node = entry["nodes"][0]
        corrupt_capsule_file(os.path.join(base2, "nodes", first_node),
                             entry["capsule_id"])
        v = mc2.verify("victim")
        rep = {r["node"]: r["result"] for r in v["capsules"][0]["replicas"]}
        check("壊した複製を corrupt と判定", rep[first_node].startswith("corrupt"),
              f"({rep})")
        check("verify は all_replicas_ok=False", not v["all_replicas_ok"])
        back, report = mc2.get("victim")
        check("取り出しは健全な複製で成功し一致", back == data
              and report["capsules"][0]["served_by"] != first_node,
              f"(served_by={report['capsules'][0]['served_by']})")

        print("== 4. 全複製を壊す → 取り出しは失敗を正直に返す ==")
        for nid in entry["nodes"]:
            if nid != first_node:
                corrupt_capsule_file(os.path.join(base2, "nodes", nid),
                                     entry["capsule_id"])
        try:
            mc2.get("victim")
            check("全複製破損で例外", False)
        except MegaCloudError:
            check("全複製破損で例外", True)

        # ---------- 5. カプセル単体の照合 ----------
        print("== 5. カプセル形式の単体照合 ==")
        blob = capsule_mod.build_capsule(b"\x01" * 16, [b"abcd" * 100, b"efgh" * 50])
        ok, _, _, nb, bad = capsule_mod.verify_capsule(blob)
        check("正常なカプセル", ok and nb == 2 and bad is None)
        broken = bytearray(blob)
        broken[-40] ^= 0xFF
        ok2, _, _, _, bad2 = capsule_mod.verify_capsule(bytes(broken))
        check("壊れたカプセルを検出", not ok2 and bad2 is not None, f"(bad={bad2})")

        # ---------- 6. 大規模を模した試験 ----------
        print("== 6. 大規模を模した試験（64MiB、8ノード、複製3） ==")
        base3 = os.path.join(tmp, "large")
        mc3 = MegaCloud(base3, n_nodes=8, replication=3)
        size = 64 * 1024 * 1024
        # 決定的な疑似ランダム列（チャンク単位で作り、ハッシュで照合する）
        chunk = bytes(random.Random(99).randrange(256) for _ in range(1024 * 1024))
        big = chunk * 64
        assert len(big) == size
        t0 = time.time()
        m3 = mc3.put("big", big, source="test:large-64MiB")
        t_put = time.time() - t0
        t0 = time.time()
        back3, rep3 = mc3.get("big")
        t_get = time.time() - t0
        check("64MiB 往復一致", back3 == big,
              f"(capsules={len(m3['capsules'])}, put {t_put:.1f}s, get {t_get:.1f}s)")
        v3 = mc3.verify("big")
        check("64MiB 全複製照合 OK", v3["all_replicas_ok"] and v3["grand_total_ok"])
        stored = sum(c["stored_bytes"] for c in m3["capsules"]) * 3
        check("格納量の目安を記録", True,
              f"(複製込み格納量 約 {stored/1024/1024:.1f} MiB / 元 {size/1024/1024:.0f} MiB)")

        # ---------- 7. 多数の小さなファイル ----------
        print("== 7. 多数の小さなファイル（200件） ==")
        base4 = os.path.join(tmp, "many")
        mc4 = MegaCloud(base4, n_nodes=4, replication=2)
        ok_all = True
        for i in range(200):
            d = f"file-{i}-".encode() * (i % 37 + 1)
            mc4.put(f"obj-{i:03d}", d, source="test:many")
            back4, _ = mc4.get(f"obj-{i:03d}")
            ok_all &= (back4 == d)
        check("200件すべて往復一致", ok_all and len(mc4.list_objects()) == 200)

        print()
        failed = [r for r in RESULTS if not r[1]]
        print(f"{len(RESULTS) - len(failed)}/{len(RESULTS)} passed")
        if failed:
            print("FAILED:", [f[0] for f in failed])
            return 1
        print("ALL TESTS PASSED")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

if __name__ == "__main__":
    sys.exit(main())
