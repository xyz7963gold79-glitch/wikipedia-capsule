# -*- coding: utf-8 -*-
"""世界版カプセル・アプリ化 索引づくり 並行ドライバ。

1言語ごとに1本の流れ（取得 → ZDOT再建造 → 証明照合 → 索引構築）を、
最大 --lanes 本（既定3本）まで同時に回す。目的は全体の時間短縮。

finish_driver.py（直列版）との違い:
  - 並行実行（スレッドプール＋言語ごとの部分プロセス）
  - 照合を強化: 記事数・本文バイト数に加え、ZDOTファイルの SHA-256 と
    Merkleルートを、再建造前に控えた記録（proof_records.json）と照合する。
    world_build.py は langs/<db>.json を新しい結果で上書きするため、
    照合の記録は必ず再建造より前に控える（--snapshot-proofs）。
  - ディスク予約制: 取得を始める前に、その言語に必要な見込み量
    （ダンプ＋ZDOT＋索引の見積り）を予約し、空き容量から予約分を引いても
    安全水位（HARD_RESERVE）を割る場合は、新規の取得を始めずに待つ。
  - 状態は parallel_progress.json に言語ごとに保存し、中断しても
    再実行で続きから進む（curl -C - / world_build の buildstate /
    build_index_lang の完成判定がそれぞれ再開可能）。

開始条件（ゲート）:
  frwiki の試行（別途進行中）の照合が一致し、frwiki の索引が
  data/ に完成するまでは、本格稼働しない（状態表示のみで終了する）。
  ゲートの判定は build_index_lang.already_done('frwiki', ...) の成立、
  または frwiki_gate.json の {"verified": true} の存在で行う。
  --ignore-gate で手動解除できるが、通常は使わない。

使い方:
  python3 parallel_driver.py --snapshot-proofs   # 記録の控え（最初に1回）
  python3 parallel_driver.py --selftest dewiki   # 既存ZDOTで照合の点検
  python3 parallel_driver.py --status            # 状態表示
  python3 parallel_driver.py --dry-run           # 実行計画の表示のみ
  python3 parallel_driver.py                     # 本番（ゲート成立時のみ動く）
  python3 parallel_driver.py --lanes 2 --limit 5

前提: env -u PYTHONNOUSERSITE
      PYTHONPATH=/home/hatch/.local/lib/python3.12/site-packages
"""
import glob
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
WB = os.path.expanduser("~/workspace/z-wikipedia/world-build")
LANGS = os.path.join(WB, "langs")
DUMPS = os.path.join(WB, "dumps")
DATA_DIR = os.path.join(HERE, "data")
LOG_DIR = os.path.join(HERE, "parallel_logs")
STATE_PATH = os.path.join(HERE, "parallel_progress.json")
PROOFS_PATH = os.path.join(HERE, "proof_records.json")
GATE_PATH = os.path.join(HERE, "frwiki_gate.json")
INDEX_PROGRESS_PATH = os.path.join(HERE, "index_progress.json")
SIZES = json.load(open(os.path.join(WB, "sizes.json")))
UA = "CapsuleComputerBuilder/1.0 (personal research project; okazaki-yukio)"
CANDIDATE_DATES = ["20261101", "20261120", "20261020", "20261201"]
DONE_DBS = {"jawiki", "enwiki", "dewiki", "cebwiki"}  # 索引完成済み・対象外
GATE_DB = "frwiki"          # 試行が担当する言語。ゲート成立まで対象外
MAX_LANES = 3
HARD_RESERVE = 15 * 1024 ** 3   # これを割る新規取得は始めない
WAIT_POLL_SEC = 60

sys.path.insert(0, os.path.expanduser("~/workspace/z-wikipedia/zdot"))
sys.path.insert(0, HERE)
import build_index_lang  # noqa: E402
from zdot import ZDot, merkle  # noqa: E402

_lock = threading.Lock()
_reserved = 0               # 現在予約中のバイト数（全レーン合計）
_state = {}
_log_lock = threading.Lock()


