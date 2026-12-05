# -*- coding: utf-8 -*-
"""計算機ソフトウェア司令塔：世界百科事典アプリ索引づくりの分散計算。

代表の指示「計算機ソフトウェアを極大に作成する」「分業体制にして下さい」
に基づく司令塔。言語ごとの仕事を5つの係に分け、借りられる計算資源へ
配って回す。係の間は状態ファイル（pipeline_state.json）と作業場
（yard/<db>/）のファイルで受け渡し、どこかが止まっても全体は止まらない。

係（段階）:
  取得係   fetch    元のデータ（Wikimediaダンプ）を取る
  再建造係 rebuild  対応表（ZDOT）を作り直す。一番重い段階
  照合係   verify   記録してある証明（SHA-256／Merkle／記事数／本文）と照合
  索引係   index    題名索引（sqlite＋区切り表）を作る
  回収係   collect  照合を通った索引だけをアプリの data/ へ入れる

共通の決め:
  - 照合が一致しない言語は、その言語だけ止めて記録する（failed-nomatch）
  - カード登録が要る計算資源は使わない
  - 本格稼働は frwiki の照合が一致してから（ゲート）。
    ただし点検（test：小さい言語1件を通す）はゲートの外で認める

使い方:
  python3 computer.py init                 仕事の一覧を作る（冪等）
  python3 computer.py status               全体の進み具合と接続状態
  python3 computer.py plan                 配分の計画を表示し plan.json へ
  python3 computer.py work fetch   --worker local-1 [--limit N] [--only db]
  python3 computer.py work rebuild --worker gha-1 [--budget-min N]
  python3 computer.py work verify  --worker local-1
  python3 computer.py work index   --worker local-1
  python3 computer.py collect              索引係まで終わった物を data/ へ
  python3 computer.py test <db>            点検：1言語を全係通しで回す
  python3 computer.py dispatch-github      Actions 実行用の言語バッチを作る

前提: env -u PYTHONNOUSERSITE
      PYTHONPATH=/home/hatch/.local/lib/python3.12/site-packages
"""
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)                       # world-capsule-app/
KIT = os.path.join(APP, "remote-kit")
COMMON = os.path.join(HERE, "common")
YARD = os.path.join(HERE, "yard")
STATE_PATH = os.path.join(HERE, "pipeline_state.json")
PLAN_PATH = os.path.join(HERE, "plan.json")
CONNECTORS = os.path.join(HERE, "connectors")
WB = os.path.expanduser("~/workspace/z-wikipedia/world-build")
LANGS_WB = os.path.join(WB, "langs")
PROOFS = json.load(open(os.path.join(APP, "proof_records.json")))
RECORDS = json.load(open(os.path.join(KIT, "remote_records.json")))
UA = "CapsuleComputerBuilder/1.0 (personal research project; okazaki-yukio)"
CANDIDATE_DATES = ["20261101", "20261120", "20261020", "20261201"]
DONE_DBS = {"jawiki", "enwiki", "dewiki", "cebwiki"}
GATE_DB = "frwiki"
HARD_RESERVE = 15 * 1024 ** 3
DEVICE_BODY_MAX = 10 * 1024 * 1024      # 端末担当の上限（本文10MB未満）
ACTIONS_TOP_N = 50                      # 重い言語のうち Actions 担当の数
CLAIM_TTL = {"fetch": 3600, "rebuild": 8 * 3600, "verify": 3600,
             "index": 2 * 3600}
STAGES = ["fetch", "rebuild", "verify", "index"]
NEXT = {"queued": "fetch", "fetched": "rebuild", "rebuilt": "verify",
        "verified": "index", "indexed": "collect"}

sys.path.insert(0, os.path.expanduser("~/workspace/z-wikipedia/zdot"))
sys.path.insert(0, APP)
from zdot import ZDot, merkle  # noqa: E402
import parallel_driver  # noqa: E402  （ゲート判定を共有する）


def log(msg):
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}", flush=True)


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


# ---------------- 状態 ----------------

def load_state():
    if os.path.exists(STATE_PATH):
        return json.load(open(STATE_PATH))
    return {}


def save_state(st):
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.rename(tmp, STATE_PATH)


def set_entry(st, db, **kw):
    e = st.setdefault(db, {"stage": "queued", "history": []})
    e.update(kw)
    e["updated"] = now()
    return e


def push_history(st, db, stage, worker, result):
    e = st.setdefault(db, {"stage": "queued", "history": []})
    e.setdefault("history", []).append(
        {"stage": stage, "worker": worker, "result": result, "at": now()})


