# -*- coding: utf-8 -*-
"""経路カプセル（relay）の自動テスト。

実行: python3 run_tests.py（このフォルダの1つ上）。
ネットワークは使わない。バックエンドは見本で置き換える。
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from kuutaru import RouteCapsuleStore, wrap_backend  # noqa: E402
from kuutaru.relay import KIND_MATERIAL, KIND_REQUEST, KIND_RESPONSE  # noqa: E402


def _tmp():
    return tempfile.mkdtemp(prefix="kuutaru-relay-test-")


def test_request_roundtrip():
    store = RouteCapsuleStore(_tmp())
    msgs = [{"role": "user", "content": "富士山の標高は？"}]
    name = store.put_request("gemini", msgs, source="あかり（ais-agent）",
                             field="fact", mode="parallel")
    body = store.get_request(name)
    assert body["kind"] == KIND_REQUEST
    assert body["route"] == "gemini"
    assert body["payload"]["messages"] == msgs
    assert body["payload"]["field"] == "fact"
    cert = store.prove(name)
    assert cert["source"] == "あかり（ais-agent）"
    assert store.verify(name)["all_replicas_ok"]


def test_material_roundtrip():
    store = RouteCapsuleStore(_tmp())
    mat = {"title": "富士山", "citation": "出典: 記事「富士山」",
           "text": "富士山は日本の最高峰で、高さは3,776メートルである。"}
    name = store.put_material("local-grounded", mat)
    body = store.get_material(name)
    assert body["kind"] == KIND_MATERIAL
    assert body["payload"]["text"] == mat["text"]
    # 出典は省略時に引用その物になる
    assert store.prove(name)["source"] == mat["citation"]


def test_response_with_references():
    store = RouteCapsuleStore(_tmp())
    req = store.put_request("local-grounded",
                            [{"role": "user", "content": "q"}],
                            source="vlm")
    mat = store.put_material("local-grounded",
                             {"title": "t", "citation": "c", "text": "x"})
    resp = store.put_response(
        "local-grounded",
        {"text": "答え", "model": "qwen", "status": "ok"},
        material_names=[mat], request_name=req)
    body = store.get_response(resp)
    assert body["kind"] == KIND_RESPONSE
    assert body["payload"]["materials"] == [mat]
    assert body["payload"]["request"] == req
    assert body["payload"]["text"] == "答え"


def test_kind_mismatch_rejected():
    store = RouteCapsuleStore(_tmp())
    name = store.put_request("groq", [{"role": "user", "content": "q"}],
                             source="vlm")
    try:
        store.get_response(name)
        raise AssertionError("should have raised")
    except ValueError:
        pass


def test_list_by_kind():
    store = RouteCapsuleStore(_tmp())
    store.put_request("gemini", [{"role": "user", "content": "a"}],
                      source="vlm")
    store.put_request("groq", [{"role": "user", "content": "b"}],
                      source="vlm")
    store.put_material("local-grounded",
                       {"title": "t", "citation": "c", "text": "x"})
    assert len(store.list(KIND_REQUEST)) == 2
    assert len(store.list(KIND_MATERIAL)) == 1
    assert len(store.list()) == 3


def _fake_backend(route_key, messages):
    if route_key == "local-grounded":
        return ("材料に基づく答え", "qwen-local",
                [{"title": "富士山", "citation": "出典: 記事「富士山」",
                  "text": "高さは3,776メートルである。"}])
    return ("通常の答え", "model-x", [])


def test_wrap_backend_grounded():
    store = RouteCapsuleStore(_tmp())
    backend = wrap_backend(_fake_backend, store, source="vlm")
    text, model, sources, extra = backend(
        "local-grounded", [{"role": "user", "content": "富士山は？"}])
    assert text == "材料に基づく答え"
    assert model == "qwen-local"
    assert len(sources) == 1
    caps = extra["capsules"]
    assert caps["request"] and caps["response"]
    assert len(caps["materials"]) == 1 and caps["materials"][0]
    resp = store.get_response(caps["response"])
    assert resp["payload"]["materials"] == caps["materials"]
    assert resp["payload"]["request"] == caps["request"]
    mat = store.get_material(caps["materials"][0])
    assert "3,776" in mat["payload"]["text"]
    assert store.verify(caps["response"])["all_replicas_ok"]


def test_wrap_backend_plain():
    store = RouteCapsuleStore(_tmp())
    backend = wrap_backend(_fake_backend, store, source="vlm")
    text, model, sources, extra = backend(
        "gemini", [{"role": "user", "content": "q"}])
    assert text == "通常の答え" and sources == []
    assert extra["capsules"]["materials"] == []
    assert len(store.list(KIND_MATERIAL)) == 0
    assert len(store.list(KIND_RESPONSE)) == 1


def test_wrap_backend_error_recorded_and_reraised():
    class Boom(Exception):
        pass

    def bad_backend(route_key, messages):
        raise Boom("経路の失敗")

    store = RouteCapsuleStore(_tmp())
    backend = wrap_backend(bad_backend, store, source="vlm")
    try:
        backend("groq", [{"role": "user", "content": "q"}])
        raise AssertionError("should have raised")
    except Boom:
        pass
    resps = store.list(KIND_RESPONSE)
    assert len(resps) == 1
    body = store.get_response(resps[0])
    assert body["payload"]["status"] == "Boom"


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
