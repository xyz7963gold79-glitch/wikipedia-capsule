# -*- coding: utf-8 -*-
"""土台「vkey」：仮キー係のゲートウェイ経由で先方APIを呼ぶ土台。

providers.py の差し替え窓口に「vkey」という名前で登録してある。
エンジン側は、土台の名前を vkey にするだけで、直接の呼び出しから
仮キー経由（VKeyProvider → ゲートウェイ → 既存ヘルパー）へ切り替わる。

接続の指定は環境変数で受ける（鍵の平文はこのファイルに書かない）:
  AIS_VKEY_KEYFILE  仮キーの平文が入ったファイルの場所（route-keys 配下）
  AIS_VKEY_UPSTREAM 実際に中継する先方API（gemini／groq／…、既定 gemini）
  AIS_VKEY_GATEWAY  ゲートウェイのURL（既定 http://127.0.0.1:8791）

例外の変換: ゲートウェイ側の拒否は ProviderError、無料枠の制限は
RateLimited にして、エンジン側の既存の扱いに乗せる。
"""
import os
import sys

VKEY_HOME = os.path.expanduser("~/workspace/vkey-tool")
DEFAULT_GATEWAY = "http://127.0.0.1:8791"


class VKeyEngineProvider:
    """providers.HelperProvider と同じ顔（name／default_model／generate）。"""

    def __init__(self):
        self.name = "vkey"
        self.default_model = None
        self.keyfile = os.environ.get("AIS_VKEY_KEYFILE") or ""
        self.upstream = os.environ.get("AIS_VKEY_UPSTREAM") or "gemini"
        self.gateway_url = os.environ.get("AIS_VKEY_GATEWAY") or DEFAULT_GATEWAY

    def generate(self, prompt, model=None):
        from providers import ProviderError, RateLimited
        if not self.keyfile or not os.path.exists(self.keyfile):
            raise ProviderError(
                "vkey: 仮キーファイルがありません（AIS_VKEY_KEYFILE を確認してください）")
        if VKEY_HOME not in sys.path:
            sys.path.insert(0, VKEY_HOME)
        try:
            from jutai_vkey_provider import (VKeyDenied, VKeyProvider,
                                             VKeyProviderError)
        except Exception as e:
            raise ProviderError(f"vkey: 仮キー用アダプタが読み込めません: {e}")
        with open(self.keyfile, encoding="utf-8") as f:
            plain = f.read().strip()
        provider = VKeyProvider(plain, provider=self.upstream,
                                gateway_url=self.gateway_url)
        try:
            return provider.generate(prompt, model=model)
        except VKeyDenied as e:
            raise ProviderError(f"vkey: {e}")
        except VKeyProviderError as e:
            if "rate_limited" in str(e):
                raise RateLimited(f"vkey: {e}")
            raise ProviderError(f"vkey: {e}")


def make():
    return VKeyEngineProvider()
