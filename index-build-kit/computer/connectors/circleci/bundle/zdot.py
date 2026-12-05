# -*- coding: utf-8 -*-
"""
多層化圧縮プログラム ZDOT
ドット = 【{(0~∞)×Χ}≦∞】=Ζ をソフトウェアの単位として実装する。
  (0~∞) : ドットが内蔵する内容の範囲
  ×Χ    : ドットが内蔵する子ドットの数（層の分岐）
  ≦∞    : 内蔵を示す目次（ヘッダと根ドットの索引）
  =Ζ    : 内容全体の SHA-256 証明書（開けば全体がそのまま戻る）

層構造: ファイル → 根ドット（全体） → 題名ドット／ブロックドット（Χ=93）
        → 葉ドット（各ブロック内、証明書つき） → 記事（最内の中身）

使い方:
  python3 zdot.py build   （コーパスから .zdot を建造）
  python3 zdot.py stats
  python3 zdot.py verify  （全ドットの証明書とルートを検証）
  python3 zdot.py read <題名>
  python3 zdot.py search <語>  （題名検索）
"""
import hashlib
import json
import os
import struct
import sys

import zstandard as zstd

HERE = os.path.dirname(os.path.abspath(__file__))
CORPUS = os.path.join(HERE, "..", "ja-build", "corpus_ja.bin")
INDEX = os.path.join(HERE, "..", "ja-build", "corpus_ja.index.jsonl")
OUT = os.path.join(HERE, "nihongo.zdot")

BLOCK_ARTICLES = 16384
LEAF_ARTICLES = 512
DOT_HDR = 56  # magic4 + layer1 + comp1 + rsv2 + stored8 + raw8 + cert32


