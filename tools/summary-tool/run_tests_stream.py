#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
要約係・ストリーム要約モジュール（自動インクリメンタル要約）v0.2.0 の自動テスト。
テスト用データは test-run/ の中だけに作る（正本の台帳とは混ぜない）。
正本の checkpoints.json は、テストの前後で内容が変わっていない事も確かめる。

  python3 run_tests_stream.py
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
STREAM_CLI = os.path.join(HERE, "stream_summary.py")
STREAM_SERVER = os.path.join(HERE, "stream_server.py")
SUMMARY_CLI = os.path.join(HERE, "summary.py")
SNAPSHOT_CLI = os.path.join(os.path.dirname(HERE), "snapshot-tool", "snapshot.py")
REAL_DATA = os.path.join(HERE, "checkpoints.json")
TEST_DIR = os.path.join(HERE, "test-run")
DATA = os.path.join(TEST_DIR, "streams-test.json")
CPS = os.path.join(TEST_DIR, "checkpoints-test.json")
SEED_CPS = os.path.join(TEST_DIR, "checkpoints-seed.json")

results = []


def run_cli(script, *args):
    proc = subprocess.run([sys.executable, script] + list(args),
                          capture_output=True, text=True)
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def run_stream(*args):
    return run_cli(STREAM_CLI, "--data", DATA, *args)


def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + "｜" + str(evidence))


def http(method, url, payload=None, token=None, header_style="x"):
    body = None
    headers = {"Content-Type": "application/json"}
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if token is not None:
        if header_style == "x":
            headers["X-Stream-Token"] = token
        else:
            headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8"))
        except Exception:
            return e.code, {}


