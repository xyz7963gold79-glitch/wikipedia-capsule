# -*- coding: utf-8 -*-
"""端末側の管理・コントロール受け手（device_control.py）

軍師側の管理コンソール（端末管理係 device_console.py）が出した「指示」を、
device-control-api のキューから受け取り、端末上で実行して結果を返す
小さな受け手です。Termux / Python 標準ライブラリのみで動きます。

ブースター（booster_worker.py）と同じ作法です:
  claim（占有）→ 実行 → result（結果返却）。結果の POST に失敗した時は
  控えを control_outbox.jsonl に残し、次回の見回りで再送します。

置き場所はメガクラウド端末パッケージ（megacloud-device）の直下です。
同じフォルダの device_jobs.py / fleet_pass.py / jobs.jsonl / results.jsonl
を相手にします（ブースターのキューとは干渉しません）。

指示の種類（kind）:
  ping         … 状態スナップショットを返す（時刻・ノード名・fleet の
                 生死・仕事と結果の件数）。
  fleet_start  … 演算モジュール群（device_jobs.py --watch）を開始する。
  fleet_stop   … 演算モジュール群を止める。
  fleet_status … fleet の生死＋モジュール群の状態（fleet_pass.py --status）。
  compute      … 演算の仕事を1件。payload: {"question": "...",
                 "capsule": false, "goun": false, "job_id": "任意"}。
                 job_id を略すと cmd_id が仕事のIDになります。仕事は
                 jobs.jsonl に積まれ、device_jobs で処理されます。
                 fleet が見回り中なら結果の出現を待ち、止まっていれば
                 その場で device_jobs を1巡だけ回します。

使い方:
  BOOSTER_API_KEY=<鍵> python3 device_control.py \\
      --worker pixel8a --api-url https://device-control-api....workers.dev
      … 連続モード（--wait-sec 既定30秒ごとに見回り）。
  python3 device_control.py --worker pixel8a --api-url <URL> --once
      … 指示を1件だけ処理して終わる。

鍵の渡し方（booster_worker.py と同じ）:
  環境変数 BOOSTER_API_KEY → --api-key-file → 環境変数
  BOOSTER_API_KEY_FILE → このファイルの隣の booster_api_key.txt →
  ~/.booster_api_key。鍵そのものはパッケージ（zip）には絶対に入れません。

正直な線引き:
  この受け手は「端末が起きていて、このプログラムが動いている間」だけ
  指示を受けられます。端末の電源が切れている・Termux が完全に止まって
  いる場合は、軍師側から端末を起こす事は出来ません。指示はキューに
  残り、端末が次に起きた時に自動で拾われます。
"""
import argparse
import json
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request

PKG_ROOT = os.path.dirname(os.path.abspath(__file__))
JOBS_PATH = os.path.join(PKG_ROOT, "jobs.jsonl")
RESULTS_PATH = os.path.join(PKG_ROOT, "results.jsonl")
STATE_PATH = os.path.join(PKG_ROOT, "control_state.json")
OUTBOX_PATH = os.path.join(PKG_ROOT, "control_outbox.jsonl")
FLEET_LOG_PATH = os.path.join(PKG_ROOT, "fleet_out.log")

NODE_ID_BY_WORKER = {
    "pixel8a": "pixel8a",
    "tablet": "tcl-tablet",
    "a23": "galaxy-a23",
}


def log(worker, msg):
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] [{worker}] {msg}",
          flush=True)


# ---------------- 鍵とAPI通信（booster_worker.py と同じ作法） ----------------

def resolve_api_key(api_key_file=None):
    """API の鍵を解決する。鍵の値そのものはログに出さない。"""
    key = os.environ.get("BOOSTER_API_KEY", "").strip()
    if key:
        return key
    candidates = []
    if api_key_file:
        candidates.append(api_key_file)
    env_file = os.environ.get("BOOSTER_API_KEY_FILE", "").strip()
    if env_file:
        candidates.append(env_file)
    candidates.append(os.path.join(PKG_ROOT, "booster_api_key.txt"))
    candidates.append(os.path.expanduser("~/.booster_api_key"))
    for path in candidates:
        try:
            with open(path, encoding="utf-8") as f:
                key = f.read().strip()
            if key:
                return key
        except OSError:
            continue
    return None


