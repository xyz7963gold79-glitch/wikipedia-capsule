# -*- coding: utf-8 -*-
"""v0.8.0 改良の自動テスト（偽バックエンド・偽の窓口。回線不要）。

対象:
  1. 候補生成の拡張（ais-agent の derived_candidates）: 主題の
     名詞・分類の言い換え・「〜の一覧」が候補に足される事。
  2. 引けた記事の順位付け（LocalCapsuleSearch._rank_found）:
     汎用の主体記事（「日本」）より主題に合う記事（「湖」）が
     選ばれる事、主体の記事＋抜粋の主題（「フランス」）が
     汎用の主題記事（「首都」）より優先される事、複合題
     （「日本の首都」）が最優先になる事、当たる記事が1つだけ
     の時は従来どおりそれが返る事。
  3. 辞退の除外（integrate の strict）: 出典つきの辞退が
     答えとして採用されない事。辞退を除いた残りで従来どおり
     統合される事。出典同士の本当の食い違いは従来どおり
     「分からない」のままである事。
  4. 一致判定の言い回し吸収（agree の塊比べ）: 「東京です」と
     「首都は東京です」が一致し、「東京」と「京都」は従来
     どおり食い違いになる事。
  5. 主題の取り方（question_focus）: 「どれくらい」の言い換え
     でも主題（高さ）が取れる事。
"""
import importlib.util
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from virtual_large.fields import question_focus  # noqa: E402
from virtual_large.integrate import agree, integrate  # noqa: E402

FAILURES = []


def check(name, cond, detail=""):
    if cond:
        print("ok - %s" % name)
    else:
        print("NG - %s %s" % (name, detail))
        FAILURES.append(name)


def cand(route, text, sources=None, status="ok"):
    return {"route": route, "status": status, "text": text,
            "model": "fake", "sources": sources or [],
            "elapsed_s": 0.01, "detail": ""}