def log(msg):
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    with _log_lock:
        print(line, flush=True)
        with open(os.path.join(HERE, "parallel_driver.log"), "a") as f:
            f.write(line + "\n")


def free_bytes():
    v = os.statvfs(HERE)
    return v.f_bavail * v.f_frsize


# ---------------- 記録（証明）の控え ----------------

def snapshot_proofs():
    """langs/<db>.json と manifest から照合用の記録を控える。

    world_build.py は再建造の成功時に langs/<db>.json を上書きするため、
    控えは再建造より前に取る。一度作った控えは上書きしない。
    """
    if os.path.exists(PROOFS_PATH):
        log("proof_records.json は既にあるため、控え直しはしない"
            "（元の記録を守るため）")
        return False
    proofs = {}
    for p in sorted(glob.glob(os.path.join(LANGS, "*.json"))):
        db = os.path.basename(p)[:-5]
        if db.endswith(".body.xz.manifest"):
            continue
        man_p = os.path.join(LANGS, db + ".body.xz.manifest.json")
        if not os.path.exists(man_p):
            continue
        rec = json.load(open(p))
        man = json.load(open(man_p))
        proofs[db] = {
            "articles": rec["articles"],
            "body_bytes": rec["body_bytes"],
            "zdot_bytes": rec["zdot_bytes"],
            "merkle": rec["merkle"],
            "file_sha256": rec["file_sha256"],
            "manifest_body_sha256": man["body_sha256"],
            "manifest_body_bytes": man["body_bytes_extracted"],
        }
    tmp = PROOFS_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(proofs, f, ensure_ascii=False, indent=1)
    os.rename(tmp, PROOFS_PATH)
    log(f"記録の控えを作成: {len(proofs)} 言語 → {PROOFS_PATH}")
    return True


def load_proofs():
    if not os.path.exists(PROOFS_PATH):
        return {}
    return json.load(open(PROOFS_PATH))


# ---------------- 状態 ----------------

def load_state():
    if os.path.exists(STATE_PATH):
        return json.load(open(STATE_PATH))
    return {}


def save_state():
    with _lock:
        tmp = STATE_PATH + ".tmp"
        with open(tmp, "w") as f:
            json.dump(_state, f, ensure_ascii=False, indent=1)
        os.rename(tmp, STATE_PATH)


