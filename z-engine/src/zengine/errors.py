# -*- coding: utf-8 -*-
"""Z変換エンジンの例外。"""


class ZEngineError(Exception):
    """Z変換エンジン全体の基底例外。"""


class SealError(ZEngineError):
    """封印（≦∞ の閉じ）の照合に失敗した。

    ペイロードの改変・破損、マニフェストの書き換え、復元結果が
    元データのハッシュと合わない場合に投げる。閉じは宣言ではなく
    照合を通って初めて成り立つ、という設計の現れ。
    """


class FormatError(ZEngineError):
    """パッケージ（ドット）の直列化形式が壊れている。"""
