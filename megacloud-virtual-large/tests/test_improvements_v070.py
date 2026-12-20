# -*- coding: utf-8 -*-
"""v0.7.0 改良の自動テスト（偽バックエンド・偽検索器。回線不要）。

対象:
  1. 質問の主題（question_focus／source_on_topic）: 主題を
     取り違えた材料（「日本で一番大きい湖は？」への記事「日本」）
     を弾き、合った材料（琵琶湖・首都・標高）は通す事。
  2. 材料引きの歯止め: capsule_source と出典引き経路が、主題に
     合わない材料を使わない事。
  3. 出典照合の主題確認: 主題に合わない出典だけの候補は、
     照合を通らない事。一致した出典つき候補にも照合が掛かる事。
  4. 点検の指摘の仕分け: 内容語の反復だけの指摘では採用を
     取り消さず、実質的な指摘では従来どおり取り消す事。
  5. 並列連装の全体の上限: 遅い経路を時間切れとして外し、
     残りの経路で統合が進む事。
  6. 種類判定の言い換え: 記号で書く・公式・単位の換算・
     演算の動詞の語順が、出典不要の種類に判定される事。
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from virtual_large import VirtualLargeModel  # noqa: E402
from virtual_large import capsule_source, routes  # noqa: E402
from virtual_large.fields import (  # noqa: E402
    question_focus, question_kind, source_on_topic)
from virtual_large.integrate import integrate, passes_grounding  # noqa: E402
from virtual_large.jutai_integrator import classify_check_issues  # noqa: E402
from virtual_large.parallel import run_parallel  # noqa: E402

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


# --- 1. 質問の主題 ---------------------------------------------------------

SRC_JAPAN = {"title": "日本", "citation": "出典: 記事「日本」",
             "text": ("日本、東アジアの島国で、北海道、本州、四国、"
                      "九州の主要4島をはじめとする約1万4千の島々から"
                      "構成される国である。")}
SRC_BIWA = {"title": "琵琶湖", "citation": "出典: 記事「琵琶湖」",
            "text": ("琵琶湖は、滋賀県にある湖で、日本で最大の"
                     "面積を持つ湖である。")}
SRC_TOKYO = {"title": "東京", "citation": "出典: 記事「東京」",
             "text": "東京は日本の首都であり、最大の都市である。"}
SRC_FUJI = {"title": "富士山", "citation": "出典: 記事「富士山」",
            "text": "富士山の標高は3775.56メートルである。"}


def test_question_focus():
    check("主題: 湖の質問は「湖」が主題の語",
          "湖" in question_focus("日本で一番大きい湖は何ですか？"),
          str(question_focus("日本で一番大きい湖は何ですか？")))
    check("主題: 首都の質問は「首都」が主題の語",
          question_focus("日本の首都はどこですか？") == ["首都"],
          str(question_focus("日本の首都はどこですか？")))
    check("主題: 標高の質問は「標高」が主題の語",
          question_focus("富士山の標高は何メートルですか？") == ["標高"],
          str(question_focus("富士山の標高は何メートルですか？")))


def test_source_on_topic():
    q_lake = "日本で一番大きい湖は何ですか？"
    check("主題: 記事「日本」は湖の質問の材料にならない",
          not source_on_topic(q_lake, SRC_JAPAN))
    check("主題: 記事「琵琶湖」は湖の質問の材料になる",
          source_on_topic(q_lake, SRC_BIWA))
    check("主題: 記事「東京」は首都の質問の材料になる",
          source_on_topic("日本の首都はどこですか？", SRC_TOKYO))
    check("主題: 記事「富士山」は標高の質問の材料になる",
          source_on_topic("富士山の標高は何メートルですか？", SRC_FUJI))
    check("主題: 主題が定まらなければ歯止めは掛からない",
          question_focus("お願いします") == []
          and source_on_topic("お願いします", SRC_JAPAN))


# --- 2. 材料引きの歯止め ---------------------------------------------------

class FakeSearcher:
    """質問に応じて決まった記事を返す見本の検索器。"""

    def __init__(self, hit):
        self.hit = hit
        self.calls = []

    def search(self, question):
        self.calls.append(question)
        return self.hit


def _capsule_hit(src):
    return {"status": "found", "title": src["title"],
            "citation": src["citation"], "excerpt": src["text"]}


def test_capsule_fetch_filters_off_topic():
    capsule_source.set_searcher_for_test(
        FakeSearcher(_capsule_hit(SRC_JAPAN)))
    capsule_source.set_enabled(True)
    try:
        got = capsule_source.fetch_sources("日本で一番大きい湖は何ですか？")
        check("材料引き: 主題に合わない記事は材料にならない",
              got == [], str(got))
    finally:
        capsule_source.set_searcher_for_test(None)
        capsule_source.set_enabled(None)


def test_capsule_fetch_keeps_on_topic():
    capsule_source.set_searcher_for_test(
        FakeSearcher(_capsule_hit(SRC_BIWA)))
    capsule_source.set_enabled(True)
    try:
        got = capsule_source.fetch_sources("日本で一番大きい湖は何ですか？")
        check("材料引き: 主題に合う記事は材料になる",
              len(got) == 1 and got[0]["title"] == "琵琶湖", str(got))
    finally:
        capsule_source.set_searcher_for_test(None)
        capsule_source.set_enabled(None)


# --- 3. 出典照合の主題確認 -------------------------------------------------

def test_grounding_topic_gate():
    c = cand("local-grounded", "日本は東アジアの島国です",
             sources=[SRC_JAPAN])
    check("照合: 主題に合わない出典だけでは照合を通らない",
          not passes_grounding(c, question="日本で一番大きい湖は何ですか？"))
    check("照合: 質問が無ければ従来どおり（主題の確認なし）",
          passes_grounding(c))
    c2 = cand("local-grounded", "日本で一番大きい湖は琵琶湖です",
              sources=[SRC_BIWA])
    check("照合: 主題に合う出典なら照合が通る",
          passes_grounding(c2, question="日本で一番大きい湖は何ですか？"))


def test_integrate_agreeing_off_topic_sources_rejected():
    # 全経路が同じ取り違え材料を共有し、答えが一致しても、
    # 照合を通らなければ採用しない（v0.7.0）。
    text = "日本、東アジアの島国で、北海道、本州、四国、九州の主要4島"
    cands = [cand("local-grounded", text, sources=[SRC_JAPAN]),
             cand("gemini", text, sources=[SRC_JAPAN])]
    res = integrate(cands, question="日本で一番大きい湖は何ですか？")
    check("統合: 主題違いの材料で一致しても採用されない",
          res["answer"] is None, str(res))


def test_integrate_agreeing_on_topic_sources_adopted():
    src = [{"title": "富士山", "citation": "出典A",
            "text": "富士山の標高は3775.56メートルである。"},
           {"title": "富士山", "citation": "出典B",
            "text": "富士山の標高は3776メートルとされる。"}]
    cands = [cand("local-grounded", "標高は3775.56メートルです",
                  sources=[src[0]]),
             cand("gemini", "標高は3776メートルです", sources=[src[1]])]
    res = integrate(cands, question="富士山の標高は何メートルですか？")
    check("統合: 主題に合い照合が通れば従来どおり採用される",
          res["answer"] is not None and "3775" in res["answer"],
          str(res))


def test_integrate_genuine_disagreement_still_unknown():
    src_a = [{"title": "富士山", "citation": "出典A",
              "text": "富士山の標高は3776メートルである。"}]
    src_b = [{"title": "富士山", "citation": "出典B",
              "text": "富士山の標高は4000メートルである。"}]
    cands = [cand("local-grounded", "標高は3776メートルです",
                  sources=src_a),
             cand("gemini", "標高は4000メートルです", sources=src_b)]
    res = integrate(cands, question="富士山の標高は何メートルですか？")
    check("統合: 出典同士の本当の食い違いは従来どおり分からない",
          res["answer"] is None, str(res))


# --- 4. 点検の指摘の仕分け -------------------------------------------------

def test_classify_check_issues():
    blocking, echoes = classify_check_issues(
        ["東京", "東京", "東京"], "日本の首都は東京です。")
    check("仕分け: 内容語の反復は実質的な指摘に入らない",
          blocking == [] and echoes == ["東京"],
          str((blocking, echoes)))
    blocking2, _ = classify_check_issues(
        ["根拠が不足しています"], "日本の首都は東京です。")
    check("仕分け: 問題を示す文は実質的な指摘",
          blocking2 == ["根拠が不足しています"], str(blocking2))
    blocking3, _ = classify_check_issues(
        ["琵琶湖"], "日本の首都は東京です。")
    check("仕分け: 答えに無い語の断片は実質側に倒す",
          blocking3 == ["琵琶湖"], str(blocking3))
    blocking4, _ = classify_check_issues(
        ["出典の本文と答えの数値が食い違っている"],
        "標高は3776メートルです。")
    check("仕分け: 食い違いの言明は実質的な指摘",
          len(blocking4) == 1, str(blocking4))


class StubStep:
    def __init__(self, check_issues=None):
        self.check_issues = check_issues or []


class StubResult:
    def __init__(self, check_issues=None):
        self.unknown = False
        self.incomplete = False
        self.steps = [StubStep(check_issues)]
        self.premises = [{"step": 1, "source": "呼び出し側",
                          "text": "材料"}]
        self.conclusion = "最終の答えです。"


class StubEngine:
    def __init__(self, result):
        self._result = result

    def reason(self, question, **kwargs):
        return self._result


def _jutai_model(engine):
    table = {
        "gemini": "日本の首都は東京です",
        "local-grounded": ("日本の首都は東京です", "fake",
                           [SRC_TOKYO]),
        "local": "日本の首都は東京です",
    }

    def backend(route, messages):
        v = table[route]
        if isinstance(v, tuple):
            return v
        return (v, "fake-model", [])

    return VirtualLargeModel(
        routes=["gemini", "local-grounded", "local"], backend=backend,
        record_enabled=False, integrator="jutai", jutai_engine=engine)


def test_jutai_echo_issues_do_not_cancel():
    engine = StubEngine(StubResult(check_issues=["東京", "東京", "東京"]))
    res = _jutai_model(engine).ask("日本の首都はどこですか？")
    check("点検: 内容語の反復だけでは採用を取り消さない",
          res["answer"] is not None and "東京" in res["answer"],
          str(res)[:300])
    check("点検: 反復の指摘が記録に残る",
          bool(res["jutai"] and res["jutai"]["check_echoes"] == ["東京"]),
          str(res.get("jutai")))


def test_jutai_substantive_issues_still_cancel():
    engine = StubEngine(StubResult(
        check_issues=["出典の本文と答えが食い違っている"]))
    res = _jutai_model(engine).ask("日本の首都はどこですか？")
    check("点検: 実質的な指摘が残れば従来どおり分からない",
          res["answer"] is None, str(res)[:300])


# --- 5. 並列連装の全体の上限 -----------------------------------------------

def test_parallel_deadline():
    def backend(route, messages):
        if route == "slow":
            time.sleep(5)
            return ("遅い答え", "fake", [])
        return ("速い答え（%s）" % route, "fake", [])

    t0 = time.time()
    cands = run_parallel(["fast1", "slow", "fast2"], [], backend=backend,
                         timeout=30, deadline=1)
    elapsed = time.time() - t0
    by_route = {c["route"]: c for c in cands}
    check("全体の上限: 遅い経路は時間切れとして外れる",
          by_route["slow"]["status"] == "error"
          and "全体の上限" in by_route["slow"]["detail"],
          str(by_route["slow"]))
    check("全体の上限: 速い経路の候補は残る",
          by_route["fast1"]["status"] == "ok"
          and by_route["fast2"]["status"] == "ok", str(cands))
    check("全体の上限: 待ち時間は上限の近くで収まる",
          elapsed < 3.0, "%.1f秒" % elapsed)


def test_parallel_no_deadline_unchanged():
    def backend(route, messages):
        return ("答え（%s）" % route, "fake", [])

    cands = run_parallel(["a", "b"], [], backend=backend,
                         timeout=30, deadline=None)
    check("全体の上限なし: 従来どおり全経路の候補が返る",
          all(c["status"] == "ok" for c in cands), str(cands))


# --- 6. 種類判定の言い換え -------------------------------------------------

def test_question_kind_paraphrases():
    check("言い換え: 「水を記号で書くと」は basic",
          question_kind("水を記号で書くとどうなりますか？")["kind"]
          == "basic")
    check("言い換え: 「面積の公式は」は basic",
          question_kind("三角形の面積の公式は何ですか？")["kind"]
          == "basic")
    check("言い換え: 「1メートルは何センチ」は basic",
          question_kind("1メートルは何センチメートルですか？")["kind"]
          == "basic")
    check("言い換え: 「23と4を掛けると」は arithmetic",
          question_kind("23と4を掛けると、いくつですか？")["kind"]
          == "arithmetic")
    check("言い換え: 「23に4を足すと」は arithmetic",
          question_kind("23に4を足すといくつですか？")["kind"]
          == "arithmetic")
    check("言い換え: 「公式サイト」は basic にならない",
          question_kind("気象庁の公式サイトはどこですか？")["kind"]
          != "basic")
    check("言い換え: 「標高は何メートル」は basic にならない",
          question_kind("富士山の標高は何メートルですか？")["kind"]
          == "fact")
    check("言い換え: 「お疲れさま」は greeting",
          question_kind("お疲れさまです")["kind"] == "greeting")


def main():
    test_question_focus()
    test_source_on_topic()
    test_capsule_fetch_filters_off_topic()
    test_capsule_fetch_keeps_on_topic()
    test_grounding_topic_gate()
    test_integrate_agreeing_off_topic_sources_rejected()
    test_integrate_agreeing_on_topic_sources_adopted()
    test_integrate_genuine_disagreement_still_unknown()
    test_classify_check_issues()
    test_jutai_echo_issues_do_not_cancel()
    test_jutai_substantive_issues_still_cancel()
    test_parallel_deadline()
    test_parallel_no_deadline_unchanged()
    test_question_kind_paraphrases()
    print("ALL OK (improvements v0.7.0)" if not FAILURES
          else "FAILURES: %s" % FAILURES)
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(main())
