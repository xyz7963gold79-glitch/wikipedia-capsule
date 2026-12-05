# -*- coding: utf-8 -*-
"""小さい言語（本体10MB未満・142件）を1件ずつ処理する端末用ランナー。

- 言語ごとに chunk_build_one.py を呼ぶ（取得→再建造→照合→索引の全工程）。
- 終わった言語（out/result-<db>.json が ok / nomatch / body-mismatch）は
  飛ばすので、途中で止めても再実行で続きから進む（再開可能）。
- chunk が 75（予算切れ未完）を返したら、その場で止める。再実行で続き。
- 熱と電池に配慮: 優先度を下げ（nice）、1言語ごとに休み、電池が少なく
  充電していない時は長めに待つ（termux-battery-status がある場合のみ）。
- 進み具合は progress.txt に残す。成果物は out/ に集まる。

使い方:
  python3 run_small.py [--lane 1 --lanes 3] [--limit N]
                       [--budget-min 90] [--pause-sec 20] [--only dbname]
終了コード: 0=担当分が全部終わった / 1=失敗が残った / 75=予算切れで中断
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
PROGRESS = os.path.join(HERE, "progress.txt")
TERMINAL = {"ok", "nomatch", "body-mismatch"}
RC_LABEL = {0: "ok", 3: "nomatch", 4: "body-mismatch", 2: "error", 75: "budget"}


def log(msg):
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}", flush=True)


def load_languages():
    path = os.path.join(HERE, "small_languages.json")
    data = json.load(open(path, encoding="utf-8"))
    return [x["db"] for x in data["languages"]]  # 小さい順


def result_status(db):
    p = os.path.join(OUT, f"result-{db}.json")
    if not os.path.exists(p):
        return None
    try:
        return json.load(open(p, encoding="utf-8")).get("status")
    except Exception:
        return None


def battery_low():
    """充電しておらず電池が20%以下なら True。判定できなければ False。"""
    exe = shutil.which("termux-battery-status")
    if not exe:
        return False
    try:
        out = subprocess.check_output([exe], timeout=15).decode()
        b = json.loads(out)
        pct = b.get("percentage")
        plugged = str(b.get("plugged", "")).upper()
        return pct is not None and pct <= 20 and plugged in ("", "UNPLUGGED")
    except Exception:
        return False


def write_progress(assigned, note=""):
    done = [d for d in assigned if result_status(d) in TERMINAL]
    ok = [d for d in assigned if result_status(d) == "ok"]
    lines = [
        f"updated: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"assigned: {len(assigned)}",
        f"finished: {len(done)}",
        f"ok: {len(ok)}",
        f"remaining: {len(assigned) - len(done)}",
        f"note: {note}",
        "finished_list: " + ",".join(done),
    ]
    with open(PROGRESS, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lane", type=int, default=1, help="自分の担当番号 (1始まり)")
    ap.add_argument("--lanes", type=int, default=1, help="端末の台数で分ける時の総数")
    ap.add_argument("--limit", type=int, default=0, help="今回処理する最大件数 (0=全部)")
    ap.add_argument("--budget-min", type=float, default=90,
                    help="1言語あたりの時間予算（分）")
    ap.add_argument("--pause-sec", type=int, default=20,
                    help="1言語ごとの休み（秒）")
    ap.add_argument("--only", default="", help="この言語だけ処理する")
    a = ap.parse_args()
    if a.lanes < 1 or not (1 <= a.lane <= a.lanes):
        ap.error("--lane は 1..--lanes の範囲で指定してください")

    langs = load_languages()
    if a.only:
        assigned = [d for d in langs if d == a.only]
        if not assigned:
            log(f"{a.only} は小さい言語の一覧にありません")
            return 2
    else:
        assigned = [d for i, d in enumerate(langs) if i % a.lanes == a.lane - 1]
    os.makedirs(OUT, exist_ok=True)
    todo = [d for d in assigned if result_status(d) not in TERMINAL]
    log(f"担当 {len(assigned)} 件 / 終了済み {len(assigned) - len(todo)} 件 / "
        f"残り {len(todo)} 件")
    write_progress(assigned, note="start")

    done_now = 0
    failed = 0
    for db in todo:
        if a.limit and done_now >= a.limit:
            log(f"--limit {a.limit} に達したので止めます（再実行で続き）")
            break
        while battery_low():
            log("電池が少なく充電していません。5分待ってから確認します")
            write_progress(assigned, note=f"waiting-battery before {db}")
            time.sleep(300)
        cmd = [sys.executable, os.path.join(HERE, "chunk_build_one.py"),
               db, "--budget-min", str(a.budget_min)]
        if shutil.which("nice"):
            cmd = ["nice", "-n", "10"] + cmd
        log(f"開始 {db}")
        rc = subprocess.call(cmd, cwd=HERE)
        label = RC_LABEL.get(rc, f"rc={rc}")
        log(f"終了 {db}: {label}")
        done_now += 1
        write_progress(assigned, note=f"last={db} result={label}")
        if rc == 75:
            log("予算切れで未完です。充電してから再実行すると続きから進みます")
            return 75
        if rc not in (0, 3, 4):
            failed += 1
        if db != todo[-1]:
            time.sleep(max(0, a.pause_sec))

    write_progress(assigned, note="run finished")
    remain = [d for d in assigned if result_status(d) not in TERMINAL]
    log(f"今回 {done_now} 件処理 / 担当の残り {len(remain)} 件 / 失敗 {failed} 件")
    return 1 if (failed or remain) else 0


if __name__ == "__main__":
    sys.exit(main())