def init_state():
    st = load_state()
    n = 0
    for db in RECORDS:
        if db in DONE_DBS or db == GATE_DB:
            continue
        if db not in st:
            st[db] = {"stage": "queued", "history": [], "updated": now()}
            n += 1
    save_state(st)
    log(f"仕事の一覧を用意: 新規 {n} 件 / 全 {len(st)} 件")
    return st


# ---------------- 作業場 ----------------

KIT_FILES = ["zdot.py", "world_build.py", "build_index_remote.py",
             "remote_build_one.py", "remote_records.json"]


def workdir(db):
    wd = os.path.join(YARD, db)
    for sub in ("work", "langs", "out"):
        os.makedirs(os.path.join(wd, sub), exist_ok=True)
    for name in KIT_FILES:
        src = os.path.join(KIT, name)
        dst = os.path.join(wd, name)
        if not os.path.exists(dst):
            shutil.copyfile(src, dst)
    chunk = os.path.join(COMMON, "chunk_build_one.py")
    if os.path.exists(chunk) and not os.path.exists(
            os.path.join(wd, "chunk_build_one.py")):
        shutil.copyfile(chunk, os.path.join(wd, "chunk_build_one.py"))
    return wd


def pyenv():
    env = dict(os.environ)
    env.pop("PYTHONNOUSERSITE", None)
    env["PYTHONPATH"] = "/home/hatch/.local/lib/python3.12/site-packages"
    return env


def free_bytes():
    v = os.statvfs(HERE)
    return v.f_bavail * v.f_frsize


# ---------------- 取得係 ----------------

