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

0.2.0 の追加: 逐次（ストリーミング）格納・取り出し
（put_stream / get_stream、put_file の逐次化）、削除と掃除
（delete / collect_garbage、再格納時の置き残しの自動処理）、
圧縮の見本判定の多点化、鍵の保管の定型（パスフレーズで包む
鍵ファイルと環境変数からの読み込み）。カプセル形式・マニフェスト
形式は 0.1.0 から変更していない。

0.3.0 の追加: MegaStore（1TB規模の大規模格納。Vault の上に
区間（セグメント）の層を足し、複数シャードへの振り分け、容量の
集計と上限の管理、区間単位の検証・削除・回収を行う。設計は
docs/1TBストレージ設計.md）。カプセル形式・マニフェスト形式は
変更していない。

0.4.0 の追加: 経路カプセル（relay）。あかりと仮想大規模モデルが
使う各経路（無料API経路・手元の出典引き）の呼び出しと受け渡しを、
要求・材料・応答の3種類のカプセルとして扱う再解釈の層。
詳細は docs/経路の再解釈.md。再解釈は呼び出し方の統一であり、
各経路の先のモデルの中身を作り替える物ではない。

層の構成（クウタル技術としての読み直し。詳細は docs/再解釈.md）:
  層0 索引層       vault のマニフェスト（目次・出典・全体の証明）
  層1 カプセル層   capsule（ブロックの束と Merkleルート）
  層2 ブロック層   codec（四値符号化・Zトークン・適応圧縮）
  守りの層         crypto（AES-256-GCM。層2のバイト列に被さる）
  配置層           store（ノードへの分散配置）
  連装層           fleet（領域ごとの Vault の束）
  区間層・容量層   megastore（区間への分割とシャード振り分け、
                   容量の集計と上限の管理）

正直な線引き: 四値符号化は論理的な符号化で、データ量は減らない。
量が減るのは適応圧縮（xz）が効いた分だけであり、データ依存。
効率の数値は bench/ の実測に基づく。
"""

from . import codec, crypto
from .errors import (CryptoError, IntegrityError, KuutaruError,
                     NotFoundError, QuotaError)
from .fleet import Fleet
from .megastore import MegaStore
from .relay import RouteCapsuleStore, wrap_backend
from .vault import Vault

__all__ = [
    "Vault", "Fleet", "MegaStore",
    "RouteCapsuleStore", "wrap_backend",
    "codec", "crypto",
    "KuutaruError", "NotFoundError", "IntegrityError", "CryptoError",
    "QuotaError",
]
__version__ = "0.4.0"
