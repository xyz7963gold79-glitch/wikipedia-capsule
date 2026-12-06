# -*- coding: utf-8 -*-
"""
クウタル四値符号の小さな実証デモ

記録にあるモデル（Meta AIスレッド2、2026-07-05）を、既存技術だけで再構成したもの。
- 信号は4種類: 0, 1, P(=0=1 パターントークン), Z(=総和トークン)
- 0 / 1      : ビットそのもの
- P (0=1)    : パターン 010 を1シンボルに置き換える代表シンボル（パターン圧縮）
- Z (総和)   : ブロックの末尾に置く総和トークン。ブロック内シンボル数と
               チェックサム（SHA-256の先頭2バイト）を持ち、検証に使う。
               情報カプセル（ZDOT）のMerkleルート／総合トラックにあたる役割を、
               小さな形で再現したもの。

可逆（ロスレス）であり、復号後に元データと一致することを確認する。
圧縮の効果はデータの内容（010パターンの頻度）に依存する。過大な主張はしない。
"""
import hashlib
import sys

BLOCK = 64  # 1ブロックあたりのシンボル数（Zトークンを除く）

def bits_of(data: bytes):
    for b in data:
        for i in range(7, -1, -1):
            yield (b >> i) & 1

def encode(data: bytes):
    """bytes -> シンボル列 [('0'|'1'|'P'|'Z', payload)]"""
    bits = list(bits_of(data))
    body = []
    i = 0
    while i < len(bits):
        if bits[i:i+3] == [0, 1, 0]:
            body.append('P')
            i += 3
        else:
            body.append(str(bits[i]))
            i += 1
    # 元のビット長は復号に必要（末尾の桁そろえのため）。先頭に長さ情報を持たせる代わりに、
    # デモではデータ長（バイト数）を別途渡す。
    out = []
    for j in range(0, len(body), BLOCK):
        blk = body[j:j+BLOCK]
        out.extend(blk)
        digest = hashlib.sha256(''.join(blk).encode()).digest()[:2]
        out.append(('Z', len(blk), digest))
    return out

def decode(symbols, nbytes: int) -> bytes:
    bits = []
    blk = []
    def flush_check(sym):
        tag, n, digest = sym
        assert tag == 'Z'
        assert n == len(blk), "block length mismatch"
        d = hashlib.sha256(''.join(blk).encode()).digest()[:2]
        assert d == digest, "checksum mismatch"
    for s in symbols:
        if isinstance(s, tuple):
            flush_check(s)
            blk = []
        else:
            blk.append(s)
            if s == 'P':
                bits.extend([0, 1, 0])
            else:
                bits.append(int(s))
    bits = bits[:nbytes * 8]
    out = bytearray()
    for j in range(0, len(bits), 8):
        v = 0
        for bit in bits[j:j+8]:
            v = (v << 1) | bit
        out.append(v)
    return bytes(out)

def report(name, data: bytes):
    symbols = encode(data)
    n_body = sum(1 for s in symbols if not isinstance(s, tuple))
    n_z = sum(1 for s in symbols if isinstance(s, tuple))
    n_p = sum(1 for s in symbols if s == 'P')
    back = decode(symbols, len(data))
    ok = (back == data)
    # 4値シンボルは1つで2ビット分の情報量。シンボル列をそのまま送る場合の換算ビット数
    equiv_bits = len(symbols) * 2
    print(f"[{name}] 入力 {len(data)} バイト = {len(data)*8} ビット")
    print(f"  本体シンボル {n_body}（うちPトークン {n_p}）、Zトークン {n_z}、総シンボル {len(symbols)}")
    print(f"  2ビット換算 {equiv_bits} ビット / 元の {len(data)*8} ビット = {equiv_bits/(len(data)*8):.3f}")
    print(f"  復号一致: {ok}")
    return ok

def main():
    all_ok = True
    # 1) 010パターンを多く含む合成データ（0xAA = 10101010 の繰り返し等）
    synth = bytes([0xAA] * 512) + bytes([0x55] * 512)
    all_ok &= report("合成データ（010/101繰返し）", synth)
    # 2) 実データ: 構想論文のテキスト
    with open('/home/hatch/workspace/your_files/多層多重電磁波放送技術・構想論文・岡崎幸雄.md', 'rb') as f:
        text = f.read()
    all_ok &= report("実データ（構想論文テキスト）", text)
    # 3) ランダムデータ（パターンが少ない場合）
    import random
    random.seed(42)
    rnd = bytes(random.randrange(256) for _ in range(2048))
    all_ok &= report("ランダムデータ", rnd)
    print("ALL ROUND-TRIP OK" if all_ok else "MISMATCH FOUND")
    return 0 if all_ok else 1

if __name__ == '__main__':
    sys.exit(main())
