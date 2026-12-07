# -*- coding: utf-8 -*-
"""
クウタル・カプセル形式

多層多重の構造:
  層0（索引層）  : マニフェスト（megacloud.py が管理）。全体の目次と証明。
  層1（カプセル層）: 本モジュール。ブロックを束ね、束の総和（Merkleルート）を持つ。
  層2（ブロック層）: codec.py。四値符号化されたブロックと、ブロックごとの Z。

カプセルファイルの形式（バイナリ）:
  magic        4バイト  "KCAP"
  version      1バイト  1
  capsule_id   16バイト
  block_count  4バイト  big-endian
  各ブロック   : シンボル数 4バイト + SHA-256 32バイト   （= Zトークンの並び）
  payload      : ブロックのバイト列を連結したもの
  trailer      : カプセルの総和 32バイト（Merkleルート = ブロック要約の連結の SHA-256）

Merkleルートは ZDOT の証明の仕組みと同じ考え方（葉 = ブロック要約、
ルート = その連結のハッシュ）。
"""
import hashlib
import struct

MAGIC = b"KCAP"
VERSION = 1
_HEADER = struct.Struct(">4sB16sI")
_U32 = struct.Struct(">I")

def merkle_root(digests) -> bytes:
    if not digests:
        return hashlib.sha256(b"").digest()
    return hashlib.sha256(b"".join(digests)).digest()

def build_capsule(capsule_id: bytes, blocks) -> bytes:
    """blocks: バイト列のリスト -> カプセルファイルのバイト列。"""
    assert len(capsule_id) == 16
    tokens = []
    payload = bytearray()
    for b in blocks:
        tokens.append((len(b) * 4, hashlib.sha256(b).digest()))
        payload.extend(b)
    root = merkle_root([d for _, d in tokens])
    out = bytearray()
    out += _HEADER.pack(MAGIC, VERSION, capsule_id, len(tokens))
    for n, d in tokens:
        out += _U32.pack(n)
        out += d
    out += payload
    out += root
    return bytes(out)

def parse_capsule(blob: bytes):
    """カプセルを読み、(capsule_id, [(block_bytes, z_token), ...], merkle_root) を返す。
    形式が壊れていれば ValueError。"""
    if len(blob) < _HEADER.size + 32:
        raise ValueError("capsule too short")
    magic, version, capsule_id, block_count = _HEADER.unpack_from(blob, 0)
    if magic != MAGIC or version != VERSION:
        raise ValueError("bad capsule header")
    off = _HEADER.size
    tokens = []
    for _ in range(block_count):
        if off + 36 > len(blob):
            raise ValueError("capsule truncated in token table")
        (n,) = _U32.unpack_from(blob, off)
        d = blob[off + 4: off + 36]
        tokens.append((n, d))
        off += 36
    blocks = []
    for n, d in tokens:
        blen = n // 4
        if off + blen > len(blob):
            raise ValueError("capsule truncated in payload")
        blocks.append((blob[off:off + blen], (n, d)))
        off += blen
    root = blob[off:off + 32]
    if len(root) != 32 or off + 32 != len(blob):
        raise ValueError("capsule size mismatch")
    return capsule_id, blocks, root

def verify_capsule(blob: bytes):
    """カプセル全体を照合する。
    戻り値: (ok, capsule_id, root, n_blocks, bad_block_index_or_None)

    形式そのものが壊れている場合（ヘッダの破損、途中で切れたデータ等）は
    例外を投げず、(False, None, None, 0, -1) を返す。呼び出し側は
    「壊れた複製」として扱い、健全な複製へ切り替えられる。
    （2026-12-07 修正：従来は parse_capsule の ValueError がそのまま
    呼び出し側へ伝わり、複製の切り替えができずに落ちていた。）"""
    try:
        capsule_id, blocks, root = parse_capsule(blob)
    except (ValueError, struct.error, IndexError, OverflowError):
        return (False, None, None, 0, -1)
    for i, (bdata, token) in enumerate(blocks):
        n, d = token
        if len(bdata) * 4 != n or hashlib.sha256(bdata).digest() != d:
            return (False, capsule_id, root, len(blocks), i)
    calc = merkle_root([token[1] for _, token in blocks])
    if calc != root:
        return (False, capsule_id, root, len(blocks), -1)
    return (True, capsule_id, root, len(blocks), None)
