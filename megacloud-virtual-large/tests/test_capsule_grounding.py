# -*- coding: utf-8 -*-
"""カプセル材料の標準化（開発計画 第1段）の自動テスト。

ネットワークも実モデルも使わない。カプセルの検索器と土台の
呼び出し（routes._mc_call）を見本で置き換え、次を確かめる:

  - どの経路でも、答える前に世界カプセルから材料が引かれ、
    引けたら材料つきの messages と出典が返る。
  - 引けなければ、従来どおり材料なし・出典なし。
  - 無効化の指定がある時は、材料引き自体が起きない。
  - 個人的な事の質問では、カプセル標準化の材料引きが起きない
    （一般記事が個人の答えの材料に化ける事への歯止め）。
  - 同じ質問の材料引きは1回だけ（キャッシュ）。
  - 出典引き経路（local-grounded）の検索器の先頭がカプセル。
  - 受け口（VirtualLargeModel）を通しても出典が付く。
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from virtual_large import VirtualLargeModel  # noqa: E402
from virtual_large import capsule_source, routes  # noqa: E402

FAILURES = []


def check(name, cond, detail=""):
    if cond:
        print("ok - %s" % name)
    else:
        print("NG - %s %s" % (name, detail))
        FAILURES.append(name)


class FakeSearcher:
    """世界カプセルの検索器の見本。富士山と体重にだけ当たる。"""

    def __init__(self):
        self.calls = []

    def search(self, question):
        self.calls.append(question)
        if "富士山" in question:
            return {"status": "found", "title": "富士山",
                    "citation": "出典: 記事「富士山」／Zカプセル日本語版（jawiki）",
                    "excerpt": "富士山の標高は3775.56 m、最高地点は3776.12 mである。"}
        if "体重" in question:
            return {"status": "found", "title": "体重",
                    "citation": "出典: 記事「体重」／Zカプセル日本語版（jawiki）",
                    "excerpt": "体重は、人や動物の個体の質量である。"}
        return {"status": "not_found"}


class FakeMcCall:
    """土台の呼び出し（会話エンジン）の見本。受けた messages を記録。"""

    def __init__(self):
        self.seen = []

    def __call__(self, route_key, messages):
        self.seen.append((route_key, messages))
        return "標高は3776メートルです", "fake-model"


def setup():
    searcher = FakeSearcher()
    mc = FakeMcCall()
    capsule_source.set_searcher_for_test(searcher)
    capsule_source.set_enabled(True)
    routes._mc_call_orig = routes._mc_call
    routes._mc_call = mc
    routes._searchers = None
    return searcher, mc


def teardown():
    routes._mc_call = routes._mc_call_orig
    capsule_source.set_searcher_for_test(None)
    capsule_source.set_enabled(None)
    routes._searchers = None


def msgs(q):
    return [{"role": "user", "content": q}]


def test_api_route_gets_capsule_material():
    searcher, mc = setup()
    try:
        text, model, sources = routes.default_backend(
            "gemini", msgs("富士山の標高は何メートルですか？"))
        check("API経路でも出典が付く", len(sources) == 1
              and sources[0]["title"] == "富士山", str(sources))
        check("経路へ材料つきで渡る",
              "［材料］富士山" in mc.seen[0][1][-1]["content"],
              str(mc.seen))
        check("出典に引用が入る", "Zカプセル" in sources[0]["citation"],
              str(sources))
    finally:
        teardown()


def test_no_hit_no_material():
    searcher, mc = setup()
    try:
        q = "アンドロメダ銀河までの距離はどのくらいですか？"
        text, model, sources = routes.default_backend("groq", msgs(q))
        check("引けなければ出典なし", sources == [], str(sources))
        check("引けなければ元の messages のまま",
              mc.seen[0][1] == msgs(q), str(mc.seen))
    finally:
        teardown()


def test_disabled_no_fetch():
    searcher, mc = setup()
    try:
        capsule_source.set_enabled(False)
        text, model, sources = routes.default_backend(
            "gemini", msgs("富士山の標高は何メートルですか？"))
        check("無効化の時は材料引きが起きない", searcher.calls == [],
              str(searcher.calls))
        check("無効化の時は出典なし", sources == [], str(sources))
    finally:
        teardown()


def test_personal_question_skipped():
    searcher, mc = setup()
    try:
        text, model, sources = routes.default_backend(
            "gemini", msgs("私の飼い猫の体重は何キロですか？"))
        check("個人的な事ではカプセルを引きにいかない",
              searcher.calls == [], str(searcher.calls))
        check("個人的な事では出典が付かない", sources == [], str(sources))
    finally:
        teardown()


def test_cache_one_fetch_per_question():
    searcher, mc = setup()
    try:
        q = "富士山の標高は何メートルですか？"
        routes.default_backend("gemini", msgs(q))
        routes.default_backend("groq", msgs(q))
        check("同じ質問の材料引きは1回だけ", len(searcher.calls) == 1,
              str(searcher.calls))
    finally:
        teardown()


def test_grounded_route_searcher_order():
    searcher, mc = setup()
    try:
        searchers = routes._get_searchers()
        check("出典引き経路の先頭はカプセルの検索器",
              searchers[0] is searcher, str(searchers))
        check("補いに要点層と教科書群が残る", len(searchers) == 3,
              str(len(searchers)))
    finally:
        teardown()


def test_model_end_to_end():
    searcher, mc = setup()
    try:
        model = VirtualLargeModel(routes=["gemini"],
                                  record_enabled=False)
        res = model.ask("富士山の標高は何メートルですか？")
        check("受け口を通して出典が付く",
              len(res["sources"]) == 1
              and res["sources"][0]["title"] == "富士山", str(res))
        check("答えが採用される", res["ok"] and "3776" in res["answer"],
              str(res))
        st = model.status()
        check("状態にカプセル標準化が出る",
              st["capsule_grounding"]["enabled"] is True, str(st))
    finally:
        teardown()


def main():
    test_api_route_gets_capsule_material()
    test_no_hit_no_material()
    test_disabled_no_fetch()
    test_personal_question_skipped()
    test_cache_one_fetch_per_question()
    test_grounded_route_searcher_order()
    test_model_end_to_end()
    if FAILURES:
        print("FAILED: %d 件" % len(FAILURES))
        return 1
    print("ALL OK (capsule grounding)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