def wait_port(proc, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        line = proc.stdout.readline()
        if line.startswith("PORT "):
            return int(line.split()[1])
        if proc.poll() is not None:
            return None
    return None


def main():
    os.makedirs(TEST_DIR, exist_ok=True)
    for p in (DATA, CPS, SEED_CPS):
        if os.path.exists(p):
            os.remove(p)
    real_hash_before = file_hash(REAL_DATA) if os.path.exists(REAL_DATA) else None

    # --- 1. 作成と台帳の形 ---
    rc, out, _ = run_stream("create", "--title", "長い作業の記録テスト",
                            "--purpose", "差分要約の検証")
    streams = load_json(DATA)["streams"] if os.path.exists(DATA) else []
    check("作成と台帳の形",
          rc == 0 and len(streams) == 1 and streams[0]["id"] == "ST-0001"
          and streams[0]["summary"]["decisions"] == []
          and "chunks" in streams[0],
          out.splitlines()[0] if out else "")

    # --- 2. 差分の追加：長い作業記録を5回に分けて渡す ---
    # 1回目
    rc1, out1, _ = run_stream("append", "ST-0001",
                              "--decisions", "方式はAに決定;材料は公式の物を使う",
                              "--pending", "下書きを作る;点検する;公開する",
                              "--position", "開始直後", "--next", "下書きを作る",
                              "--key", "chunk-001")
    # 2回目（一部は1回目と重複する内容を混ぜる）
    rc2, out2, _ = run_stream("append", "ST-0001",
                              "--decisions", "方式はAに決定;表紙は付けない",
                              "--done", "下書きを作る",
                              "--position", "下書きが終わった所",
                              "--next", "点検する", "--key", "chunk-002")
    st = load_json(DATA)["streams"][0]
    s = st["summary"]
    check("差分だけが追加される（重複は除外）",
          rc1 == 0 and rc2 == 0
          and s["decisions"] == ["方式はAに決定", "材料は公式の物を使う", "下書きを作る", "表紙は付けない"]
          and st["chunks"][1]["skipped_duplicates"] == 1,
          f"決まった事={s['decisions']}／2回目の重複除外={st['chunks'][1]['skipped_duplicates']}")
    check("完了の移動と状態の更新（全体の一貫性）",
          s["pending"] == ["点検する", "公開する"]
          and st["chunks"][1]["moved_done"] == 1
          and s["position"] == "下書きが終わった所" and s["next"] == "点検する",
          f"未完了={s['pending']}／現在地={s['position']}")

    # --- 3. 冪等性：同じ目印の再送 ---
    rc3, out3, _ = run_stream("append", "ST-0001",
                              "--decisions", "方式はAに決定;材料は公式の物を使う",
                              "--pending", "下書きを作る;点検する;公開する",
                              "--position", "開始直後", "--next", "下書きを作る",
                              "--key", "chunk-001")
    st = load_json(DATA)["streams"][0]
    check("同じ目印の再送は二重に追加しない",
          rc3 == 0 and "二重に追加しませんでした" in out3
          and len(st["chunks"]) == 2 and len(st["summary"]["decisions"]) == 4,
          out3)

    # --- 4. 中断後の再開：新しいプロセスから続きの差分を追加 ---
    # （run_stream 自体が毎回別プロセス。ここでは resume の読み戻しを確認）
    rc4, out4, _ = run_stream("append", "ST-0001",
                              "--done", "点検する",
                              "--notes", "点検で誤字を2件直した",
                              "--position", "点検が終わった所", "--next", "公開する",
                              "--key", "chunk-003")
    rc5, out5, _ = run_stream("resume", "ST-0001")
    st = load_json(DATA)["streams"][0]
    check("中断後に続きから差分を追加できる",
          rc4 == 0 and rc5 == 0
          and st["summary"]["pending"] == ["公開する"]
          and "点検する" in st["summary"]["decisions"]
          and "次の一手：公開する" in out5 and "点検で誤字を2件直した" in out5,
          f"未完了={st['summary']['pending']}")

    # --- 5. 自由文テキストの分類 ---
    text = "決：公開先は2か所に決めた\n未：公開後の確認\n完了：公開する\n注意：公開は午前に行う"
    rc6, out6, _ = run_stream("append", "ST-0001", "--text", text, "--key", "chunk-004")
    st = load_json(DATA)["streams"][0]
    s = st["summary"]
    check("自由文テキストの分類",
          rc6 == 0 and "公開先は2か所に決めた" in s["decisions"]
          and s["pending"] == ["公開後の確認"]
          and "公開する" in s["decisions"]
          and s["caution"] == "公開は午前に行う",
          f"未完了={s['pending']}／注意={s['caution']}")

    # --- 6. 個人データの歯止め ---
    before = file_hash(DATA)
    rc7, out7, err7 = run_stream("append", "ST-0001",
                                 "--decisions", "連絡先は test@example.com です",
                                 "--key", "chunk-bad")
    check("個人データらしい文字列は止める（台帳は不変）",
          rc7 == 1 and file_hash(DATA) == before
          and len(load_json(DATA)["streams"][0]["chunks"]) == 4,
          (out7 + err7).splitlines()[0] if (out7 + err7) else "")

    # --- 7. export → 実物の要約係で読み戻し ---
    rc8, out8, _ = run_stream("export", "ST-0001", "--checkpoints", CPS)
    rc9, out9, _ = run_cli(SUMMARY_CLI, "--data", CPS, "latest")
    cps = load_json(CPS)["checkpoints"]
    check("書き出しが要約係の台帳形式と完全互換",
          rc8 == 0 and len(cps) == 1
          and set(["id", "date", "title", "purpose", "position", "decisions",
                   "pending", "next", "caution", "created"]) <= set(cps[0].keys())
          and rc9 == 0 and "公開先は2か所に決めた" in out9,
          out8)

    # --- 8. export → 実物のスナップショット係 import-summary ---
    snap_dir = os.path.join(TEST_DIR, "snap-store-test")
    if os.path.exists(snap_dir):
        shutil.rmtree(snap_dir)
    rc10, out10, err10 = run_cli(SNAPSHOT_CLI, "--store", snap_dir,
                                 "import-summary", "--file", CPS)
    check("スナップショット係への取り込み（互換の連鎖）",
          rc10 == 0 and "SN-" in (out10 + err10),
          (out10 + err10).splitlines()[0] if (out10 + err10) else "")

    # --- 9. 既存チェックポイントからストリームを作成 ---
    rc11, out11, _ = run_cli(SUMMARY_CLI, "--data", SEED_CPS, "save",
                             "--title", "種になる作業", "--purpose", "互換の確認",
                             "--position", "途中まで進んだ所",
                             "--decisions", "種の決定1", "--pending", "種の未完了1",
                             "--next", "種の次の一手")
    rc12, out12, _ = run_cli(STREAM_CLI, "--data", DATA, "create",
                             "--title", "種から始めるストリーム", "--purpose", "互換の確認",
                             "--from-checkpoint", "S-0001", "--checkpoints", SEED_CPS)
    streams = load_json(DATA)["streams"]
    seeded = [x for x in streams if x.get("seeded_from") == "S-0001"]
    check("要約係のチェックポイントから開始できる",
          rc11 == 0 and rc12 == 0 and len(seeded) == 1
          and seeded[0]["summary"]["decisions"] == ["種の決定1"]
          and seeded[0]["summary"]["pending"] == ["種の未完了1"],
          out12.splitlines()[0] if out12 else "")

    # --- 10. REST の往復と認証 ---
    token = "test-token-stream-123"
    env = dict(os.environ)
    env["STREAM_API_TOKEN"] = token
    proc = subprocess.Popen(
        [sys.executable, STREAM_SERVER, "--data", DATA, "--checkpoints", CPS,
         "--port", "0"],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
    try:
        port = wait_port(proc)
        base = f"http://127.0.0.1:{port}"
        st_h, health = http("GET", base + "/health")
        st_401a, _ = http("GET", base + "/streams")
        st_401b, _ = http("GET", base + "/streams", token="wrong-token")
        st_list, listing = http("GET", base + "/streams", token=token)
        st_create, created = http("POST", base + "/streams",
                                  {"title": "API経由の作業", "purpose": "RESTの検証"},
                                  token=token, header_style="bearer")
        new_id = created.get("id", "")
        st_app, appended = http("POST", f"{base}/streams/{new_id}/chunks",
                                {"decisions": ["APIで決めた事"], "pending": ["APIの未完了"],
                                 "chunk_key": "api-001"}, token=token)
        st_app2, appended2 = http("POST", f"{base}/streams/{new_id}/chunks",
                                  {"decisions": ["APIで決めた事"], "pending": ["APIの未完了"],
                                   "chunk_key": "api-001"}, token=token)
        st_sum, summary_resp = http("GET", f"{base}/streams/{new_id}/summary", token=token)
        st_exp, exported = http("POST", f"{base}/streams/{new_id}/export", {}, token=token)
        ok_rest = (port is not None and st_h == 200 and health.get("auth") == "token"
                   and st_401a == 401 and st_401b == 401 and st_list == 200
                   and st_create == 201 and st_app == 200
                   and appended.get("added", {}).get("decisions") == 1
                   and appended2.get("duplicate_chunk") is True
                   and st_sum == 200
                   and summary_resp.get("checkpoint", {}).get("decisions") == ["APIで決めた事"]
                   and st_exp == 200 and exported.get("checkpoint_id", "").startswith("S-"))
        check("REST の往復と認証（通過／401／冪等／書き出し）", ok_rest,
              f"health={st_h} noauth={st_401a} wrong={st_401b} create={st_create} "
              f"append={st_app} dup={appended2.get('duplicate_chunk')} export={exported.get('checkpoint_id')}")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()

    # --- 11. 鍵なしでは起動しない ---
    env2 = dict(os.environ)
    env2.pop("STREAM_API_TOKEN", None)
    proc2 = subprocess.run([sys.executable, STREAM_SERVER, "--data", DATA, "--port", "0"],
                           capture_output=True, text=True, env=env2, timeout=20)
    check("鍵が無く認証なしの許可も無い場合は起動しない",
          proc2.returncode == 2 and "起動を止めます" in proc2.stderr,
          proc2.stderr.splitlines()[0] if proc2.stderr else "")

    # --- 12. 正本の台帳が不変である事 ---
    real_hash_after = file_hash(REAL_DATA) if os.path.exists(REAL_DATA) else None
    check("正本の checkpoints.json は不変",
          real_hash_before == real_hash_after,
          f"before={str(real_hash_before)[:12]} after={str(real_hash_after)[:12]}")

    passed = sum(1 for _, ok in results if ok)
    print(f"\n合計：{passed}/{len(results)} 件合格")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
