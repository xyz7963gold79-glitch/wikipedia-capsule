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


_SAMPLE_MARGIN = 0.95  # 見本が5%以上縮まないデータは圧縮を試みない
_PROBE_SEGMENTS = 3          # 見本を取る区間の数（先頭・中央・末尾）
_PROBE_SEGMENT_BYTES = 2048  # 1区間の最大バイト数
_PROBE_EXACT_BYTES = 6144    # この大きさ以下のブロックは全体を見本にする
_PROBE_PRESET = 1            # 見本判定専用の軽い圧縮設定（本圧縮は preset 6）


def probe_sample(block: bytes) -> bytes:
    """圧縮の効きを測るための見本を取り出す（v0.2で多点化）。

    v0.1 は先頭8KiBだけを見ていたため、先頭と後半で性質の違うデータで
    判定を誤る余地があった。v0.2 ではブロックが大きい場合、先頭・中央・
    末尾の3区間（各最大2KiB）をつないだものを見本にする。小さい
    ブロック（6KiB以下）は全体をそのまま見本にする（判定が正確になる）。
    見本の圧縮は判定専用の軽い設定（preset 1）で行い、判定その物の
    コストを下げる。当たり外れとコストの実測比較は bench/bench_v02.py
    （60ブロックの評価集合で v0.1 の誤判定24件 -> v0.2 は0件、判定の
    合計時間は約3分の1）。
    """
    n = len(block)
    if n <= _PROBE_EXACT_BYTES:
        return block
    seg = _PROBE_SEGMENT_BYTES
    mid = n // 2
    parts = [
        block[:seg],
        block[mid - seg // 2: mid + seg // 2],
        block[n - seg:],
    ]
    return b"".join(parts)


def sample_ratio(block: bytes) -> float:
    """見本の圧縮率（圧縮後の長さ / 見本の長さ）。小さいほど効く。"""
    sample = probe_sample(block)
    if not sample:
        return 1.0
    probe = lzma.compress(sample, preset=_PROBE_PRESET)
    return len(probe) / len(sample)


def probe_compressible(block: bytes) -> bool:
    """見本判定: ブロック全体の圧縮を試みる価値があるかどうか。"""
    if not block:
        return False
    return sample_ratio(block) < _SAMPLE_MARGIN


def compress_block(block: bytes):
    """(格納バイト列, 圧縮したか) を返す。圧縮して小さくなる時だけ圧縮形。

    見本（v0.2では先頭・中央・末尾の多点見本）で圧縮の効きを先に測り、
    効かないデータには全体の圧縮試行を行わない。bench の実測で、
    圧縮の効かない1MiBのランダムデータへの無駄な試行が put を約2.3秒
    遅くしていたための対処（実測値は bench/results.json と README を
    参照）。見本判定の当たり外れの実測比較は bench/bench_v02.py。
    """
    if not block:
        return block, False
    if not probe_compressible(block):
        return block, False
    comp = lzma.compress(block, preset=6)
    if len(comp) < len(block):
        return comp, True
    return block, False


def decompress_block(blob: bytes) -> bytes:
    return lzma.decompress(blob)
