# -*- coding: utf-8 -*-
"""土台モデルの差し替え窓口（プロバイダ）。

十諦論の各層は、土台のモデルを直接呼ばず、この窓口を通して呼ぶ。
設定で Gemini・Groq・OpenRouter・NVIDIA・Mistral の無料APIを切り替えられる。
（Mistral は 2026-12-07、下請け全経路への演算エンジン実装に合わせて追加。）
仮キー経由の土台「vkey」もここに登録してある（vkey_provider.py）。
Cloudflare は生成用ヘルパーが無いため、窓口の形だけを用意し、
呼ぶと「未接続」を正直に返す（第1段の状態）。

各社のヘルパーは ~/workspace/custom-connectors/ 配下の既存の物を使う。
鍵その物はここでは扱わない（ヘルパー側の仕組みに任せる）。
"""
import json
import os
import subprocess
import sys

HOME = os.path.expanduser("~")
CONNECTORS = os.path.join(HOME, "workspace", "custom-connectors")


class ProviderError(Exception):
    """土台モデルの呼び出し全般の失敗。"""


class ProviderUnavailable(ProviderError):
    """その土台は、まだ接続されていない。"""


class RateLimited(ProviderError):
    """無料枠の制限（429等）にかかった。"""


def _parse_gemini(stdout):
    data = json.loads(stdout)
    return data["candidates"][0]["content"]["parts"][0]["text"].strip()


def _parse_openai(stdout):
    data = json.loads(stdout)
    return data["choices"][0]["message"]["content"].strip()


class HelperProvider:
    """既存の接続ヘルパーを subprocess で呼ぶ土台。"""

    def __init__(self, name, helper_relpath, subcommand, parse, default_model, timeout=120):
        self.name = name
        self.helper = os.path.join(CONNECTORS, helper_relpath)
        self.subcommand = subcommand
        self._parse = parse
        self.default_model = default_model
        self.timeout = timeout

    def generate(self, prompt, model=None, attempts=3):
        model = model or self.default_model
        last_out = ""
        for _ in range(attempts):
            r = subprocess.run(
                [sys.executable, self.helper, self.subcommand, model, prompt],
                capture_output=True, text=True, timeout=self.timeout,
            )
            out = (r.stdout or "") + (r.stderr or "")
            if "429" in out or "RESOURCE_EXHAUSTED" in out:
                # 制限にかかったら、再試行せず止まる（正直な線引き）
                raise RateLimited(f"{self.name}: 無料枠の制限にかかりました: {out[:300]}")
            if r.returncode == 0:
                try:
                    return self._parse(r.stdout)
                except Exception as e:
                    raise ProviderError(f"{self.name}: 応答の読み取りに失敗しました: {e}")
            last_out = out
        raise ProviderError(
            f"{self.name}: ヘルパーが{attempts}回とも失敗しました: {last_out[-500:]}")


