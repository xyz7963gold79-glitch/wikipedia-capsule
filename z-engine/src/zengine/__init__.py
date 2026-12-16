# -*- coding: utf-8 -*-
"""
zengine — Z方程式の変換アーキテクチャエンジン。

Z方程式 【{(0~∞)×Χ}≦∞】=Ζ を、多重多層圧縮処理技術工学
（情報処理工学の一分野）の枠組みで、データが層を通る時に形を
変える「変換」の仕組みとして実装したもの。設計は docs/設計.md、
土台の読み直しは「多重多層圧縮処理技術工学としての再解釈」。

部品は既存の kuutaru ライブラリ（四値符号化の定義・適応圧縮・
AES-256-GCM暗号化・出典証明つき保管庫）に拠る。kuutaru が
import できない時は、隣の kuutaru-python/src を探して使う。
"""
import os as _os
import sys as _sys

try:
    import kuutaru  # noqa: F401
except ImportError:
    _cand = _os.path.normpath(_os.path.join(
        _os.path.dirname(__file__), "..", "..", "..",
        "kuutaru-python", "src"))
    if _os.path.isdir(_cand) and _cand not in _sys.path:
        _sys.path.insert(0, _cand)

from .context import Context  # noqa: E402
from .engine import ENGINE_VERSION, PACKAGE_FORMAT, ZEngine  # noqa: E402
from .errors import FormatError, SealError, ZEngineError  # noqa: E402
from .layers import (  # noqa: E402
    CompressLayer, EncryptLayer, QuaternaryLayer, Transform,
)
from .package import ZPackage  # noqa: E402

__all__ = [
    "ZEngine", "ZPackage", "Context",
    "Transform", "QuaternaryLayer", "CompressLayer", "EncryptLayer",
    "ZEngineError", "SealError", "FormatError",
    "ENGINE_VERSION", "PACKAGE_FORMAT",
]
__version__ = "0.1.0"
