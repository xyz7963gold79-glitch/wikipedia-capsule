# -*- coding: utf-8 -*-
"""v0.9.6 改良の自動テスト（2026-12-21、教科書群を常識の層に）。

内容:
  基盤DBの教科書群の層を、統合の「常識の照合先」として引く
  仕組み（integrate._textbook_arbitrate）への対策と確認。

  1. 出典つき同士が食い違い、自分の出典照合でも定まらない時、
     教科書群で裏付けられた側を採用する。
  2. 教科書群でも裏付けが定まらない（どちらも裏付けられない）
     場合は、従来どおり「分からない」に倒す。
  3. 裏付けられた候補同士が互いに食い違う場合は、教科書群
     でも定まらないものとして倒す（多数決にしない）。
  4. 出典のない単独の候補は、教科書群で裏付けられれば、
     教科書群の出典を付けて採用する。教科書本文に無い数値を
     言う候補は裏付けられず、従来どおり採用しない。
  5. 出典のない候補同士の食い違いも、教科書群の裏付けが
     1つに定まれば採用する。
  6. 教科書群に材料が無い場合は、全て従来どおりの扱いに戻る。
  7. 出典つき同士が一致しても自分の照合を通らない時、
     教科書群の裏付けで採用する。
  8. 質問の主題に合わない教科書材料では裏付けにならない
     （主題の歯止めは教科書照合でも掛かる）。

教科書群の引き方は差し替え（set_textbook_lookup）で与え、
ネットワークも実モデルも使わない。実在の教科書群の形に
近い材料（社会「江戸時代」章を模した物）を使う。
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from virtual_large.integrate import (  # noqa: E402
    integrate, set_textbook_lookup)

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


# 教科書『社会』「江戸時代」章を模した材料。江戸時代の
# 1603〜1868 と、明治時代の 1868〜1912 の両方を含む
# （裏付けが割れる形の再現のため）。
TB_EDO = [{"layer": "textbook", "kind": "textbook",
           "title": "社会「江戸時代」",
           "citation": "出典: 教科書『社会』「江戸時代」章",
           "text": "江戸時代は、日本の歴史の内江戸幕府（徳川幕府）"
                   "の統治時代を指す時代区分である。江戸時代は"
                   "1603年から1868年まで続いた。明治時代は"
                   "1868年から1912年まで続いた。"}]

Q_EDO = "日本の歴史で、江戸時代はいつからいつまでですか？"

# 数値を含まない出典（自分の出典では照合が定まらない形）
SRC_NONUM = [{"title": "時代区分", "citation": "c",
              "text": "江戸時代は日本の時代区分の一つである。"}]

TXT_OK = ("江戸時代は、江戸幕府の統治した時代で、1603年から"
          "1868年まで続きました。")
TXT_WRONG = ("江戸時代は、江戸幕府の統治した時代で、1600年から"
             "1867年まで続きました。")
TXT_MEIJI = ("江戸時代は、江戸幕府の統治した時代で、1868年から"
             "1912年まで続きました。")


def use_textbook(sources):
    set_textbook_lookup(lambda q: sources)


def test_disagreement_arbitrated():
    # 1. 出典つき同士の食い違い → 教科書で裏付けられた側
    use_textbook(TB_EDO)
    a = cand("a", TXT_OK, sources=SRC_NONUM)
    b = cand("b", TXT_WRONG, sources=SRC_NONUM)
    res = integrate([a, b], question=Q_EDO)
    check("食い違い: 教科書で裏付けられた側が採用される",
          res["answer"] is not None and "1603" in res["answer"],
          str(res.get("basis")))
    check("食い違い: 根拠に教科書群の照合が残る",
          "教科書群" in (res.get("basis") or ""),
          str(res.get("basis")))


def test_no_support_falls_back():
    # 2. どちらも教科書で裏付けられない → 従来どおり倒す
    use_textbook(TB_EDO)
    a = cand("a", "江戸時代は、江戸幕府の統治した時代で、"
                  "1700年から1800年まで続きました。",
             sources=SRC_NONUM)
    b = cand("b", TXT_WRONG, sources=SRC_NONUM)
    res = integrate([a, b], question=Q_EDO)
    check("裏付けなし: 従来どおり分からない",
          res["answer"] is None, str(res.get("basis")))


def test_split_support_falls_back():
    # 3. 裏付けが割れて食い違う → 定まらないものとして倒す
    use_textbook(TB_EDO)
    a = cand("a", TXT_OK, sources=SRC_NONUM)
    b = cand("b", TXT_MEIJI, sources=SRC_NONUM)
    res = integrate([a, b], question=Q_EDO)
    check("裏付けが割れる: 分からないに倒す",
          res["answer"] is None, str(res.get("basis")))
    check("裏付けが割れる: その旨が点検記録に残る",
          any("裏付けが割れて" in c for c in res["checks"]),
          str(res.get("checks")))


def test_single_plain_backed():
    # 4. 単独の出典なし候補: 教科書裏付けで採用、出典は教科書
    use_textbook(TB_EDO)
    res = integrate([cand("a", TXT_OK)], question=Q_EDO)
    check("単独: 教科書裏付けで採用される",
          res["answer"] is not None and "1603" in res["answer"],
          str(res.get("basis")))
    check("単独: 答えの出典が教科書群になる",
          bool(res["sources"])
          and res["sources"][0].get("title") == "社会「江戸時代」",
          str(res.get("sources")))
    # 教科書本文に無い数値は裏付けられない
    res2 = integrate(
        [cand("a", "江戸時代は、江戸幕府の統治した時代で、"
                   "1500年から1600年まで続きました。")],
        question=Q_EDO)
    check("単独: 教科書に無い数値は従来どおり採用しない",
          res2["answer"] is None, str(res2.get("basis")))


def test_plain_disagreement_arbitrated():
    # 5. 出典なし同士の食い違い → 教科書裏付けで採用
    use_textbook(TB_EDO)
    res = integrate([cand("a", TXT_OK), cand("b", TXT_WRONG)],
                    question=Q_EDO)
    check("出典なし食い違い: 裏付けられた側が採用される",
          res["answer"] is not None and "1603" in res["answer"],
          str(res.get("basis")))
    check("出典なし食い違い: 出典として教科書群が付く",
          bool(res["sources"])
          and res["sources"][0].get("layer") == "textbook",
          str(res.get("sources")))


def test_no_textbook_material_unchanged():
    # 6. 教科書群に材料が無い → 全て従来どおり
    use_textbook([])
    a = cand("a", TXT_OK, sources=SRC_NONUM)
    b = cand("b", TXT_WRONG, sources=SRC_NONUM)
    res = integrate([a, b], question=Q_EDO)
    check("材料なし: 出典つき食い違いは従来どおり分からない",
          res["answer"] is None, str(res.get("basis")))
    res2 = integrate([cand("a", TXT_OK)], question=Q_EDO)
    check("材料なし: 単独の出典なしは従来どおり採用しない",
          res2["answer"] is None, str(res2.get("basis")))


def test_agree_but_ungrounded_backed():
    # 7. 一致した出典つき同士が自分の照合を通らない → 教科書
    use_textbook(TB_EDO)
    a = cand("a", TXT_OK, sources=SRC_NONUM)
    b = cand("b", TXT_OK, sources=SRC_NONUM)
    res = integrate([a, b], question=Q_EDO)
    check("一致・照合不通: 教科書裏付けで採用される",
          res["answer"] is not None and "1603" in res["answer"],
          str(res.get("basis")))


def test_off_topic_textbook_not_used():
    # 8. 主題に合わない教科書材料は裏付けにならない
    use_textbook(TB_EDO)
    res = integrate(
        [cand("a", "富士山の標高は1603メートルです。")],
        question="富士山の標高は何メートルですか？")
    check("主題違い: 教科書材料では裏付けられず採用しない",
          res["answer"] is None, str(res.get("basis")))


def test_real_textbook_deep_search():
    # 9. 実在の教科書群への深引き（基盤DB textbook_search）と、
    #    それを使った統合の実地確認。教科書群の中に実在する
    #    内容（江戸時代の年号、各国の首都）に届き、実在しない
    #    内容（富士山の標高・湖）では裏付けにならない事を見る。
    from virtual_large import basedb

    def real_lookup(q):
        return basedb.textbook_search(q)["sources"]

    set_textbook_lookup(real_lookup)
    r = basedb.textbook_search(Q_EDO)
    check("深引き: 江戸時代の章が引ける",
          r["status"] == "found"
          and any("江戸時代" in s["title"] for s in r["sources"]),
          str(r.get("tried")))
    check("深引き: 抜粋に1603と1868が入る",
          any("1603" in s["text"] and "1868" in s["text"]
              for s in r["sources"]))
    r = basedb.textbook_search("フランスの首都はどこですか？")
    check("深引き: 首都の材料（パリ）が引ける",
          r["status"] == "found"
          and any("パリ" in s["text"] for s in r["sources"]),
          str([s["title"] for s in r["sources"]]))
    r = basedb.textbook_search("私の飼い猫の体重は何キロですか？")
    check("深引き: 教科書群に無い事は引けない",
          r["status"] == "not_found", str(r.get("tried"))[:120])
    # 統合の実地: 単独の出典なし候補が、実在の教科書材料で
    # 裏付けられれば採用され、教科書に無い数値は採用されない
    res = integrate([cand("a", "フランスの首都はパリです。")],
                    question="フランスの首都はどこですか？")
    check("実地: パリは教科書裏付けで採用される",
          res["answer"] is not None and "パリ" in res["answer"],
          str(res.get("basis")))
    check("実地: 出典は教科書群（世界の国々）になる",
          bool(res["sources"])
          and any("世界の国々" in (s.get("title") or "")
                  for s in res["sources"]),
          str(res.get("sources"))[:160])
    res = integrate(
        [cand("a", "富士山の標高は3775.56メートルです。")],
        question="富士山の標高は何メートルですか？")
    check("実地: 教科書に無い標高は裏付けられず採用しない",
          res["answer"] is None, str(res.get("basis")))


def main():
    try:
        test_disagreement_arbitrated()
        test_no_support_falls_back()
        test_split_support_falls_back()
        test_single_plain_backed()
        test_plain_disagreement_arbitrated()
        test_no_textbook_material_unchanged()
        test_agree_but_ungrounded_backed()
        test_off_topic_textbook_not_used()
        test_real_textbook_deep_search()
    finally:
        set_textbook_lookup(None)
    print("FAILURES: %d" % len(FAILURES))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
