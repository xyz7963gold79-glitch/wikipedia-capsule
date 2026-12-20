# -*- coding: utf-8 -*-
"""経路カプセル（再解釈）の自動テスト。

ネットワークは使わない。土台のバックエンドは見本で置き換え、
経路カプセルの包み（kuutaru.relay.wrap_backend）を通して
仮想大規模モデルが従来どおり動き、候補にカプセルの参照が
付き、置き場へ要求・材料・応答が残る事を確かめる。
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.expanduser("~"),
                                "workspace", "kuutaru-python", "src"))

from virtual_large import VirtualLargeModel  # noqa: E402
from virtual_large.capsule_routes import make_capsule_backend  # noqa: E402
from virtual_large.routes import ProviderError  # noqa: E402


def _tmp():
    return tempfile.mkdtemp(prefix="vlm-capsule-test-")


def _fake_backend(table):
    def backend(route_key, messages):
        item = table[route_key]
        if isinstance(item, Exception):
            raise item
        return item  # (text, model, sources)
    return backend


SRC = [{"title": "富士山",
        "citation": "出典: 記事「富士山」／Zカプセル日本語版",
        "text": "富士山は日本の最高峰で、高さは3,776メートルである。"}]


def test_capsule_backend_records_exchange():
    table = {
        "local-grounded": ("富士山の高さは3,776メートルです。",
                           "qwen-local", SRC),
        "local": ("富士山の高さは3,776メートルです。", "qwen-local", []),
    }
    backend, store = make_capsule_backend(
        _tmp(), base_backend=_fake_backend(table))
    model = VirtualLargeModel(routes=["local-grounded", "local"],
                              backend=backend, record_enabled=False)
    res = model.ask("富士山の標高は何メートルですか？")
    assert res["ok"], res["basis"]
    assert res["answer"] and "3,776" in res["answer"]
    grounded = [c for c in res["candidates"]
                if c["route"] == "local-grounded"][0]
    caps = grounded["capsules"]
    assert caps and caps["request"] and caps["response"]
    assert len(caps["materials"]) == 1
    # 置き場に要求・材料・応答が残り、照合が通る
    assert store.verify(caps["response"])["all_replicas_ok"]
    resp = store.get_response(caps["response"])
    assert resp["payload"]["materials"] == caps["materials"]
    assert resp["payload"]["request"] == caps["request"]
    mat = store.get_material(caps["materials"][0])
    assert mat["payload"]["citation"] == SRC[0]["citation"]
    reqs = store.list("request")
    assert len(reqs) == 2  # 2経路ぶんの要求
    resps = store.list("response")
    assert len(resps) == 2


def test_capsule_backend_error_path():
    table = {
        "gemini": ProviderError("失敗の見本"),
        "local": ("答えです。", "qwen-local", []),
    }
    backend, store = make_capsule_backend(
        _tmp(), base_backend=_fake_backend(table))
    model = VirtualLargeModel(routes=["gemini", "local"], mode="sequential",
                              backend=backend, record_enabled=False)
    res = model.ask("何か答えてください")
    assert res["ok"]
    statuses = {r["payload"]["status"]
                for r in (store.get_response(n)
                          for n in store.list("response"))}
    assert "ProviderError" in statuses
    assert "ok" in statuses


def test_engine_adapter_with_capsule_dir():
    from virtual_large.engine_adapter import VirtualLargeEngine
    d = _tmp()
    engine = VirtualLargeEngine(capsule_dir=d, record_enabled=False)
    assert engine.capsule_store is not None
    st = engine.status()
    assert st["model"] == "megacloud-virtual-large"
    # 包まない既定では置き場は無い
    engine2 = VirtualLargeEngine(record_enabled=False)
    assert engine2.capsule_store is None


ALL = [v for k, v in sorted(globals().items()) if k.startswith("test_")]


def main():
    failed = 0
    for t in ALL:
        try:
            t()
            print(f"ok - {t.__name__}")
        except Exception as e:
            failed += 1
            print(f"FAIL - {t.__name__}: {type(e).__name__}: {e}")
    print(f"{len(ALL) - failed}/{len(ALL)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
