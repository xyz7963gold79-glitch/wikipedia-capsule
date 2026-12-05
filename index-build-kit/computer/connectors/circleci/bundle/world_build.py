# -*- coding: utf-8 -*-
"""
全世界版 ZDOT 建造（言語ごと、ストリーミング、再開可能）
使い方: python3 world_build.py <dbname> <dump.xml.bz2>
ダンプを読みながら記事をブロックに詰め、<dbname>.zdot を直接作る（中間コーパスを作らない）。
完成後、その言語の総合ドット <dbname>.sougou.zdot も作る。

再開の仕組み（2026-11-16 追加）: ブロックを1つ書き終えるごとに
<dbname>.buildstate.json へ進捗を保存し、題名は <dbname>.titles.tmp へ追記する。
VM再起動で殺されても、次回は完了したブロックを飛ばして続きから建造する。
（英語版の建造は数時間級で、VMの約2時間の稼働枠では1回で終わらないため）
"""
import bz2
import hashlib
import json
import os
import re
import struct
import sys
import time
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.expanduser("~/workspace/z-wikipedia/zdot"))
from zdot import make_dot, merkle, varint, DOT_HDR  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
NS = "{http://www.mediawiki.org/xml/export-0.11/}"
BLOCK_ARTICLES = 16384
LEAF_ARTICLES = 512

NS_PREFIX = ("File|Image|Media|Category|ファイル|画像|カテゴリ|カテゴリー|"
             "Datei|Bild|Kategorie|Fichier|Catégorie|Archivo|Categoría|"
             "Ficheiro|Categoria|Файл|Категория|Изображение|파일|분류|"
             "分类|分類|文件|Plik|Grafika|Soubor|Kategorie|Dosya|Kategori|Resim")


def strip_wikitext(s):
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)
    s = re.sub(r"<ref[^>]*>.*?</ref>", "", s, flags=re.S)
    s = re.sub(r"<ref[^>]*/>", "", s)
    s = re.sub(r"<[^>]+>", "", s)
    for _ in range(6):
        s2 = re.sub(r"\{\{[^{}]*\}\}", "", s)
        if s2 == s:
            break
        s = s2
    s = re.sub(r"\{\{.*?\}\}", "", s, flags=re.S)
    s = re.sub(r"\[\[(?:" + NS_PREFIX + r"):[^\]]*\]\]", "", s)
    s = re.sub(r"\[\[[^|\]]*\|([^\]]*)\]\]", r"\1", s)
    s = re.sub(r"\[\[([^\]]*)\]\]", r"\1", s)
    s = re.sub(r"\[https?://[^ \]]+ ([^\]]*)\]", r"\1", s)
    s = re.sub(r"https?://\S+", "", s)
    s = re.sub(r"'{2,3}", "", s)
    s = re.sub(r"^={1,6}\s*(.*?)\s*={1,6}$", r"\1", s, flags=re.M)
    s = re.sub(r"^\*+\s*", "", s, flags=re.M)
    s = re.sub(r"^#+\s*", "", s, flags=re.M)
    s = re.sub(r"^[:;]+\s*", "", s, flags=re.M)
    s = re.sub(r"__\w+__", "", s)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def build_block(chunk):
    """chunk: [(title, bytes), ...] → ブロック raw（zdot と同一レイアウト）"""
    leaves = []
    for li in range(0, len(chunk), LEAF_ARTICLES):
        part = chunk[li:li + LEAF_ARTICLES]
        leaves.append(b"".join(b for _, b in part))
    head = bytearray()
    head += struct.pack(">I", len(chunk)) + struct.pack(">I", len(leaves))
    leaf_starts = []
    s = 0
    for lb in leaves:
        head += varint(len(lb)) + hashlib.sha256(lb).digest()
        leaf_starts.append(s)
        s += len(lb)
    pos_in_body = 0
    offsets = []
    for _, b in chunk:
        offsets.append(pos_in_body)
        pos_in_body += len(b)
    for ai, (t, b) in enumerate(chunk):
        leaf = ai // LEAF_ARTICLES
        within = offsets[ai] - leaf_starts[leaf]
        tb = t.encode("utf-8")
        head += varint(len(tb)) + tb + varint(leaf) + varint(within) + varint(len(b))
    return bytes(head) + b"".join(b for _, b in chunk)


def save_state(state_path, state):
    tmp = state_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False)
    os.rename(tmp, state_path)


