# -*- coding: utf-8 -*-
"""クウタルライブラリの例外。"""


class KuutaruError(Exception):
    """ライブラリ全体の基底例外。"""


class NotFoundError(KuutaruError):
    """指定した名前のオブジェクトが無い。"""


class IntegrityError(KuutaruError):
    """照合に失敗した（全複製が壊れている、全体ハッシュ不一致など）。"""


class CryptoError(KuutaruError):
    """暗号化・復号の失敗（鍵の不一致、cryptography 未導入など）。"""


class QuotaError(KuutaruError):
    """容量の上限により格納できない（MegaStore の事前判定）。"""
