# -*- coding: utf-8 -*-
"""遠隔建造（GitHub Actions / Kaggle 共通）: 1言語分の索引を作る。

流れ（この機械の parallel_driver.py と同じ方式）:
  1. Wikimedia ダンプを直接取得する（記録サイズと一致する日付を優先）
  2. world_build.py で ZDOT を再建造する
  3. 記録（remote_records.json）の証明と照合する
     （ファイルSHA-256 / Merkleルート（ヘッダ＋再計算）/ 記事数 / 本文バイト数）
     一致しなければ、その言語は 'nomatch' として止める（索引は作らない）
  4. カプセル本体（強い圧縮形）を archive.org から取得し、
     連結後の SHA-256 が記録と一致する事を確かめる
  5. build_index_remote.py で題名索引を作り、out/ へ出す

成果物（out/）:
  - <db>_index.sqlite / <db>_segments.json … 索引本体
  - result-<db>.json … 結果と照合の内訳

使い方: python3 remote_build_one.py <dbname>
終了コード: 0=成功 / 3=照合不一致 / 4=本体の照合不一致 / 2=取得・建造の失敗
前提: zdot.py / world_build.py / build_index_remote.py /
      remote_records.json が同じフォルダにある事。
"""
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
LANGS = os.path.join(HERE, "langs")
WORK = os.path.join(HERE, "work")
OUT = os.path.join(HERE, "out")
ARCHIVE_BASE = ("https://archive.org/download/"
                "z-capsule-world-wikipedia-strong-348/")
UA = "CapsuleComputerBuilder/1.0 (personal research project; okazaki-yukio)"
CANDIDATE_DATES = ["20261101", "20261120", "20261020", "20261201"]

sys.path.insert(0, HERE)
from zdot import ZDot, merkle  # noqa: E402


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(8 * 1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def head(url):
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            cl = r.headers.get("Content-Length")
            return r.status, (int(cl) if cl else None)
    except urllib.error.HTTPError as e:
        return e.code, None
    except Exception:
        return None, None


def curl(url, dest):
    return subprocess.call(["curl", "-C", "-", "-f", "-sS", "-A", UA,
                            "-o", dest, url])


def write_result(db, status, checks=None, **kw):
    os.makedirs(OUT, exist_ok=True)
    checks = dict(checks or {})
    # ファイル全体のハッシュは合否の対象ではない（verify_zdot の注記参照）。
    # checks からは外し、参考値として別欄に残す（取り込み側は checks の
    # 全項目一致で判定するため）。
    if "file_sha256" in checks:
        kw.setdefault("file_sha256_match", checks.pop("file_sha256"))
    res = {"db": db, "status": status, "checks": checks,
           "finished": time.strftime("%Y-%m-%d %H:%M:%S")}
    res.update(kw)
    with open(os.path.join(OUT, f"result-{db}.json"), "w") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    log(f"結果: {status} {checks or ''}")
    return res


def verify_zdot(db, rec):
    p = os.path.join(LANGS, db + ".zdot")
    checks = {}
    if not os.path.exists(p):
        return False, {"exists": False}
    checks["exists"] = True
    try:
        checks["file_sha256"] = (sha256_file(p) == rec["file_sha256"])
        z = ZDot(p)
        checks["articles"] = (z.count == rec["articles"])
        checks["body_bytes"] = (z.body_total == rec["body_bytes"])
        checks["merkle_header"] = (z.merkle.hex() == rec["merkle"])
        m = merkle([bm["cert"] for bm in z.blocks])
        checks["merkle_recomputed"] = (m.hex() == rec["merkle"])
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


def fetch_dump(db, rec):
    want = rec.get("dump_bytes")
    scored = []
    for d in dict.fromkeys(CANDIDATE_DATES):
        url = (f"https://dumps.wikimedia.org/{db}/{d}/"
               f"{db}-{d}-pages-articles.xml.bz2")
        _, sz = head(url)
        scored.append((0 if (sz is not None and sz == want) else 1, d, url))
    scored.sort()
    for _, date, url in scored:
        dump = os.path.join(WORK, f"{db}-{date}.xml.bz2")
        if os.path.exists(dump) and want and os.path.getsize(dump) == want:
            return dump, date
        log(f"ダンプ取得 {url}")
        rc = curl(url, dump)
        if rc != 0 or not os.path.exists(dump):
            log(f"ダウンロード失敗 rc={rc}（{date}）")
            continue
        if want and os.path.getsize(dump) != want:
            log(f"大きさが記録と違う（{date}）")
            os.remove(dump)
            continue
        return dump, date
    return None, None


def fetch_body(db, rec):
    """archive.org から本体を取得する。分割（.partNN）にも対応し、
    連結後の SHA-256 と大きさを記録と照合する。"""
    dest = os.path.join(LANGS, db + ".body.xz")
    name = db + ".body.xz"
    status, _ = head(ARCHIVE_BASE + name)
    if status == 200:
        log(f"本体取得 {name}")
        if curl(ARCHIVE_BASE + name, dest) != 0:
            return False
    else:
        log(f"本体取得（分割） {name}.partNN")
        tmp = dest + ".tmp"
        with open(tmp, "wb") as out:
            i = 0
            while True:
                part = f"{name}.part{i:02d}"
                st, _ = head(ARCHIVE_BASE + part)
                if st != 200:
                    break
                local = os.path.join(WORK, part)
                if curl(ARCHIVE_BASE + part, local) != 0:
                    return False
                with open(local, "rb") as pf:
                    while True:
                        b = pf.read(8 * 1024 * 1024)
                        if not b:
                            break
                        out.write(b)
                os.remove(local)
                i += 1
        if i == 0:
            log("本体が archive.org に見つからない")
            return False
        os.rename(tmp, dest)
    if os.path.getsize(dest) != rec["xz_bytes"]:
        log("本体の大きさが記録と違う")
        return False
    if sha256_file(dest) != rec["manifest_body_sha256"]:
        log("本体の SHA-256 が記録と違う")
        return False
    log("本体の照合一致")
    return True


def main():
    db = sys.argv[1]
    t0 = time.time()
    records = json.load(open(os.path.join(HERE, "remote_records.json")))
    rec = records[db]
    os.makedirs(LANGS, exist_ok=True)
    os.makedirs(WORK, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)

    dump, date = fetch_dump(db, rec)
    if not dump:
        write_result(db, "error", stage="fetch")
        return 2
    log(f"ZDOT 再建造（{date}）")
    rc = subprocess.call([sys.executable,
                          os.path.join(HERE, "world_build.py"), db, dump])
    if rc != 0:
        write_result(db, "error", stage="build", rc=rc)
        return 2
    ok, checks = verify_zdot(db, rec)
    if not ok:
        write_result(db, "nomatch", checks, dump_date=date)
        return 3
    log(f"ZDOT 照合一致（{date}）")
    os.remove(dump)
    if not fetch_body(db, rec):
        write_result(db, "body-mismatch", checks, dump_date=date)
        return 4
    man = {"db": db, "articles": rec["articles"],
           "body_bytes_extracted": rec["body_bytes"],
           "body_sha256": rec["manifest_body_sha256"],
           "xz_bytes": rec["xz_bytes"]}
    with open(os.path.join(LANGS, db + ".body.xz.manifest.json"), "w") as f:
        json.dump(man, f, ensure_ascii=False, indent=1)
    import build_index_remote
    build_index_remote.build(db)
    write_result(db, "ok", checks, dump_date=date,
                 articles=rec["articles"],
                 seconds=round(time.time() - t0, 1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