def head_size(url):
    req = urllib.request.Request(url, method="HEAD",
                                 headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            cl = r.headers.get("Content-Length")
            return int(cl) if cl else None
    except Exception:
        return None


def stage_fetch(db, worker):
    wd = workdir(db)
    rec = RECORDS[db]
    want = rec.get("dump_bytes")
    scored = []
    for d in dict.fromkeys(CANDIDATE_DATES):
        url = (f"https://dumps.wikimedia.org/{db}/{d}/"
               f"{db}-{d}-pages-articles.xml.bz2")
        sz = head_size(url)
        scored.append((0 if (sz is not None and sz == want) else 1, d, url))
    scored.sort()
    for _, date, url in scored:
        dump = os.path.join(wd, "work", f"{db}-{date}.xml.bz2")
        if os.path.exists(dump) and want and \
                os.path.getsize(dump) == want:
            return "fetched", {"dump_date": date, "dump": dump}
        if free_bytes() - HARD_RESERVE < (want or 0):
            return "error", {"reason": "ディスクの安全水位を割る"}
        log(f"{db}: 取得係 {url}")
        rc = subprocess.call(["curl", "-C", "-", "-f", "-sS", "-A", UA,
                              "-o", dump, url], env=pyenv())
        if rc != 0 or not os.path.exists(dump):
            log(f"{db}: 取得に失敗 rc={rc}（{date}）")
            continue
        if want and os.path.getsize(dump) != want:
            log(f"{db}: 大きさが記録と違う（{date}）")
            os.remove(dump)
            continue
        return "fetched", {"dump_date": date, "dump": dump}
    return "error", {"reason": "一致する日付のダンプが無い"}


# ---------------- 再建造係 ----------------

def build_complete(wd, db):
    rec = os.path.join(wd, "langs", db + ".json")
    state = os.path.join(wd, "langs", db + ".buildstate.json")
    return os.path.exists(rec) and not os.path.exists(state)


def stage_rebuild(db, worker, budget_min=None):
    wd = workdir(db)
    st = load_state()
    dump = st.get(db, {}).get("dump")
    if not dump or not os.path.exists(dump):
        return "error", {"reason": "ダンプが作業場に無い"}
    if build_complete(wd, db):
        return "rebuilt", {}
    timeout = int(budget_min * 60) if budget_min else None
    log(f"{db}: 再建造係（予算 "
        f"{budget_min if budget_min else '無制限'} 分）")
    try:
        rc = subprocess.call(
            [sys.executable, os.path.join(wd, "world_build.py"), db, dump],
            cwd=wd, env=pyenv(), timeout=timeout)
    except subprocess.TimeoutExpired:
        log(f"{db}: 予算切れ。buildstate から次回再開できる")
        return "incomplete", {}
    if rc != 0:
        return "error", {"reason": f"建造が異常終了 rc={rc}"}
    if build_complete(wd, db):
        os.remove(dump)
        return "rebuilt", {}
    return "incomplete", {}


# ---------------- 照合係 ----------------

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(8 * 1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


CONTENT_KEYS = ("articles", "body_bytes", "merkle_header",
                "merkle_recomputed")


def stage_verify(db, worker):
    """照合係。合否は「中身の証明」で決める。

    ZDOT ファイルには建造時の情報（built_at の時刻、建造した機械の
    ディスク容量、キューの環境変数）が「条件ドット」として埋め込まれる
    ため、ファイル全体の SHA-256 は再建造では二度と一致しない
    （2026-12-06 の点検で実証：sgwiki を2回作り直すとファイルの
    ハッシュは両方とも記録と違い、かつ互いにも違う。しかし記事数・
    本文バイト数・Merkleルートは記録と完全一致した）。
    したがって合否は中身の証明（記事数／本文バイト数／Merkleルートの
    ヘッダ値と再計算値）で決め、ファイルのハッシュは参考として記録する。
    """
    wd = workdir(db)
    proof = PROOFS[db]
    p = os.path.join(wd, "langs", db + ".zdot")
    checks = {}
    if not os.path.exists(p):
        return "error", {"reason": "ZDOT が作業場に無い"}
    checks["exists"] = True
    try:
        file_match = (sha256_file(p) == proof["file_sha256"])
        z = ZDot(p)
        checks["articles"] = (z.count == proof["articles"])
        checks["body_bytes"] = (z.body_total == proof["body_bytes"])
        checks["merkle_header"] = (z.merkle.hex() == proof["merkle"])
        m = merkle([bm["cert"] for bm in z.blocks])
        checks["merkle_recomputed"] = (m.hex() == proof["merkle"])
        z.f.close()
    except Exception as ex:
        return "error", {"reason": f"照合中の例外 {ex}", "checks": checks}
    extra = {"verify_checks": checks, "file_sha256_match": file_match}
    if all(checks.get(k) is True for k in CONTENT_KEYS):
        return "verified", extra
    return "nomatch", extra


# ---------------- 索引係 ----------------

def stage_index(db, worker):
    wd = workdir(db)
    src_xz = os.path.join(LANGS_WB, db + ".body.xz")
    src_man = src_xz + ".manifest.json"
    dst_xz = os.path.join(wd, "langs", db + ".body.xz")
    dst_man = dst_xz + ".manifest.json"
    if not os.path.exists(dst_xz):
        if not os.path.exists(src_xz):
            return "error", {"reason": "本体（body.xz）が手元に無い"}
        os.symlink(src_xz, dst_xz)
    if not os.path.exists(dst_man):
        shutil.copyfile(src_man, dst_man)
    log(f"{db}: 索引係")
    code = f"import build_index_remote; build_index_remote.build('{db}')"
    rc = subprocess.call([sys.executable, "-c", code],
                         cwd=wd, env=pyenv())
    sql = os.path.join(wd, "out", db + "_index.sqlite")
    seg = os.path.join(wd, "out", db + "_segments.json")
    if rc != 0 or not (os.path.exists(sql) and os.path.exists(seg)):
        return "error", {"reason": f"索引構築に失敗 rc={rc}"}
    st = load_state()
    all_checks = st.get(db, {}).get("verify_checks", {})
    checks = {k: all_checks.get(k) for k in CONTENT_KEYS}
    res = {"db": db, "status": "ok", "checks": checks,
           "file_sha256_match": st.get(db, {}).get("file_sha256_match"),
           "articles": RECORDS[db]["articles"],
           "source": "local-pipeline", "finished": now()}
    with open(os.path.join(wd, "out", f"result-{db}.json"), "w") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    return "indexed", {}


STAGE_FN = {"fetch": stage_fetch, "rebuild": stage_rebuild,
            "verify": stage_verify, "index": stage_index}
RESULT_STAGE = {"fetch": "fetched", "rebuild": "rebuilt",
                "verify": "verified", "index": "indexed"}


def run_stage_on(st, db, stage, worker, budget_min=None):
    """1言語に1つの係の仕事をさせる。状態を進め、結果を返す。"""
    if stage == "rebuild":
        result, extra = stage_rebuild(db, worker, budget_min)
    else:
        result, extra = STAGE_FN[stage](db, worker)
    push_history(st, db, stage, worker, result)
    if result == RESULT_STAGE[stage]:
        set_entry(st, db, stage=RESULT_STAGE[stage], claim=None, **extra)
    elif result == "nomatch":
        set_entry(st, db, stage="failed-nomatch", claim=None, **extra)
    elif result == "incomplete":
        set_entry(st, db, claim=None)  # 段階は据え置き、次回続きから
    else:
        set_entry(st, db, stage="failed-error", claim=None,
                  error_stage=stage, **extra)
    save_state(st)
    return result


def claimable(st, db, stage):
    e = st.get(db)
    if not e or NEXT.get(e.get("stage")) != stage:
        return False
    c = e.get("claim")
    if not c:
        return True
    if c.get("stage") != stage:
        return True
    return (time.time() - c.get("ts", 0)) > CLAIM_TTL.get(stage, 3600)


def cmd_work(stage, worker, limit=None, only=None, budget_min=None):
    opened, why = parallel_driver.gate_open()
    if not opened:
        log(f"ゲートが閉じているため本格稼働しない: {why}")
        return
    st = init_state()
    targets = []
    for db in sorted(st):
        if only and db not in only:
            continue
        if claimable(st, db, stage):
            e = st[db]
            e["claim"] = {"stage": stage, "worker": worker,
                          "ts": time.time()}
            targets.append(db)
            if limit and len(targets) >= limit:
                break
    save_state(st)
    log(f"{stage}係（{worker}）: 対象 {len(targets)} 件")
    for db in targets:
        st = load_state()
        r = run_stage_on(st, db, stage, worker, budget_min)
        log(f"{db}: {stage} → {r}")


def cmd_test(db):
    """点検：1言語を全係通しで回し、回収まで行う（ゲートの外）。"""
    if db in DONE_DBS or db == GATE_DB:
        log(f"{db} は点検の対象外（完成済み、または試行担当）")
        return
    st = init_state()
    log(f"点検開始: {db} を全係通しで回す")
    for stage in STAGES:
        st = load_state()
        r = run_stage_on(st, db, stage, "test-local")
        log(f"{db}: {stage} → {r}")
        if r != RESULT_STAGE[stage]:
            log(f"点検はここで止める（{stage} で {r}）")
            return
    cmd_collect(only=[db])
    st = load_state()
    log(f"点検終了: {db} の段階は {st.get(db, {}).get('stage')}")


# ---------------- 回収係 ----------------

def cmd_collect(only=None):
    import collect_results
    st = init_state()
    n = 0
    for db in sorted(st):
        if only and db not in only:
            continue
        if st[db].get("stage") != "indexed":
            continue
        out = os.path.join(YARD, db, "out")
        log(f"{db}: 回収係（{out}）")
        collect_results.ingest(out, "local-pipeline")
        st2 = load_state()
        import build_index_lang
        man = json.load(open(os.path.join(
            LANGS_WB, db + ".body.xz.manifest.json")))
        if build_index_lang.already_done(db, man):
            set_entry(st2, db, stage="collected", claim=None)
            save_state(st2)
            n += 1
            log(f"{db}: data/ へ回収完了")
        else:
            log(f"{db}: 回収の照合に通らなかった")
    log(f"回収係 終了: {n} 件を data/ へ")


# ---------------- 計画 ----------------

def estimate_rebuild_sec(rec):
    """cebwiki 実測（本文1.59GiBで再建造54分）を物差しにした見積り。"""
    return rec["body_bytes"] / (1.59 * 1024 ** 3) * 54 * 60


def cmd_plan():
    rows = []
    for db, rec in RECORDS.items():
        if db in DONE_DBS or db == GATE_DB:
            continue
        rows.append((estimate_rebuild_sec(rec), db, rec))
    rows.sort(reverse=True)
    device = [db for _, db, r in rows if r["body_bytes"] < DEVICE_BODY_MAX]
    actions = [db for _, db, _ in rows[:ACTIONS_TOP_N]]
    pool = [db for _, db, _ in rows
            if db not in device and db not in actions]
    plan = {
        "made": now(),
        "total": len(rows),
        "roles": {
            "取得係": "この機械／GitHub Actions／Kaggle（軽い段階）",
            "再建造係": "GitHub Actions（本命）＋Kaggle／Lightning／AWS／"
                        "CircleCI／Codespaces／Colab／この機械",
            "照合係": "各作業場でその場で照合＋回収時に手元でも再照合",
            "索引係": "この機械／端末（小さい言語）／各遠隔の作業場",
            "回収係": "この機械のみ（data/ への門番）",
        },
        "assignment": {
            "github-actions": {"role": "再建造係（重い言語）",
                               "languages": actions},
            "devices-termux": {"role": "小さい言語の全係（端末で完結）",
                               "languages": device},
            "pool": {"role": "再建造係の補助（中くらいの言語）",
                     "resources": ["local", "kaggle", "lightning", "aws",
                                   "circleci", "codespaces", "colab"],
                     "languages": pool},
        },
        "total_rebuild_hours_one_lane": round(
            sum(s for s, _, _ in rows) / 3600, 1),
    }
    with open(PLAN_PATH, "w") as f:
        json.dump(plan, f, ensure_ascii=False, indent=1)
    print(f"対象 {plan['total']} 言語 / 再建造の合計見積り "
          f"{plan['total_rebuild_hours_one_lane']} 時間（1本換算）")
    print(f"GitHub Actions（重い {len(actions)} 言語）: "
          f"{', '.join(actions[:10])} …")
    print(f"端末（小さい {len(device)} 言語）")
    print(f"補助プール（中くらい {len(pool)} 言語）")
    print(f"計画を書いた: {PLAN_PATH}")


# ---------------- GitHub Actions への発注書 ----------------

def cmd_dispatch_github(batch_size=100):
    if not os.path.exists(PLAN_PATH):
        cmd_plan()
    plan = json.load(open(PLAN_PATH))
    langs = plan["assignment"]["github-actions"]["languages"]
    outdir = os.path.join(CONNECTORS, "github_actions", "dispatch")
    os.makedirs(outdir, exist_ok=True)
    files = []
    for i in range(0, len(langs), batch_size):
        batch = langs[i:i + batch_size]
        tag = f"index-batch-{time.strftime('%Y%m%d')}-{i // batch_size + 1}"
        path = os.path.join(outdir, f"batch-{i // batch_size + 1}.json")
        with open(path, "w") as f:
            json.dump({"tag": tag, "languages": batch,
                       "languages_csv": ",".join(batch)},
                      f, ensure_ascii=False, indent=1)
        files.append(path)
    print(f"Actions 用バッチ {len(files)} 件を用意: {outdir}")
    print("実行はワークフロー配置後（.github/workflows/ はウェブ画面から）。"
          "ゲート（frwiki照合）が開いてから行う事")


# ---------------- 状態表示 ----------------

def cmd_status():
    st = load_state()
    counts = {}
    for v in st.values():
        if isinstance(v, dict):
            counts[v.get("stage", "?")] = counts.get(v.get("stage", "?"), 0) + 1
    opened, why = parallel_driver.gate_open()
    print("== 計算機ソフトウェア司令塔 ==")
    print(f"ゲート（frwiki）: {'開' if opened else '閉'} — {why}")
    print(f"仕事の進み具合: {counts if counts else '未初期化'}")
    print("接続部品の状態:")
    for p in sorted(glob.glob(os.path.join(CONNECTORS, "*", "STATUS.json"))):
        try:
            s = json.load(open(p))
            print(f"  {s.get('resource')}: {s.get('status')} "
                  f"（流れ {s.get('lanes')} 本／役割 {s.get('role')}）")
        except Exception as ex:
            print(f"  {p}: 読み取り失敗 {ex}")
    print("係ごとの担い手:")
    print("  取得係: この機械／GitHub Actions／Kaggle")
    print("  再建造係: GitHub Actions（本命）ほか全資源")
    print("  照合係: 各作業場＋回収時の再照合")
    print("  索引係: この機械／端末／各作業場")
    print("  回収係: この機械のみ")


def main():
    args = sys.argv[1:]
    if not args:
        cmd_status()
        return
    cmd = args[0]
    rest = args[1:]

    def opt(name, default=None):
        return rest[rest.index(name) + 1] if name in rest else default

    if cmd == "init":
        init_state()
    elif cmd == "status":
        cmd_status()
    elif cmd == "plan":
        cmd_plan()
    elif cmd == "work":
        stage = rest[0]
        if stage not in STAGES:
            print(f"係の名前が違う: {stage}（{STAGES}）")
            return
        only = opt("--only")
        cmd_work(stage, opt("--worker", "local-1"),
                 limit=int(opt("--limit", 0)) or None,
                 only=only.split(",") if only else None,
                 budget_min=float(opt("--budget-min", 0)) or None)
    elif cmd == "collect":
        only = opt("--only")
        cmd_collect(only=only.split(",") if only else None)
    elif cmd == "test":
        cmd_test(rest[0])
    elif cmd == "dispatch-github":
        cmd_dispatch_github()
    else:
        print(f"知らない命令: {cmd}")


if __name__ == "__main__":
    main()
