# -*- coding: utf-8 -*-
"""Kaggle 無料枠での遠隔建造（再建造係の補助担当）。

世界百科事典アプリの題名索引を、言語ごとに作る Kaggle カーネル用スクリプト。
既存ひな形（~/workspace/world-capsule-app/ci/kaggle/kaggle_build.py）の改良版。

前提・上限（Kaggle の無料枠の目安。変わる事があるので実行前に公式で確認）:
  - セッション（1回の実行）の上限は約12時間。長引く言語は時間予算つき
    ランナー（chunk_build_one.py）が途中で区切り、次回に続きから建造する。
  - 同時に走らせられるカーネルは2本程度が目安。それ以上は順番待ちになる。
  - ディスクは言語ごとに材料を消して空ける（索引は out/ に残る）。

流れ:
  1. GitHub リポジトリの index-build-kit/ から建造キットを取り寄せる
  2. 下の LANGS の言語を1つずつ chunk_build_one.py で回す
     （取れなければ remote_build_one.py に切り替える）
  3. 言語ごとに材料（langs/ と work/ の中間ファイル）を消す
  4. 終了コードを集計し、out/summary-kaggle.json と画面に表示する

終了コード（chunk_build_one.py / remote_build_one.py 共通）:
  0=成功 / 3=照合不一致 / 4=本体の照合不一致 / 2=取得・建造の失敗 /
  75=予算切れで未完（chunk_build_one.py のみ。再実行で続きから建造）

使い方:
  1. 下の LANGS に、このカーネルで作る言語を書く（1回で1〜3言語が目安）
  2. カーネルの設定でインターネットを有効にする
  3. 実行する（CPUカーネル）
  4. 成果物は /kaggle/working/kit/out/ に残る。取り込み方は README 参照。

前提: リポジトリ xyz7963gold79-glitch/wikipedia-capsule の main に
      index-build-kit/ が置いてある事。
開始条件: frwiki の試行の照合が一致するまでは本格稼働しない（運用ルール）。
          このスクリプト自体は frwiki を対象に含めない事。
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request

# ===== ここを書き換える =====
LANGS = ["examplewiki"]  # ← 作る言語コードを書く（例: "kowiki"）。frwiki は入れない
# セッション上限（約12時間）より少し手前で止めるための全体予算（分）
SESSION_BUDGET_MIN = 660
# 1言語に渡す時間予算の上限（分）。chunk_build_one.py 用
PER_LANG_BUDGET_MIN = 300
# ===========================

RAW = ("https://raw.githubusercontent.com/xyz7963gold79-glitch/"
       "wikipedia-capsule/main/index-build-kit/")
KIT_FILES = ["zdot.py", "world_build.py", "build_index_remote.py",
             "remote_build_one.py", "remote_records.json"]
# 時間予算つきランナー（同じ場所に置いてあれば使う。無ければ通常版で回す）
CHUNK_FILE = "chunk_build_one.py"
WORK = "/kaggle/working/kit"
OUT = os.path.join(WORK, "out")

RC_MEANING = {0: "成功", 2: "取得・建造の失敗", 3: "照合不一致",
              4: "本体の照合不一致", 75: "予算切れ未完（再実行で続き）"}


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def fetch(name, required=True):
    url = RAW + name
    dest = os.path.join(WORK, name)
    log(f"取得 {url}")
    try:
        urllib.request.urlretrieve(url, dest)
        return True
    except Exception as ex:
        if required:
            raise
        log(f"取得できなかった（任意ファイル）: {name}: {ex}")
        return False


def cleanup_lang(db):
    """その言語の材料を消してディスクを空ける。索引（out/）は残す。"""
    for suf in (".zdot", ".sougou.zdot", ".body.xz",
                ".body.xz.manifest.json", ".buildstate.json",
                ".titles.tmp", ".json"):
        p = os.path.join(WORK, "langs", db + suf)
        if os.path.exists(p):
            os.remove(p)
    work = os.path.join(WORK, "work")
    if os.path.isdir(work):
        for name in os.listdir(work):
            if name.startswith(db + "-") or name.startswith(db + "."):
                os.remove(os.path.join(work, name))
    # 空き容量の目安を表示する
    try:
        free = shutil.disk_usage(WORK).free // (1024 ** 3)
        log(f"{db}: 材料を削除。空き約 {free} GB")
    except Exception:
        pass


def main():
    t0 = time.time()
    os.makedirs(WORK, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    subprocess.call([sys.executable, "-m", "pip", "install", "-q",
                     "zstandard"])
    for name in KIT_FILES:
        fetch(name)
    use_chunk = fetch(CHUNK_FILE, required=False)
    runner = CHUNK_FILE if use_chunk else "remote_build_one.py"
    log(f"ランナー: {runner} / 対象: {LANGS}")

    results = {}
    for db in LANGS:
        elapsed_min = (time.time() - t0) / 60
        remain = SESSION_BUDGET_MIN - elapsed_min
        if remain <= 10:
            log(f"セッション予算の残りが少ないため {db} 以降を止める"
                f"（経過 {elapsed_min:.0f} 分 / 予算 {SESSION_BUDGET_MIN} 分）")
            results[db] = "skipped-budget"
            continue
        log(f"===== {db} =====")
        cmd = [sys.executable, os.path.join(WORK, runner), db]
        if use_chunk:
            budget = max(30, int(min(PER_LANG_BUDGET_MIN, remain - 10)))
            cmd += ["--budget-min", str(budget)]
        rc = subprocess.call(cmd, cwd=WORK)
        results[db] = rc
        log(f"{db}: 終了コード {rc}（{RC_MEANING.get(rc, '不明')}）")
        cleanup_lang(db)

    summary = {"resource": "kaggle", "runner": runner,
               "results": results,
               "elapsed_min": round((time.time() - t0) / 60, 1),
               "finished": time.strftime("%Y-%m-%d %H:%M:%S")}
    with open(os.path.join(OUT, "summary-kaggle.json"), "w") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    log("===== 集計 =====")
    for db, rc in results.items():
        log(f"  {db}: {rc}（{RC_MEANING.get(rc, rc if isinstance(rc, str) else '不明')}）")
    log(f"成果物: {OUT}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
