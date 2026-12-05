# -*- coding: utf-8 -*-
"""Lightning AI 無料Studio用 セッションランナー（世界百科事典アプリ 索引づくり）。

Lightning AI の無料Studioは 4時間ごとの再起動が必須のため、1セッションを
約3.5時間と見て、その中で言語キューを chunk_build_one.py の時間予算で
区切りながら回す。再起動で消えないよう、作業フォルダ（bundle/）の中に
状態ファイル（session_state.json）を残し、次セッションは続きから再開する。

前提:
  - このファイルと同じ階層に bundle/（建造キット一式＋chunk_build_one.py）
    があり、フォルダごと Studio の保存領域に置かれている事。
  - 言語キューは queue.txt（1行に1言語コード。# 始まりは注釈）。
    無ければ --queue で別のファイルを指定できる。
  - frwiki は本元の試行中のため対象外（キューにあっても飛ばす）。

使い方:
  python3 lightning_session.py [--queue queue.txt]
                               [--budget-min 200]   セッション全体の予算
                               [--chunk-min 30]     1回の区切りの予算

終了コード:
  0  = キューが全て片付いた（成功・失敗とも記録済み）
  75 = セッション予算が尽きた。状態は保存済みなので、
       次セッションで同じコマンドを打てば続きから再開する
"""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_WORKDIR = os.path.join(HERE, "bundle")
SKIP_DBS = {"frwiki"}  # 本元の試行中。照合が一致するまで遠隔では触らない
FINAL_RESERVE_MIN = 5  # セッション終了間際に新しい区切りを始めない余裕


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def load_queue(path):
    dbs = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s and not s.startswith("#"):
                dbs.append(s)
    return dbs


def load_state(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_state(path, state):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def main(argv):
    queue_path = os.path.join(HERE, "queue.txt")
    workdir = DEFAULT_WORKDIR
    budget_min = 200.0   # 4時間の再起動間隔に対し、約3.5時間を1セッションとする
    chunk_min = 30.0
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--queue":
            queue_path = argv[i + 1]; i += 2
        elif a == "--budget-min":
            budget_min = float(argv[i + 1]); i += 2
        elif a == "--chunk-min":
            chunk_min = float(argv[i + 1]); i += 2
        elif a == "--workdir":
            workdir = argv[i + 1]; i += 2
        else:
            print(f"不明な引数: {a}", flush=True)
            return 2

    if not os.path.isdir(workdir):
        print(f"作業フォルダが無い: {workdir}（bundle/ を置く事）", flush=True)
        return 2
    chunk = os.path.join(workdir, "chunk_build_one.py")
    if not os.path.exists(chunk):
        print(f"chunk_build_one.py が無い: {chunk}", flush=True)
        return 2
    if not os.path.exists(queue_path):
        print(f"キューが無い: {queue_path}（1行1言語で作る事）", flush=True)
        return 2

    # zdot.py が zstandard を使う。入っていなければ入れる（失敗しても続行し、
    # 建造側のエラーとして記録される）。
    try:
        import zstandard  # noqa: F401
    except ImportError:
        log("zstandard を入れます")
        subprocess.call([sys.executable, "-m", "pip", "install", "-q",
                         "zstandard"])

    dbs = load_queue(queue_path)
    state_path = os.path.join(workdir, "session_state.json")
    state = load_state(state_path)
    for db in dbs:
        state.setdefault(db, {"status": "pending", "attempts": 0,
                              "last_rc": None, "updated": None})

    t0 = time.time()
    budget_sec = budget_min * 60

    def left_min():
        return (budget_sec - (time.time() - t0)) / 60.0

    log(f"セッション開始: {len(dbs)}言語 / 予算 {budget_min:.0f}分 / "
        f"区切り {chunk_min:.0f}分")
    for db in dbs:
        if db in SKIP_DBS:
            log(f"{db}: 対象外（本元の試行中）のため飛ばす")
            continue
        while state[db]["status"] not in ("done", "failed"):
            remain = left_min()
            if remain < FINAL_RESERVE_MIN:
                save_state(state_path, state)
                log(f"セッション予算が尽きた（残り約{remain:.1f}分）。"
                    f"状態を保存した。次セッションで再開できる")
                return 75
            use = min(chunk_min, remain)
            log(f"{db}: 区切り開始（予算 {use:.0f}分 / セッション残り "
                f"{remain:.0f}分）")
            rc = subprocess.call(
                [sys.executable, chunk, db, "--budget-min", str(use)],
                cwd=workdir)
            state[db]["attempts"] += 1
            state[db]["last_rc"] = rc
            state[db]["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
            if rc == 0:
                state[db]["status"] = "done"
                log(f"{db}: 完了")
            elif rc == 75:
                state[db]["status"] = "in_progress"
                log(f"{db}: 未完（区切りの予算切れ）。"
                    f"buildstate から続きを建造する")
            elif rc in (2, 3, 4):
                state[db]["status"] = "failed"
                log(f"{db}: 失敗として記録（終了コード {rc}）。"
                    f"内訳は bundle/out/result-{db}.json を見る事")
            else:
                state[db]["status"] = "failed"
                log(f"{db}: 予期しない終了コード {rc}。失敗として記録")
            save_state(state_path, state)

    save_state(state_path, state)
    done = sum(1 for db in dbs if state[db]["status"] == "done")
    failed = sum(1 for db in dbs if state[db]["status"] == "failed")
    log(f"セッション終了: 完了 {done} / 失敗 {failed} / 全 {len(dbs)}言語。"
        f"成果物は bundle/out/ にある")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
