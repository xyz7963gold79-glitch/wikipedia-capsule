#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
スナップショット係（snapshot-tool）v0.2.0 の自動テスト。
テスト用の保存庫と台帳は test-run/ の中にだけ作る（正本とは混ぜない）。
要約係・復旧係の正本の台帳は、テストの前後で内容が変わっていない事も確かめる。

  python3 run_tests.py
"""

import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "snapshot.py")
SERVER = os.path.join(HERE, "snapshot_server.py")
SUMMARY_PY = "/home/hatch/workspace/summary-tool/summary.py"
RECOVERY_PY = "/home/hatch/workspace/recovery-tool/recovery.py"
REAL_SUMMARY = "/home/hatch/workspace/summary-tool/checkpoints.json"
REAL_RECOVERY = "/home/hatch/workspace/recovery-tool/jobs.json"
TEST_DIR = os.path.join(HERE, "test-run")
STORE = os.path.join(TEST_DIR, "store")
STORE2 = os.path.join(TEST_DIR, "store2")
CP_DIR = os.path.join(TEST_DIR, "cp")
CP_DATA = os.path.join(CP_DIR, "checkpoints.json")
CP_EXPORT = os.path.join(TEST_DIR, "cp-export", "checkpoints.json")
REC_DIR = os.path.join(TEST_DIR, "rec")
REC_DATA = os.path.join(REC_DIR, "jobs.json")
REC2_DATA = os.path.join(TEST_DIR, "rec2", "jobs.json")
ART_DIR = os.path.join(TEST_DIR, "art")

CHECKPOINT_KEYS = ["id", "date", "title", "purpose", "position",
                   "decisions", "pending", "next", "caution", "created"]
JOB_KEYS = ["id", "title", "purpose", "steps", "created", "status", "memo"]
STEP_KEYS = ["title", "state", "completed_date", "hold_reason", "resume_memo"]

results = []


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s ― %s" % ("PASS" if cond else "FAIL", name, evidence))


def run_cli(script, *args):
    proc = subprocess.run([sys.executable, script] + list(args),
                          capture_output=True, text=True)
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def snap(*args, store=STORE):
    return run_cli(SCRIPT, "--store", store, *args)


def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main():
    real_summary_before = file_hash(REAL_SUMMARY)
    real_recovery_before = file_hash(REAL_RECOVERY)
    if os.path.exists(TEST_DIR):
        shutil.rmtree(TEST_DIR)
    os.makedirs(TEST_DIR, exist_ok=True)

    # 1. 保存の正常系：番号 SN-0001 が付き、本体は gzip 圧縮で保存される
    rc, out, _ = snap("save", "--title", "長期タスクの試作", "--purpose", "中断しても再開できる事の確認",
                      "--position", "設計が終わり実装の途中", "--decisions", "保存形式はgzip圧縮JSON;台帳は要約係・復旧係と互換",
                      "--pending", "テストの作成", "--next", "テストを書く", "--caution", "個人データは書かない")
    gz_path = os.path.join(STORE, "files", "SN-0001.json.gz")
    magic = open(gz_path, "rb").read(2) if os.path.exists(gz_path) else b""
    check("保存とgzip形式", rc == 0 and "SN-0001" in out and magic == b"\x1f\x8b",
          out.splitlines()[0] if out else f"rc={rc}")

    # 2. 圧縮の効果：繰り返しの多い文面では、圧縮後の方が小さい
    entry = read_json(os.path.join(STORE, "snapshots.json"))["snapshots"][0]
    check("圧縮で小さくなる", entry["gz_bytes"] < entry["raw_bytes"],
          f"{entry['raw_bytes']} → {entry['gz_bytes']} バイト")

    # 3. 全セクションの往復（ライブラリ経由）：変数・変更履歴・API記録（構造付き）・手順
    sys.path.insert(0, HERE)
    import snapshot as snaplib
    store2 = snaplib.SnapshotStore(STORE2)
    spec = {
        "title": "往復テスト", "purpose": "全セクションの保存と復元の確認",
        "position": "手順2の途中", "decisions": ["方針Aを採用"], "pending": ["手順3"],
        "next": "手順2を終える", "caution": "",
        "steps": ["手順1", "手順2", "手順3"],
        "variables": {"phase": "build", "done_ratio": 0.4, "retry": 2},
        "code_history": [{"file": "app.py", "kind": "edit", "summary": "保存処理を追加",
                          "at": "2026-12-08T03:00:00", "sha256": ""}],
        "api_log": [{"name": "在庫照会", "method": "GET", "endpoint": "/items/1",
                     "status": 200, "structure": {"id": "int", "name": "str"},
                     "summary": "正常応答", "at": "2026-12-08T03:01:00"}],
    }
    sid = store2.save(spec)
    loaded = store2.load(sid)
    ok = (loaded["variables"] == spec["variables"]
          and loaded["code_history"][0]["summary"] == "保存処理を追加"
          and loaded["api_log"][0]["structure"] == {"id": "int", "name": "str"}
          and [s["title"] for s in loaded["job"]["steps"]] == ["手順1", "手順2", "手順3"]
          and loaded["context"]["decisions"] == ["方針Aを採用"])
    check("全セクションの往復", ok, f"{sid} の variables／code_history／api_log／steps／context が一致")

    # 4. 個人データの歯止め：メールアドレス入りの目的は登録できない
    rc, out, _ = snap("save", "--title", "悪い例", "--purpose", "連絡は test@example.com まで")
    n_entries = len(read_json(os.path.join(STORE, "snapshots.json"))["snapshots"])
    check("個人データの歯止め", rc == 1 and n_entries == 1,
          "メールアドレス入りの保存は止まり、台帳は1件のまま")

    # 5. 要約係からの取り込み：実物の summary.py で作った台帳と完全互換
    os.makedirs(CP_DIR, exist_ok=True)
    run_cli(SUMMARY_PY, "--data", CP_DATA, "save", "--title", "互換テスト",
            "--purpose", "要約係との往復の確認", "--position", "1件目を保存した所",
            "--decisions", "形式は既存に合わせる", "--pending", "往復の確認", "--next", "取り込む")
    run_cli(SUMMARY_PY, "--data", CP_DATA, "save", "--title", "互換テスト2件目",
            "--purpose", "最新の取り込みの確認", "--position", "2件目まで進んだ",
            "--decisions", "最新を使う", "--pending", "なし", "--next", "戻す")
    cp_ledger = read_json(CP_DATA)
    latest_cp = cp_ledger["checkpoints"][-1]
    rc, out, _ = snap("import-summary", "--file", CP_DATA)
    rc2, out2, _ = snap("show", "SN-0002")
    snap_ctx = json.loads(out2)["context"] if rc2 == 0 else {}
    check("要約係からの取り込み（完全互換）",
          rc == 0 and snap_ctx == latest_cp,
          f"取り込んだ context がチェックポイント {latest_cp['id']} と項目・値とも完全一致")

    # 6. 要約係への書き戻し：新しい番号で、項目は完全一致のまま戻る
    os.makedirs(os.path.dirname(CP_EXPORT), exist_ok=True)
    rc, out, _ = snap("load", "SN-0002", "--export-summary", CP_EXPORT)
    exported = read_json(CP_EXPORT)["checkpoints"]
    back = exported[-1] if exported else {}
    same = (list(back.keys()) == CHECKPOINT_KEYS and back.get("id") == "S-0001"
            and all(back.get(k) == latest_cp.get(k) for k in CHECKPOINT_KEYS if k != "id"))
    rc3, out3, _ = run_cli(SUMMARY_PY, "--data", CP_EXPORT, "show", "S-0001")
    check("要約係への書き戻し（完全互換）",
          rc == 0 and same and rc3 == 0 and "互換テスト2件目" in out3,
          "書き戻した台帳を実物の summary.py がそのまま読める")

    # 7. 復旧係からの取り込み：手順の状態がそのまま写る
    os.makedirs(REC_DIR, exist_ok=True)
    run_cli(RECOVERY_PY, "--data", REC_DATA, "new", "--title", "復旧互換テスト",
            "--purpose", "復旧係との往復の確認", "--steps", "準備,実装,点検")
    run_cli(RECOVERY_PY, "--data", REC_DATA, "done", "R-0001", "1")
    orig_job = read_json(REC_DATA)["jobs"][0]
    rc, out, _ = snap("import-recovery", "--file", REC_DATA, "--id", "R-0001")
    rc2, out2, _ = snap("show", "SN-0003")
    snap_job = json.loads(out2)["job"] if rc2 == 0 else {}
    check("復旧係からの取り込み（完全互換）",
          rc == 0 and snap_job == orig_job,
          "取り込んだ job が仕事 R-0001 と項目・値とも完全一致（手順1は完了のまま）")

    # 8. 中断→スナップショット→復元→再開の一巡（この道具の本題）
    #    会期A：5手順の長期タスク。手順1・2を終え、手順3の途中で止まる。
    rec_a = os.path.join(TEST_DIR, "long", "jobs.json")
    os.makedirs(os.path.dirname(rec_a), exist_ok=True)
    run_cli(RECOVERY_PY, "--data", rec_a, "new", "--title", "長期タスク（一巡テスト）",
            "--purpose", "中断と復元の往復を確かめる",
            "--steps", "調査,設計,実装,点検,公開")
    run_cli(RECOVERY_PY, "--data", rec_a, "done", "R-0001", "1")
    run_cli(RECOVERY_PY, "--data", rec_a, "done", "R-0001", "2")
    run_cli(RECOVERY_PY, "--data", rec_a, "start", "R-0001", "3", "--memo", "APIの応答待ちで停止")
    rc, out, _ = snap("save", "--from-job", f"{rec_a}:R-0001",
                      "--title", "長期タスク（一巡テスト）", "--purpose", "中断と復元の往復を確かめる",
                      "--position", "手順3の実装の途中", "--decisions", "設計は確定",
                      "--pending", "実装の残り;点検;公開", "--next", "手順3の続きから",
                      "--var", "phase=build", "--var", "done_ratio=0.4")
    #    会期B：別プロセスで読み戻し、止まった所が手順3である事を見る。
    rc, out, _ = snap("load", "SN-0004", "--json")
    pack = json.loads(out) if rc == 0 else {}
    job_pack = pack.get("job") or {}
    ns = job_pack.get("next_step") or {}
    check("中断→復元：止まった所の特定",
          rc == 0 and ns.get("no") == 3 and ns.get("title") == "実装"
          and job_pack.get("progress_percent") == 40
          and pack.get("variables", {}).get("done_ratio") == 0.4,
          f"復元した再開用の形：進み具合 {job_pack.get('progress_percent')}%／次は手順{ns.get('no')}「{ns.get('title')}」")
    #    書き戻して、実物の復旧係で残りの手順を終える。
    os.makedirs(os.path.dirname(REC2_DATA), exist_ok=True)
    rc, out, _ = snap("load", "SN-0004", "--export-recovery", REC2_DATA)
    for step_no in ("3", "4", "5"):
        run_cli(RECOVERY_PY, "--data", REC2_DATA, "done", "R-0001", step_no)
    final_job = read_json(REC2_DATA)["jobs"][0]
    check("復元→再開→完了の一巡",
          rc == 0 and final_job.get("status") == "完了"
          and all(s.get("state") == "完了" for s in final_job.get("steps", [])),
          "書き戻した仕事を復旧係で手順3から再開し、全手順を完了できた")

    # 9. 成果物の証明：保存時と一致すれば ok、書き換えれば不一致になる
    os.makedirs(ART_DIR, exist_ok=True)
    with open(os.path.join(ART_DIR, "a.txt"), "w", encoding="utf-8") as f:
        f.write("成果物A\n")
    with open(os.path.join(ART_DIR, "b.txt"), "w", encoding="utf-8") as f:
        f.write("成果物B\n")
    rc, out, _ = snap("save", "--title", "成果物テスト", "--purpose", "証明の確認",
                      "--position", "成果物を作った所", "--artifact", ART_DIR)
    rc, out, _ = snap("load", "SN-0005", "--json")
    av1 = (json.loads(out).get("artifacts_verify") or {}) if rc == 0 else {}
    with open(os.path.join(ART_DIR, "a.txt"), "a", encoding="utf-8") as f:
        f.write("書き換え\n")
    rc, out, _ = snap("load", "SN-0005", "--json")
    av2 = (json.loads(out).get("artifacts_verify") or {}) if rc == 0 else {}
    check("成果物の証明と照合", av1.get("ok") is True and av2.get("ok") is False,
          "保存直後は一致、成果物を書き換えた後は不一致として検出")

    # 10. 改ざんの検出：本体を書き換えると checksum で止まる
    path = os.path.join(STORE, "files", "SN-0001.json.gz")
    raw = gzip.decompress(open(path, "rb").read()).decode("utf-8")
    tampered = raw.replace("長期タスクの試作", "書き換えた題名")
    with open(path, "wb") as f:
        f.write(gzip.compress(tampered.encode("utf-8"), mtime=0))
    rc, out, _ = snap("verify", "SN-0001")
    rc2, out2, _ = snap("load", "SN-0001")
    check("改ざんの検出", rc == 1 and rc2 == 1 and "checksum" in (out + out2),
          "書き換えた本体は checksum 不一致で読み込みを止める")

    # 11. REST（認証なし＝明示許可した従来動作）：保存・一覧・取得・復元・404
    proc = subprocess.Popen([sys.executable, SERVER, "--store", STORE2, "--port", "0",
                             "--allow-no-auth"],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        port = None
        for line in proc.stdout:
            if line.startswith("PORT "):
                port = int(line.split()[1])
                break
        base = f"http://127.0.0.1:{port}"

        def http(method, path_, payload=None):
            data = json.dumps(payload).encode("utf-8") if payload is not None else None
            req = urllib.request.Request(base + path_, data=data, method=method,
                                         headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    return resp.status, json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read().decode("utf-8"))

        st, created = http("POST", "/snapshots",
                           {"title": "RESTテスト", "purpose": "RESTの往復確認",
                            "position": "手順1の途中", "next": "手順1を終える",
                            "context": {"id": "S-0099", "date": "2026-12-08", "title": "RESTテスト",
                                        "purpose": "RESTの往復確認", "position": "文脈も一緒に送る",
                                        "decisions": ["RESTで保存"], "pending": [], "next": "復元する",
                                        "caution": "", "created": "2026-12-08"},
                            "job": {"id": "R-0099", "title": "RESTテスト", "purpose": "RESTの往復確認",
                                    "steps": [{"title": "送信", "state": "完了", "completed_date": "2026-12-08",
                                               "hold_reason": "", "resume_memo": ""},
                                              {"title": "復元", "state": "未着手", "completed_date": "",
                                               "hold_reason": "", "resume_memo": ""}],
                                    "created": "2026-12-08", "status": "進行中", "memo": ""}})
        new_id = created.get("id", "")
        st2, listing = http("GET", "/snapshots")
        st3, got = http("GET", f"/snapshots/{new_id}")
        st4, pack_r = http("POST", f"/snapshots/{new_id}/restore")
        st5, _ = http("GET", "/snapshots/SN-9999")
        ok = (st == 201 and st2 == 200 and any(e.get("id") == new_id for e in listing.get("snapshots", []))
              and st3 == 200 and got.get("context", {}).get("position") == "文脈も一緒に送る"
              and st4 == 200 and (pack_r.get("job") or {}).get("next_step", {}).get("title") == "復元"
              and st5 == 404)
        check("RESTの往復", ok,
              f"POST 201／一覧／取得／復元（次は手順「復元」）／無い番号は404")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()

    # 12. REST認証：正しい鍵で通り、鍵なし・誤った鍵は拒否される
    import secrets
    test_token = secrets.token_hex(16)
    env_auth = dict(os.environ)
    env_auth["SNAPSHOT_API_TOKEN"] = test_token
    env_auth.pop("SNAPSHOT_ALLOW_NO_AUTH", None)
    env_auth.pop("SNAPSHOT_API_TOKEN_FILE", None)
    proc = subprocess.Popen([sys.executable, SERVER, "--store", STORE2, "--port", "0"],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, env=env_auth)
    try:
        port = None
        for line in proc.stdout:
            if line.startswith("PORT "):
                port = int(line.split()[1])
                break
        base = f"http://127.0.0.1:{port}"

        def http_auth(method, path_, payload=None, headers_extra=None):
            data = json.dumps(payload).encode("utf-8") if payload is not None else None
            headers = {"Content-Type": "application/json"}
            if headers_extra:
                headers.update(headers_extra)
            req = urllib.request.Request(base + path_, data=data, method=method,
                                         headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    return resp.status, json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read().decode("utf-8"))

        st_health, _ = http_auth("GET", "/health")
        st_none, _ = http_auth("GET", "/snapshots")
        st_wrong, _ = http_auth("GET", "/snapshots",
                                headers_extra={"X-Snapshot-Token": "wrong-token"})
        st_post_none, _ = http_auth("POST", "/snapshots",
                                    {"title": "認証なし保存", "purpose": "拒否されるはず",
                                     "position": "テスト中", "next": "確認する"})
        st_ok, listing = http_auth("GET", "/snapshots",
                                   headers_extra={"X-Snapshot-Token": test_token})
        st_bearer, created2 = http_auth("POST", "/snapshots",
                                        {"title": "認証つき保存", "purpose": "Bearerで通るはず",
                                         "position": "テスト中", "next": "確認する"},
                                        headers_extra={"Authorization": f"Bearer {test_token}"})
        ok = (st_health == 200 and st_none == 401 and st_wrong == 401
              and st_post_none == 401 and st_ok == 200
              and st_bearer == 201 and bool(created2.get("id")))
        check("REST認証（簡易トークン）", ok,
              "鍵なし・誤った鍵は401／正しい鍵は X-Snapshot-Token でも Bearer でも通過／healthは認証なしで200")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()

    # 13. 鍵が無く、認証なしの明示許可も無い場合は、サーバは起動を止める
    env_plain = dict(os.environ)
    env_plain.pop("SNAPSHOT_API_TOKEN", None)
    env_plain.pop("SNAPSHOT_ALLOW_NO_AUTH", None)
    env_plain.pop("SNAPSHOT_API_TOKEN_FILE", None)
    refused = subprocess.run([sys.executable, SERVER, "--store", STORE2, "--port", "0"],
                             capture_output=True, text=True, env=env_plain, timeout=15)
    check("鍵なしでは起動しない", refused.returncode == 2 and "起動を止めます" in refused.stderr,
          "鍵も明示許可も無い起動は、理由を表示して終了コード2で止まる")

    # 14. 正本の台帳は無事か（テストは test-run/ の中だけで行う約束）
    check("正本の台帳は不変",
          file_hash(REAL_SUMMARY) == real_summary_before
          and file_hash(REAL_RECOVERY) == real_recovery_before,
          "要約係・復旧係の正本 checkpoints.json／jobs.json は前後で同一")

    failed = [n for n, ok in results if not ok]
    print("")
    print("テスト結果：%d件中 %d件合格" % (len(results), len(results) - len(failed)))
    if failed:
        print("不合格：%s" % "／".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
