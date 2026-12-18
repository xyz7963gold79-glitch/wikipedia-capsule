# -*- coding: utf-8 -*-
"""
暗号化: AES-256-GCM（認証つき暗号）のみ。自作の暗号はしない。
実装は cryptography パッケージの AESGCM に任せる。

クウタル・メガクラウド v0.4.0 の crypto.py と同じ方式・同じ鍵の扱い
（鍵は32バイト、使う側が保持し、ライブラリは鍵の値をディスクへ書かない。
マニフェストには照合用の控え key_hint = SHA-256 先頭16桁だけを記録する）。
ブロックごとに nonce（12バイト、毎回ランダム）を付け、暗号文＋認証タグ
（16バイト）を格納する。照合（Zトークン・Merkleルート）は暗号文に対して
計算されるため、verify / prove は鍵なしで可能。
"""
import base64
import hashlib
import os

from .errors import CryptoError

ALGORITHM = "AES-256-GCM"
KEY_LEN = 32
NONCE_LEN = 12
TAG_LEN = 16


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
        raise CryptoError(f"暗号化の鍵は{KEY_LEN}バイトである必要があります")
    return bytes(key)


def generate_key() -> bytes:
    return os.urandom(KEY_LEN)


def key_to_text(key: bytes) -> str:
    return base64.b64encode(validate_key(key)).decode("ascii")


def key_from_text(text: str) -> bytes:
    try:
        raw = base64.b64decode((text or "").strip(), validate=True)
    except Exception as e:
        raise CryptoError("鍵の表記（Base64）が読めません") from e
    return validate_key(raw)


def key_hint(key: bytes) -> str:
    return hashlib.sha256(validate_key(key)).hexdigest()[:16]


# ---------- 鍵の保管・受け渡しの定型（v0.2で追加） ----------
#
# 鍵その物は使う側が保持する原則は変えないが、保管と受け渡しの定型を
# ライブラリ側で用意する。鍵を平文でディスクへ書く形にはしない。
#   - save_key_file / load_key_file: パスフレーズから scrypt で導いた
#     鍵で、鍵その物を AES-256-GCM で包んで JSON ファイルに書く。
#     ファイルに残るのは包まれた姿と key_hint（照合用）だけ。
#   - key_from_env: 環境変数（Base64表記）から鍵を読む。ファイルに
#     残したくない運用向けの受け渡し口。

import json as _json

KEYFILE_FORMAT = "kuutaru-keyfile/1"
_SCRYPT_N = 2 ** 14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SALT_LEN = 16


def _pass_bytes(passphrase) -> bytes:
    if isinstance(passphrase, str):
        return passphrase.encode("utf-8")
    if isinstance(passphrase, (bytes, bytearray)):
        return bytes(passphrase)
    raise CryptoError("パスフレーズは文字列かバイト列で渡してください")


def _derive(passphrase, salt: bytes) -> bytes:
    return hashlib.scrypt(_pass_bytes(passphrase), salt=salt,
                          n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P,
                          dklen=KEY_LEN)


def save_key_file(path: str, key: bytes, passphrase) -> dict:
    """鍵をパスフレーズで包んでファイルへ書く。戻り値は書いた内容の要約。

    鍵その物は平文では書かない。ファイルには導出用の塩、nonce、
    包まれた鍵（暗号文）、key_hint のみが残る。
    """
    import base64 as _b64
    key = validate_key(key)
    salt = os.urandom(_SALT_LEN)
    wrap = _derive(passphrase, salt)
    nonce = os.urandom(NONCE_LEN)
    ct = _aesgcm(wrap).encrypt(nonce, key, None)
    doc = {
        "format": KEYFILE_FORMAT,
        "kdf": {"name": "scrypt", "n": _SCRYPT_N, "r": _SCRYPT_R,
                "p": _SCRYPT_P,
                "salt": _b64.b64encode(salt).decode("ascii")},
        "wrap": {"algorithm": ALGORITHM,
                 "nonce": _b64.b64encode(nonce).decode("ascii"),
                 "ciphertext": _b64.b64encode(ct).decode("ascii")},
        "key_hint": key_hint(key),
    }
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        _json.dump(doc, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return {"path": path, "format": KEYFILE_FORMAT,
            "key_hint": doc["key_hint"]}


def load_key_file(path: str, passphrase) -> bytes:
    """save_key_file で書いたファイルから鍵を取り出す。

    パスフレーズが違う・ファイルが壊れている場合は CryptoError。
    """
    import base64 as _b64
    try:
        with open(path, encoding="utf-8") as f:
            doc = _json.load(f)
    except (OSError, ValueError) as e:
        raise CryptoError(f"鍵ファイルが読めません: {path}") from e
    if doc.get("format") != KEYFILE_FORMAT:
        raise CryptoError("鍵ファイルの形式が合いません")
    try:
        kdf = doc["kdf"]
        salt = _b64.b64decode(kdf["salt"], validate=True)
        nonce = _b64.b64decode(doc["wrap"]["nonce"], validate=True)
        ct = _b64.b64decode(doc["wrap"]["ciphertext"], validate=True)
        wrap = hashlib.scrypt(
            _pass_bytes(passphrase), salt=salt,
            n=int(kdf["n"]), r=int(kdf["r"]), p=int(kdf["p"]),
            dklen=KEY_LEN)
        key = _aesgcm(wrap).decrypt(nonce, ct, None)
    except CryptoError:
        raise
    except Exception as e:
        raise CryptoError(
            "鍵の取り出しに失敗しました"
            "（パスフレーズが違うか、鍵ファイルが壊れています）") from e
    key = validate_key(key)
    hint = doc.get("key_hint")
    if hint and hint != key_hint(key):
        raise CryptoError("鍵ファイルの控え（key_hint）が合いません")
    return key


def key_from_env(var: str = "KUUTARU_KEY") -> bytes:
    """環境変数（Base64表記）から鍵を読む。無ければ CryptoError。"""
    text = os.environ.get(var)
    if not text:
        raise CryptoError(f"環境変数 {var} に鍵がありません")
    return key_from_text(text)


def encrypt_block(key: bytes, plaintext: bytes) -> bytes:
    """戻り値 = nonce(12) + 暗号文 + タグ(16)。"""
    key = validate_key(key)
    nonce = os.urandom(NONCE_LEN)
    return nonce + _aesgcm(key).encrypt(nonce, bytes(plaintext), None)


def decrypt_block(key: bytes, blob: bytes) -> bytes:
    key = validate_key(key)
    if len(blob) < NONCE_LEN + TAG_LEN:
        raise CryptoError("暗号化ブロックが短すぎます")
    nonce, ct = blob[:NONCE_LEN], blob[NONCE_LEN:]
    try:
        return _aesgcm(key).decrypt(nonce, ct, None)
    except Exception as e:
        raise CryptoError(
            "復号に失敗しました（鍵が違うか、データが壊れています）") from e
