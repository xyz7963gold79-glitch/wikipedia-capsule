# -*- coding: utf-8 -*-
"""v0.6.0 改良の自動テスト（偽バックエンド。回線・実モデル不要）。

対象:
  1. 数値の表記差（3775.56 と 3776 等）を同じ値として扱う事。
     本当に違う値は従来どおり食い違いになる事。
  2. 守りの振り分け: 出典が要らない種類（あいさつ・簡単な
     計算・基礎常識）は経路の一致で答え、出典確認が要る質問は
     従来どおり厳しい事。個人的な事は緩めない事。
  3. 採用の整え: 抜粋の断片が採用されず、完結した文に整う事。
     書式（LaTeX 等）が素の表記になる事。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from virtual_large import VirtualLargeModel  # noqa: E402
from virtual_large.fields import question_kind  # noqa: E402
from virtual_large.integrate import (  # noqa: E402
    agree, integrate, numbers_equivalent, passes_grounding)
from virtual_large.record import Recorder  # noqa: E402
from virtual_large.shape import shape_answer  # noqa: E402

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


# --- 1. 数値の表記差 -------------------------------------------------------

def test_numbers_equivalent():
    check("3775.56 と 3776 は同じ値（丸め）",
          numbers_equivalent("3775.56", "3776"))
    check("3776 と 3775.56 は同じ値（逆向き）",
          numbers_equivalent("3776", "3775.56"))
    check("3776 と 3776.0 は同じ値",
          numbers_equivalent("3776", "3776.0"))
    check("1867 と 1868 は違う値",
          not numbers_equivalent("1867", "1868"))
    check("3 と 3.5 は違う値（丸めても一致しない）",
          not numbers_equivalent("3", "3.5"))
    check("100 と 200 は違う値",
          not numbers_equivalent("100", "200"))
    check("92 と 92 は同じ値", numbers_equivalent("92", "92"))


def test_agree_numeric_forms():
    check("標高 3775.56 と 3776 の答えは一致する",
          agree("富士山の標高は3775.56メートルです",
                "富士山の標高は3776メートルです"))
    check("標高 3776 と 3000 の答えは一致しない",
          not agree("富士山の標高は3776メートルです",
                    "富士山の標高は3000メートルです"))


def test_grounding_numeric_forms():
    src = [{"title": "富士山", "citation": "出典: 記事「富士山」",
            "text": "富士山の標高は3775.56メートルである。"}]
    c = cand("local-grounded", "標高は3776メートルです", sources=src)
    check("出典照合: 3776 は出典の 3775.56 で照合が通る",
          passes_grounding(c))
    src2 = [{"title": "富士山", "citation": "出典: 記事「富士山」",
             "text": "富士山の標高は3000メートルである。"}]
    c2 = cand("local-grounded", "標高は3776メートルです", sources=src2)
    check("出典照合: 3776 は出典の 3000 では通らない",
          not passes_grounding(c2))


def test_integrate_numeric_forms_agree():
    src_a = [{"title": "A", "citation": "出典A",
              "text": "富士山の標高は3775.56メートルである。"}]
    src_b = [{"title": "B", "citation": "出典B",
              "text": "富士山の標高は3,776メートルとされる。"}]
    cands = [cand("local-grounded", "標高は3775.56メートルです",
                  sources=src_a),
             cand("local", "標高は3776メートルです", sources=src_b)]
    res = integrate(cands)
    check("出典同士でも表記差だけなら一致として採用される",
          res["answer"] is not None and "3775" in res["answer"],
          str(res))


# --- 2. 守りの振り分け -----------------------------------------------------

def test_question_kind():
    check("あいさつは greeting",
          question_kind("こんにちは、元気ですか？")["kind"] == "greeting")
    check("23かける4 は arithmetic",
          question_kind("23かける4はいくつですか？")["kind"]
          == "arithmetic")
    check("水の化学式は basic",
          question_kind("水の化学式を教えてください。")["kind"]
          == "basic")
    check("富士山の標高は fact",
          question_kind("富士山の標高は何メートルですか？")["kind"]
          == "fact")
    check("飼い猫の体重は出典不要にならない",
          not question_kind("私の飼い猫の体重は何キロですか？")
          ["source_free"])


def test_relaxed_arithmetic():
    cands = [cand("gemini", "92です"),
             cand("groq", "23かける4は92です"),
             cand("local-grounded", "材料に無いので分かりません",
                  sources=[{"title": "記事", "citation": "出典",
                            "text": "関係の無い記事の本文である。"}])]
    res = integrate(cands, guard="relaxed", kind="arithmetic",
                    question_numbers={"23", "4"},
                    question="23かける4はいくつですか？")
    check("計算: 辞退を除き、経路の一致で 92 が採用される",
          res["answer"] is not None and "92" in res["answer"],
          str(res))


def test_relaxed_greeting():
    cands = [cand("gemini", "こんにちは！元気ですよ。"),
             cand("groq", "やあ、調子はどうですか？"),
             cand("local", "こんばんは。お手伝いします。")]
    res = integrate(cands, guard="relaxed", kind="greeting",
                    question="こんにちは、元気ですか？")
    check("あいさつ: 文面がバラバラでも答えが出る",
          res["answer"] is not None, str(res))


def test_relaxed_basic():
    cands = [cand("gemini", "水の化学式はH2Oです"),
             cand("groq", "H₂Oです"),
             cand("local", "化学式は $\\text{H}_2\\text{O}$ です")]
    res = integrate(cands, guard="relaxed", kind="basic",
                    question="水の化学式を教えてください。")
    check("基礎常識: 表記の違う H2O で一致し、採用される",
          res["answer"] is not None and "H2O" in res["answer"],
          str(res))


def test_relaxed_genuine_disagreement_still_unknown():
    cands = [cand("gemini", "92です"),
             cand("groq", "81です"),
             cand("local", "95です")]
    res = integrate(cands, guard="relaxed", kind="arithmetic",
                    question_numbers={"23", "4"},
                    question="23かける4はいくつですか？")
    check("計算でも答えの数が食い違えば分からない",
          res["answer"] is None, str(res))


def test_strict_unchanged():
    cands = [cand("gemini", "92です"),
             cand("groq", "81です")]
    res = integrate(cands, question_numbers={"23", "4"})
    check("strict: 出典なし同士の食い違いは従来どおり分からない",
          res["answer"] is None, str(res))
    src_a = [{"title": "A", "citation": "出典A",
              "text": "標高は3776メートルである。"}]
    src_b = [{"title": "B", "citation": "出典B",
              "text": "標高は4000メートルである。"}]
    cands2 = [cand("local-grounded", "標高は3776メートルです",
                   sources=src_a),
              cand("local", "標高は4000メートルです", sources=src_b)]
    res2 = integrate(cands2)
    check("strict: 出典同士の本当の食い違いは分からない",
          res2["answer"] is None, str(res2))


def test_model_guard_wiring():
    import tempfile
    rec = Recorder(vault_dir=tempfile.mkdtemp(),
                   local_log=os.path.join(tempfile.mkdtemp(),
                                          "log.jsonl"))
    table = {"gemini": "92です", "groq": "答えは92です",
             "openrouter": "92",
             "cloudflare": "92です",
             "local-grounded": "92です"}

    def backend(route, messages):
        return (table[route], "fake-model", [])

    model = VirtualLargeModel(backend=backend, recorder=rec,
                              record_enabled=False)
    res = model.ask("23かける4はいくつですか？")
    check("受け口: 計算は guard=relaxed で答えが出る",
          res["answer"] is not None and "92" in res["answer"]
          and res["guard"] == "relaxed"
          and res["question_kind"] == "arithmetic", str(res)[:300])
    res2 = model.ask("私の飼い猫の体重は何キロですか？")
    check("受け口: 個人的な事は guard=strict のまま",
          res2["guard"] == "strict", str(res2)[:300])


# --- 3. 採用の整え -----------------------------------------------------------

def test_shape_format_cleanup():
    shaped, note = shape_answer(
        "水の化学式は **$\\text{H}_2\\text{O}$** です。",
        "水の化学式を教えてください。")
    check("整え: LaTeX が H2O の素の表記になる",
          "H2O" in shaped and "$" not in shaped, shaped)


def test_shape_extracts_complete_sentence():
    text = ("日本は東アジアの国である。1947年の憲法に基づき、"
            "日本、の首都機能は、東京")
    shaped, note = shape_answer(text, "日本の首都はどこですか？")
    check("整え: 断片で終わる本文は冒頭の完結文になる",
          shaped.startswith("日本は東アジアの国である"), shaped)


def test_shape_keeps_good_answer():
    text = "富士山の標高は3776メートルです。"
    shaped, note = shape_answer(text, "富士山の標高は何メートルですか？")
    check("整え: 完結した短い答えはそのまま", shaped == text
          and note is None, shaped)


def test_shape_fragment_without_sentence_stays():
    text = "日本、時代、年）、時代"
    shaped, note = shape_answer(text, "日本の首都はどこですか？")
    check("整え: 完結した文が無い断片は作り変えない",
          shaped == text, shaped)


def test_choose_falls_back_to_source_sentence():
    src = [{"title": "日本", "citation": "出典: 記事「日本」",
            "text": ("日本は東アジアに位置する国である。"
                     "首都は東京である。人口は約1億人である。")}]
    cands = [cand("local-grounded", "日本、時代、年）、時代",
                  sources=src)]
    res = integrate(cands, question="日本の首都はどこですか？")
    check("採用: 断片の候補は出典本文の完結文（首都は東京）へ整う",
          res["answer"] is not None and "東京" in res["answer"],
          str(res))


def main():
    test_numbers_equivalent()
    test_agree_numeric_forms()
    test_grounding_numeric_forms()
    test_integrate_numeric_forms_agree()
    test_question_kind()
    test_relaxed_arithmetic()
    test_relaxed_greeting()
    test_relaxed_basic()
    test_relaxed_genuine_disagreement_still_unknown()
    test_strict_unchanged()
    test_model_guard_wiring()
    test_shape_format_cleanup()
    test_shape_extracts_complete_sentence()
    test_shape_keeps_good_answer()
    test_shape_fragment_without_sentence_stays()
    test_choose_falls_back_to_source_sentence()
    print("ALL OK (improvements)" if not FAILURES
          else "FAILURES: %s" % FAILURES)
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