def varint(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def rd_varint(buf, pos):
    shift = 0
    val = 0
    while True:
        b = buf[pos]
        pos += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, pos
        shift += 7


def merkle(hashes):
    lv = list(hashes)
    while len(lv) > 1:
        lv = [hashlib.sha256(lv[i] + (lv[i + 1] if i + 1 < len(lv) else lv[i])).digest()
              for i in range(0, len(lv), 2)]
    return lv[0]


def make_dot(layer, raw, compress=True):
    """内容（raw）をドットに包む。証明書は raw に対する SHA-256。"""
    cert = hashlib.sha256(raw).digest()
    if compress:
        stored = zstd.ZstdCompressor(level=13).compress(raw)
        comp = 1
    else:
        stored = raw
        comp = 0
    hdr = b"ZDOT" + bytes([layer, comp]) + b"\0\0" + \
        struct.pack(">Q", len(stored)) + struct.pack(">Q", len(raw)) + cert
    return hdr + stored


def open_dot_at(f, off):
    f.seek(off)
    hdr = f.read(DOT_HDR)
    assert hdr[:4] == b"ZDOT", "ドットのマジック不正"
    layer, comp = hdr[4], hdr[5]
    (slen,) = struct.unpack(">Q", hdr[8:16])
    (rlen,) = struct.unpack(">Q", hdr[16:24])
    cert = hdr[24:56]
    stored = f.read(slen)
    if comp:
        raw = zstd.ZstdDecompressor().decompress(stored, max_output_size=rlen)
    else:
        raw = stored
    assert len(raw) == rlen
    return {"layer": layer, "cert": cert, "raw": raw, "total": DOT_HDR + slen}


# ---------------- build ----------------

def build():
    print("索引を読みます...", flush=True)
    entries = []
    with open(INDEX, encoding="utf-8") as jf:
        for line in jf:
            d = json.loads(line)
            entries.append((d["t"], d["o"], d["l"]))
    total = len(entries)
    print(f"記事 {total:,} 件", flush=True)
    corpus = open(CORPUS, "rb")
    out = open(OUT, "wb")
    out.write(b"\0" * 24)  # ファイルヘッダ（後で root の位置を書く）
    pos = 24
    blocks_meta = []
    nblocks = (total + BLOCK_ARTICLES - 1) // BLOCK_ARTICLES
    for bi in range(nblocks):
        chunk = entries[bi * BLOCK_ARTICLES:(bi + 1) * BLOCK_ARTICLES]
        # 葉に分ける
        leaves = []
        for li in range(0, len(chunk), LEAF_ARTICLES):
            part = chunk[li:li + LEAF_ARTICLES]
            start = part[0][1]
            end = part[-1][1] + part[-1][2]
            leaves.append((start, end - start))
        # ブロック raw を組む: nart, nleaf, 葉(長さ+証明), 記事目次, 本文
        head = bytearray()
        head += struct.pack(">I", len(chunk)) + struct.pack(">I", len(leaves))
        body_off = chunk[0][1]
        leaf_starts = []
        s = 0
        for (loff, llen) in leaves:
            corpus.seek(loff)
            data = corpus.read(llen)
            head += varint(llen) + hashlib.sha256(data).digest()
            leaf_starts.append(s)
            s += llen
        for ai, (t, o, l) in enumerate(chunk):
            leaf = ai // LEAF_ARTICLES
            within = (o - body_off) - leaf_starts[leaf]
            tb = t.encode("utf-8")
            head += varint(len(tb)) + tb + varint(leaf) + varint(within) + varint(l)
        corpus.seek(body_off)
        body = corpus.read(leaves[-1][0] + leaves[-1][1] - body_off)
        raw = bytes(head) + body
        dot = make_dot(2, raw, compress=True)
        cert = dot[24:56]
        out.write(dot)
        blocks_meta.append({"off": pos, "len": len(dot), "raw": len(raw),
                            "cert": cert, "n": len(chunk),
                            "first": chunk[0][0], "last": chunk[-1][0]})
        pos += len(dot)
        print(f"建造: ブロックドット {bi + 1}/{nblocks} 完了", flush=True)
    # 題名ドット
    titles_raw = "\n".join(t for t, _, _ in entries).encode("utf-8")
    tdot = make_dot(1, titles_raw, compress=True)
    titles_meta = {"off": pos, "len": len(tdot), "cert": tdot[24:56]}
    out.write(tdot)
    pos += len(tdot)
    print("題名ドット 完了", flush=True)
    # 根ドット（全体）: 子ドットの目次 + ルート証明
    root = bytearray()
    root += struct.pack(">Q", total)
    root += struct.pack(">Q", os.path.getsize(CORPUS))
    root += struct.pack(">I", len(blocks_meta))
    root += struct.pack(">Q", titles_meta["off"]) + struct.pack(">Q", titles_meta["len"])
    root += titles_meta["cert"]
    for bm in blocks_meta:
        root += struct.pack(">Q", bm["off"]) + struct.pack(">Q", bm["len"])
        root += struct.pack(">Q", bm["raw"]) + bm["cert"] + struct.pack(">I", bm["n"])
        fb = bm["first"].encode("utf-8")
        lb = bm["last"].encode("utf-8")
        root += varint(len(fb)) + fb + varint(len(lb)) + lb
    root_cert = merkle([bm["cert"] for bm in blocks_meta])
    root += root_cert
    rdot = make_dot(0, bytes(root), compress=False)
    root_off = pos
    out.write(rdot)
    pos += len(rdot)
    out.seek(0)
    out.write(b"ZDOTF1\0\0" + struct.pack(">Q", root_off) + struct.pack(">Q", len(rdot)))
    out.close()
    print(f"完成: {OUT} = {pos:,} バイト", flush=True)
    print(f"ルート証明（Merkle）: {root_cert.hex()}", flush=True)
    print(f"根ドットの証明書: {rdot[24:56].hex()}", flush=True)


# ---------------- read side ----------------

class ZDot:
    def __init__(self, path=OUT):
        self.f = open(path, "rb")
        hdr = self.f.read(24)
        assert hdr[:6] == b"ZDOTF1", "ファイル形式が違います"
        (self.root_off,) = struct.unpack(">Q", hdr[8:16])
        rd = open_dot_at(self.f, self.root_off)
        assert hashlib.sha256(rd["raw"]).digest() == rd["cert"], "根ドットの証明NG"
        raw = rd["raw"]
        p = 0
        (self.count,) = struct.unpack(">Q", raw[p:p + 8]); p += 8
        (self.body_total,) = struct.unpack(">Q", raw[p:p + 8]); p += 8
        (nb,) = struct.unpack(">I", raw[p:p + 4]); p += 4
        (toff,) = struct.unpack(">Q", raw[p:p + 8]); p += 8
        (tlen,) = struct.unpack(">Q", raw[p:p + 8]); p += 8
        self.titles = {"off": toff, "len": tlen, "cert": raw[p:p + 32]}; p += 32
        self.blocks = []
        for _ in range(nb):
            (off,) = struct.unpack(">Q", raw[p:p + 8]); p += 8
            (ln,) = struct.unpack(">Q", raw[p:p + 8]); p += 8
            (rl,) = struct.unpack(">Q", raw[p:p + 8]); p += 8
            cert = raw[p:p + 32]; p += 32
            (n,) = struct.unpack(">I", raw[p:p + 4]); p += 4
            fl, p = rd_varint(raw, p)
            first = raw[p:p + fl].decode("utf-8"); p += fl
            ll, p = rd_varint(raw, p)
            last = raw[p:p + ll].decode("utf-8"); p += ll
            self.blocks.append({"off": off, "len": ln, "raw": rl, "cert": cert,
                                "n": n, "first": first, "last": last})
        self.merkle = raw[p:p + 32]
        self._titles = None

    def titles_list(self):
        if self._titles is None:
            d = open_dot_at(self.f, self.titles["off"])
            assert d["cert"] == self.titles["cert"]
            self._titles = d["raw"].decode("utf-8").split("\n")
        return self._titles

    def block_raw(self, bi):
        bm = self.blocks[bi]
        d = open_dot_at(self.f, bm["off"])
        assert d["cert"] == bm["cert"], f"ブロック{bi}の証明NG"
        return d["raw"]

    @staticmethod
    def parse_block(raw):
        (nart,) = struct.unpack(">I", raw[:4])
        (nleaf,) = struct.unpack(">I", raw[4:8])
        p = 8
        leaves = []
        for _ in range(nleaf):
            ln, p = rd_varint(raw, p)
            cert = raw[p:p + 32]; p += 32
            leaves.append({"len": ln, "cert": cert})
        entries = []
        for _ in range(nart):
            tl, p = rd_varint(raw, p)
            title = raw[p:p + tl].decode("utf-8"); p += tl
            leaf, p = rd_varint(raw, p)
            off, p = rd_varint(raw, p)
            ln, p = rd_varint(raw, p)
            entries.append((title, leaf, off, ln))
        return leaves, entries, raw[p:]

    def read_article(self, title):
        titles = self.titles_list()
        try:
            gi = titles.index(title)
        except ValueError:
            return None
        bi = gi // BLOCK_ARTICLES
        leaves, entries, data = self.parse_block(self.block_raw(bi))
        starts = []
        s = 0
        for lf in leaves:
            starts.append(s)
            s += lf["len"]
        t, leaf, off, ln = entries[gi - bi * BLOCK_ARTICLES]
        assert t == title
        return data[starts[leaf] + off:starts[leaf] + off + ln].decode("utf-8")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "stats"
    if cmd == "build":
        build()
        return
    z = ZDot()
    if cmd == "stats":
        n_leaves = 0
        for bm in z.blocks:
            n_leaves += (bm["n"] + LEAF_ARTICLES - 1) // LEAF_ARTICLES
        print("=== 多層化圧縮プログラム ZDOT（日本語版Wikipedia） ===")
        print(f"層0 根ドット: 1 個（全体）")
        print(f"層1 題名ドット: 1 個 / ブロックドット: {len(z.blocks)} 個")
        print(f"層2 葉ドット: {n_leaves:,} 個")
        print(f"層3 記事: {z.count:,} 件（本文 {z.body_total:,} バイト）")
        print(f"ファイル: {os.path.getsize(OUT):,} バイト")
        print(f"ルート証明: {z.merkle.hex()}")
    elif cmd == "verify":
        for bi, bm in enumerate(z.blocks):
            raw = z.block_raw(bi)
            leaves, entries, data = z.parse_block(raw)
            starts = []
            s = 0
            for lf in leaves:
                starts.append(s)
                s += lf["len"]
            for lf, st in zip(leaves, starts):
                assert hashlib.sha256(data[st:st + lf["len"]]).digest() == lf["cert"], \
                    f"ブロック{bi}の葉の証明NG"
            print(f"検証: ブロックドット {bi + 1}/{len(z.blocks)} OK", flush=True)
        m = merkle([bm["cert"] for bm in z.blocks])
        print(f"ルート証明: {'一致' if m == z.merkle else '不一致'}")
        t = z.titles_list()
        print(f"題名ドット: OK（{len(t):,} 件）")
        print(f"検証完了: 記事 {z.count:,} 件")
    elif cmd == "read":
        x = z.read_article(sys.argv[2])
        if x is None:
            print("見つかりませんでした")
        else:
            print(f"題名: {sys.argv[2]}")
            print(x[:1000])
    elif cmd == "search":
        q = sys.argv[2]
        hits = [t for t in z.titles_list() if q in t]
        print(f"題名検索「{q}」: {len(hits):,} 件")
        for t in hits[:20]:
            print(f"  {t}")


if __name__ == "__main__":
    main()