def _load_ais_agent():
    path = os.path.join(os.path.expanduser("~"), "workspace",
                        "ais-agent", "ais_agent.py")
    spec = importlib.util.spec_from_file_location(
        "test_v080_ais_agent", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ais_agent = _load_ais_agent()


# --- 1. 候補生成の拡張 ------------------------------------------------------

def test_derived_candidates():
    got = ais_agent.derived_candidates("日本で一番大きい湖は何ですか？")
    check("候補: 湖の質問に主題の名詞「湖」が入る", "湖" in got, str(got))
    check("候補: 湖の質問に言い換え「湖沼」が入る", "湖沼" in got, str(got))
    check("候補: 湖の質問に「湖沼の一覧」が入る",
          "湖沼の一覧" in got, str(got))
    got2 = ais_agent.derived_candidates("日本の首都はどこですか？")
    check("候補: 首都の質問に「首都」が入る", "首都" in got2, str(got2))
    got3 = ais_agent.derived_candidates("富士山の標高は何メートルですか？")
    check("候補: 標高の質問に「標高」が入る（量り言葉は主題にしない）",
          "標高" in got3, str(got3))


# --- 2. 引けた記事の順位付け --------------------------------------------------

class FakeWindow:
    """タイトル→記事（抜粋）の対応表で答える、窓口の見本。"""

    def __init__(self, articles):
        self.articles = articles  # {title: excerpt}

    def lookup(self, title):
        if title in self.articles:
            return {"status": "found",
                    "source": {"article_title": title,
                               "database": "見本DB", "doi": "10.0000/fake"},
                    "excerpt": self.articles[title]}
        return {"status": "not_found", "title_candidates": []}


def _search(articles, question):
    s = ais_agent.LocalCapsuleSearch(window=FakeWindow(articles))
    return s.search(question)


def test_rank_prefers_topic_article_over_generic():
    articles = {
        "日本": "日本国。東アジアの島国であり、約1万4千の島々から"
                "構成される国である。",
        "湖": "湖は、湖沼のうち比較的大きなもの。日本最大の湖は"
              "琵琶湖である。",
    }
    hit = _search(articles, "日本で一番大きい湖は何ですか？")
    check("順位: 湖の質問では記事「日本」より「湖」が選ばれる",
          hit.get("status") == "found" and hit.get("title") == "湖",
          str(hit.get("title")))


def test_rank_prefers_subject_article_with_topic():
    articles = {
        "フランス": "フランス共和国。首都はパリである。欧州の大国。",
        "首都": "首都とは、一国の統治機関が置かれている都市のこと。",
    }
    hit = _search(articles, "フランスの首都はどこですか？")
    check("順位: 首都の質問では記事「首都」より「フランス」が選ばれる",
          hit.get("status") == "found" and hit.get("title") == "フランス",
          str(hit.get("title")))


def test_rank_prefers_compound_title():
    articles = {
        "日本の首都": "日本の首都は東京である。法令上の定義はない。",
        "日本": "日本国。東アジアの島国である。",
    }
    hit = _search(articles, "日本の首都はどこですか？")
    check("順位: 複合題「日本の首都」が最優先になる",
          hit.get("status") == "found"
          and hit.get("title") == "日本の首都",
          str(hit.get("title")))


def test_rank_fallback_single_hit():
    articles = {"日本": "日本国。東アジアの島国である。"}
    hit = _search(articles, "日本で一番大きい湖は何ですか？")
    check("順位: 当たる記事が1つだけなら従来どおりそれが返る",
          hit.get("status") == "found" and hit.get("title") == "日本",
          str(hit.get("title")))


# --- 3. 辞退の除外（strict） --------------------------------------------------

SRC_FRANCE = {"title": "フランス", "citation": "出典: 記事「フランス」",
              "text": "フランス共和国。首都はパリである。"}


def test_strict_refusal_not_adopted():
    cands = [cand("local-grounded",
                  "提供された材料にフランスの首都についての記載は"
                  "ありません。そのため、分かりません。",
                  sources=[SRC_FRANCE])]
    res = integrate(cands, question="フランスの首都はどこですか？")
    check("辞退: 出典つきの辞退だけでは答えにならない",
          res["answer"] is None, str(res))


def test_strict_refusal_filtered_others_integrate():
    cands = [cand("local-grounded",
                  "材料に記載はありません。分かりません。",
                  sources=[SRC_FRANCE]),
             cand("gemini", "フランスの首都はパリです"),
             cand("groq", "フランスの首都はパリです")]
    res = integrate(cands, question="フランスの首都はどこですか？")
    check("辞退: 辞退を除いた残りの一致で答えが出る",
          res["answer"] is not None and "パリ" in res["answer"],
          str(res))


def test_strict_genuine_disagreement_still_unknown():
    src_a = [{"title": "富士山", "citation": "出典A",
              "text": "富士山の標高は3776メートルである。"}]
    src_b = [{"title": "富士山", "citation": "出典B",
              "text": "富士山の標高は4000メートルである。"}]
    cands = [cand("local-grounded", "標高は3776メートルです",
                  sources=src_a),
             cand("gemini", "標高は4000メートルです", sources=src_b)]
    res = integrate(cands, question="富士山の標高は何メートルですか？")
    check("辞退: 出典同士の本当の食い違いは従来どおり分からない",
          res["answer"] is None, str(res))


# --- 4. 一致判定の言い回し吸収 -------------------------------------------------

def test_agree_wording_variants():
    check("一致: 「東京です」と「首都は東京です」は一致する",
          agree("東京です", "首都は東京です"))
    check("一致: 「東京です」と「京都です」は食い違う",
          not agree("東京です", "京都です"))
    check("一致: 「日本の首都は東京です」と「東京です」は一致する",
          agree("日本の首都は東京です", "東京です"))


# --- 5. 主題の取り方（言い換え） ----------------------------------------------

def test_question_focus_dore():
    check("主題: 「高さはどれくらい」でも主題は「高さ」",
          question_focus("富士山の高さはどれくらいですか？") == ["高さ"],
          str(question_focus("富士山の高さはどれくらいですか？")))


# --- 6. 追加の歯止め（改良後ベンチ第1回の実測を受けて） -------------------------

from virtual_large.integrate import (answer_superlative_mismatch,  # noqa: E402
                                     is_refusal, number_sets_match)


def test_refusal_material_absence_phrases():
    check("辞退: 「記述はありません」も辞退として扱う",
          is_refusal("提供された材料には、日本一大きい湖が何であるか"
                     "についての記述はありません。"))
    check("辞退: 通常の答えは辞退にしない",
          not is_refusal("日本で一番大きい湖は琵琶湖です。"))


def test_superlative_mismatch():
    check("属性: 「一番深い湖」に「最大の湖」は取り違え",
          answer_superlative_mismatch(
              "日本の最大の湖は琵琶湖です。",
              "日本で一番深い湖は何ですか？"))
    check("属性: 「一番大きい湖」に「最大の湖」は取り違えでない",
          not answer_superlative_mismatch(
              "日本の最大の湖は琵琶湖です。",
              "日本で一番大きい湖は何ですか？"))
    check("属性: 「一番深い湖」に「最も深い湖」は取り違えでない",
          not answer_superlative_mismatch(
              "世界で最も深い湖はバイカル湖です。",
              "世界で一番深い湖は何ですか？"))
    check("属性: 最上級でない質問では取り違えにしない",
          not answer_superlative_mismatch(
              "日本の最大の湖は琵琶湖です。",
              "琵琶湖について教えてください。"))


def test_superlative_mismatch_not_adopted():
    src_lake = [{"title": "湖", "database": "見本DB",
                 "doi": "10.0000/fake",
                 "text": "湖は湖沼のうち比較的大きなもの。"
                         "日本最大の湖は琵琶湖である。"}]
    res = integrate([cand("local", "日本の最大の湖は琵琶湖です。",
                          sources=src_lake)],
                    question="日本で一番深い湖は何ですか？")
    check("属性: 取り違えた答えは採用されない",
          res["answer"] is None, str(res))
    res2 = integrate([cand("local", "日本で一番大きい湖は琵琶湖です。",
                           sources=src_lake)],
                     question="日本で一番大きい湖は何ですか？")
    check("属性: 属性が合う答えは従来どおり採用される",
          res2["answer"] is not None
          and "琵琶湖" in (res2["answer"] or ""), str(res2))


def test_superlative_scope_mismatch():
    check("範囲: 「世界で一番大きい湖」に「日本最大の湖」は取り違え",
          answer_superlative_mismatch(
              "日本最大の湖は琵琶湖です。",
              "世界で一番大きい湖は何ですか？"))
    check("範囲: 「世界で一番大きい湖」に「世界最大の湖」は取り違えでない",
          not answer_superlative_mismatch(
              "世界最大の湖はカスピ海です。",
              "世界で一番大きい湖は何ですか？"))
    check("範囲: 「日本で一番大きい湖」に「日本最大の湖」は取り違えでない",
          not answer_superlative_mismatch(
              "日本最大の湖は琵琶湖です。",
              "日本で一番大きい湖は何ですか？"))


def test_grounding_entity_focus_link():
    from virtual_large.integrate import passes_grounding
    lake = [{"title": "湖", "text":
             "湖は湖沼のうち比較的大きなもの。日本最大の湖は"
             "琵琶湖である。世界最大の湖はカスピ海で、最も深い"
             "湖はバイカル湖である。"}]
    fr = [{"title": "フランス",
           "text": "フランス共和国。首都はパリである。"}]
    check("照合: 属性と結び付かない作り話は通らない",
          not passes_grounding(
              cand("local", "日本の最も深い湖は琵琶湖です。",
                   sources=lake),
              question="日本で一番深い湖は何ですか？"))
    check("照合: 出典に無い名詞の作り話は通らない",
          not passes_grounding(
              cand("local", "日本最大の湖は「富山の湖」です。",
                   sources=lake),
              question="日本一大きい湖は何ですか？"))
    check("照合: 属性と結び付いた正しい答えは通る",
          passes_grounding(
              cand("local", "日本で一番大きい湖は琵琶湖です。",
                   sources=lake),
              question="日本で一番大きい湖は何ですか？"))
    check("照合: 首都の正しい答えは通る",
          passes_grounding(
              cand("local", "フランスの首都は、パリです。",
                   sources=fr),
              question="フランスの首都はどこですか？"))


def test_number_sets_subset():
    check("数値集合: 付随数値のある側へ包含されれば一致",
          number_sets_match({"3776"}, {"3775.56", "670.1"}))
    check("数値集合: 本当に違う値は従来どおり食い違い",
          not number_sets_match({"1222"}, {"1282"}))
    check("数値集合: 両側に余分な値があれば食い違い",
          not number_sets_match({"1222", "999"}, {"1282", "888"}))
    check("数値集合: 空集合同士は従来どおり",
          number_sets_match(set(), set()))


def main():
    test_derived_candidates()
    test_rank_prefers_topic_article_over_generic()
    test_rank_prefers_subject_article_with_topic()
    test_rank_prefers_compound_title()
    test_rank_fallback_single_hit()
    test_strict_refusal_not_adopted()
    test_strict_refusal_filtered_others_integrate()
    test_strict_genuine_disagreement_still_unknown()
    test_agree_wording_variants()
    test_question_focus_dore()
    test_refusal_material_absence_phrases()
    test_superlative_mismatch()
    test_superlative_mismatch_not_adopted()
    test_superlative_scope_mismatch()
    test_grounding_entity_focus_link()
    test_number_sets_subset()
    print("ALL OK (improvements v0.8.0)" if not FAILURES
          else "FAILURES: %s" % FAILURES)
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
