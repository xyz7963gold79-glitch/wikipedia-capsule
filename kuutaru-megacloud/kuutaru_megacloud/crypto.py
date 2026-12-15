# -*- coding: utf-8 -*-
"""
暗号化（v0.4.0で追加）

保存するブロックを、置く前に暗号化する。方式は標準的で実績のある
AES-256-GCM（認証つき暗号）のみを使い、自作の暗号はしない。
実装は cryptography パッケージの AESGCM に任せる。

鍵の扱い:
- 鍵は32バイト（256ビット）。利用する側が保持し、このソフトウェアは
  鍵の値をディスクへ書かない（メモリ上でのみ使う）。
- 鍵の受け渡しは、環境変数や鍵ファイル（利用者が管理する場所）経由。
  マニフェストには鍵その物ではなく、鍵の照合用の控え（SHA-256 の
  先頭16桁＝key_hint）だけを記録する。違う鍵で取り出そうとすると、
  復号の前にその時点で分かる。

暗号化の単位はブロック（層2）。ブロックごとに nonce（12バイト、
毎回ランダム）を付け、暗号文＋認証タグ（16バイト）をブロックの
バイト列としてカプセルへ格納する。総和トークン Z と Merkleルートは
暗号文に対して計算されるため、verify / prove は鍵なしでも
「置かれた物の完全性」を照合できる。平文の完全性は、get の時に
復号してから全体の SHA-256 で照合する（従来どおり）。
"""
import base64
import hashlib
import os

ALGORITHM = "AES-256-GCM"
KEY_LEN = 32
NONCE_LEN = 12
TAG_LEN = 16


class CryptoError(Exception):
    pass


def _aesgcm(key: bytes):
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as e:
        raise CryptoError(
            "暗号化には cryptography パッケージが必要です"
            "（python3 -m pip install cryptography）") from e
    return AESGCM(key)


def validate_key(key: bytes) -> bytes:
    if not isinstance(key, (bytes, bytearray)) or len(key) != KEY_LEN:
        raise CryptoError(
            f"暗号化の鍵は{KEY_LEN}バイトである必要があります"
            "（enckeygen で作った鍵を使ってください）")
    return bytes(key)


def generate_key() -> bytes:
    return os.urandom(KEY_LEN)


def key_to_text(key: bytes) -> str:
    """鍵ファイル・環境変数で渡すための Base64 表記。"""
    return base64.b64encode(validate_key(key)).decode("ascii")


def key_from_text(text: str) -> bytes:
    try:
        raw = base64.b64decode((text or "").strip(), validate=True)
    except Exception as e:
        raise CryptoError("鍵の表記（Base64）が読めません") from e
    return validate_key(raw)


def key_hint(key: bytes) -> str:
    """鍵の照合用の控え（鍵その物ではない）。マニフェストへ記録する。"""
    return hashlib.sha256(validate_key(key)).hexdigest()[:16]


def encrypt_block(key: bytes, plaintext: bytes) -> bytes:
    """1ブロックを暗号化する。戻り値 = nonce(12) + 暗号文 + タグ(16)。"""
    key = validate_key(key)
    nonce = os.urandom(NONCE_LEN)
    ct = _aesgcm(key).encrypt(nonce, bytes(plaintext), None)
    return nonce + ct


def decrypt_block(key: bytes, blob: bytes) -> bytes:
    """encrypt_block の戻り値を復号する。鍵が違う・改ざんされていれば
    CryptoError（GCM の認証タグで検出する）。"""
    key = validate_key(key)
    if len(blob) < NONCE_LEN + TAG_LEN:
        raise CryptoError("暗号化ブロックが短すぎます")
    nonce, ct = blob[:NONCE_LEN], blob[NONCE_LEN:]
    try:
        return _aesgcm(key).decrypt(nonce, ct, None)
    except Exception as e:
        raise CryptoError(
            "復号に失敗しました（鍵が違うか、データが壊れています）") from e
