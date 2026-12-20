# -*- coding: utf-8 -*-
"""基盤DB（第1段）の自動テスト。

ネットワークも実モデルも使わない。検索器を見本で置き換え、次を
確かめる:

  - search が層の順（世界カプセル→要点層→教科書群）に引き、
    found の出典を層つきで返す。
  - 主題を取り違えた材料は出典にしない（主題の歯止め）。
  - 引けなければ status は not_found で出典は空。
  - capsule_search は found の hit か None を返す。
  - capsule_source.fetch_sources（公開窓口 /agents/ask の材料
    引き）が basedb.capsule_search 経由になっている。
  - dict_status / status の形が崩れていない。
  - 抜粋の上限（モバイル回線向けの軽い形）が効く。

run_tests.py への組み込みは、v0.8.0 改良側の作業と重なるため
第1段では見送った（単体で実行できる形にしてある）。
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from virtual_large import basedb, capsule_source  # noqa: E402

FAILURES = []


def check(name, cond, detail=""):
    if cond:
        print("ok - %s" % name)
    else:
        print("NG - %s %s" % (name, detail))
        FAILURES.append(name)


class FakeCapsule:
    """世界カプセルの検索器の見本。富士山に当たり、湖の問いには
    主題を取り違えた記事（日本）を返す。"""

    def __init__(self):
        self.calls = []

    def search(self, question):
        self.calls.append(question)
        if "富士山" in question:
            return {"status": "found", "kind": "capsule",
                    "title": "富士山",
                    "citation": "出典: 記事「富士山」／Zカプセル日本語版（jawiki）",
                    "excerpt": "富士山の標高は3775.56 mである。"}
        if "湖" in question:
            return {"status": "found", "kind": "capsule",
                    "title": "日本",
                    "citation": "出典: 記事「日本」／Zカプセル日本語版（jawiki）",
                    "excerpt": "日本は東アジアの島国である。"}
        return {"status": "not_found", "kind": "capsule"}


class FakePoints:
    def search(self, question):
        if "富士山" in question:
            return {"status": "found", "kind": "points",
                    "title": "富士山",
                    "citation": "出典: 記事「富士山」／Zカプセル日本語版（jawiki）",
                    "excerpt": "富士山の標高は3775.56 mで、日本最高峰の山である。"}
        return {"status": "not_found", "kind": "points"}


class FakeTextbook:
    def search(self, question):
        return {"status": "not_found", "kind": "textbook"}


class RaisingSearcher:
    """呼ばれたら例外を出す検索器（経由の確認用）。"""

    def search(self, question):
        raise RuntimeError("real searcher must not be called")


def setup():
    cap = FakeCapsule()
    basedb.set_searchers_for_test((cap, FakePoints(), FakeTextbook()))
    return cap


def teardown():
    basedb.set_searchers_for_test(None)


def test_search_layer_order():
    cap = setup()
    try:
        res = basedb.search("富士山の標高は何メートルですか？")
        check("search は found", res["status"] == "found", str(res))
        check("層の順は capsule→points",
              [s["layer"] for s in res["sources"]] == ["capsule", "points"],
              str(res["sources"]))
        check("出典に引用が入る",
              all("Zカプセル" in s["citation"] for s in res["sources"]),
              str(res["sources"]))
    finally:
        teardown()


def test_search_off_topic_guard():
    cap = setup()
    try:
        res = basedb.search("日本で一番大きい湖は何ですか？")
        check("主題を取り違えた材料は出典にしない",
              res["status"] == "not_found" and res["sources"] == [],
              str(res))
        check("tried に off_topic が残る",
              any(t.get("status") == "off_topic" for t in res["tried"]),
              str(res["tried"]))
    finally:
        teardown()


def test_search_not_found():
    cap = setup()
    try:
        res = basedb.search("アンドロメダ銀河までの距離はどのくらいですか？")
        check("引けなければ not_found で出典は空",
              res["status"] == "not_found" and res["sources"] == [],
              str(res))
    finally:
        teardown()


def test_capsule_search_passthrough():
    capsule_source.set_searcher_for_test(FakeCapsule())
    try:
        hit = basedb.capsule_search("富士山の標高は何メートルですか？")
        check("capsule_search は found の hit を返す",
              isinstance(hit, dict) and hit.get("title") == "富士山",
              str(hit))
        none = basedb.capsule_search("アンドロメダ銀河までの距離は？")
        check("capsule_search は引けなければ None", none is None,
              str(none))
    finally:
        capsule_source.set_searcher_for_test(None)


def test_fetch_sources_goes_through_basedb():
    orig = basedb.capsule_search
    calls = []

    def fake_capsule_search(q):
        calls.append(q)
        return {"status": "found", "title": "富士山",
                "citation": "出典: 記事「富士山」／Zカプセル日本語版（jawiki）",
                "excerpt": "富士山の標高は3775.56 mである。"}

    capsule_source.set_searcher_for_test(RaisingSearcher())
    capsule_source.set_enabled(True)
    basedb.capsule_search = fake_capsule_search
    try:
        sources = capsule_source.fetch_sources(
            "富士山の標高は何メートルですか？")
        check("fetch_sources が basedb 経由で引く", len(calls) == 1,
              str(calls))
        check("fetch_sources の出典の形は従来どおり",
              len(sources) == 1 and sources[0]["title"] == "富士山"
              and "text" in sources[0], str(sources))
    finally:
        basedb.capsule_search = orig
        capsule_source.set_searcher_for_test(None)
        capsule_source.set_enabled(None)


def test_search_excerpt_cap():
    cap = setup()
    try:
        res = basedb.search("富士山の標高は何メートルですか？",
                            excerpt_chars=10)
        check("抜粋の上限（モバイル向けの軽い形）が効く",
              res["status"] == "found"
              and all(len(s["text"]) <= 10 for s in res["sources"]),
              str(res["sources"]))
        full = basedb.search("富士山の標高は何メートルですか？")
        check("上限なしでは抜粋が全文返る",
              all(len(s["text"]) > 10 for s in full["sources"]),
              str(full["sources"]))
    finally:
        teardown()


def test_status_shape():
    st = basedb.status()
    check("status に層と版が出る",
          st["layers"] == ["capsule", "points", "textbook"]
          and st["version"] == basedb.VERSION, str(st))
    ds = basedb.dict_status()
    check("dict_status の形が崩れていない",
          "available" in ds and "built_wikis" in ds, str(ds))


def main():
    test_search_layer_order()
    test_search_off_topic_guard()
    test_search_not_found()
    test_capsule_search_passthrough()
    test_fetch_sources_goes_through_basedb()
    test_search_excerpt_cap()
    test_status_shape()
    if FAILURES:
        print("FAILED: %d 件" % len(FAILURES))
        return 1
    print("ALL OK (basedb)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
