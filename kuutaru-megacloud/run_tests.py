# -*- coding: utf-8 -*-
"""
クウタル・メガクラウド テスト一式

実行: python3 run_tests.py
全て合格すると "ALL TESTS PASSED" と出し、終了コード 0 を返す。
"""
import hashlib
import http.server
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import threading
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

        # ---------- 8. ヘッダ破損でも verify_capsule が落ちない（回帰） ----------
        print("== 8. カプセルのヘッダ破損（既知の欠陥の修正確認） ==")
        blob = capsule_mod.build_capsule(b"\x02" * 16, [b"abcd" * 100])
        head_broken = bytearray(blob)
        head_broken[0] ^= 0xFF  # magic を壊す
        try:
            ok_h, cid_h, root_h, nb_h, bad_h = capsule_mod.verify_capsule(bytes(head_broken))
            check("ヘッダ破損で例外なく ok=False",
                  (not ok_h) and cid_h is None and bad_h == -1)
        except Exception as e:
            check("ヘッダ破損で例外なく ok=False", False, f"(raised {e!r})")
        try:
            ok_t, *_ = capsule_mod.verify_capsule(blob[:10])
            check("途中で切れたカプセルでも例外なく ok=False", not ok_t)
        except Exception as e:
            check("途中で切れたカプセルでも例外なく ok=False", False,
                  f"(raised {e!r})")

        print("== 8b. ヘッダ破損した複製からの取り出し切り替え ==")
        base5 = os.path.join(tmp, "headfallback")
        mc5 = MegaCloud(base5, n_nodes=4, replication=2)
        data5 = bytes(rng.randrange(256) for _ in range(50000))
        m5 = mc5.put("victim2", data5, source="test:head-fallback")
        entry5 = m5["capsules"][0]
        first5 = entry5["nodes"][0]
        p5 = os.path.join(base5, "nodes", first5, "capsules",
                          entry5["capsule_id"] + ".kcap")
        with open(p5, "r+b") as f:
            b0 = f.read(1)
            f.seek(0)
            f.write(bytes([b0[0] ^ 0xFF]))
        v5 = mc5.verify("victim2")
        rep5 = {r["node"]: r["result"] for r in v5["capsules"][0]["replicas"]}
        check("ヘッダ破損の複製を corrupt と判定", rep5[first5].startswith("corrupt"),
              f"({rep5})")
        back5, report5 = mc5.get("victim2")
        check("取り出しは健全な複製へ切り替えて成功", back5 == data5
              and report5["capsules"][0]["served_by"] != first5,
              f"(served_by={report5['capsules'][0]['served_by']})")

        # ---------- 9. 多連装メガモジュール（演算エンジン搭載） ----------
        print("== 9. 多連装メガモジュール（十諦論演算エンジンの搭載） ==")
        base6 = os.path.join(tmp, "compute")
        mc6 = MegaCloud(base6, n_nodes=4, replication=2)
        fleet = mc6.attach_compute(provider="fake", n_modules=3, timeout=60)
        try:
            r1 = fleet.compute("すべての存在の尊厳について教えてください")
            check("単一の演算が返る", r1["status"] == "ok"
                  and "最終の答えです" in (r1["answer"] or ""),
                  f"(module={r1['module_id']}@{r1['node_id']})")

            qs = [f"尊厳とは何ですか（その{i}）" for i in range(6)]
            batch = fleet.compute_many(qs)
            check("並行バッチ6件が全て成功", batch["ok"] == 6
                  and batch["failed"] == 0, f"(ok={batch['ok']}/6)")
            check("仕事が複数のモジュールへ振り分けられた",
                  len(batch["per_module"]) >= 2,
                  f"(per_module={batch['per_module']})")
            check("集約は入力順", [r["question"] for r in batch["results"]] == qs)

            # モジュール1基のプロセスを直接落とす → 仕事は完走する
            victim_mod = fleet.modules[1]
            if victim_mod._proc is not None:
                victim_mod._proc.kill()
                victim_mod._proc.wait(timeout=5)
            r2 = fleet.compute("事実とは何ですか")
            check("モジュールが死んでも演算は完走する", r2["status"] == "ok",
                  f"(served by {r2['module_id']})")
            fleet.restart_module(victim_mod.module_id)
            check("落としたモジュールを再起動できる", victim_mod.alive())

            # 意図的に1基止める → 残りでバッチが回り、止めた基は使われない
            fleet.stop_module("engine-00")
            st = {m["module_id"]: m["state"] for m in fleet.status()["modules"]}
            check("止めたモジュールは stopped と見える", st["engine-00"] == "stopped",
                  f"({st})")
            batch2 = fleet.compute_many(qs[:4])
            check("1基停止でもバッチは全て成功", batch2["ok"] == 4,
                  f"(per_module={batch2['per_module']})")
            check("止めたモジュールは使われない",
                  "engine-00" not in batch2["per_module"])

            # 結果をクラウド自身へ格納し、照合つきで取り出せる
            batch3 = fleet.compute_and_store(["尊厳とは何ですか", "事実とは何ですか"])
            stored_ok = all(s["stored"] for s in batch3["stored"])
            check("演算結果をクラウドへ格納できた", stored_ok,
                  f"({batch3['stored']})")
            name0 = batch3["stored"][0]["name"]
            back6, _rep6 = mc6.get(name0)
            got = json.loads(back6.decode("utf-8"))
            check("格納した結果が照合つきで取り出せる",
                  got["status"] == "ok" and "最終の答えです" in got["answer"])
        finally:
            fleet.close()

        # ---------- 10. S3互換ノード接続口・外部ノード・アクセスキー（v0.3.0） ----------
        print("== 10. S3互換ノード・外部ノード・アクセスキー認証 ==")
        from kuutaru_megacloud.store import S3Node

        s3_store = {}
        s3_auth_headers = []

        class FakeS3Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _key(self):
                # /bucket/<key> の <key> 部分
                return self.path.lstrip("/").split("/", 1)[1]

            def do_PUT(self):
                s3_auth_headers.append(self.headers.get("Authorization", ""))
                body = self.rfile.read(int(self.headers["Content-Length"]))
                s3_store[self._key()] = body
                self.send_response(200)
                self.end_headers()

            def do_GET(self):
                if self._key() in s3_store:
                    body = s3_store[self._key()]
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_response(404)
                    self.end_headers()

            def do_HEAD(self):
                self.send_response(200 if self._key() in s3_store else 404)
                self.end_headers()

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0),
                                                 FakeS3Handler)
        port = server.server_address[1]
        th = threading.Thread(target=server.serve_forever, daemon=True)
        th.start()
        try:
            node = S3Node("test-s3", "test-bucket", prefix="mc",
                          endpoint=f"http://127.0.0.1:{port}",
                          access_key_id="test-access-key-id",
                          secret_access_key="test-secret")
            blob = b"capsule-bytes-" + os.urandom(64)
            cid = "ab" * 32
            node.put(cid, blob)
            check("S3ノードへ put できる", s3_store.get(f"mc/capsules/{cid}.kcap") == blob)
            check("S3ノードから get で往復できる", node.get(cid) == blob)
            check("S3ノードの has が真を返す", node.has(cid) is True)
            check("無い物は get で None・has で偽",
                  node.get("cd" * 32) is None and node.has("cd" * 32) is False)
            auth = s3_auth_headers[0] if s3_auth_headers else ""
            check("SigV4 の署名ヘッダが付いている",
                  auth.startswith("AWS4-HMAC-SHA256")
                  and "Credential=test-access-key-id/" in auth,
                  f"({auth[:60]}...)")

            # 外部ノード（dir と s3）を含むクラウドで往復
            # （S3 の接続先と認証情報は環境変数で渡す＝仕組みどおり）
            os.environ["KUUTARU_S3_ENDPOINT"] = f"http://127.0.0.1:{port}"
            os.environ["KUUTARU_S3_ACCESS_KEY_ID"] = "test-access-key-id"
            os.environ["KUUTARU_S3_SECRET_ACCESS_KEY"] = "test-secret"
            base10 = os.path.join(tmp, "extnodes")
            ext_dir = os.path.join(tmp, "ext-dir")
            mc10 = MegaCloud(base10, n_nodes=1, replication=3,
                             node_specs=[f"dir:{ext_dir}",
                                         "s3://test-bucket/mc"])
            data10 = b"external nodes roundtrip " * 500
            mc10.put("ext-test", data10, source="test")
            back10, _rep10 = mc10.get("ext-test")
            check("外部ノード併用で put/get が往復する", back10 == data10)
            v10 = mc10.verify("ext-test")
            check("外部ノード併用で全複製が照合できる",
                  v10["all_replicas_ok"] is True)
        finally:
            for k in ("KUUTARU_S3_ENDPOINT", "KUUTARU_S3_ACCESS_KEY_ID",
                      "KUUTARU_S3_SECRET_ACCESS_KEY"):
                os.environ.pop(k, None)
            server.shutdown()

        # CLI のアクセスキー認証（keygen → 鍵なし拒否 → 正しい鍵で通過）
        base11 = os.path.join(tmp, "authcli")
        pkg_root = os.path.dirname(os.path.abspath(__file__))
        env11 = dict(os.environ)
        env11.pop("KUUTARU_MEGACLOUD_KEY", None)

        def run_cli(args, env=None):
            return subprocess.run(
                [sys.executable, "-m", "kuutaru_megacloud"] + args,
                capture_output=True, text=True, cwd=pkg_root,
                env=env or env11, timeout=60)

        r = run_cli(["--base", base11, "keygen"])
        key_path = os.path.join(base11, "access.key")
        check("keygen で鍵ファイルができる", r.returncode == 0
              and os.path.exists(key_path), f"(rc={r.returncode})")
        with open(key_path, encoding="utf-8") as f:
            key_value = f.read().strip()
        src11 = os.path.join(tmp, "auth-src.txt")
        with open(src11, "w", encoding="utf-8") as f:
            f.write("auth test payload")
        r = run_cli(["--base", base11, "put", "auth-obj", src11])
        check("鍵なしの put は拒否される（終了コード2）", r.returncode == 2,
              f"(rc={r.returncode})")
        r = run_cli(["--base", base11, "--key", "wrong-key",
                     "put", "auth-obj", src11])
        check("誤った鍵の put は拒否される", r.returncode == 2,
              f"(rc={r.returncode})")
        r = run_cli(["--base", base11, "--key", key_value,
                     "put", "auth-obj", src11])
        check("正しい鍵の put は通る", r.returncode == 0,
              f"(rc={r.returncode})")
        r = run_cli(["--base", base11, "list"])
        check("鍵なしの list は拒否される", r.returncode == 2,
              f"(rc={r.returncode})")

        # ---------- 11. 暗号化・仮キー認証・HTTP受け口（v0.4.0） ----------
        print("== 11. 暗号化（AES-256-GCM）・仮キー認証・HTTP受け口 ==")
        import urllib.error
        import urllib.request
        from kuutaru_megacloud import crypto as crypto_mod
        from kuutaru_megacloud.auth import KeyStore, PresentedKey
        from kuutaru_megacloud.server import make_server

        # --- 暗号化 ---
        base12 = os.path.join(tmp, "enc")
        enc_key = crypto_mod.generate_key()
        mc12 = MegaCloud(base12, n_nodes=4, replication=2,
                         encryption_key=enc_key)
        marker = b"KUUTARU-SECRET-MARKER-"
        data12 = marker + bytes(rng.randrange(256) for _ in range(150000))
        m12 = mc12.put("secret", data12, source="test:enc")
        check("暗号化つき格納でマニフェストに方式が記録される",
              m12.get("encryption", {}).get("algorithm") == "AES-256-GCM")
        leaked = False
        nodes_dir = os.path.join(base12, "nodes")
        for root, _dirs, files in os.walk(nodes_dir):
            for fn in files:
                with open(os.path.join(root, fn), "rb") as f:
                    if marker in f.read():
                        leaked = True
        check("置かれたカプセルに平文が含まれない", not leaked)
        back12, rep12 = mc12.get("secret")
        check("暗号化した物を復号して取り出せる（往復一致）",
              back12 == data12 and rep12["verified"])
        v12 = mc12.verify("secret")
        check("暗号化した物の照合（鍵なしでも完全性は照合できる）",
              v12["all_replicas_ok"] and v12["grand_total_ok"])
        cert12 = mc12.prove("secret")
        check("証明書に暗号化の方式が出る",
              cert12.get("encryption", {}).get("algorithm") == "AES-256-GCM")
        try:
            MegaCloud(base12, n_nodes=4, replication=2).get("secret")
            check("鍵なしの取り出しは拒否される", False)
        except MegaCloudError:
            check("鍵なしの取り出しは拒否される", True)
        try:
            MegaCloud(base12, n_nodes=4, replication=2,
                      encryption_key=crypto_mod.generate_key()).get("secret")
            check("違う鍵での取り出しは拒否される", False)
        except MegaCloudError:
            check("違う鍵での取り出しは拒否される", True)

        # --- 仮キー認証（ライブラリ） ---
        base13 = os.path.join(tmp, "vkey")
        store13 = KeyStore.for_base(base13)
        rec13, plain13 = store13.issue("試験ボット", ["put", "get"],
                                       expires_spec="+1h", max_calls=3)
        mc13 = MegaCloud(base13, n_nodes=4, replication=2,
                         authorizer=PresentedKey(store13, plain13))
        mc13.put("auth-obj", b"vkey-auth " * 100, source="test")
        back13, _ = mc13.get("auth-obj")
        check("仮キーで put/get ができる", back13 == b"vkey-auth " * 100)
        try:
            mc13.verify("auth-obj")
            check("範囲外の操作（verify）は拒否される", False)
        except MegaCloudError:
            check("範囲外の操作（verify）は拒否される", True)
        mc13.get("auth-obj")  # 3回目で上限に届く
        try:
            mc13.get("auth-obj")
            check("回数上限を超えると拒否される", False)
        except MegaCloudError:
            check("回数上限を超えると拒否される", True)
        rec13b, plain13b = store13.issue("期限切れ試験", ["get"],
                                         expires_spec="2000-01-01")
        ok13, code13 = store13.check(plain13b, "get")
        check("期限切れの仮キーは拒否される",
              (not ok13) and code13 == "key_expired", f"({code13})")
        rec13c, plain13c = store13.issue("無効化試験", ["get"])
        store13.revoke(rec13c["id"])
        ok13, code13 = store13.check(plain13c, "get")
        check("無効化した仮キーは次の照合から拒否される",
              (not ok13) and code13 == "key_revoked", f"({code13})")
        with open(store13.path, encoding="utf-8") as f:
            ledger_text = f.read()
        check("台帳に仮キーの平文が残っていない",
              plain13 not in ledger_text and plain13c not in ledger_text)

        # --- 仮キー認証（CLI） ---
        base14 = os.path.join(tmp, "vkeycli")
        r = run_cli(["--base", base14, "vkey-issue", "--holder", "CLI試験",
                     "--scopes", "put,get,list"])
        issued = None
        try:
            issued = json.loads(r.stdout)
        except Exception:
            pass
        check("CLI で仮キーを発行できる",
              r.returncode == 0 and issued and issued.get("key"),
              f"(rc={r.returncode})")
        plain14 = (issued or {}).get("key", "")
        src14 = os.path.join(tmp, "vkey-src.txt")
        with open(src14, "w", encoding="utf-8") as f:
            f.write("vkey cli payload")
        r = run_cli(["--base", base14, "put", "cli-obj", src14])
        check("台帳があると仮キーなしの put は拒否される（終了コード2）",
              r.returncode == 2, f"(rc={r.returncode})")
        r = run_cli(["--base", base14, "--vkey", plain14,
                     "put", "cli-obj", src14])
        check("仮キーを渡せば put が通る", r.returncode == 0,
              f"(rc={r.returncode})")
        r = run_cli(["--base", base14, "vkey-revoke",
                     "--id", (issued or {}).get("id", "")])
        check("CLI で仮キーを無効化できる", r.returncode == 0,
              f"(rc={r.returncode})")
        r = run_cli(["--base", base14, "--vkey", plain14, "list"])
        check("無効化した後は CLI の操作も拒否される",
              r.returncode == 2, f"(rc={r.returncode})")

        # --- 暗号化（CLI: enckeygen → put/get） ---
        base15 = os.path.join(tmp, "enccli")
        enc_file = os.path.join(tmp, "enc.key")
        r = run_cli(["--base", base15, "enckeygen", "--out", enc_file])
        check("enckeygen で鍵ファイルができる（値は表示されない）",
              r.returncode == 0 and os.path.exists(enc_file)
              and "aismk_" not in r.stdout
              and len(r.stdout) < 1000, f"(rc={r.returncode})")
        src15 = os.path.join(tmp, "enc-src.bin")
        data15 = b"cli-enc-" + bytes(rng.randrange(256) for _ in range(5000))
        with open(src15, "wb") as f:
            f.write(data15)
        r = run_cli(["--base", base15, "--enc-key-file", enc_file,
                     "put", "enc-obj", src15])
        check("鍵ファイルを指定した put が通る", r.returncode == 0,
              f"(rc={r.returncode})")
        out15 = os.path.join(tmp, "enc-out.bin")
        r = run_cli(["--base", base15, "--enc-key-file", enc_file,
                     "get", "enc-obj", out15])
        got15 = None
        if os.path.exists(out15):
            with open(out15, "rb") as f:
                got15 = f.read()
        check("鍵ファイルを指定した get で往復一致",
              r.returncode == 0 and got15 == data15, f"(rc={r.returncode})")
        r = run_cli(["--base", base15, "get", "enc-obj", out15])
        check("鍵なしの get は失敗する", r.returncode != 0,
              f"(rc={r.returncode})")

        # --- HTTP 受け口 ---
        base16 = os.path.join(tmp, "http")
        store16 = KeyStore.for_base(base16)
        rec16, plain16 = store16.issue(
            "HTTP試験", ["put", "get", "verify", "prove", "list"])
        mc16 = MegaCloud(base16, n_nodes=4, replication=2,
                         encryption_key=crypto_mod.generate_key())
        srv = make_server(mc16, host="127.0.0.1", port=0, key_store=store16)
        port16 = srv.server_address[1]
        th16 = threading.Thread(target=srv.serve_forever, daemon=True)
        th16.start()
        try:
            def http_req(method, path, data=None, key=None):
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port16}" + path, data=data,
                    method=method)
                if key:
                    req.add_header("X-Virtual-Key", key)
                try:
                    with urllib.request.urlopen(req, timeout=30) as resp:
                        return resp.status, resp.read(), resp.headers
                except urllib.error.HTTPError as e:
                    return e.code, e.read(), e.headers

            st, _b, _h = http_req("GET", "/health")
            check("HTTP: /health が返る", st == 200, f"({st})")
            st, _b, _h = http_req("PUT", "/v1/objects/h1",
                                  data=b"http-payload" * 100)
            check("HTTP: 仮キーなしの PUT は 401", st == 401, f"({st})")
            st, body, _h = http_req("PUT", "/v1/objects/h1?source=test",
                                    data=b"http-payload" * 100, key=plain16)
            res16 = {}
            try:
                res16 = json.loads(body).get("result", {})
            except Exception:
                pass
            check("HTTP: 仮キーで PUT ができ、暗号化されて格納される",
                  st == 200 and res16.get("encrypted") is True, f"({st})")
            st, body, hdrs = http_req("GET", "/v1/objects/h1", key=plain16)
            check("HTTP: GET で復号されたデータが往復する",
                  st == 200 and body == b"http-payload" * 100
                  and bool(hdrs.get("X-Kuutaru-Sha256")), f"({st})")
            st, body, _h = http_req("GET", "/v1/objects/h1/verify",
                                    key=plain16)
            v16 = {}
            try:
                v16 = json.loads(body).get("result", {})
            except Exception:
                pass
            check("HTTP: verify の結果が JSON で返る",
                  st == 200 and v16.get("all_replicas_ok") is True, f"({st})")
            st, body, _h = http_req("GET", "/v1/objects", key=plain16)
            names16 = []
            try:
                names16 = [o["name"] for o in json.loads(body)["objects"]]
            except Exception:
                pass
            check("HTTP: 一覧が返る", st == 200 and names16 == ["h1"],
                  f"({names16})")
            store16.revoke(rec16["id"])
            st, _b, _h = http_req("GET", "/v1/objects/h1", key=plain16)
            check("HTTP: 無効化した仮キーは次のリクエストから 403",
                  st == 403, f"({st})")
        finally:
            srv.shutdown()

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
