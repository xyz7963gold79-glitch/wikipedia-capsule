# -*- coding: utf-8 -*-
"""v0.9.3 改良の自動テスト（2026-12-21）。

内容:
  1. 主題の言い換え吸収の拡充（topic_expand）: 量・寸法
     （全高・深度・重量・時速・気温/温度）と分類名（河川・
     島嶼・海洋・沙漠・橋梁・山岳）の組が、どちらの向きでも
     広がる事。
  2. 言い換えで正しい記事が落ちない事: 従来判定
     （fields.source_on_topic）では落ちる材料が、wide 判定
     では通る事（「全高」で聞いて記事側が「標高」の例）。
  3. 材料引きの歯止め（capsule_source.fetch_sources）:
     当初案（判定を wide へ広げる）は物差しで誤った答えの
     採用が増えたため不採用とし、従来判定のままである事を
     固定する。あわせて、最上級の照合の追加（名指しした
     対象が出典に無い答えを通さない）を確認する。
  4. 総合の常駐モード（system_cli.serve_handle）: JSONの
     要求・素の質問文・外部対応の指定・空行（終了）が
     取り決めどおりに扱われる事。

ネットワークも実モデルも使わない。
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from virtual_large import capsule_source  # noqa: E402
from virtual_large.fields import source_on_topic  # noqa: E402
from virtual_large.topic_expand import (  # noqa: E402
    expand_terms, focus_terms_wide, source_on_topic_wide)
import system_cli  # noqa: E402

FAILURES = []


def check(name, cond, detail=""):
    if cond:
        print("ok - %s" % name)
    else:
        print("NG - %s %s" % (name, detail))
        FAILURES.append(name)


class FakeSearcher:
    """capsule_source 用の見本の検索器（basedb 経由で使われる）。"""

    def __init__(self, hit):
        self._hit = hit

    def search(self, question):
        return self._hit


def test_expand():
    check("言い換え: 全高→標高・高さ",
          set(expand_terms(["全高"])) >= {"標高", "高さ"})
    check("言い換え: 標高→全高",
          "全高" in expand_terms(["標高"]))
    check("言い換え: 深度→水深・深さ",
          set(expand_terms(["深度"])) >= {"水深", "深さ"})
    check("言い換え: 重量→体重・重さ",
          set(expand_terms(["重量"])) >= {"体重", "重さ"})
    check("言い換え: 時速→速度・速さ",
          set(expand_terms(["時速"])) >= {"速度", "速さ"})
    check("言い換え: 気温→温度",
          "温度" in expand_terms(["気温"]))
    check("言い換え: 河川→川", "川" in expand_terms(["河川"]))
    check("言い換え: 島嶼→島", "島" in expand_terms(["島嶼"]))
    check("言い換え: 海洋→海", "海" in expand_terms(["海洋"]))
    check("言い換え: 沙漠→砂漠", "砂漠" in expand_terms(["沙漠"]))
    check("言い換え: 橋梁→橋", "橋" in expand_terms(["橋梁"]))
    check("言い換え: 山岳→山", "山" in expand_terms(["山岳"]))
    terms = focus_terms_wide("富士山の全高は何メートルですか？")
    check("主題の語（wide）: 全高の質問に標高が含まれる",
          "全高" in terms and "標高" in terms, str(terms))


def test_wide_gate():
    src = {"title": "富士山",
           "text": "富士山は日本の活火山である。標高は3775.56 mで、"
                   "日本最高峰の独立峰である。"}
    q = "富士山の全高は何メートルですか？"
    check("従来判定では落ちる（全高≠標高）",
          source_on_topic(q, src) is False)
    check("wide 判定では通る（言い換え吸収）",
          source_on_topic_wide(q, src) is True)
    off = {"title": "日本",
           "text": "日本国。東アジアの島国であり、北海道・本州・"
                   "四国・九州の主要4島から構成される。"}
    q2 = "日本で一番大きい湖は何ですか？"
    check("主題違いの材料は wide でも落ちる",
          source_on_topic_wide(q2, off) is False)


def test_fetch_sources_gate_unchanged():
    # fetch_sources の歯止めは従来判定のまま（wide 化は
    # 物差しで不採用になった。実施記録 v0.9.3 参照）。
    hit = {"status": "found", "kind": "capsule",
           "title": "富士山",
           "excerpt": "富士山は日本の活火山である。標高は"
                      "3775.56 mで、日本最高峰の独立峰である。",
           "citation": "出典: 記事「富士山」"}
    capsule_source.set_searcher_for_test(FakeSearcher(hit))
    capsule_source.set_enabled(True)
    try:
        got = capsule_source.fetch_sources(
            "富士山の標高は何メートルですか？")
        check("材料引き: 主題の合う材料が渡る",
              len(got) == 1 and got[0]["title"] == "富士山",
              str(got))
        got2 = capsule_source.fetch_sources(
            "富士山の全高は何メートルですか？")
        check("材料引き: 言い換えだけの材料は従来どおり落ちる"
              "（wide 化は不採用）", got2 == [], str(got2))
        got3 = capsule_source.fetch_sources(
            "日本で一番大きい湖は何ですか？")
        check("材料引き: 主題違いの材料は渡らない", got3 == [],
              str(got3))
    finally:
        capsule_source.set_searcher_for_test(None)
        capsule_source.set_enabled(None)


def test_grounding_superlative_entity():
    # 最上級の質問で、数値が出典と一致しても、名指しした
    # 対象が出典に無ければ照合を通らない（v0.9.3 の追加）。
    from virtual_large.integrate import passes_grounding
    q = "日本で一番大きい湖は何ですか？"
    fabricated = {"route": "local-grounded",
                  "text": "日本で一番大きい湖はマリラ湖です。"
                          "面積は31,722平方キロです。",
                  "sources": [{"title": "湖", "citation": "c",
                               "text": "日本で最大の湖は琵琶湖です。"
                                       "バイカル湖の面積は31,722"
                                       "平方キロです。"}]}
    check("照合: 作り話の名前は通らない",
          passes_grounding(fabricated, frozenset(), q) is False)
    real = {"route": "local-grounded",
            "text": "日本で一番大きい湖は琵琶湖です。"
                    "面積は670.4平方キロです。",
            "sources": [{"title": "湖", "citation": "c",
                         "text": "日本で最大の湖は琵琶湖です。"
                                 "面積は670.4平方キロです。"}]}
    check("照合: 出典に在る名前は通る",
          passes_grounding(real, frozenset(), q) is True)
    plain = {"route": "local-grounded",
             "text": "富士山の標高は3775.56メートルです。",
             "sources": [{"title": "富士山", "citation": "c",
                          "text": "標高は3775.56メートルです。"}]}
    check("照合: 最上級でない質問は従来どおり",
          passes_grounding(plain, frozenset(),
                           "富士山の標高は何メートルですか？")
          is True)


def test_single_source_unverified_not_adopted():
    # 名指しした対象が出典に無い事がはっきりした単独の
    # 出典つき候補は、「照合は未確定」の扱いでも採用しない
    # （v0.9.3）。照合が確かめられなかっただけの候補は
    # 従来どおり未確定と明記して採用する。
    from virtual_large.integrate import integrate
    cand = {"route": "local-grounded", "status": "ok",
            "text": "世界で最も深い湖はパラパラ湖です。"
                    "面積は約31,722平方キロです。",
            "sources": [{"title": "湖", "citation": "c",
                         "text": "バイカル湖の面積は31,722"
                                 "平方キロです。"}]}
    res = integrate([cand], question="世界で一番深い湖は何ですか？")
    check("統合: 名指しが出典に無い単独候補は不採用",
          res["answer"] is None, str(res.get("basis")))
    good = {"route": "local-grounded", "status": "ok",
            "text": "日本で一番大きい湖は琵琶湖です。",
            "sources": [{"title": "湖", "citation": "c",
                         "text": "日本で最大の湖は琵琶湖です。"}]}
    res2 = integrate([good],
                     question="日本で一番大きい湖は何ですか？")
    check("統合: 照合を通る単独の出典つき候補は採用",
          res2["answer"] is not None
          and "琵琶湖" in res2["answer"], str(res2.get("basis")))


class FakeSystem:
    def __init__(self):
        self.calls = []

    def ask(self, q, context=None):
        self.calls.append((q, context))
        return {"answer": "答え", "status": "ok", "q": q}


def test_serve_handle():
    fake = FakeSystem()
    out = system_cli.serve_handle(
        fake, json.dumps({"q": "富士山の標高は？"}))
    res = json.loads(out)
    check("常駐: JSONの要求に応答が返る",
          res["answer"] == "答え" and fake.calls[-1][1] is None)
    out = system_cli.serve_handle(
        fake, json.dumps({"q": "連絡です", "external": True}))
    check("常駐: 外部対応の指定が context に渡る",
          fake.calls[-1][1] == {"channel": "external"})
    out = system_cli.serve_handle(fake, "素の質問文")
    check("常駐: 素の行は質問文として扱う",
          json.loads(out)["q"] == "素の質問文")
    check("常駐: 空行は終了（None）",
          system_cli.serve_handle(fake, "  ") is None)


def main():
    test_expand()
    test_wide_gate()
    test_fetch_sources_gate_unchanged()
    test_grounding_superlative_entity()
    test_single_source_unverified_not_adopted()
    test_serve_handle()
    print("FAILURES: %d" % len(FAILURES))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
