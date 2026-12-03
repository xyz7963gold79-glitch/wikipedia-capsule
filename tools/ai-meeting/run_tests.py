#!/usr/bin/env python3
"""AI連携会議係（AI連携会議システム）の動作テスト。

ネットワークを使わない確認（ファイル構成・読み込み・予備経路・線引きの文言）と、
台帳の読み書きの確認を行います。実際の会議（API呼び出し）は含みません
（会議その物の動作は、販売前の実走確認で確かめてあります）。
使い方：python3 run_tests.py
"""
import json
import os
import subprocess
import sys
import types
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "ais-peer-bridge"))
sys.path.insert(0, os.path.join(HERE, "ais-api-bridge"))

RESULTS = []


def check(name, fn):
    try:
        fn()
        RESULTS.append((name, True, ""))
    except Exception as e:  # noqa: BLE001
        RESULTS.append((name, False, str(e)))


def read(rel):
    with open(os.path.join(HERE, rel), encoding="utf-8") as f:
        return f.read()


# ---------------------------------------------------------------- 構成

def t_files():
    for rel in ("ai-meeting/meeting.py", "ai-meeting/README.md",
                "ai-meeting/meetings/index.json",
                "ais-peer-bridge/peer_ask.py", "ais-api-bridge/ask.py",
                "使い方マニュアル.md", "ライセンス.md", "README.md"):
        assert os.path.exists(os.path.join(HERE, rel)), rel + " がありません"


def t_compile():
    import py_compile
    for rel in ("ai-meeting/meeting.py", "ais-peer-bridge/peer_ask.py",
                "ais-api-bridge/ask.py"):
        py_compile.compile(os.path.join(HERE, rel), doraise=True)


def t_index_empty():
    data = json.loads(read("ai-meeting/meetings/index.json"))
    assert data == [], "出荷時の台帳は空のはずです"


# ---------------------------------------------------------------- 読み込み

def t_providers_ask():
    import ask
    assert set(ask.PROVIDERS) == {"groq", "openrouter", "nvidia", "mistral", "cloudflare"}
    for name, cfg in ask.PROVIDERS.items():
        for key in ("connector", "hosts", "url", "model"):
            assert cfg.get(key), name + " の " + key + " がありません"


def t_providers_peer():
    import peer_ask
    assert set(peer_ask.PROVIDERS) == {"gemini", "groq", "openrouter", "nvidia", "cloudflare"}
    assert peer_ask.PROVIDERS["gemini"]["kind"] == "gemini"
    assert set(peer_ask.LABELS) == set(peer_ask.PROVIDERS)


def t_meeting_globals():
    src = read("ai-meeting/meeting.py")
    for word in ("決定事項", "意見が分かれた点", "次の行動", "代表の判断が要る点"):
        assert word in src, "議事録の節「" + word + "」が本体にありません"
    assert "会議では決めず" in src, "代表だけが決める事柄の歯止めがありません"


def t_list_command():
    r = subprocess.run([sys.executable, os.path.join(HERE, "ai-meeting/meeting.py"), "list"],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-300:]


# ---------------------------------------------------------------- 予備経路

def _blocked_import(modname):
    """dynamic_credentials が無い環境を装って、対象モジュールを読み直す。"""
    stub = types.ModuleType("dynamic_credentials")
    sys.modules["dynamic_credentials"] = stub
    sys.modules.pop(modname, None)
    try:
        import importlib
        return importlib.import_module(modname)
    finally:
        sys.modules.pop("dynamic_credentials", None)


def t_fallback_groq_header():
    mod = _blocked_import("ask")
    os.environ["GROQ_API_KEY"] = "dummy-key-for-test"
    try:
        req = urllib.request.Request("https://api.groq.com/openai/v1/chat/completions")
        mod.add_surrogate_to_request(req, "custom.groq", allowed_hosts=["api.groq.com"])
        assert req.get_header("Authorization") == "Bearer dummy-key-for-test"
    finally:
        os.environ.pop("GROQ_API_KEY", None)


def t_fallback_gemini_header():
    mod = _blocked_import("peer_ask")
    os.environ["GEMINI_API_KEY"] = "dummy-gemini-key"
    try:
        req = urllib.request.Request("https://generativelanguage.googleapis.com/")
        mod.add_surrogate_to_request(req, "custom.gemini",
                                     allowed_hosts=["generativelanguage.googleapis.com"])
        assert req.get_header("X-goog-api-key") == "dummy-gemini-key"
    finally:
        os.environ.pop("GEMINI_API_KEY", None)


def t_fallback_missing_key():
    mod = _blocked_import("ask")
    os.environ.pop("NVIDIA_API_KEY", None)
    req = urllib.request.Request("https://integrate.api.nvidia.com/v1/chat/completions")
    try:
        mod.add_surrogate_to_request(req, "custom.nvidia",
                                     allowed_hosts=["integrate.api.nvidia.com"])
    except RuntimeError:
        return
    raise AssertionError("キーが無いのに通りました")


def t_fallback_read_json():
    mod = _blocked_import("ask")

    class Resp:
        def read(self):
            return '{"a": 1}'.encode("utf-8")

    assert mod.read_json_response(Resp()) == {"a": 1}


# ---------------------------------------------------------------- 線引き

def t_no_personal_name():
    for rel in ("ai-meeting/meeting.py", "ais-peer-bridge/peer_ask.py",
                "ais-api-bridge/ask.py"):
        assert "岡崎" not in read(rel), rel + " に個人名が残っています"


def t_no_our_cf_account():
    assert "5c74d8ec6e4a269bced37b82fdf6ac8a" not in read("ais-api-bridge/ask.py"), \
        "販売元の Cloudflare アカウントIDが残っています"


def t_no_forbidden_words():
    for rel in ("使い方マニュアル.md", "ライセンス.md", "README.md"):
        text = read(rel)
        for word in ("福祉", "生活保護", "施設", "受給"):
            assert word not in text, rel + " に「" + word + "」があります"


def t_manual_distinction():
    text = read("使い方マニュアル.md")
    assert "商品（販売版）" in text and "配布品" in text


def t_license():
    text = read("ライセンス.md")
    assert "AI連携会議係" in text and "再配布" in text


TESTS = [
    ("ファイル構成", t_files),
    ("プログラムの文法", t_compile),
    ("台帳の初期状態は空", t_index_empty),
    ("AIS API橋渡しの接続先5社", t_providers_ask),
    ("相互橋渡しの参加者5社", t_providers_peer),
    ("議事録の4節と代表の歯止め", t_meeting_globals),
    ("list コマンドが動く", t_list_command),
    ("予備経路：Groqの認証ヘッダ", t_fallback_groq_header),
    ("予備経路：Geminiの認証ヘッダ", t_fallback_gemini_header),
    ("予備経路：キーが無ければ止まる", t_fallback_missing_key),
    ("予備経路：応答の読み取り", t_fallback_read_json),
    ("個人名が残っていない", t_no_personal_name),
    ("販売元のアカウントIDが残っていない", t_no_our_cf_account),
    ("公開物に載せない言葉が無い", t_no_forbidden_words),
    ("マニュアルに商品と配布品の区別", t_manual_distinction),
    ("ライセンスの内容", t_license),
]


def main():
    for name, fn in TESTS:
        check(name, fn)
    failed = 0
    for name, ok, err in RESULTS:
        print(("PASS " if ok else "FAIL ") + name + ((" ― " + err) if err else ""))
        if not ok:
            failed += 1
    print("合計 " + str(len(RESULTS)) + " 件 / 合格 " + str(len(RESULTS) - failed) +
          " 件 / 不合格 " + str(failed) + " 件")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
