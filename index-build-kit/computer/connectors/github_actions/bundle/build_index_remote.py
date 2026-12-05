# -*- coding: utf-8 -*-
"""世界版カプセルのアプリ用索引を言語ごとに構築する（汎用版）。

使い方: python3 build_index_lang.py <dbname> [--force]

入力:
  - ZDOT 正本: jawiki は ~/workspace/z-wikipedia/zdot/nihongo.zdot、
    他言語は ~/workspace/z-wikipedia/world-build/langs/<db>.zdot
  - 強い圧縮形: ~/workspace/z-wikipedia/world-build/langs/<db>.body.xz
  - manifest: 同 .body.xz.manifest.json（記事数・本文バイト数で照合する）

出力（data/ 配下、完成時のみ正式名へ rename する）:
  - data/<db>_index.sqlite … 記事索引（title → 本文流オフセット, 長さ）
  - data/<db>_segments.json … xz 区切り表

既に完成済み（meta が manifest と一致）なら何もしない（再開可能な作り）。
"""
import json
import lzma
import os
import sqlite3
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
LANGS = os.path.join(HERE, "langs")
DATA_DIR = os.path.join(HERE, "out")

sys.path.insert(0, HERE)
from zdot import ZDot  # noqa: E402


def zdot_path(db):
    return os.path.join(LANGS, db + ".zdot")


def build_segments(xz_path):
    """xz ファイルを走査し、独立ストリーム（区切り）の境界表を作る。"""
    segments = []
    raw_total = 0
    fed = 0
    dec = None
    seg_xz_start = 0
    seg_xz_len = 0
    seg_raw = 0
    with open(xz_path, "rb") as f:
        while True:
            chunk = f.read(4 * 1024 * 1024)
            if not chunk:
                break
            data = chunk
            base_fed = fed
            fed += len(chunk)
            while data:
                if dec is None:
                    dec = lzma.LZMADecompressor()
                    seg_xz_start = base_fed
                    seg_xz_len = 0
                    seg_raw = 0
                out = dec.decompress(data)
                seg_raw += len(out)
                if dec.eof:
                    consumed = len(data) - len(dec.unused_data)
                    seg_xz_len += consumed
                    segments.append({
                        "xz_off": seg_xz_start,
                        "xz_len": seg_xz_len,
                        "raw_off": raw_total,
                        "raw_len": seg_raw,
                    })
                    raw_total += seg_raw
                    data = dec.unused_data
                    base_fed = seg_xz_start + seg_xz_len
                    dec = None
                else:
                    seg_xz_len += len(data)
                    data = b""
    assert dec is None, "最後の区切りが閉じていません"
    total_xz = os.path.getsize(xz_path)
    assert segments[-1]["xz_off"] + segments[-1]["xz_len"] == total_xz, \
        "区切りがファイル全体を覆っていません"
    return segments, raw_total


def already_done(db, man):
    db_path = os.path.join(DATA_DIR, db + "_index.sqlite")
    seg_path = os.path.join(DATA_DIR, db + "_segments.json")
    if not (os.path.exists(db_path) and os.path.exists(seg_path)):
        return False
    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        meta = dict(con.execute("SELECT key, value FROM meta"))
        con.close()
        return (meta.get("articles") == str(man["articles"])
                and meta.get("body_bytes") == str(man["body_bytes_extracted"])
                and meta.get("body_sha256") == man["body_sha256"])
    except Exception:
        return False


def build_index(db, segments, man, db_path_tmp):
    z = ZDot(zdot_path(db))
    assert z.count == man["articles"], (z.count, man["articles"])
    assert z.body_total == man["body_bytes_extracted"], \
        (z.body_total, man["body_bytes_extracted"])
    if os.path.exists(db_path_tmp):
        os.remove(db_path_tmp)
    con = sqlite3.connect(db_path_tmp)
    con.execute("CREATE TABLE articles (title TEXT PRIMARY KEY, "
                "off INTEGER NOT NULL, len INTEGER NOT NULL)")
    con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    rows = []
    g_off = 0
    n = 0
    dup = 0
    seen = set()
    for bi in range(len(z.blocks)):
        leaves, entries, data = z.parse_block(z.block_raw(bi))
        starts = []
        s = 0
        for lf in leaves:
            starts.append(s)
            s += lf["len"]
        for (t, leaf, off, ln) in entries:
            if t in seen:
                # 題名の重複（enwiki 等で実在）: 正本 read_article は
                # 最初の一致を返すため、索引も最初のものを残す
                dup += 1
                continue
            seen.add(t)
            rows.append((t, g_off + starts[leaf] + off, ln))
        g_off += len(data)
        n += len(entries)
        if len(rows) >= 100000:
            con.executemany("INSERT INTO articles VALUES (?,?,?)", rows)
            rows = []
        if bi % 20 == 0 or bi == len(z.blocks) - 1:
            print(f"  索引: ブロック {bi + 1}/{len(z.blocks)} 記事 {n:,}",
                  flush=True)
    if rows:
        con.executemany("INSERT INTO articles VALUES (?,?,?)", rows)
    assert n == z.count, (n, z.count)
    assert g_off == z.body_total, (g_off, z.body_total)
    if dup:
        print(f"  題名の重複 {dup:,} 件（最初のものを索引に残した）", flush=True)
    con.executemany("INSERT INTO meta VALUES (?,?)", [
        ("db", db), ("articles", str(n)),
        ("titles_indexed", str(len(seen))),
        ("duplicate_titles", str(dup)),
        ("body_bytes", str(g_off)),
        ("body_sha256", man["body_sha256"]),
    ])
    con.commit()
    con.execute("CREATE INDEX idx_title ON articles(title)")
    con.commit()
    con.close()
    return n, g_off


def build(db, force=False):
    man = json.load(open(os.path.join(LANGS, db + ".body.xz.manifest.json")))
    if not force and already_done(db, man):
        print(f"{db}: 索引は完成済み（記事 {man['articles']:,} 件）", flush=True)
        return "done"
    xz_path = os.path.join(LANGS, db + ".body.xz")
    os.makedirs(DATA_DIR, exist_ok=True)
    t0 = time.time()
    segments, raw_total = build_segments(xz_path)
    assert raw_total == man["body_bytes_extracted"], (raw_total, man)
    seg_tmp = os.path.join(DATA_DIR, db + "_segments.json.tmp")
    with open(seg_tmp, "w") as f:
        json.dump({"db": db, "segments": segments}, f)
    print(f"{db}: 区切り表 {len(segments)} 区切り / 展開総量 {raw_total:,} "
          f"バイト（{time.time() - t0:.1f} 秒）", flush=True)
    db_tmp = os.path.join(DATA_DIR, db + "_index.sqlite.tmp")
    n, total = build_index(db, segments, man, db_tmp)
    os.rename(seg_tmp, os.path.join(DATA_DIR, db + "_segments.json"))
    os.rename(db_tmp, os.path.join(DATA_DIR, db + "_index.sqlite"))
    print(f"{db}: 索引完成 記事 {n:,} 件 / 本文 {total:,} バイト"
          f"（累計 {time.time() - t0:.1f} 秒）", flush=True)
    return "built"


if __name__ == "__main__":
    db = sys.argv[1]
    force = "--force" in sys.argv
    build(db, force)
