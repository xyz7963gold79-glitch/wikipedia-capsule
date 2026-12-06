# -*- coding: utf-8 -*-
"""
クウタル四値符号（詰め込み方式）

クウタル技術の再構成（kuutaru-reconstruction/packing_demo.py）で実証した
詰め込み方式を、大規模データ向けに整えたもの。

- データを2ビットずつ四値シンボル（0, 1, 0=1, すべて に対応する 0..3）に詰める。
  1バイト = 4シンボル。シンボル列はそのままバイト列として保持する
  （物理的な4値信号ではなく、論理的な符号化であることを設計書に明記）。
- ブロック（既定 256Ki シンボル = 64KiB）ごとに総和トークン（Z）を付ける。
  Z = (シンボル数, SHA-256(ブロックのバイト列))。
  再構成の開発Cでは要約は SHA-256 の先頭2バイトだったが、メガクラウドでは
  照合の強度を上げるため全32バイトを使う（仕様変更として設計書に明記）。
"""
import hashlib

SYMBOLS_PER_BLOCK = 262144  # 256Ki シンボル = 64KiB の元データ

def z_token(block_bytes: bytes, symbol_count: int):
    """総和トークン（Z）: (シンボル数, SHA-256 全長)。"""
    return (symbol_count, hashlib.sha256(block_bytes).digest())

def check_z(block_bytes: bytes, token) -> bool:
    n, digest = token
    if len(block_bytes) * 4 != n:
        return False
    return hashlib.sha256(block_bytes).digest() == digest

def iter_blocks(data: bytes, symbols_per_block: int = SYMBOLS_PER_BLOCK):
    """bytes -> ブロックのバイト列（= シンボル列の保持形）を順に返す。

    詰め込み方式では元データのバイト列がそのままシンボル列の保持形になる
    （1バイトに4シンボル）。ブロック境界はシンボル数で数える。
    """
    block_bytes_len = symbols_per_block // 4
    for j in range(0, len(data), block_bytes_len):
        yield data[j:j + block_bytes_len]

def symbol_count_of(nbytes: int) -> int:
    return nbytes * 4
