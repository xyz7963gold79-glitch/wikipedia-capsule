# -*- coding: utf-8 -*-
"""十諦論演算エンジン（jutai-large）の土台として仮キー経由で呼ぶためのアダプタ。

jutai-large の providers.py の土台と同じ顔（name / default_model /
generate(prompt, model=None)）を持つ。エンジン側は、このクラスを
土台の1つとして差し替えるだけで、仮キー経由の中継に切り替えられる。

本物のAPIキーはここにも無い。あるのは仮キーだけで、ゲートウェイが
検証し、既存コネクタのヘルパー経由で先方APIへ中継する。
仮キーを無効化すれば、このアダプタからの呼び出しは即座に止まる。
"""
import json
import urllib.error
import urllib.request


class VKeyProviderError(Exception):
    """仮キー経由の呼び出しの失敗。"""


class VKeyDenied(VKeyProviderError):
    """仮キーが使えない（無効化・期限切れ・範囲外・上限）。"""


class VKeyProvider:
    def __init__(self, virtual_key, provider="gemini", default_model=None,
                 gateway_url="http://127.0.0.1:8791", name="vkey", timeout=180):
        self.name = name
        self.virtual_key = virtual_key
        self.provider = provider
        self.default_model = default_model
        self.gateway_url = gateway_url.rstrip("/")
        self.timeout = timeout

    def generate(self, prompt, model=None):
        body = json.dumps({"provider": self.provider, "model": model,
                           "prompt": prompt}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(self.gateway_url + "/v1/generate",
                                     data=body, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("X-Virtual-Key", self.virtual_key)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                data = json.loads(e.read().decode("utf-8"))
            except Exception:
                raise VKeyProviderError(f"ゲートウェイから読めない応答です（HTTP {e.code}）")
            err = data.get("error", {})
            code = err.get("code", "")
            if e.code in (401, 403):
                raise VKeyDenied(f"仮キーが使えません（{code}）: {err.get('message', '')}")
            raise VKeyProviderError(f"中継に失敗しました（{code}）: {err.get('message', '')}")
        except urllib.error.URLError as e:
            raise VKeyProviderError(f"ゲートウェイへ届きません: {e}")
        if not data.get("ok"):
            err = data.get("error", {})
            raise VKeyProviderError(f"中継に失敗しました: {err.get('message', '')}")
        return data.get("text", "")