def api_request(api_url, method, path, body, api_key, timeout=30):
    url = api_url.rstrip("/") + path
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json; charset=utf-8")
    req.add_header("X-Booster-Key", api_key)
    # Cloudflare が Python-urllib の既定 User-Agent を遮断する（1010）ため明示する
    req.add_header("User-Agent", "booster-worker/1.0")
    # 接続が途中で切れる事があるため、接続レベルの失敗だけ最大3回試す
    # （HTTPの応答が返った場合は試し直さない）。
    last_exc = None
    for _attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8")
            break
        except urllib.error.HTTPError:
            raise
        except Exception as e:
            last_exc = e
            time.sleep(2)
    else:
        raise last_exc
    if not raw.strip():
        return {}
    return json.loads(raw)


def api_post(api_url, path, body, api_key, timeout=30):
    return api_request(api_url, "POST", path, body, api_key, timeout)


def claim_command(api_url, api_key, worker):
    """POST /claim で自分の宛ての指示を1件受け取る。無ければ None。"""
    resp = api_post(api_url, "/claim", {"worker": worker}, api_key)
    if not isinstance(resp, dict):
        raise ValueError("claim の応答が JSON オブジェクトではありません")
    cmd = resp.get("command")
    if cmd is None:
        return None
    return cmd


# ---------------- 結果の控え（POST失敗時に失わないため） ----------------

def save_outbox(result):
    with open(OUTBOX_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(result, ensure_ascii=False) + "\n")


def flush_outbox(api_url, api_key, worker):
    """控えに残っている結果を再送する。送れた分は控えから消す。"""
    if not os.path.exists(OUTBOX_PATH):
        return 0
    kept = []
    sent = 0
    with open(OUTBOX_PATH, encoding="utf-8") as f:
        lines = [ln for ln in f if ln.strip()]
    for ln in lines:
        try:
            result = json.loads(ln)
        except ValueError:
            continue
        try:
            api_post(api_url, "/result", result, api_key)
            sent += 1
        except Exception:
            kept.append(ln if ln.endswith("\n") else ln + "\n")
    with open(OUTBOX_PATH, "w", encoding="utf-8") as f:
        f.writelines(kept)
    if sent:
        log(worker, f"控えの結果を {sent} 件再送しました")
    return sent


# ---------------- fleet（演算モジュール群）の管理 ----------------

def load_state():
    if os.path.exists(STATE_PATH):
        try:
            with open(STATE_PATH, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except (ValueError, OSError):
            pass
    return {"fleet": {"running": False, "pid": None, "started_at": None}}


def save_state(state):
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE_PATH)


_FLEET_PROC = None  # 自分が開始した fleet の Popen（ゾンビ化を避けて poll で見る）


def pid_alive(pid):
    if not pid:
        return False
    if _FLEET_PROC is not None and int(pid) == _FLEET_PROC.pid:
        return _FLEET_PROC.poll() is None
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError):
        return False


def fleet_env(node_id):
    env = dict(os.environ)
    env["FLEET_NODE_ID"] = node_id
    env.setdefault("FLEET_PROVIDER", "fake")
    env.setdefault("FLEET_MODULES", "2")
    return env


def fleet_state(node_id):
    """control_state.json とプロセスの生死を突き合わせた現在の状態。"""
    state = load_state()
    fl = state.get("fleet", {})
    alive = pid_alive(fl.get("pid"))
    if fl.get("running") and not alive:
        fl = {"running": False, "pid": None, "started_at": fl.get("started_at"),
              "stopped_reason": "process_not_found"}
        state["fleet"] = fl
        save_state(state)
    return {"running": bool(alive), "pid": fl.get("pid") if alive else None,
            "started_at": fl.get("started_at") if alive else None,
            "node_id": node_id}