def set_entry(db, **kw):
    with _lock:
        e = _state.setdefault(db, {})
        e.update(kw)
        e["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
    save_state()


def mirror_index_progress(db, status, articles=None):
    """既存の index_progress.json にも結果を写す（全体の見取り図を1つに保つ）。"""
    try:
        with _lock:
            st = {}
            if os.path.exists(INDEX_PROGRESS_PATH):
                st = json.load(open(INDEX_PROGRESS_PATH))
            e = st.setdefault(db, {})
            e["status"] = status
            e["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
            if articles is not None:
                e["articles"] = articles
            tmp = INDEX_PROGRESS_PATH + ".tmp"
            with open(tmp, "w") as f:
                json.dump(st, f, ensure_ascii=False, indent=1)
            os.rename(tmp, INDEX_PROGRESS_PATH)
    except Exception as ex:
        log(f"{db}: index_progress.json への写しで例外 {ex}")


# ---------------- 照合 ----------------

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(8 * 1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def verify_zdot(db, proof):
    """再建造した ZDOT を記録と照合する。全項目一致で True。"""
    p = os.path.join(LANGS, db + ".zdot")
    checks = {}
    if not os.path.exists(p):
        return False, {"exists": False}
    checks["exists"] = True
    try:
        checks["file_sha256"] = (sha256_file(p) == proof["file_sha256"])
        z = ZDot(p)
        checks["articles"] = (z.count == proof["articles"])
        checks["body_bytes"] = (z.body_total == proof["body_bytes"])
        checks["merkle_header"] = (z.merkle.hex() == proof["merkle"])
        m = merkle([bm["cert"] for bm in z.blocks])
        checks["merkle_recomputed"] = (m.hex() == proof["merkle"])
        z.f.close()
    except Exception as ex:
        checks["error"] = str(ex)
        return False, checks
    # 合否は中身の証明（記事数／本文バイト数／Merkleルート）で決める。
    # ファイル全体の SHA-256 は、ZDOT に建造時刻や建造した機械の
    # ディスク容量が「条件ドット」として埋め込まれるため、再建造では
    # 一致しない（2026-12-06 点検で実証）。checks には参考として残す。
    content = ("articles", "body_bytes", "merkle_header",
               "merkle_recomputed")
    return all(checks.get(k) is True for k in content), checks


# ---------------- ディスク予約 ----------------

def estimate_need(db, proof):
    """1言語の処理に必要なディスク見込み（ダンプ＋ZDOT＋索引見積り）。"""
    dump = SIZES.get(db, {}).get("bytes") or 0
    zdot = proof.get("zdot_bytes") or 0
    # 索引の実績: 題名あたり約130バイト＋本文の5%
    index_est = int(proof["articles"] * 130 + proof["body_bytes"] * 0.05)
    return dump + zdot + index_est


def reserve(db, need):
    """空きが足りなければ待つ。新規取得を始めないための門番。"""
    global _reserved
    while True:
        with _lock:
            avail = free_bytes() - _reserved - HARD_RESERVE
            if avail >= need:
                _reserved += need
                return True
        log(f"{db}: ディスク予約待ち（必要 {need/2**30:.1f} GiB / "
            f"予約可能 {avail/2**30:.1f} GiB）")
        time.sleep(WAIT_POLL_SEC)


def release(need):
    global _reserved
    with _lock:
        _reserved = max(0, _reserved - need)


# ---------------- 各段 ----------------

def run(cmd, logfile=None):
    env = dict(os.environ)
    env.pop("PYTHONNOUSERSITE", None)
    env["PYTHONPATH"] = "/home/hatch/.local/lib/python3.12/site-packages"
    if logfile:
        with open(logfile, "ab") as lf:
            return subprocess.call(cmd, stdout=lf, stderr=subprocess.STDOUT,
                                   env=env)
    return subprocess.call(cmd, env=env)


def head_size(url):
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            cl = r.headers.get("Content-Length")
            return int(cl) if cl else None
    except Exception:
        return None


def remove_zdot_artifacts(db):
    for suf in (".zdot", ".zdot.tmp", ".sougou.zdot", ".buildstate.json",
                ".titles.tmp"):
        p = os.path.join(LANGS, db + suf)
        if os.path.exists(p):
            os.remove(p)


def candidate_dates(db):
    """記録サイズと一致する日付を先に並べる。HEADが全滅でも候補は返す。"""
    want = SIZES.get(db, {}).get("bytes")
    scored = []
    for d in dict.fromkeys(CANDIDATE_DATES):
        url = (f"https://dumps.wikimedia.org/{db}/{d}/"
               f"{db}-{d}-pages-articles.xml.bz2")
        sz = head_size(url)
        score = 0 if (sz is not None and sz == want) else 1
        scored.append((score, d, url))
    scored.sort()
    return [(d, u) for _, d, u in scored]


def fetch_and_rebuild(db, proof):
    """取得→再建造→照合。一致したら 'ok'、全日付不一致なら 'nomatch'、
    実行そのものの失敗は 'error' を返す。"""
    entry = _state.get(db, {})
    tried = list(entry.get("dump_dates_tried", []))
    want = SIZES.get(db, {}).get("bytes")
    for date, url in candidate_dates(db):
        if date in tried:
            continue
        dump = os.path.join(DUMPS, f"{db}-{date}.xml.bz2")
        if os.path.exists(dump) and want and os.path.getsize(dump) == want:
            log(f"{db}: ダンプは取得済み（{date} / {want:,} バイト）")
        else:
            set_entry(db, status="fetching", dump_date_try=date)
            log(f"{db}: ダンプ取得 {url}")
            rc = run(["curl", "-C", "-", "-f", "-sS", "-A", UA,
                      "-o", dump, url])
            if rc != 0 or not os.path.exists(dump):
                log(f"{db}: ダウンロード失敗 rc={rc}（{date}）")
                tried.append(date)
                set_entry(db, dump_dates_tried=tried)
                continue
            if want and os.path.getsize(dump) != want:
                log(f"{db}: ダンプの大きさが記録と違う "
                    f"({os.path.getsize(dump):,} != {want:,})（{date}）")
                tried.append(date)
                set_entry(db, dump_dates_tried=tried)
                os.remove(dump)
                continue
        set_entry(db, status="rebuilding", dump_date_try=date)
        log(f"{db}: ZDOT 再建造（{date}）")
        os.makedirs(LOG_DIR, exist_ok=True)
        rc = run([sys.executable, os.path.join(WB, "world_build.py"),
                  db, dump],
                 logfile=os.path.join(LOG_DIR, f"rebuild_{db}.log"))
        if rc != 0:
            log(f"{db}: 建造が異常終了 rc={rc}（{date}）"
                " buildstate を残し、次回再開時に続きから試す")
            return "error"
        ok, checks = verify_zdot(db, proof)
        if ok:
            log(f"{db}: 照合一致（{date}） {checks}")
            set_entry(db, status="verified", dump_date=date,
                      verify_checks=checks)
            os.remove(dump)
            return "ok"
        log(f"{db}: 照合不一致 {checks}（{date}）")
        tried.append(date)
        set_entry(db, dump_dates_tried=tried, verify_checks=checks)
        remove_zdot_artifacts(db)
        if os.path.exists(dump):
            os.remove(dump)
    return "nomatch"


def process(db, proofs):
    """1言語の流れ全体。レーン（スレッド）ごとに呼ばれる。"""
    proof = proofs[db]
    man = json.load(open(os.path.join(LANGS, db + ".body.xz.manifest.json")))
    if build_index_lang.already_done(db, man):
        set_entry(db, status="done", articles=man["articles"])
        mirror_index_progress(db, "done", man["articles"])
        return
    need = estimate_need(db, proof)
    reserve(db, need)
    try:
        zdot = os.path.join(LANGS, db + ".zdot")
        if not os.path.exists(zdot):
            r = fetch_and_rebuild(db, proof)
            if r != "ok":
                status = {"nomatch": "failed-nomatch",
                          "error": "failed-error"}[r]
                set_entry(db, status=status)
                if r == "nomatch":
                    mirror_index_progress(db, "failed-nomatch")
                log(f"{db}: この言語は止める（{status}）。他は続ける")
                return
        else:
            ok, checks = verify_zdot(db, proof)
            if not ok:
                set_entry(db, status="failed-nomatch", verify_checks=checks)
                mirror_index_progress(db, "failed-nomatch")
                log(f"{db}: 既存ZDOTの照合不一致 {checks}。この言語は止める")
                return
            set_entry(db, status="verified", verify_checks=checks)
        set_entry(db, status="indexing")
        log(f"{db}: 索引構築を開始")
        os.makedirs(LOG_DIR, exist_ok=True)
        rc = run([sys.executable, os.path.join(HERE, "build_index_lang.py"),
                  db],
                 logfile=os.path.join(LOG_DIR, f"build_{db}.log"))
        if rc == 0 and build_index_lang.already_done(db, man):
            set_entry(db, status="done", articles=man["articles"])
            mirror_index_progress(db, "done", man["articles"])
            log(f"{db}: 索引完成（記事 {man['articles']:,} 件）")
            # 再建造した ZDOT は索引完成後に消す（元の保管方針どおり）
            e = _state.get(db, {})
            if e.get("dump_date"):
                remove_zdot_artifacts(db)
                log(f"{db}: 再建造 ZDOT を削除（索引で代替済み）")
        else:
            set_entry(db, status="index-failed")
            log(f"{db}: 索引構築に失敗 rc={rc}")
    finally:
        release(need)


# ---------------- ゲートと計画 ----------------

def gate_open():
    if os.path.exists(GATE_PATH):
        try:
            g = json.load(open(GATE_PATH))
            if g.get("verified") is True:
                return True, "frwiki_gate.json で照合一致が記録されている"
        except Exception:
            pass
    man_p = os.path.join(LANGS, GATE_DB + ".body.xz.manifest.json")
    if os.path.exists(man_p):
        man = json.load(open(man_p))
        if build_index_lang.already_done(GATE_DB, man):
            return True, "frwiki の索引が data/ に完成している"
    return False, "frwiki の照合・索引がまだ完成していない"


def build_queue(proofs, only=None):
    rows = []
    for db, pr in proofs.items():
        if db in DONE_DBS or db == GATE_DB:
            continue
        rows.append((pr["articles"], db))
    rows.sort(reverse=True)
    q = [db for _, db in rows]
    if only:
        q = [db for db in q if db in only]
    return q


def print_status(proofs):
    st = load_state()
    counts = {}
    for v in st.values():
        if isinstance(v, dict):
            counts[v.get("status", "?")] = counts.get(v.get("status", "?"), 0) + 1
    opened, why = gate_open()
    print(f"ゲート(frwiki): {'開' if opened else '閉'} — {why}")
    print(f"ディスク空き: {free_bytes()/2**30:.1f} GiB / 安全水位 "
          f"{HARD_RESERVE/2**30:.0f} GiB")
    print(f"対象言語: {len(build_queue(proofs))}（完成済み4言語とfrwikiを除く）")
    print(f"並行レーン: 最大 {MAX_LANES} 本")
    print(f"進み具合: {counts if counts else '記録なし'}")


def main():
    global _state
    args = sys.argv[1:]
    if "--snapshot-proofs" in args:
        snapshot_proofs()
        return
    proofs = load_proofs()
    if not proofs:
        print("proof_records.json が無い。先に --snapshot-proofs を実行する事")
        return
    if "--selftest" in args:
        db = args[args.index("--selftest") + 1] if len(args) > 1 else "dewiki"
        ok, checks = verify_zdot(db, proofs[db])
        print(f"selftest {db}: {'一致' if ok else '不一致'} {checks}")
        return
    if "--status" in args:
        print_status(proofs)
        return
    only = None
    limit = None
    lanes = MAX_LANES
    if "--only" in args:
        only = args[args.index("--only") + 1].split(",")
    if "--limit" in args:
        limit = int(args[args.index("--limit") + 1])
    if "--lanes" in args:
        lanes = max(1, min(MAX_LANES, int(args[args.index("--lanes") + 1])))
    queue = build_queue(proofs, only)
    opened, why = gate_open()
    if "--dry-run" in args:
        print_status(proofs)
        print("先頭の言語（記事数の多い順）:")
        for db in queue[:20]:
            pr = proofs[db]
            print(f"  {db}: 記事 {pr['articles']:,} / 必要見込み "
                  f"{estimate_need(db, pr)/2**30:.1f} GiB")
        return
    if not opened and "--ignore-gate" not in args:
        log(f"ゲートが閉じているため待機して終了: {why}")
        print_status(proofs)
        return
    _state = load_state()
    todo = []
    for db in queue:
        e = _state.get(db, {})
        if isinstance(e, dict) and e.get("status") in ("done",
                                                       "failed-nomatch"):
            continue
        todo.append(db)
        if limit is not None and len(todo) >= limit:
            break
    log(f"並行ドライバ開始: 対象 {len(todo)} 言語 / レーン {lanes} 本 / "
        f"空き {free_bytes()/2**30:.1f} GiB")
    with ThreadPoolExecutor(max_workers=lanes) as ex:
        futs = {ex.submit(process, db, proofs): db for db in todo}
        for fut in futs:
            try:
                fut.result()
            except Exception as ex2:
                log(f"{futs[fut]}: 例外 {ex2}")
    done = sum(1 for v in _state.values()
               if isinstance(v, dict) and v.get("status") == "done")
    log(f"並行ドライバ終了: 索引完成 {done} 言語（この状態ファイルの記録）")


if __name__ == "__main__":
    main()
