# -*- coding: utf-8 -*-
"""GitHub Codespaces 用ランナー（再建造係の補助担当）。

無料枠を意識した言語キューの実行係:
  - GitHub Codespaces の無料枠は月120コア時間。2コアの機械なら
    月60時間（壁時計）まで。4コアなら月30時間になるので、機械の種類は
    2コアを選ぶ前提で計算している。
  - このフォルダの usage_state.json に当月の使用見込み（分）を記録し、
    残り時間の目安を表示する。枠を使い切る前に（予備30分を残して）
    止まれる形にしてある。
  - 言語は bundle/ の chunk_build_one.py（時間予算つき）で回す。
    予算切れ（終了コード75）の言語は、残り時間がある限り続きを回し、
    それでも終わらなければ次の実行に回す（buildstate から再開できる）。

使い方:
  python3 run_codespace.py                 # LANGS のキューを回す
  python3 run_codespace.py --budget-min 240  # 今回の実行予算を指定（分）
  python3 run_codespace.py --status        # 残り時間の目安だけ表示

終了コード（chunk_build_one.py）:
  0=成功 / 3=照合不一致 / 4=本体の照合不一致 / 2=失敗 / 75=予算切れ未完

注意: usage_state.json はこの Codespace 内の記録であり目安に過ぎない。
      実際の使用量は GitHub の Settings → Billing で確認する事。
      Codespace を消すと記録も消えるため、月をまたぐ運用では
      この機械側へ usage_state.json を持ち帰る事。
開始条件: frwiki の試行の照合が一致するまでは本格稼働しない（運用ルール）。
          frwiki はキューに入れない事。
"""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
BUNDLE = os.path.join(HERE, "bundle")
OUT = os.path.join(BUNDLE, "out")
STATE = os.path.join(HERE, "usage_state.json")

# ===== 設定 =====
LANGS = ["examplewiki"]  # ← 作る言語コードのキュー（例: "kowiki"）。frwiki は入れない
CORES = 2                # Codespace の機械のコア数（無料枠の計算に使う）
MONTHLY_CORE_HOURS = 120  # 無料枠（コア時間/月）
RESERVE_MIN = 30          # 枠を使い切る前に残す予備（分）
DEFAULT_BUDGET_MIN = 240  # 1回の実行の予算（分）の初期値
# ================

RC_MEANING = {0: "成功", 2: "取得・建造の失敗", 3: "照合不一致",
              4: "本体の照合不一致", 75: "予算切れ未完（再実行で続き）"}


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def monthly_wall_min():
    """今の機械の種類で、無料枠が壁時計何分に当たるか。"""
    return MONTHLY_CORE_HOURS * 60 // CORES


def load_state():
    month = time.strftime("%Y-%m")
    if os.path.exists(STATE):
        st = json.load(open(STATE))
        if st.get("month") == month:
            return st
    return {"month": month, "used_min": 0.0, "runs": []}


def save_state(st):
    tmp = STATE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.rename(tmp, STATE)


def remaining_min(st):
    return monthly_wall_min() - st["used_min"] - RESERVE_MIN


def show_status(st):
    wall = monthly_wall_min()
    log(f"当月（{st['month']}）の無料枠: {MONTHLY_CORE_HOURS} コア時間"
        f" = 壁時計 約{wall // 60}時間（{CORES}コア換算）")
    log(f"使用見込み: 約{st['used_min']:.0f}分 / 残り目安: "
        f"約{max(0, remaining_min(st)):.0f}分（予備{RESERVE_MIN}分を除く）")


def cleanup_lang(db):
    """その言語の材料を消してディスクを空ける。索引（bundle/out/）は残す。"""
    for suf in (".zdot", ".sougou.zdot", ".body.xz",
                ".body.xz.manifest.json", ".buildstate.json",
                ".titles.tmp", ".json"):
        p = os.path.join(BUNDLE, "langs", db + suf)
        if os.path.exists(p):
            os.remove(p)
    work = os.path.join(BUNDLE, "work")
    if os.path.isdir(work):
        for name in os.listdir(work):
            if name.startswith(db + "-") or name.startswith(db + "."):
                os.remove(os.path.join(work, name))


def main():
    st = load_state()
    if "--status" in sys.argv:
        show_status(st)
        return 0
    budget = DEFAULT_BUDGET_MIN
    if "--budget-min" in sys.argv:
        budget = float(sys.argv[sys.argv.index("--budget-min") + 1])

    show_status(st)
    remain_frame = remaining_min(st)
    if remain_frame <= 0:
        log("無料枠の残り目安が無いため止める（予備分のみ残っている）")
        return 0
    run_budget = min(budget, remain_frame)
    if run_budget < budget:
        log(f"今回の予算を枠の残りに合わせて {run_budget:.0f} 分に絞る")
    log(f"対象: {LANGS} / 今回の予算: {run_budget:.0f} 分")

    t0 = time.time()

    def left():
        return run_budget - (time.time() - t0) / 60

    results = {}
    for db in LANGS:
        rc = None
        # 予算切れ（75）の間は、残り時間がある限り続きを回す
        while left() > 5:
            per = max(15, int(left() - 5))
            log(f"===== {db}（予算 {per} 分） =====")
            rc = subprocess.call(
                [sys.executable, os.path.join(BUNDLE, "chunk_build_one.py"),
                 db, "--budget-min", str(per)], cwd=BUNDLE)
            log(f"{db}: 終了コード {rc}（{RC_MEANING.get(rc, '不明')}）")
            if rc != 75:
                break
            log(f"{db}: 未完。残り時間で続きを回す")
        results[db] = rc if rc is not None else "skipped-budget"
        if rc == 0:
            cleanup_lang(db)

    used = (time.time() - t0) / 60
    st["used_min"] += used
    st["runs"].append({"at": time.strftime("%Y-%m-%d %H:%M:%S"),
                       "minutes": round(used, 1), "results": results})
    save_state(st)
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "summary-codespaces.json"), "w") as f:
        json.dump({"resource": "codespaces", "results": results,
                   "minutes": round(used, 1),
                   "finished": time.strftime("%Y-%m-%d %H:%M:%S")},
                  f, ensure_ascii=False, indent=1)
    log("===== 集計 =====")
    for db, rc in results.items():
        log(f"  {db}: {rc}（{RC_MEANING.get(rc, rc if isinstance(rc, str) else '不明')}）")
    show_status(st)
    log(f"成果物: {OUT}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
