#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ハルカ ともしび連装（haruka_vlm）の自動テスト。

実モデル・実DBには触れず、基盤DBの検索器と中心核のエンジンを
疑似物に差し替えて、連装の各段の振る舞いを確かめる。

使い方: python3 test_haruka_vlm.py
"""
import os
import sys
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, "/home/hatch/workspace/megacloud-virtual-large")

import haruka_vlm  # noqa: E402
from virtual_large import basedb  # noqa: E402

FAILED = []


def check(name, cond, detail=""):
    if cond:
        print("ok   %s" % name)
    else:
        print("FAIL %s %s" % (name, detail))
        FAILED.append(name)


# --- 切り替え -------------------------------------------------------------
os.environ.pop("HARUKA_VLM", None)
check("既定は無効", haruka_vlm.enabled() is False)
os.environ["HARUKA_VLM"] = "1"
check("HARUKA_VLM=1 で有効", haruka_vlm.enabled() is True)
os.environ.pop("HARUKA_VLM", None)

# --- M1 種類判定 -----------------------------------------------------------
c = haruka_vlm.classify_question("光合成って何ですか")
check("事実の質問は subject_fact", c["kind"] == "subject_fact", str(c))
c = haruka_vlm.classify_question("将来、宇宙飛行士になりたいのですが、どう思いますか")
check("意見の質問は opinion", c["kind"] == "opinion", str(c))
c = haruka_vlm.classify_question("私の名前はたろうです。覚えておいてください")
check("個人的な事は personal", c["kind"] == "personal", str(c))
c = haruka_vlm.classify_question("こんにちは")
check("挨拶は source_free", c["kind"] == "source_free", str(c))
c = haruka_vlm.classify_question("23かける4はいくつですか")
check("計算は source_free", c["kind"] == "source_free", str(c))

# --- M2 基盤DB（疑似検索器） ----------------------------------------------

class FakeSearcher:
    def __init__(self, hit):
        self.hit = hit

    def search(self, q):
        return self.hit


CAPSULE_HIT = {"status": "found", "kind": "capsule", "title": "富士山",
               "citation": "出典: 記事「富士山」／Zカプセル日本語版",
               "excerpt": "富士山の標高は3775.56メートルです。"}
NONE_HIT = {"status": "not_found"}

basedb.set_searchers_for_test(
    (FakeSearcher(CAPSULE_HIT), FakeSearcher(NONE_HIT),
     FakeSearcher(NONE_HIT)))
try:
    res = haruka_vlm.fetch_materials("富士山の標高はどれくらいですか")
    check("基盤DB found", res["status"] == "found"
          and res["sources"][0]["layer"] == "capsule", str(res)[:200])
    mat = haruka_vlm.basedb_material("富士山の標高はどれくらいですか")
    check("材料の形に整う", mat is not None
          and "3775.56" in mat["material"]
          and mat["hit_info"]["kind"] == "basedb", str(mat)[:200])
    basedb.set_searchers_for_test(
        (FakeSearcher(NONE_HIT), FakeSearcher(NONE_HIT),
         FakeSearcher(NONE_HIT)))
    res = haruka_vlm.fetch_materials("富士山の標高はどれくらいですか")
    check("引けなければ not_found", res["status"] == "not_found")
    check("材料は None", haruka_vlm.basedb_material(
        "富士山の標高はどれくらいですか") is None)
finally:
    basedb.set_searchers_for_test(None)

# --- M3 種類で分ける答え方 --------------------------------------------------
out = haruka_vlm.answer_without_material(
    "私の名前はたろうです。覚えておいてください", "こうがくねん",
    {"kind": "personal"})
check("personal はプログラム側で返す",
      out is not None and out["status"] == "personal"
      and "覚えない" in out["answer"], str(out))
out = haruka_vlm.answer_without_material(
    "光合成って何ですか", "こうがくねん", {"kind": "subject_fact"})
check("事実の質問は分岐しない", out is None)

# --- M4 中心核（疑似エンジン） ----------------------------------------------

class FakeEngine:
    def __init__(self, issues=(), unknown=False):
        self.issues = list(issues)
        self.unknown = unknown

    def reason(self, question, premises=None, citation=None,
               max_steps=1, retry_on_check=False):
        return SimpleNamespace(
            unknown=self.unknown, incomplete=False, conclusion="結論",
            premises=premises or [],
            steps=[SimpleNamespace(check_issues=self.issues)])


from virtual_large.jutai_integrator import JutaiIntegrator  # noqa: E402

haruka_vlm.set_integrator_for_test(JutaiIntegrator(engine=FakeEngine()))
try:
    d = haruka_vlm.core_check(
        "富士山の標高はどれくらいですか",
        "富士山の標高は3775.56メートルです。",
        citation="出典: 記事「富士山」",
        source_title="富士山",
        source_text="富士山の標高は3775.56メートルです。")
    check("点検の指摘なし→採用", d["adopted"] is True, str(d)[:300])

    haruka_vlm.set_integrator_for_test(
        JutaiIntegrator(engine=FakeEngine(
            issues=["根拠に出典が含まれていない点が問題です"])))
    d = haruka_vlm.core_check(
        "富士山の標高はどれくらいですか",
        "富士山の標高は3775.56メートルです。",
        citation="出典: 記事「富士山」",
        source_title="富士山",
        source_text="富士山の標高は3775.56メートルです。")
    check("実質的な指摘→取り消し", d["adopted"] is False, str(d)[:300])

    haruka_vlm.set_integrator_for_test(
        JutaiIntegrator(engine=FakeEngine(issues=["富士山"])))
    d = haruka_vlm.core_check(
        "富士山の標高はどれくらいですか",
        "富士山の標高は3775.56メートルです。",
        citation="出典: 記事「富士山」",
        source_title="富士山",
        source_text="富士山の標高は3775.56メートルです。")
    check("内容語の反復だけの指摘→採用のまま",
          d["adopted"] is True, str(d)[:300])

    haruka_vlm.set_integrator_for_test(
        JutaiIntegrator(engine=FakeEngine(unknown=True)))
    d = haruka_vlm.core_check(
        "富士山の標高はどれくらいですか",
        "富士山の標高は3775.56メートルです。",
        citation="出典: 記事「富士山」",
        source_title="富士山",
        source_text="富士山の標高は3775.56メートルです。")
    check("エンジンが分からない→規則側の決定（採用）",
          d["adopted"] is True, str(d)[:300])
finally:
    haruka_vlm.set_integrator_for_test(None)

print()
if FAILED:
    print("不合格: %d 件" % len(FAILED))
    sys.exit(1)
print("全件合格")
