# -*- coding: utf-8 -*-
"""
パッケージ（ドット）: 変換の結果の単位。

著者の定義では、ドットとは「式そのものの単位であり、中に実データを
入れた完全なカプセル」。本エンジンでは、封印マニフェスト（文脈・層
構成・入出力のハッシュ・封印）と変換後のバイト列を1つに束ねた
ZPackage がその単位にあたる。直列化したバイト列は、それ自体を
次の変換の入力（入れ子）にも、kuutaru.Vault への格納（出典・証明
つきの保管）にも使える。

直列化形式:
  magic        4バイト  "ZPKG"
  version      1バイト  1
  manifest_len 4バイト  big-endian
  manifest     UTF-8 JSON
  payload      変換後のバイト列（残り全部）
"""
import json
import struct

from .errors import FormatError

MAGIC = b"ZPKG"
VERSION = 1
_HEADER = struct.Struct(">4sBI")


class ZPackage:
    """封印マニフェスト + 変換後バイト列。"""

    def __init__(self, manifest: dict, payload: bytes):
        self.manifest = manifest
        self.payload = bytes(payload)

    @property
    def seal(self):
        return (self.manifest or {}).get("seal")

    def to_bytes(self) -> bytes:
        m = json.dumps(self.manifest, ensure_ascii=False,
                       sort_keys=True).encode("utf-8")
        return _HEADER.pack(MAGIC, VERSION, len(m)) + m + self.payload

    @classmethod
    def from_bytes(cls, blob: bytes) -> "ZPackage":
        blob = bytes(blob)
        if len(blob) < _HEADER.size:
            raise FormatError("パッケージが短すぎます")
        magic, version, mlen = _HEADER.unpack_from(blob, 0)
        if magic != MAGIC or version != VERSION:
            raise FormatError("パッケージのヘッダが合いません")
        mraw = blob[_HEADER.size:_HEADER.size + mlen]
        if len(mraw) != mlen:
            raise FormatError("マニフェストが途中で切れています")
        try:
            manifest = json.loads(mraw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as e:
            raise FormatError("マニフェストが読めません") from e
        return cls(manifest, blob[_HEADER.size + mlen:])

    # ---------- kuutaru.Vault とのつなぎ ----------

    def store_in_vault(self, vault, name: str, source: str = "") -> dict:
        """このパッケージを kuutaru.Vault へ出典つきで格納する。
        戻り値は Vault の受領書。"""
        src = source or (self.manifest.get("context") or {}).get("source", "")
        return vault.put(name, self.to_bytes(), source=src)

    @classmethod
    def load_from_vault(cls, vault, name: str):
        """Vault から取り出して戻す。(ZPackage, 取り出しの証明記録)。"""
        data, report = vault.get(name)
        return cls.from_bytes(data), report
