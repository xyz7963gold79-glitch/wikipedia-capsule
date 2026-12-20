# -*- coding: utf-8 -*-
"""
経路カプセルの接続 ― 経路の受け渡しをクウタルPythonコードへ
再解釈する接続部品（2026-12-19、代表の指示による）。

設計は kuutaru-python の docs/経路の再解釈.md。考え方は:
  経路の呼び出し（入力）と受け渡し（材料・出力）を、クウタル
  ライブラリ（kuutaru）の経路カプセル（要求・材料・応答）と
  して扱う。経路の違いはカプセルの中身の違いになる。

この部品は、既定バックエンド（routes.default_backend）を
kuutaru.relay.wrap_backend で包んだバックエンドを返す。
包んでも、候補の本文・モデル名・出典は変えない。包んだ結果は
候補に capsules（要求・材料・応答カプセルの名前）が付く。

線引き: 再解釈は呼び出し方の統一であり、各経路の先のモデルの
中身を作り替える事ではない。各社の利用条件は従来どおり。
"""
import os
import sys

HOME = os.path.expanduser("~")
KUUTARU_SRC = os.path.join(HOME, "workspace", "kuutaru-python", "src")

SOURCE_LABEL = "仮想大規模モデル（megacloud-virtual-large）"


def load_kuutaru():
    """クウタルPythonライブラリを読み込む（src を sys.path へ）。"""
    if KUUTARU_SRC not in sys.path:
        sys.path.insert(0, KUUTARU_SRC)
    import kuutaru
    return kuutaru


def make_store(base_dir):
    """経路カプセルの置き場（RouteCapsuleStore）を作る。"""
    kuutaru = load_kuutaru()
    return kuutaru.RouteCapsuleStore(base_dir)


def make_capsule_backend(base_dir, base_backend=None, source=SOURCE_LABEL):
    """経路カプセルで受け渡すバックエンドを返す。

    base_dir: カプセルの置き場所（Vault のディレクトリ）。
    base_backend: 包む元のバックエンド。省略時は既定バックエンド。
    戻り値: (バックエンド, 置き場) の組。
    """
    from .routes import default_backend
    kuutaru = load_kuutaru()
    store = kuutaru.RouteCapsuleStore(base_dir)
    backend = kuutaru.wrap_backend(base_backend or default_backend,
                                   store, source)
    return backend, store


__all__ = ["make_store", "make_capsule_backend", "load_kuutaru",
           "SOURCE_LABEL", "KUUTARU_SRC"]