class LocalProvider:
    """自前の環境で動く小さなモデル（llama.cpp の llama-server、OpenAI互換）。

    ハルカ作り直し（2026-12-16）で正式登録した土台「local」。
    外部APIではないため、仮キー（vkey）経由にはしない事（呼び出し側の
    工場でも local は vkey へ差し替えない決め）。
    接続先は環境変数 HARUKA_LLAMA_URL で変えられる（既定 127.0.0.1:8793）。
    生成の上限は HARUKA_LOCAL_MAX_TOKENS（既定 384）で絞り、速度を確保する。
    """

    name = "local"
    default_model = "qwen2.5-0.5b-instruct-q4_k_m"

    def __init__(self, url=None, timeout=300):
        self.url = url or os.environ.get(
            "HARUKA_LLAMA_URL", "http://127.0.0.1:8793/v1/chat/completions")
        self.timeout = timeout
        try:
            self.max_tokens = int(os.environ.get("HARUKA_LOCAL_MAX_TOKENS", "384"))
        except ValueError:
            self.max_tokens = 384

    def generate(self, prompt, model=None):
        import urllib.error
        import urllib.request
        body = {"messages": [{"role": "user", "content": prompt}],
                "max_tokens": self.max_tokens, "temperature": 0.6,
                "cache_prompt": True}
        if model:
            body["model"] = model
        req = urllib.request.Request(
            self.url, data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                d = json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code == 429:
                raise RateLimited("local: llama-server が 429 を返しました")
            raise ProviderError(f"local: llama-server が HTTP {e.code} を返しました")
        except Exception as e:
            raise ProviderUnavailable(f"local: llama-server へ接続できません: {e}")
        try:
            return d["choices"][0]["message"]["content"].strip()
        except Exception as e:
            raise ProviderError(f"local: 応答の読み取りに失敗しました: {e}")


class UnavailableProvider:
    """形だけ用意した未接続の土台。呼ぶと理由を返して止まる。"""

    def __init__(self, name, reason):
        self.name = name
        self.default_model = None
        self.reason = reason

    def generate(self, prompt, model=None):
        raise ProviderUnavailable(f"{self.name}: {self.reason}")


class FakeProvider:
    """テスト用の疑似の土台。ネットワークを使わず、目印で応答を返す。"""

    def __init__(self, name="fake"):
        self.name = name
        self.default_model = "fake-model"
        self.calls = []

    def generate(self, prompt, model=None):
        self.calls.append(prompt)
        if "五蘊の順で受け止めてください" in prompt:
            return ("色：問いの文面そのもの。\n受：事実を求める調子。\n"
                    "想：主題は尊厳と事実。\n行：根拠を示して答える向き。\n"
                    "識：尊厳と事実についての問いとして受け取られた。")
        if "三諦で考える" in prompt:
            return "空：決まった姿ではない。\n仮：今の場ではこう働いている。\n中：両方を合わせて見る。\n下書き：これは下書きです。"
        if "点検してください" in prompt:
            return "指摘：なし"
        if "尊厳の物差しで確かめ" in prompt:
            return "清浄済みの下書き：すべての存在を尊いものとして扱う下書きです。"
        if "最終の答えを作ってください" in prompt:
            return "最終の答えです。すべての存在は、事実としてある一点で同じです。"
        return "（疑似の応答）"


_REGISTRY = {
    "gemini": lambda: HelperProvider(
        "gemini", "custom.gemini/bin/gemini_api.py", "generate",
        _parse_gemini, "gemini-3.5-flash-lite"),
    "groq": lambda: HelperProvider(
        "groq", "custom.groq/bin/groq_api.py", "chat",
        _parse_openai, "openai/gpt-oss-20b"),
    "openrouter": lambda: HelperProvider(
        "openrouter", "custom.openrouter/bin/openrouter_api.py", "chat",
        _parse_openai, "google/gemma-4-31b-it:free"),
    # 既定モデルは qwen/qwen4-35b-a3b。以前の google/gemma-3-12b-it は
    # /v1/models の一覧には載るが chat completions が HTTP 404 を返す
    # 事が 2026-12-17 の測り直しで判明したため変更した（gemma-3-4b-it
    # も同様に404。qwen は実経路で応答確認済み）。
    "nvidia": lambda: HelperProvider(
        "nvidia", "custom.nvidia/bin/nvidia_api.py", "chat",
        _parse_openai, "qwen/qwen4-35b-a3b"),
    "mistral": lambda: HelperProvider(
        "mistral", "custom.mistral/bin/mistral_api.py", "chat",
        _parse_openai, "mistral-small-latest"),
    # 自前の小さなモデル（2026-12-16、ハルカ作り直しで正式登録）
    "local": lambda: LocalProvider(),
    "cloudflare": lambda: UnavailableProvider(
        "cloudflare",
        "生成用の接続ヘルパーが無いため、第1段では未接続です。窓口の形だけを用意しています。"),
    "fake": lambda: FakeProvider(),
    # 仮キー経由（2026-12-07 利用開始）。接続の指定は環境変数で受ける。
    "vkey": lambda: __import__("vkey_provider").make(),
}

KNOWN_PROVIDERS = tuple(_REGISTRY.keys())


def get_provider(name):
    """名前から土台を取り出す。知らない名前は ProviderError。"""
    if name not in _REGISTRY:
        raise ProviderError(f"知らない土台です: {name}（使えるのは {', '.join(KNOWN_PROVIDERS)}）")
    return _REGISTRY[name]()
