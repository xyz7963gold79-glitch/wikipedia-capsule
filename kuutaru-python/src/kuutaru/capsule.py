# -*- coding: utf-8 -*-
"""
クウタル・カプセル形式 v2

メガクラウドのカプセル形式（KCAP v1）を土台に、ブロックごとの
フラグ（圧縮・暗号化）と格納長を持つ形へ拡張した物。

形式（バイナリ）:
  magic        4バイト  "KCP2"
  version      1バイト  2
  capsule_id   16バイト
  block_count  4バイト  big-endian
  各ブロックの表: フラグ 1バイト + 格納長 4バイト + SHA-256 32バイト
                 （SHA-256 は「格納バイト列」に対して計算する。
                  圧縮・暗号化の後の姿に対する照合になるため、
                  復号・解凍なしで完全性を照合できる）
  payload      : 格納バイト列を連結したもの
  trailer      : カプセルの総和 32バイト
                 （Merkleルート = ブロック要約の連結の SHA-256）

ブロックの復元順は、暗号化を解く -> 圧縮を解く、の順（格納時は
圧縮 -> 暗号化）。元の長さはマニフェスト側の全体サイズと、各ブロックの
復元結果の連結で決まる。

層の分担: ブロック要約（Zトークンの要約部）の定義は符号化層
（codec.z_token / codec.check_z）に一本化し、本モジュールはそれを
使うだけにする。要約の値は従来どおり SHA-256（格納バイト列）であり、
カプセル形式のバイト列は変わらない。
"""
import hashlib
import struct

from . import codec as _codec

MAGIC = b"KCP2"
VERSION = 2
_HEADER = struct.Struct(">4sB16sI")
_U32 = struct.Struct(">I")
_ENTRY = struct.Struct(">BI")  # flags(1) + stored_len(4), その後に digest 32


def merkle_root(digests) -> bytes:
    if not digests:
        return hashlib.sha256(b"").digest()
    return hashlib.sha256(b"".join(digests)).digest()


def build_capsule(capsule_id: bytes, blocks) -> bytes:
    """blocks: (格納バイト列, フラグ) のリスト -> カプセルファイルのバイト列。"""
    assert len(capsule_id) == 16
    entries = []
    payload = bytearray()
    for stored, flags in blocks:
        digest = _codec.z_token(stored, _codec.symbol_count_of(len(stored)))[1]
        entries.append((flags, len(stored), digest))
        payload.extend(stored)
    root = merkle_root([d for _, _, d in entries])
    out = bytearray()
    out += _HEADER.pack(MAGIC, VERSION, capsule_id, len(entries))
    for flags, slen, d in entries:
        out += _ENTRY.pack(flags, slen)
        out += d
    out += payload
    out += root
    return bytes(out)


def parse_capsule(blob: bytes):
    """(capsule_id, [(格納バイト列, フラグ, digest), ...], merkle_root) を返す。
    形式が壊れていれば ValueError。"""
    if len(blob) < _HEADER.size + 32:
        raise ValueError("capsule too short")
    magic, version, capsule_id, block_count = _HEADER.unpack_from(blob, 0)
    if magic != MAGIC or version != VERSION:
        raise ValueError("bad capsule header")
    off = _HEADER.size
    entries = []
    for _ in range(block_count):
        if off + _ENTRY.size + 32 > len(blob):
            raise ValueError("capsule truncated in entry table")
        flags, slen = _ENTRY.unpack_from(blob, off)
        d = blob[off + _ENTRY.size: off + _ENTRY.size + 32]
        entries.append((flags, slen, d))
        off += _ENTRY.size + 32
    blocks = []
    for flags, slen, d in entries:
        if off + slen > len(blob):
            raise ValueError("capsule truncated in payload")
        blocks.append((blob[off:off + slen], flags, d))
        off += slen
    root = blob[off:off + 32]
    if len(root) != 32 or off + 32 != len(blob):
        raise ValueError("capsule size mismatch")
    return capsule_id, blocks, root


def verify_capsule(blob: bytes):
    """カプセル全体を照合する。
    戻り値: (ok, capsule_id, root, n_blocks, bad_block_index_or_None)。
    形式そのものが壊れている場合は例外を投げず
    (False, None, None, 0, -1) を返す（壊れた複製として扱える）。"""
    try:
        capsule_id, blocks, root = parse_capsule(blob)
    except (ValueError, struct.error, IndexError, OverflowError):
        return (False, None, None, 0, -1)
    for i, (stored, _flags, d) in enumerate(blocks):
        token = (_codec.symbol_count_of(len(stored)), d)
        if not _codec.check_z(stored, token):
            return (False, capsule_id, root, len(blocks), i)
    calc = merkle_root([d for _, _, d in blocks])
    if calc != root:
        return (False, capsule_id, root, len(blocks), -1)
    return (True, capsule_id, root, len(blocks), None)
