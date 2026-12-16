# -*- coding: utf-8 -*-
"""
kuutaru — クウタル技術のPythonライブラリ。

クウタル・メガクラウド（v0.4.0）の仕組みを、他のプログラムから
import して使える部品として切り出したもの。

中核:
  - Vault : 出典・ハッシュ検証つきのカプセル格納／取得、適応圧縮、
            AES-256-GCM暗号化、複製つき分散配置、証明書の発行。
  - Fleet : 領域（ドメイン）ごとの Vault への振り分け（多連装）。
  - 鍵の生成・変換（crypto）、例外（errors）。

層の構成（クウタル技術としての読み直し。詳細は docs/再解釈.md）:
  層0 索引層       vault のマニフェスト（目次・出典・全体の証明）
  層1 カプセル層   capsule（ブロックの束と Merkleルート）
  層2 ブロック層   codec（四値符号化・Zトークン・適応圧縮）
  守りの層         crypto（AES-256-GCM。層2のバイト列に被さる）
  配置層           store（ノードへの分散配置）
  連装層           fleet（領域ごとの Vault の束）

正直な線引き: 四値符号化は論理的な符号化で、データ量は減らない。
量が減るのは適応圧縮（xz）が効いた分だけであり、データ依存。
効率の数値は bench/ の実測に基づく。
"""

from . import codec, crypto
from .errors import CryptoError, IntegrityError, KuutaruError, NotFoundError
from .fleet import Fleet
from .vault import Vault

__all__ = [
    "Vault", "Fleet",
    "codec", "crypto",
    "KuutaruError", "NotFoundError", "IntegrityError", "CryptoError",
]
__version__ = "0.1.0"
