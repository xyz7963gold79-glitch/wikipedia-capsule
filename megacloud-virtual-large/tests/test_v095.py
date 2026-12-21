# -*- coding: utf-8 -*-
"""v0.9.5 改良の自動テスト（2026-12-21、湖の最上級の類題）。

内容:
  v0.9.4 の物差しで誤答採用の主因となった、最上級の質問への
  作り話のすり抜けへの対策。

  1. 名前を出さない作り話: 「アルゼンチンにある氷河湖は…
     深さ1,637 mで、世界で最も深い湖です」の形。種類の名詞
     （氷河湖）と、出典に在る地名（アルゼンチン）だけで、
     対象の固有名を一切出さず、材料の数値（バイカル湖の
     面積・深さ）を借りる。従来は出典照合を通って採用
     された。→ 名指しの裏付けが無いため取り違えとする。
  2. 後ろの文での名指し: 作り話の名前が最初の文でなく
     2文目以降に出る形も、出典に無ければ取り違えとする
     （従来は最初の文だけを見ていた）。
  3. 名指しした対象が出典の中で質問の最上級と結び付いて
     いない場合（実在する別の対象の名前＋別の対象の数値）
     も取り違えとする。
  4. 数値を含まない作り話にも、最上級の名指しの確認が
     掛かる（出典照合の入口で確認する）。
  5. 正しい答え（バイカル湖・琵琶湖・カスピ海）は従来
     どおり採用される。最上級でない質問には影響しない。

ネットワークも実モデルも使わない。
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from virtual_large.integrate import (  # noqa: E402
    integrate, passes_grounding, superlative_entity_mismatch)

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


# jawiki「湖」記事を模した材料。バイカル湖の数値（面積
# 31,722 km²・深さ1,637 m）と、氷河湖の例としての
# アルゼンチン湖を含む、現実の材料に近い構成。
SRC_LAKE = [{"title": "湖", "citation": "出典: 記事「湖」",
             "text": "湖は陸に囲まれた水域である。"
                     "世界最大の湖はカスピ海で、面積は371,000"
                     "平方キロメートルである。"
                     "バイカル湖は世界で最も深い湖で、深さは"
                     "1,637メートル、面積は31,722平方キロ"
                     "メートルである。"
                     "日本の最大の湖は琵琶湖で、面積は670"
                     "平方キロメートルである。"
                     "氷河湖は氷河の作用でできた湖で、"
                     "アルゼンチン湖やモレノ湖などが知られて"
                     "いる。"}]

Q_DEEP_WORLD = "世界で一番深い湖は何ですか？"
Q_BIG_WORLD = "世界で一番大きい湖は何ですか？"
Q_BIG_JP = "日本で一番大きい湖は何ですか？"
Q_BIG_JP_ICHI = "日本一大きい湖は何ですか？"


def test_nameless_fabrication():
    # 1. 名前を出さない作り話（v0.9.4 物差しの実測の形）
    c = cand("local-grounded",
             "アルゼンチンにある氷河湖は、アルゼンチンの最大の"
             "湖で、面積31,722 km²です。その深さは1,637 mで、"
             "世界で最も深い湖です。", SRC_LAKE)
    check("名指しなし: 取り違えと判定される",
          superlative_entity_mismatch(c, Q_DEEP_WORLD) is True)
    check("名指しなし: 出典照合を通らない",
          passes_grounding(c, question=Q_DEEP_WORLD) is False)
    res = integrate([c], question=Q_DEEP_WORLD)
    check("名指しなし: 統合で採用されない",
          res["answer"] is None, str(res.get("basis")))


def test_late_sentence_naming():
    # 2. 作り話の名前が2文目以降に出る形
    c = cand("local-grounded",
             "湖には多くの種類があります。世界で一番大きい湖は"
             "アルゼンチンの「ルミナ湖」です。面積は31,722 km²"
             "です。", SRC_LAKE)
    check("後ろの文の名指し: 出典に無い名前は取り違え",
          superlative_entity_mismatch(c, Q_BIG_WORLD) is True)
    res = integrate([c], question=Q_BIG_WORLD)
    check("後ろの文の名指し: 統合で採用されない",
          res["answer"] is None, str(res.get("basis")))


def test_wrong_entity_borrowed_numbers():
    # 3. 実在する別の対象の名前＋別の対象の数値
    c = cand("local-grounded",
             "世界で一番深い湖は琵琶湖です。深さは1,637"
             "メートルです。", SRC_LAKE)
    check("別の対象: 出典の中で最上級と結び付かなければ取り違え",
          superlative_entity_mismatch(c, Q_DEEP_WORLD) is True)
    res = integrate([c], question=Q_DEEP_WORLD)
    check("別の対象: 統合で採用されない",
          res["answer"] is None, str(res.get("basis")))


def test_ichi_uncertain_adoption():
    # 「日本一」の形: 数値が照合できず未確定の扱いで採用
    # されていた形（v0.9.4 物差しの実測）。名指しの裏付けが
    # 無ければ、未確定でも採用しない。
    c = cand("local-grounded",
             "アルゼンチンの氷河湖は、面積31,722 km²で世界7位の"
             "日本最大の湖を約46倍の大きさを誇る巨大な湖です。"
             "深さ1,637mの世界1位の深さを持つ湖です。", SRC_LAKE)
    res = integrate([c], question=Q_BIG_JP_ICHI)
    check("日本一: 名指しの裏付けが無ければ採用されない",
          res["answer"] is None, str(res.get("basis")))


def test_no_number_fabrication():
    # 4. 数値を含まない作り話にも名指しの確認が掛かる
    c = cand("local-grounded",
             "世界で一番大きい湖は、アルゼンチンにある氷河湖"
             "です。この湖は氷河の作用によって形成された、"
             "自然起源の湖として知られています。", SRC_LAKE)
    check("数値なし作り話: 出典照合を通らない",
          passes_grounding(c, question=Q_BIG_WORLD) is False)


def test_correct_answers_kept():
    # 5. 正しい答えは従来どおり
    cases = [
        (Q_DEEP_WORLD,
         "世界で一番深い湖はバイカル湖で、深さは1,637"
         "メートルです。"),
        (Q_BIG_JP,
         "日本で一番大きい湖は琵琶湖です。面積は670平方"
         "キロメートルです。"),
        (Q_BIG_WORLD,
         "世界で一番大きい湖はカスピ海です。面積は371,000"
         "平方キロメートルです。"),
        (Q_BIG_JP_ICHI,
         "日本一大きい湖は琵琶湖です。"),
    ]
    for q, text in cases:
        c = cand("local-grounded", text, SRC_LAKE)
        check("正しい答え: 取り違えでない（%s）" % text[:14],
              superlative_entity_mismatch(c, q) is False)
        res = integrate([c], question=q)
        check("正しい答え: 採用される（%s）" % text[:14],
              res["answer"] is not None, str(res.get("basis")))


def test_non_superlative_unaffected():
    src_fuji = [{"title": "富士山", "citation": "出典: 記事「富士山」",
                 "text": "富士山は、静岡県と山梨県に跨る活火山で"
                         "ある。標高は3775.56 mで、日本最高峰の"
                         "独立峰である。"}]
    c = cand("local-grounded",
             "富士山の標高は3775.56メートルです。", src_fuji)
    check("最上級でない質問: 出典照合は従来どおり通る",
          passes_grounding(c, question="富士山の標高は何メートル"
                                       "ですか？") is True)


def main():
    test_nameless_fabrication()
    test_late_sentence_naming()
    test_wrong_entity_borrowed_numbers()
    test_ichi_uncertain_adoption()
    test_no_number_fabrication()
    test_correct_answers_kept()
    test_non_superlative_unaffected()
    print("FAILURES: %d" % len(FAILURES))
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