def main():
    dbname, dump = sys.argv[1], sys.argv[2]
    out_path = os.path.join(HERE, "langs", dbname + ".zdot")
    tmp_path = out_path + ".tmp"
    state_path = os.path.join(HERE, "langs", dbname + ".buildstate.json")
    titles_path = os.path.join(HERE, "langs", dbname + ".titles.tmp")

    blocks_meta = []
    total_bytes = 0
    articles_done = 0  # 完了ブロックに収まった記事数（= 再開時に飛ばす数）
    pos = 24
    resume = False
    resume_off = None
    if os.path.exists(tmp_path) and os.path.exists(state_path) and os.path.exists(titles_path):
        try:
            st = json.load(open(state_path, encoding="utf-8"))
            if os.path.getsize(tmp_path) == st["pos"]:
                with open(titles_path, "rb") as tf:
                    n_titles = tf.read().count(b"\n")
                if n_titles == st["articles_done"]:
                    blocks_meta = st["blocks_meta"]
                    total_bytes = st["total_bytes"]
                    articles_done = st["articles_done"]
                    pos = st["pos"]
                    resume_off = st.get("stream_off")
                    resume = True
        except Exception:
            resume = False
    if resume:
        out = open(tmp_path, "r+b")
        out.seek(pos)
        if resume_off:
            print(f"再開（オフセット {resume_off:,}）: 完了済みブロック {len(blocks_meta)} / 記事 {articles_done:,} 件から続きを建造",
                  flush=True)
        else:
            print(f"再開: 完了済みブロック {len(blocks_meta)} / 記事 {articles_done:,} 件から続きを建造",
                  flush=True)
    else:
        out = open(tmp_path, "wb")
        out.write(b"\0" * 24)
        pos = 24
        with open(titles_path, "wb"):
            pass
        if os.path.exists(state_path):
            os.remove(state_path)
    cur_off = resume_off or 0  # 展開ストリームの現在位置（最後に読み終えたページの末尾）
    titles_f = open(titles_path, "ab")
    chunk = []
    accepted_seen = 0  # この実行で数えた受付記事数（再開時のスキップ判定用）

    def flush():
        nonlocal pos, chunk, articles_done, total_bytes
        if not chunk:
            return
        raw = build_block(chunk)
        dot = make_dot(2, raw, compress=True)
        out.write(dot)
        out.flush()
        os.fsync(out.fileno())
        blocks_meta.append({"off": pos, "len": len(dot), "raw": len(raw),
                            "cert": dot[24:56].hex(), "n": len(chunk),
                            "first": chunk[0][0], "last": chunk[-1][0]})
        pos += len(dot)
        articles_done += len(chunk)
        titles_f.write(("\n".join(t for t, _ in chunk) + "\n").encode("utf-8"))
        titles_f.flush()
        os.fsync(titles_f.fileno())
        save_state(state_path, {"pos": pos, "articles_done": articles_done,
                                "total_bytes": total_bytes, "blocks_meta": blocks_meta,
                                "stream_off": cur_off})
        print(f"  ブロック {len(blocks_meta)} 完了（記事 {articles_done:,} 件）", flush=True)
        chunk = []

    def page_iter(f, start_off):
        """展開ストリームを <page>...</page> 単位で切り出して (page_bytes, end_off) を返す。
        ページ境界の正確なオフセットが分かるので、再開時は seek で一気に飛べる。
        本文中の </page> は XML エスケープされるため、バイト列の単純検索で安全に切れる。"""
        buf = b""
        base = start_off
        while True:
            data = f.read(1 << 20)
            if not data:
                return
            buf += data
            while True:
                i = buf.find(b"<page>")
                if i < 0:
                    keep = 5
                    if len(buf) > keep:
                        base += len(buf) - keep
                        buf = buf[-keep:]
                    break
                j = buf.find(b"</page>", i)
                if j < 0:
                    if i > 0:
                        base += i
                        buf = buf[i:]
                    break
                end = j + 7
                page = buf[i:end]
                page_end = base + end
                base += end
                buf = buf[end:]
                yield page, page_end

    skip_mode = not (resume and resume_off)
    with bz2.BZ2File(dump) as f:
        start_off = 0
        if not skip_mode:
            f.seek(resume_off)
            start_off = resume_off
        for page_bytes, page_end in page_iter(f, start_off):
            cur_off = page_end
            head = page_bytes[:page_bytes.find(b">") + 1]
            if b"xmlns" not in head:
                page_bytes = re.sub(
                    rb"<page(\s[^>]*)?>",
                    rb'<page\1 xmlns="http://www.mediawiki.org/xml/export-0.11/">',
                    page_bytes, count=1)
            try:
                elem = ET.fromstring(page_bytes)
            except ET.ParseError:
                continue
            ns_el = elem.find(NS + "ns")
            if ns_el is None or ns_el.text != "0":
                continue
            if elem.find(NS + "redirect") is not None:
                continue
            title_el = elem.find(NS + "title")
            text_el = elem.find(NS + "revision/" + NS + "text")
            if title_el is None or text_el is None or not text_el.text:
                continue
            text = strip_wikitext(text_el.text)
            if len(text) < 50:
                continue
            accepted_seen += 1
            if skip_mode and accepted_seen <= articles_done:
                continue  # 再開（オフセット無し）: 完了ブロック分は飛ばす
            b = text.encode("utf-8")
            chunk.append((title_el.text, b))
            total_bytes += len(b)
            if len(chunk) >= BLOCK_ARTICLES:
                flush()
    flush()
    titles_f.close()
    total = articles_done
    # 題名ドット（題名ファイルは1行1題名・末尾改行あり → 結合形に戻す）
    with open(titles_path, "rb") as tf:
        traw = tf.read()
    if traw.endswith(b"\n"):
        traw = traw[:-1]
    tdot = make_dot(1, traw, compress=True)
    titles_meta = {"off": pos, "len": len(tdot), "cert": tdot[24:56]}
    out.write(tdot)
    pos += len(tdot)
    # 条件ドット（拡張形: 制限の有数・条件による有数を全体の内側に入れる）
    _sv = os.statvfs(HERE)
    cond = {
        "format": "ZDOTF1+C1",
        "source": "build",
        "dbname": dbname,
        "limits": {"block_articles": BLOCK_ARTICLES, "leaf_articles": LEAF_ARTICLES,
                   "min_text_chars": 50,
                   "disk_total_bytes": _sv.f_blocks * _sv.f_frsize,
                   "disk_guard_multiplier": 1.6,
                   "disk_guard_extra_bytes": 3000000000},
        "conditions": {"dump_bytes": os.path.getsize(dump),
                       "queue_rank": os.environ.get("ZDOT_QUEUE_RANK"),
                       "queue_total": os.environ.get("ZDOT_QUEUE_TOTAL"),
                       "built_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                       "stream_off_final": cur_off,
                       "builder": "world_build.py (offset-resume + conditions)"},
    }
    cond_raw = json.dumps(cond, ensure_ascii=False, sort_keys=True).encode("utf-8")
    cdot = make_dot(3, cond_raw, compress=True)
    cond_meta = {"off": pos, "len": len(cdot), "cert": cdot[24:56]}
    out.write(cdot)
    pos += len(cdot)
    # 根ドット
    root = bytearray()
    root += struct.pack(">Q", total)
    root += struct.pack(">Q", total_bytes)
    root += struct.pack(">I", len(blocks_meta))
    root += struct.pack(">Q", titles_meta["off"]) + struct.pack(">Q", titles_meta["len"])
    root += titles_meta["cert"]
    for bm in blocks_meta:
        root += struct.pack(">Q", bm["off"]) + struct.pack(">Q", bm["len"])
        root += struct.pack(">Q", bm["raw"]) + bytes.fromhex(bm["cert"]) + struct.pack(">I", bm["n"])
        fb = bm["first"].encode("utf-8")
        lb = bm["last"].encode("utf-8")
        root += varint(len(fb)) + fb + varint(len(lb)) + lb
    root_cert = merkle([bytes.fromhex(bm["cert"]) for bm in blocks_meta])
    root += root_cert
    # 拡張形: 条件ドットへの参照を根の末尾に含め、証明の連なりの対象にする
    root += struct.pack(">Q", cond_meta["off"]) + struct.pack(">Q", cond_meta["len"]) + cond_meta["cert"]
    rdot = make_dot(0, bytes(root), compress=False)
    root_off = pos
    out.write(rdot)
    pos += len(rdot)
    out.seek(0)
    out.write(b"ZDOTF1\0\0" + struct.pack(">Q", root_off) + struct.pack(">Q", len(rdot)))
    out.close()
    os.rename(tmp_path, out_path)
    for p in (state_path, titles_path):
        if os.path.exists(p):
            os.remove(p)
    print(f"完成: {out_path} = {pos:,} バイト / 記事 {total:,} 件 / 本文 {total_bytes:,} バイト", flush=True)
    print(f"ルート証明: {root_cert.hex()}", flush=True)

    # 総合ドット（その言語の総合トラック）
    h = hashlib.sha256()
    with open(out_path, "rb") as f:
        for c in iter(lambda: f.read(1 << 22), b""):
            h.update(c)
    manifest = (b"SOUGOU" + h.digest() + struct.pack(">Q", pos)
                + struct.pack(">Q", total) + root_cert)
    sdot = make_dot(0, manifest, compress=False)
    spath = os.path.join(HERE, "langs", dbname + ".sougou.zdot")
    with open(spath, "wb") as f:
        f.write(sdot)
    print(f"総合トラック: {spath} = {len(sdot):,} バイト", flush=True)
    result = {"dbname": dbname, "articles": total, "body_bytes": total_bytes,
              "zdot_bytes": pos, "sougou_bytes": len(sdot),
              "merkle": root_cert.hex(), "file_sha256": h.hexdigest()}
    with open(os.path.join(HERE, "langs", dbname + ".json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    print("RESULT " + json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
