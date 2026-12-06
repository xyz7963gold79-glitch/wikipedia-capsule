# -*- coding: utf-8 -*-
"""
詰め込み方式（既存の4値技術の実用形）の確認

4値シンボルに2ビットずつ詰める（PAM4 / QPSK / QLCメモリの実際の使い方）。
シンボル数 = ビット数 / 2 になることを、実データで数えて確かめる。
Zトークン（総和トークン）はブロック64シンボルごとに1つ付ける。
"""
import hashlib

BLOCK = 64

def pack(data: bytes):
    syms = []
    for b in data:
        syms.append((b >> 6) & 3)
        syms.append((b >> 4) & 3)
        syms.append((b >> 2) & 3)
        syms.append(b & 3)
    out = []
    for j in range(0, len(syms), BLOCK):
        blk = syms[j:j+BLOCK]
        out.extend(blk)
        out.append(('Z', len(blk), hashlib.sha256(bytes(blk)).digest()[:2]))
    return out

def unpack(symbols, nbytes):
    vals = []
    blk = []
    for s in symbols:
        if isinstance(s, tuple):
            tag, n, d = s
            assert n == len(blk) and hashlib.sha256(bytes(blk)).digest()[:2] == d
            blk = []
        else:
            blk.append(s)
            vals.append(s)
    out = bytearray()
    for j in range(0, len(vals), 4):
        v = 0
        for s in vals[j:j+4]:
            v = (v << 2) | s
        out.append(v)
    return bytes(out[:nbytes])

with open('/home/hatch/workspace/your_files/多層多重電磁波放送技術・構想論文・岡崎幸雄.md', 'rb') as f:
    text = f.read()
syms = pack(text)
back = unpack(syms, len(text))
n_body = sum(1 for s in syms if not isinstance(s, tuple))
n_z = sum(1 for s in syms if isinstance(s, tuple))
print(f"入力 {len(text)} バイト = {len(text)*8} ビット")
print(f"本体シンボル {n_body}（= ビット数/2 = {len(text)*8//2}）、Zトークン {n_z}、総シンボル {len(syms)}")
print(f"シンボル数/ビット数 = {len(syms)/(len(text)*8):.3f}")
print(f"復号一致: {back == text}")
