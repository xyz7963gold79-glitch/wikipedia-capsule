# -*- coding: utf-8 -*-
"""v0.9.4 改良の自動テスト（2026-12-21、冗長性・ファジー性）。

内容:
  1. 数値の近さの許容（numbers_close）: 切り捨て表記
     （3775.56 対 3775）と、小数表記にした整数値（3775.56 対
     3776.0）は近い値。同じ細かさで違う値（1867 対 1868、
     3.5 対 3.6）、離れた値（1222 対 1282）は近い値でない。
  2. number_sets_match の fuzzy は agree 側だけ: 既定
     （strict）では切り捨て表記は一致しない。
  3. 出典照合（passes_grounding）は厳しいまま: 切り捨て
     表記の数値は、出典の細かい値では照合を通らない
     （数値の守りは不変）。丸めで一致する値は従来どおり通る。
  4. 統合: 抜粋調の長い候補と短い候補（3775.56 m 対
     3,776メートル）は、数値の一致と全員の出典照合で統合
     される（今朝の富士山の実測の形）。本当に違う値同士は
     従来どおり「分からない」。許容で一致した時は checks に
     記録が残る。
  5. 単独の出典なし候補は採用しない（strict）。単独の
     出典つき候補、出典なし同士の全一致は従来どおり採用。

ネットワークも実モデルも使わない。
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from virtual_large.integrate import (  # noqa: E402
    agree, integrate, number_sets_match, numbers_close,
    passes_grounding)

FAILURES = []


def check(name, cond, detail=""):
    if cond:
        print("ok - %s" % name)
    else:
        print("NG - %s %s" % (name, detail))
        FAILURES.append(name)


def cand(route, text, sources=None):
    return {"route": route, "status": "ok", "text": text,
            "sources": sources or []}


SRC_FUJI = [{"title": "富士山", "citation": "出典: 記事「富士山」",
             "text": "富士山は、静岡県と山梨県に跨る活火山である。"
                     "標高は3775.56 mで、日本最高峰の独立峰である。"
                     "山頂には気象観測所がある。"}]
Q_FUJI = "富士山の標高は何メートルですか？"


def test_numbers_close():
    check("近さ: 3775.56 と 3776 は丸めで近い",
          numbers_close("3775.56", "3776"))
    check("近さ: 3775.56 と 3775 は切り捨てで近い",
          numbers_close("3775.56", "3775"))
    check("近さ: 3775.56 と 3776.0 は近い",
          numbers_close("3775.56", "3776.0"))
    check("近さ: 1867 と 1868 は近くない（同じ細かさ）",
          not numbers_close("1867", "1868"))
    check("近さ: 3.5 と 3.6 は近くない（同じ細かさ）",
          not numbers_close("3.5", "3.6"))
    check("近さ: 1222 と 1282 は近くない",
          not numbers_close("1222", "1282"))
    check("近さ: 3775.56 と 3900 は近くない",
          not numbers_close("3775.56", "3900"))
    check("近さ: 0.5 と 0.6 は近くない（同じ細かさ）",
          not numbers_close("0.5", "0.6"))
    check("近さ: 0 と 5 は近くない（0 が絡めば相対差は見ない）",
          not numbers_close("0", "5"))
    check("近さ: 同じ値は近い", numbers_close("670.4", "670.4"))


def test_number_sets_fuzzy_scope():
    check("集合: strict では切り捨て表記は一致しない",
          not number_sets_match({"3775.56"}, {"3775"}))
    check("集合: fuzzy では切り捨て表記も一致する",
          number_sets_match({"3775.56"}, {"3775"}, fuzzy=True))
    check("集合: fuzzy でも本当に違う値は一致しない",
          not number_sets_match({"3775.56"}, {"3000"}, fuzzy=True))


def test_grounding_stays_strict():
    c = cand("x", "標高は3775メートルです", sources=SRC_FUJI)
    check("照合: 切り捨て表記は出典の細かい値では通らない",
          not passes_grounding(c, frozenset(), Q_FUJI))
    c2 = cand("x", "標高は3776メートルです", sources=SRC_FUJI)
    check("照合: 丸めで一致する値は従来どおり通る",
          passes_grounding(c2, frozenset(), Q_FUJI))


def test_integrate_fuji_long_short():
    long_c = cand("local-grounded", SRC_FUJI[0]["text"],
                  sources=SRC_FUJI)
    short_c = cand("gemini", "富士山の標高は3,776メートルです。",
                   sources=SRC_FUJI)
    check("一致: 長い候補と短い候補は厳しい判定では一致しない",
          not agree(long_c["text"], short_c["text"], fuzzy=False))
    res = integrate([long_c, short_c], question=Q_FUJI)
    check("統合: 富士山の長い候補と短い候補は統合される",
          res["answer"] is not None
          and "3775.56" in res["answer"], str(res.get("basis")))
    check("統合: 数値の一致と照合での統合が根拠に残る",
          "数値の一致と照合" in (res.get("basis") or ""),
          str(res.get("basis")))
    check("統合: 冗長性の記録が checks に残る",
          any("冗長性" in c for c in res["checks"]),
          str(res.get("checks")))


def test_integrate_fuzzy_note():
    a = cand("a", "富士山の標高は3775.56メートルです。",
             sources=SRC_FUJI)
    src_b = [{"title": "富士山", "citation": "c",
              "text": "富士山の標高は3775メートルとされる。"}]
    b = cand("b", "富士山の標高は3775メートルです。", sources=src_b)
    res = integrate([a, b], question=Q_FUJI)
    check("統合: 切り捨て表記同士は許容で一致して採用される",
          res["answer"] is not None, str(res.get("basis")))
    check("統合: 許容で一致した事が checks に残る",
          any("冗長性の許容" in c for c in res["checks"]),
          str(res.get("checks")))


def test_integrate_real_disagreement():
    src_c = [{"title": "富士山", "citation": "c",
              "text": "標高は3000メートルである。"}]
    a = cand("a", "富士山の標高は3775.56メートルです。",
             sources=SRC_FUJI)
    b = cand("b", "富士山の標高は3000メートルです。", sources=src_c)
    res = integrate([a, b], question=Q_FUJI)
    check("統合: 本当に違う値同士は従来どおり分からない",
          res["answer"] is None, str(res.get("basis")))


def test_single_unsourced_not_adopted():
    res = integrate(
        [cand("local-grounded", "富士山の最高峰は5,300メートルです。")],
        question="富士山の高さはどれくらいですか？")
    check("単独: 出典のない単独の候補は採用しない",
          res["answer"] is None, str(res.get("basis")))
    check("単独: 不採用の候補も記録に残る",
          len(res["disagreements"]) == 1
          and any("採用しない" in c for c in res["checks"]),
          str(res.get("checks")))
    sourced = cand("shiori", "富士山の標高は3775.56メートルです。",
                   sources=SRC_FUJI)
    res2 = integrate([sourced], question=Q_FUJI)
    check("単独: 出典つきの単独の候補は従来どおり採用される",
          res2["answer"] is not None
          and "3775.56" in res2["answer"], str(res2.get("basis")))
    p1 = cand("a", "日本の首都は東京です。")
    p2 = cand("b", "日本の首都は東京です。")
    res3 = integrate([p1, p2], question="日本の首都はどこですか？")
    check("単独: 出典なし同士の全一致は従来どおり採用される",
          res3["answer"] is not None, str(res3.get("basis")))


def test_superlative_quoted_name():
    # v0.9.4 の物差しで出た形: 接尾辞（〜湖）では拾えない
    # 鉤括弧つきの作り話の名前が、材料の数値だけ借りて
    # 照合を通った。鉤括弧の名前も出典に無ければ通さない。
    from virtual_large.integrate import superlative_entity_mismatch
    q = "世界で一番大きい湖は何ですか？"
    fabricated = {"route": "local-grounded",
                  "text": "世界で一番大きい湖はアルゼンチンの"
                          "氷河湖「アルビノ」です。"
                          "面積は31,722 km2です。",
                  "sources": [{"title": "湖", "citation": "c",
                               "text": "バイカル湖の面積は31,722"
                                       "平方キロです。氷河湖も"
                                       "存在します。"}]}
    check("最上級: 鉤括弧の作り話の名前は取り違え",
          superlative_entity_mismatch(fabricated, q) is True)
    real = {"route": "local-grounded",
            "text": "世界で一番大きい湖は「カスピ海」です。",
            "sources": [{"title": "湖", "citation": "c",
                         "text": "カスピ海は世界最大の湖です。"}]}
    check("最上級: 出典に在る鉤括弧の名前は取り違えでない",
          superlative_entity_mismatch(real, q) is False)
    c = cand("x", fabricated["text"], sources=fabricated["sources"])
    check("照合: 鉤括弧の作り話の名前は照合を通らない",
          not passes_grounding(c, frozenset(), q))
    # 名前を出さない形の作り話（v0.9.4 の物差し2回目の形）:
    # 「アルゼンチンにある氷河湖」とだけ言い、材料の数値
    # （面積31,722・深さ1,637）を借りた答え。
    nameless = {"route": "local-grounded",
                "text": "アルゼンチンにある氷河湖は、面積"
                        "31,722 km²です。その深さは1,637 mです。",
                "sources": [{"title": "バイカル湖", "citation": "c",
                             "text": "バイカル湖の面積は31,722"
                                     "平方キロメートル、最大水深は"
                                     "1,637メートルである。"}]}
    check("最上級: 名前の無い作り話（地名が出典に無い）は"
          "取り違え",
          superlative_entity_mismatch(nameless, q) is True)
    c2 = cand("x", nameless["text"], sources=nameless["sources"])
    check("照合: 名前の無い作り話は照合を通らない",
          not passes_grounding(c2, frozenset(), q))
    legit = {"route": "local-grounded",
             "text": "世界で一番深い湖はバイカル湖で、深さは"
                     "1,637メートルです。",
             "sources": nameless["sources"]}
    check("最上級: 出典に在る名前と単位は取り違えでない",
          superlative_entity_mismatch(legit, q) is False)
    # 「日本一」の形（属性マーカー無し）でも門が開く事
    # （v0.9.4 の物差し3回目の実測）。
    q_ichi = "日本一大きい湖は何ですか？"
    fab_ichi = {"route": "local-grounded",
                "text": "アルゼンチンの氷河湖は、面積31,722 km²で"
                        "世界7位の大きさです。",
                "sources": nameless["sources"]}
    check("最上級: 「日本一」の質問でも作り話の地名は取り違え",
          superlative_entity_mismatch(fab_ichi, q_ichi) is True)
    legit_ichi = {"route": "local-grounded",
                  "text": "日本一大きい湖は琵琶湖です。"
                          "面積は670.4平方キロメートルです。",
                  "sources": [{"title": "琵琶湖", "citation": "c",
                               "text": "琵琶湖は日本最大の湖で、"
                                       "面積は670.4平方キロ"
                                       "メートルである。"}]}
    check("最上級: 「日本一」でも出典に在る名前は取り違えでない",
          superlative_entity_mismatch(legit_ichi, q_ichi) is False)


def main():
    test_numbers_close()
    test_superlative_quoted_name()
    test_number_sets_fuzzy_scope()
    test_grounding_stays_strict()
    test_integrate_fuji_long_short()
    test_integrate_fuzzy_note()
    test_integrate_real_disagreement()
    test_single_unsourced_not_adopted()
    print("FAILURES: %d" % len(FAILURES))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
