# -*- coding: utf-8 -*-
"""
変換層（レイヤ）: データが層を通る時に形を変える処理の単位。

Z方程式の ×（互具互融＝多層化・重畳）は、層が同じ座に重なる形として
読む。本エンジンでは、変換を1つの大きな処理ではなく、順序を持った
層の列として組み立て、復路は層を逆順に解く事で往路と一致させる。

各層は forward（往路）/ inverse（復路）の対を持ち、可逆である事が
採用の条件。可逆でない処理（要約だけを残す、等）は層にしない。

部品は既存の kuutaru ライブラリに拠る:
  - 四値符号化の定義（シンボル数 = バイト数 × 4、Zトークン）は
    kuutaru.codec の定義を使う。
  - 適応圧縮は kuutaru.codec.compress_block / decompress_block。
  - 暗号化は kuutaru.crypto（AES-256-GCM。自作の暗号はしない）。

正直な線引き:
  - 四値層はシンボルを1バイトずつに展開する実現のため、出力は
    入力の4倍に膨らむ。量を減らす層ではない（kuutaru 本体の
    詰め込み形＝4シンボル/バイトとはバイト表現が異なる）。
  - 圧縮層はブロックごとに圧縮を試し、小さくなる時だけ圧縮形に
    する適応圧縮であり、効かないデータは無圧縮のまま通る。
  - 暗号化層は流れ全体を一括で暗号化する。大きなデータの逐次処理は
    kuutaru.Vault の put_stream / get_stream と併せる形が本筋で、
    本層は変換アーキテクチャの層としての位置づけに限る。
"""
import struct

from kuutaru import codec, crypto

from .errors import ZEngineError


class Transform:
    """変換層の基底。forward / inverse の対で可逆である事。"""

    name = "transform"

    def forward(self, data: bytes) -> bytes:
        raise NotImplementedError

    def inverse(self, data: bytes) -> bytes:
        raise NotImplementedError

    def describe(self) -> dict:
        """封印マニフェストへ記録する、この層の名乗り。"""
        return {"name": self.name}


# ---------- 四値層 ----------

_EXPAND = [bytes(((b >> 6) & 3, (b >> 4) & 3, (b >> 2) & 3, b & 3))
           for b in range(256)]


class QuaternaryLayer(Transform):
    """四値符号化層: 1バイトを四値シンボル（0..3）4つへ展開する。

    シンボルの数え方は kuutaru.codec の定義（1バイト = 4シンボル、
    symbol_count_of）に拠る。往路は各シンボルを1バイトに置くため
    出力は入力の4倍。復路はシンボルの範囲（0..3）と総数（4の倍数）
    を照合してから詰め直す。
    """

    name = "quaternary"

    def forward(self, data: bytes) -> bytes:
        return b"".join(_EXPAND[b] for b in data)

    def inverse(self, data: bytes) -> bytes:
        if len(data) % 4 != 0:
            raise ZEngineError(
                "四値層: シンボル総数が4の倍数ではありません"
                f"（{len(data)}）")
        out = bytearray(len(data) // 4)
        for i in range(len(out)):
            s0 = data[4 * i]
            s1 = data[4 * i + 1]
            s2 = data[4 * i + 2]
            s3 = data[4 * i + 3]
            if s0 > 3 or s1 > 3 or s2 > 3 or s3 > 3:
                raise ZEngineError(
                    f"四値層: 範囲外のシンボルがあります（位置 {4 * i}）")
            out[i] = (s0 << 6) | (s1 << 4) | (s2 << 2) | s3
        return bytes(out)


# ---------- 圧縮層 ----------

_FRAME = struct.Struct(">BI")  # フラグ(1: 0=無圧縮, 1=圧縮) + 格納長(4)


class CompressLayer(Transform):
    """適応圧縮層: ブロック（64KiB）ごとに圧縮を試す。

    kuutaru.codec.compress_block が「小さくなる時だけ圧縮形」を
    返すため、層はブロックごとにフラグと格納長を前置きして束ねる。
    復路はフラグを見て解凍する。圧縮が効かないデータは無圧縮で
    通る（その場合この層はほぼ素通りで、枠の分だけ大きくなる）。
    """

    name = "compress"

    def forward(self, data: bytes) -> bytes:
        out = bytearray()
        for block in codec.iter_blocks(data):
            stored, did = codec.compress_block(block)
            out += _FRAME.pack(1 if did else 0, len(stored))
            out += stored
        return bytes(out)

    def inverse(self, data: bytes) -> bytes:
        out = bytearray()
        off = 0
        while off < len(data):
            if off + _FRAME.size > len(data):
                raise ZEngineError("圧縮層: フレームの表が途中で切れています")
            flag, slen = _FRAME.unpack_from(data, off)
            off += _FRAME.size
            blob = data[off:off + slen]
            if len(blob) != slen:
                raise ZEngineError("圧縮層: フレームの実体が途中で切れています")
            off += slen
            if flag == 1:
                out += codec.decompress_block(blob)
            elif flag == 0:
                out += blob
            else:
                raise ZEngineError(f"圧縮層: 未知のフラグです（{flag}）")
        return bytes(out)


# ---------- 暗号化層 ----------


class EncryptLayer(Transform):
    """暗号化層: AES-256-GCM（kuutaru.crypto）で流れ全体を包む。

    鍵は使う側が保持し、本層は鍵の値をどこにも書かない。封印
    マニフェストへ残るのは照合用の控え key_hint だけ（kuutaru と
    同じ扱い）。復号の失敗は kuutaru の CryptoError として上がる。
    """

    name = "encrypt"

    def __init__(self, key: bytes):
        self.key = crypto.validate_key(key)
        self._key_hint = crypto.key_hint(self.key)

    def forward(self, data: bytes) -> bytes:
        return crypto.encrypt_block(self.key, data)

    def inverse(self, data: bytes) -> bytes:
        return crypto.decrypt_block(self.key, data)

    def describe(self) -> dict:
        return {"name": self.name,
                "algorithm": crypto.ALGORITHM,
                "key_hint": self._key_hint}