def do_fleet_start(node_id):
    global _FLEET_PROC
    cur = fleet_state(node_id)
    if cur["running"]:
        return {"status": "ok", "fleet": cur, "note": "already_running"}
    env = fleet_env(node_id)
    logf = open(FLEET_LOG_PATH, "ab")
    proc = subprocess.Popen(
        [sys.executable, os.path.join(PKG_ROOT, "device_jobs.py"), "--watch"],
        cwd=PKG_ROOT, env=env, stdout=logf, stderr=subprocess.STDOUT,
        start_new_session=True)
    _FLEET_PROC = proc
    state = load_state()
    state["fleet"] = {"running": True, "pid": proc.pid,
                      "started_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    save_state(state)
    time.sleep(1)
    cur = fleet_state(node_id)
    if not cur["running"]:
        return {"status": "ng", "fleet": cur,
                "reason": "開始したプロセスが直後に終わりました（fleet_out.log を確認）"}
    return {"status": "ok", "fleet": cur, "note": "started"}


def do_fleet_stop(node_id):
    cur = fleet_state(node_id)
    if not cur["running"]:
        return {"status": "ok", "fleet": cur, "note": "not_running"}
    pid = int(cur["pid"])
    try:
        os.killpg(pid, signal.SIGTERM)
    except OSError:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    for _ in range(20):
        if not pid_alive(pid):
            break
        time.sleep(0.5)
    if pid_alive(pid):
        try:
            os.killpg(pid, signal.SIGKILL)
        except OSError:
            pass
    global _FLEET_PROC
    if _FLEET_PROC is not None and _FLEET_PROC.pid == pid:
        try:
            _FLEET_PROC.wait(timeout=5)
        except Exception:
            pass
        _FLEET_PROC = None
    state = load_state()
    state["fleet"] = {"running": False, "pid": None,
                      "started_at": cur.get("started_at"),
                      "stopped_reason": "fleet_stop_command"}
    save_state(state)
    return {"status": "ok", "fleet": fleet_state(node_id), "note": "stopped"}


def fleet_modules_status(node_id, timeout=180):
    """fleet_pass.py --status でモジュール群の状態を取る。"""
    env = fleet_env(node_id)
    proc = subprocess.run(
        [sys.executable, os.path.join(PKG_ROOT, "fleet_pass.py"), "--status"],
        cwd=PKG_ROOT, env=env, capture_output=True, text=True,
        timeout=timeout)
    out = (proc.stdout or "").strip()
    try:
        return json.loads(out.splitlines()[-1]) if out else {"status": "failed",
                                                             "reason": "出力なし"}
    except (ValueError, IndexError):
        return {"status": "failed",
                "reason": f"状態の読み取りに失敗: {(proc.stderr or '')[:200]}"}


# ---------------- 演算の仕事（device_jobs と jobs.jsonl） ----------------

def count_lines(path):
    if not os.path.exists(path):
        return 0
    n = 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                n += 1
    return n


def find_job_result(job_id):
    if not os.path.exists(RESULTS_PATH):
        return None
    found = None
    with open(RESULTS_PATH, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if rec.get("id") == job_id:
                found = rec
    return found


def job_queued(job_id):
    if not os.path.exists(JOBS_PATH):
        return False
    with open(JOBS_PATH, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                if json.loads(line).get("id") == job_id:
                    return True
            except ValueError:
                continue
    return False


def do_compute(cmd, node_id):
    payload = cmd.get("payload") or {}
    question = payload.get("question")
    if not question:
        return {"status": "ng", "reason": "payload.question がありません"}
    job_id = payload.get("job_id") or cmd["cmd_id"]
    existing = find_job_result(job_id)
    if existing is not None:
        return {"status": existing.get("status") or "ok", "job": existing,
                "note": "already_done"}
    if not job_queued(job_id):
        job = {"id": job_id, "question": question,
               "capsule": bool(payload.get("capsule")),
               "goun": bool(payload.get("goun"))}
        with open(JOBS_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(job, ensure_ascii=False) + "\n")
    if fleet_state(node_id)["running"]:
        # 見回り中の device_jobs が拾うのを待つ
        deadline = time.time() + 300
        while time.time() < deadline:
            rec = find_job_result(job_id)
            if rec is not None:
                return {"status": rec.get("status") or "ok", "job": rec,
                        "note": "via_watch"}
            time.sleep(3)
        return {"status": "ng", "job_id": job_id,
                "reason": "見回り中の処理が時間内に終わりませんでした"}
    env = fleet_env(node_id)
    subprocess.run([sys.executable, os.path.join(PKG_ROOT, "device_jobs.py")],
                   cwd=PKG_ROOT, env=env, capture_output=True, text=True,
                   timeout=900)
    rec = find_job_result(job_id)
    if rec is None:
        return {"status": "ng", "job_id": job_id,
                "reason": "結果が results.jsonl に見つかりません"}
    return {"status": rec.get("status") or "ok", "job": rec, "note": "ran_once"}


# ---------------- 指示の実行 ----------------

def execute(cmd, worker, node_id):
    kind = cmd.get("kind")
    if kind == "ping":
        cur = fleet_state(node_id)
        return {"status": "ok", "detail": {
            "worker": worker, "node_id": node_id,
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "python": sys.version.split()[0],
            "fleet_running": cur["running"], "fleet_pid": cur["pid"],
            "jobs_lines": count_lines(JOBS_PATH),
            "results_lines": count_lines(RESULTS_PATH)}}
    if kind == "fleet_start":
        r = do_fleet_start(node_id)
        return {"status": r["status"], "detail": r}
    if kind == "fleet_stop":
        r = do_fleet_stop(node_id)
        return {"status": r["status"], "detail": r}
    if kind == "fleet_status":
        cur = fleet_state(node_id)
        detail = {"fleet": cur}
        try:
            detail["modules"] = fleet_modules_status(node_id)
        except Exception as ex:
            detail["modules"] = {"status": "failed", "reason": str(ex)[:200]}
        return {"status": "ok", "detail": detail}
    if kind == "compute":
        r = do_compute(cmd, node_id)
        return {"status": r["status"], "detail": r}
    return {"status": "ng", "detail": {"reason": f"知らない kind: {kind}"}}


def run_once(api_url, api_key, worker, node_id):
    """指示を1件処理する。処理したら True、無ければ False。
    claim の通信失敗は例外として呼び出し側へ伝える。"""
    try:
        flush_outbox(api_url, api_key, worker)
    except Exception as ex:
        log(worker, f"控えの再送で例外（続けます）: {ex}")
    cmd = claim_command(api_url, api_key, worker)
    if cmd is None:
        return False
    cmd_id = cmd.get("cmd_id")
    log(worker, f"指示 {cmd_id}（{cmd.get('kind')}）を受けた")
    started = time.time()
    try:
        outcome = execute(cmd, worker, node_id)
        status = outcome["status"]
        detail = outcome["detail"]
    except Exception as ex:  # 失敗も結果として正直に返す
        status = "ng"
        detail = {"reason": f"実行中の例外: {ex}"}
    result = {"cmd_id": cmd_id, "worker": worker, "status": status,
              "detail": detail,
              "elapsed_sec": round(time.time() - started, 3),
              "finished_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    try:
        api_post(api_url, "/result", result, api_key)
        log(worker, f"指示 {cmd_id} → {status}（結果を API へ送信）")
    except Exception as ex:
        save_outbox(result)
        log(worker, f"指示 {cmd_id} → {status}（結果の POST に失敗、"
                    f"控えを control_outbox.jsonl へ）: {ex}")
    return True


def main():
    ap = argparse.ArgumentParser(description="端末側の管理・コントロール受け手")
    ap.add_argument("--worker", required=True,
                    help="ワーカー名＝端末名（pixel8a / tablet / a23）")
    ap.add_argument("--node-id", default=None,
                    help="演算モジュールのノード名（略すと端末名から決める）")
    ap.add_argument("--api-url", default=None,
                    help="device-control-api のURL（環境変数 DEVICE_CONTROL_URL でも可）")
    ap.add_argument("--api-key-file", default=None,
                    help="鍵ファイルの場所（鍵は環境変数 BOOSTER_API_KEY でも渡せる）")
    ap.add_argument("--once", action="store_true", help="指示を1件だけ処理して終わる")
    ap.add_argument("--wait-sec", type=int, default=30,
                    help="指示が無い時・通信失敗時の待ち時間（秒）")
    args = ap.parse_args()
    api_url = args.api_url or os.environ.get("DEVICE_CONTROL_URL") or None
    if not api_url:
        print("API のURLが必要です: --api-url か環境変数 DEVICE_CONTROL_URL で"
              "指定してください", file=sys.stderr)
        return 2
    api_key = resolve_api_key(args.api_key_file)
    if not api_key:
        print("API の鍵が必要です: 環境変数 BOOSTER_API_KEY、環境変数 "
              "BOOSTER_API_KEY_FILE、または --api-key-file で鍵ファイルを"
              "指定してください（鍵は zip に入れない）", file=sys.stderr)
        return 2
    node_id = args.node_id or NODE_ID_BY_WORKER.get(args.worker, args.worker)
    mode = "1件のみ" if args.once else f"連続（{args.wait_sec}秒ごとに見回り）"
    log(args.worker, f"開始（API: {api_url}／ノード: {node_id}／方式: {mode}）")
    try:
        while True:
            try:
                did = run_once(api_url, api_key, args.worker, node_id)
            except Exception as ex:  # 見回り自体は止めない
                log(args.worker, f"見回り中の例外（続けます）: {ex}")
                did = False
            if args.once:
                break
            if not did:
                time.sleep(args.wait_sec)
    except KeyboardInterrupt:
        log(args.worker, "止めます（Ctrl+C）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
