# -*- coding: utf-8 -*-
"""
符号化層: 四値ブロック分割と、適応圧縮。

四値ブロック分割はクウタル・メガクラウドの codec.py と同じ考え方。
データを2ビットずつ四値シンボル（0..3）に詰める論理的な符号化で、
1バイト = 4シンボル。ブロック境界はシンボル数で数える。
総和トークン Z = (シンボル数, SHA-256 全32バイト) の定義は本モジュール
（符号化層）に一本化され、カプセル層（capsule.py）は z_token /
check_z を使って要約を作り・照らす。
なお本ライブラリのカプセル形式 v2 では、カプセルの表に載るのは
Z の要約部と格納長であり、シンボル数その物は格納しない
（メガクラウドの形式 v1 との違い。格納バイト列のシンボル数は
格納長から数え直せる）。
この符号化自体はデータ量を減らさない（保持形）。

圧縮は別段として追加した物で、ブロックごとに xz (LZMA) を試し、
実際に小さくなった時だけ圧縮形で格納する（適応圧縮）。
圧縮が効くかどうかはデータ依存であり、効かないデータでは無圧縮で
格納される。効率の主張は bench/ の実測に基づく（README参照）。
"""
import hashlib
import lzma

SYMBOLS_PER_BLOCK = 262144  # 256Ki シンボル = 64KiB の元データ
BLOCK_BYTES = SYMBOLS_PER_BLOCK // 4

FLAG_COMPRESSED = 1
FLAG_ENCRYPTED = 2


def z_token(block_bytes: bytes, symbol_count: int):
    """総和トークン（Z）: (シンボル数, SHA-256 全長)。"""
    return (symbol_count, hashlib.sha256(block_bytes).digest())


def check_z(block_bytes: bytes, token) -> bool:
    n, digest = token
    if len(block_bytes) * 4 != n:
        return False
    return hashlib.sha256(block_bytes).digest() == digest


def iter_blocks(data: bytes, block_bytes: int = BLOCK_BYTES):
    for j in range(0, len(data), block_bytes):
        yield data[j:j + block_bytes]


def symbol_count_of(nbytes: int) -> int:
    return nbytes * 4


_SAMPLE_BYTES = 8192
_SAMPLE_MARGIN = 0.95  # 見本が5%以上縮まないデータは圧縮を試みない


def compress_block(block: bytes):
    """(格納バイト列, 圧縮したか) を返す。圧縮して小さくなる時だけ圧縮形。

    先頭の見本（最大8KiB）で圧縮の効きを先に測り、効かないデータには
    全体の圧縮試行を行わない。bench の実測で、圧縮の効かない1MiBの
    ランダムデータへの無駄な試行が put を約2.3秒遅くしていたための
    対処（実測値は bench/results.json と README を参照）。
    """
    if not block:
        return block, False
    sample = block[:_SAMPLE_BYTES]
    probe = lzma.compress(sample, preset=6)
    if len(probe) >= len(sample) * _SAMPLE_MARGIN:
        return block, False
    comp = lzma.compress(block, preset=6)
    if len(comp) < len(block):
        return comp, True
    return block, False


def decompress_block(blob: bytes) -> bytes:
    return lzma.decompress(blob)
