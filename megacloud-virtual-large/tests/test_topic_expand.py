# -*- coding: utf-8 -*-
"""主題の言い換え吸収（topic_expand）の自動テスト（2026-12-20）。

ネットワークも実モデルも使わない。次を確かめる:

  - 「高さ」の主題に「標高」の言い換えが足される（基盤DB 第1段の
    実施記録・改善点1の実例）。
  - source_on_topic（従来の歯止め）では落ちる材料が、
    source_on_topic_wide では通る。
  - 主題を取り違えた材料は、言い換えを足しても通らない
    （歯止めが緩み過ぎていない）。
  - 主題が定まらない質問では、従来どおり歯止めを掛けない。
  - 「湖」の主題に「湖沼」の言い換えが足される。
  - basedb.search が言い換え吸収つきの歯止めを使う（高さ→標高の
    材料が found になる）。
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from virtual_large import basedb  # noqa: E402
from virtual_large.fields import source_on_topic  # noqa: E402
from virtual_large.topic_expand import (expand_terms,  # noqa: E402
                                        focus_terms_wide,
                                        question_segments,
                                        source_on_topic_wide)

FAILURES = []


def check(name, cond, detail=""):
    if cond:
        print("ok - %s" % name)
    else:
        print("NG - %s %s" % (name, detail))
        FAILURES.append(name)


FUJI_EXCERPT = ("富士山は、日本の最高峰である。標高は3775.56メートルで、"
                "本州の中央部に位置する独立峰である。")


def test_expand_terms():
    terms = focus_terms_wide("富士山の高さはどれくらいですか？")
    check("高さの主題が取れる", "高さ" in terms, str(terms))
    check("標高の言い換えが足される", "標高" in terms, str(terms))
    terms2 = focus_terms_wide("日本で一番大きい湖は何ですか？")
    check("湖沼の言い換えが足される", "湖沼" in terms2, str(terms2))
    check("expand_terms は重なりを作らない",
          len(expand_terms(["高さ", "高さ"])) ==
          len(set(expand_terms(["高さ", "高さ"]))))


def test_wide_passes_paraphrase():
    src = {"title": "富士山", "text": FUJI_EXCERPT}
    q = "富士山の高さはどれくらいですか？"
    check("従来の歯止めでは落ちる（前提の確認）",
          source_on_topic(q, src) is False)
    check("言い換え吸収では通る", source_on_topic_wide(q, src) is True)


def test_wide_still_rejects_off_topic():
    src = {"title": "日本",
           "text": "日本は東アジアの島国である。首都は東京で、"
                   "四季の変化に富む国土を持つ。"}
    q = "日本で一番大きい湖は何ですか？"
    check("主題違いは言い換えでも通らない",
          source_on_topic_wide(q, src) is False)


def test_no_focus_no_guard():
    src = {"title": "何か", "text": "本文"}
    check("主題が定まらなければ歯止めなし",
          source_on_topic_wide("教えてください", src) is True)


class FakeSearcher:
    def __init__(self, hit):
        self._hit = hit

    def search(self, q):
        return dict(self._hit)


def test_basedb_uses_wide_guard():
    hit = {"status": "found", "kind": "capsule", "title": "富士山",
           "citation": "出典: 記事「富士山」", "excerpt": FUJI_EXCERPT}
    miss = {"status": "not_found", "kind": "points"}
    basedb.set_searchers_for_test(
        [FakeSearcher(hit), FakeSearcher(miss), FakeSearcher(miss)])
    try:
        res = basedb.search("富士山の高さはどれくらいですか？")
    finally:
        basedb.set_searchers_for_test(None)
    check("basedb: 高さ→標高の材料が found になる",
          res["status"] == "found" and len(res["sources"]) == 1,
          str(res)[:200])


def test_question_segments():
    segs = question_segments("銀河鉄道の夜の作者は誰ですか？")
    check("断片に銀河鉄道が入る", "銀河鉄道" in segs, str(segs))
    check("断片に作者が入る", "作者" in segs, str(segs))
    check("空の質問では断片なし", question_segments("") == [])


def main():
    test_expand_terms()
    test_question_segments()
    test_wide_passes_paraphrase()
    test_wide_still_rejects_off_topic()
    test_no_focus_no_guard()
    test_basedb_uses_wide_guard()
    if FAILURES:
        print("FAILED: %d 件" % len(FAILURES))
        return 1
    print("ALL OK (topic_expand)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
