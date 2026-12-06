#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
統括係 v0.1.0 の自動テスト。
一時フォルダに偽の作業場を作って行い、正本の台帳は一切触りません。
  python3 run_tests.py
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "toukatsu.py")
results = []


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s - %s" % ("PASS" if cond else "FAIL", name, evidence))


def wj(root, rel, obj):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        if isinstance(obj, str):
            f.write(obj)
        else:
            json.dump(obj, f, ensure_ascii=False)
    return path


def ts(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def main():
    tmp = tempfile.mkdtemp(prefix="toukatsu-test-")
    tool_dir = os.path.join(tmp, "toukatsu-tool")
    os.makedirs(tool_dir)
    with open(SRC, encoding="utf-8") as f:
        code = f.read()
    with open(os.path.join(tool_dir, "toukatsu.py"), "w", encoding="utf-8") as f:
        f.write(code)
    script = os.path.join(tool_dir, "toukatsu.py")

    # 生きているダミープロセス（心拍の pid 用）
    sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    now = datetime.now()
    today = now.date().isoformat()

    # --- 偽の作業場 ---
    comp = os.path.join(tmp, "world-capsule-app", "computer")
    wj(tmp, "world-capsule-app/computer/pipeline_state.json",
       {"jawiki": {"stage": "collected"}, "enwiki": {"stage": "indexed"}})
    wj(tmp, "world-capsule-app/computer/rollout_status.json",
       {"pid": sleeper.pid, "cycle": 3, "phase": "work", "updated": ts(now)})
    wj(tmp, "world-capsule-app/computer/booster_status.json", {})
    wj(tmp, "ai-pc/manifest.json",
       {"components": [{"id": "a", "path": "ai-pc"}, {"id": "b", "path": "no-such-dir-xyz"}]})
    wj(tmp, "ai-lan/nodes.json", {"nodes": [{"id": "n1"}]})
    wj(tmp, "update-tool/versions.json", {"targets": [{"id": "t1"}]})
    wj(tmp, "progress-tool/jobs.json",
       {"jobs": [{"id": "J-1", "title": "遅れた仕事", "status": "進行中",
                  "due": (now - timedelta(days=1)).date().isoformat()}]})
    wj(tmp, "deadline-tool/deadlines.json",
       {"deadlines": [
           {"name": "過ぎた期限", "due": (now - timedelta(days=2)).date().isoformat(),
            "status": "有効", "warn_days": 7},
           {"name": "近い期限", "due": (now + timedelta(days=3)).date().isoformat(),
            "status": "有効", "warn_days": 7}]})
    wj(tmp, "booster-tool/booster.json", {"id": "booster-tool"})
    wj(tmp, "shogo-tool/shogo.json",
       {"targets": [{"name": "検証対象", "root": "/x",
                     "last_check": {"at": ts(now), "diffs": {"missing": 2, "extra": 0}}}]})
    # APIは到達不可のローカル番地にして、鍵はダミー
    keydir = os.path.join(tmp, "keyhome")
    os.makedirs(keydir)
    with open(os.path.join(keydir, "key.txt"), "w") as f:
        f.write("dummy-key-for-test")
    cfg = {
        "stale_minutes": 30,
        "booster_api": {"url": "http://127.0.0.1:1", "key_file": os.path.join(keydir, "key.txt"),
                        "timeout_seconds": 3},
    }
    wj(tmp, "toukatsu-tool/toukatsu.json", cfg)

    env = dict(os.environ)

    def run(*args):
        return subprocess.run([sys.executable, script] + list(args),
                              capture_output=True, text=True, env=env, timeout=60)

    # 1. status が動き、異常（期限超過・照合の食い違い）で終了コード2
    r = run("status")
    check("status 異常検出", r.returncode == 2 and "異常" in r.stdout,
          "rc=%d" % r.returncode)
    check("照合の食い違いが表に出る", "照合係" in r.stdout and "食い違いが 2 件" in r.stdout,
          r.stdout.strip().split("\n")[-6:])
    check("部品の実物なし検出", "実物が無い部品が 1 件" in r.stdout, "")
    check("期限超過の検出", "期限を過ぎた物が 1 件" in r.stdout, "")
    check("期限間近の検出", "期限の近い物が 1 件" in r.stdout, "")
    check("仕事の期限超過検出", "期限を過ぎた進行中の仕事が 1 件" in r.stdout, "")

    # 2. report の形
    r = run("report")
    check("report 見出し", "# 統括係 全体報告" in r.stdout and "## 全体状況" in r.stdout, "")

    # 3. watch が記録を残す
    r = run("watch")
    latest = os.path.join(tool_dir, "reports", "latest.json")
    ok = os.path.exists(latest)
    if ok:
        with open(latest, encoding="utf-8") as f:
            snap = json.load(f)
        ok = snap["exit_code"] == 2 and len(snap["findings"]) >= 4
    check("watch 記録", ok, str(r.stdout.strip()))

    # 4. 台帳が壊れたら異常として拾う（全体は止まらない）
    wj(tmp, "world-capsule-app/computer/pipeline_state.json", "{broken json")
    r = run("check")
    check("壊れた台帳の検出", r.returncode == 2 and "索引パイプライン" in r.stdout
          and "読めません" in r.stdout, "rc=%d" % r.returncode)

    # 5. 未完あり＋心拍の pid が死んでいたら異常
    wj(tmp, "world-capsule-app/computer/pipeline_state.json",
       {"jawiki": {"stage": "fetch"}})
    wj(tmp, "world-capsule-app/computer/rollout_status.json",
       {"pid": 99999999, "cycle": 1, "phase": "work", "updated": ts(now)})
    r = run("check")
    check("停止ワーカー（未完あり）の検出", "本体監督" in r.stdout and "止まっています" in r.stdout,
          r.stdout.strip()[:200])

    # 6. 未完なし＋停止は「情報」（異常にしない）
    wj(tmp, "world-capsule-app/computer/pipeline_state.json",
       {"jawiki": {"stage": "collected"}})
    r = run("check")
    seg = [ln for ln in r.stdout.split("\n") if "本体監督" in ln]
    check("停止でも未完なしなら情報", seg and seg[0].startswith("[情報]"), str(seg))

    # 7. op: local-1 は拒否
    r = run("op", "start-worker", "local-1")
    check("op local-1 拒否", r.returncode == 2 and "本体監督" in r.stdout, r.stdout.strip())

    # 8. op: ダミー監督の開始と停止（標準手順の入口）
    dummy_dir = os.path.join(tmp, "dummy-computer")
    os.makedirs(dummy_dir)
    with open(os.path.join(dummy_dir, "booster_supervisor.py"), "w") as f:
        f.write("import time, sys\ntime.sleep(60)\n")
    env2 = dict(env)
    env2["TOUKATSU_COMPUTER_DIR"] = dummy_dir

    def run2(*args):
        return subprocess.run([sys.executable, script] + list(args),
                              capture_output=True, text=True, env=env2, timeout=60)
    r = run2("op", "start-worker", "local-9")
    check("op ワーカー開始", r.returncode == 0 and "開始しました" in r.stdout, r.stdout.strip())
    r = run2("op", "start-worker", "local-9")
    check("op 二重開始の防止", "既に動いています" in r.stdout, r.stdout.strip())
    r = run2("op", "stop-worker", "local-9")
    check("op ワーカー停止", r.returncode == 0 and "停止しました" in r.stdout, r.stdout.strip())
    time.sleep(0.3)
    r = run2("op", "stop-worker", "local-9")
    check("op 停止済みは正常", "動いていません" in r.stdout, r.stdout.strip())

    sleeper.terminate()
    failed = [n for n, ok in results if not ok]
    print("---")
    print("全 %d 件中 %d 件合格" % (len(results), len(results) - len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
