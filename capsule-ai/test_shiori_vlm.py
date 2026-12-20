# -*- coding: utf-8 -*-
"""しおり × 仮想大規模モデル接続（shiori_vlm）の自動テスト。

ネットワークも実モデルも使わない。材料と答え作りと統合器を
見本で置き換え、次を確かめる:

  - 主題を取り違えた材料は候補に入らない。
  - 出典のある答え同士が一致すれば、答え＋出典が返る。
  - 出典のある答え同士が食い違い、照合でも定まらなければ
    答えは None（分からないに倒す）。
  - 材料が全部主題違いなら答えは None。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.expanduser("~"),
                                "workspace", "megacloud-virtual-large"))
import shiori_vlm  # noqa: E402
from virtual_large.integrate import integrate  # noqa: E402


class FakeIntegrator:
    """規則側の統合だけを使う見本（十諦論エンジンの点検なし）。"""

    def integrate_with_jutai(self, question, candidates, **kw):
        res = integrate(candidates, question=question)
        res["jutai"] = {"used": False, "error": "見本", "check_issues": []}
        return res


def body_maker_factory(bodies):
    def maker(question, title, excerpt):
        return bodies[title]
    return maker


FUJI = {"title": "富士山",
        "excerpt": "富士山は日本の最高峰で、標高は3775.56メートルである。",
        "citation": "出典: 記事「富士山」／Zカプセル日本語版（jawiki）"}
FUJI2 = {"title": "富士山の登山",
         "excerpt": "富士山の標高は3775.56メートルとされる。",
         "citation": "出典: 記事「富士山の登山」／Zカプセル日本語版（jawiki）"}
WRONG = {"title": "富士山",
         "excerpt": "富士山は日本の最高峰で、標高は3775.56メートルである。",
         "citation": "出典: 記事「富士山」／Zカプセル日本語版（jawiki）"}
OFFTOPIC = {"title": "日本",
            "excerpt": "日本は東アジアの島国である。首都は東京。",
            "citation": "出典: 記事「日本」／Zカプセル日本語版（jawiki）"}


class TestShioriVlm(unittest.TestCase):
    def test_agreeing_materials_answer_with_citation(self):
        bodies = {"富士山": "富士山の標高は3775.56メートルです。",
                  "富士山の登山": "富士山の標高は3775.56メートルです。"}
        ans, rec = shiori_vlm.answer_with_vlm(
            "富士山の標高は何メートルですか？", [FUJI, FUJI2],
            body_maker_factory(bodies), integrator=FakeIntegrator())
        self.assertIsNotNone(ans)
        self.assertIn("3775.56", ans)
        self.assertIn("出典:", ans)
        self.assertEqual(rec["on_topic"], 2)

    def test_conflicting_materials_unknown(self):
        # 出典その同士が食い違う材料（各候補は自分の出典とは一致）
        conflict = {"title": "富士山の登山",
                    "excerpt": "富士山の標高は2900メートルとされる。",
                    "citation": "出典: 記事「富士山の登山」"
                                "／Zカプセル日本語版（jawiki）"}
        bodies = {"富士山": "富士山の標高は3775.56メートルです。",
                  "富士山の登山": "富士山の標高は2900メートルです。"}
        ans, rec = shiori_vlm.answer_with_vlm(
            "富士山の標高は何メートルですか？", [FUJI, conflict],
            body_maker_factory(bodies), integrator=FakeIntegrator())
        self.assertIsNone(ans)
        self.assertTrue(rec["disagreements"])

    def test_off_topic_material_filtered(self):
        bodies = {"日本": "日本の首都は東京です。",
                  "富士山": "富士山の標高は3775.56メートルです。"}
        ans, rec = shiori_vlm.answer_with_vlm(
            "富士山の標高は何メートルですか？", [OFFTOPIC, FUJI],
            body_maker_factory(bodies), integrator=FakeIntegrator())
        self.assertEqual(rec["off_topic_titles"], ["日本"])
        self.assertIsNotNone(ans)
        self.assertIn("3775.56", ans)

    def test_segment_fallback_author_question(self):
        # 「銀河鉄道の夜の作者は誰ですか？」では主題の語が「作者」に
        # なり、記事「銀河鉄道の夜」が厳しい歯止めでは落ちる。
        # 断片の予備判定で残る事を確認する（2026-12-20の実測の対策）。
        ginga = {"title": "銀河鉄道の夜",
                 "excerpt": "『銀河鉄道の夜』は宮沢賢治の童話である。",
                 "citation": "出典: 記事「銀河鉄道の夜」"
                             "／Zカプセル日本語版（jawiki）"}
        bodies = {"銀河鉄道の夜": "銀河鉄道の夜の作者は宮沢賢治です。"}
        ans, rec = shiori_vlm.answer_with_vlm(
            "銀河鉄道の夜の作者は誰ですか？", [ginga],
            body_maker_factory(bodies), integrator=FakeIntegrator())
        self.assertEqual(rec["on_topic"], 1)
        self.assertIsNotNone(ans)
        self.assertIn("宮沢賢治", ans)

    def test_role_question_fallback(self):
        # 役割を聞く質問では、正しい材料（宮沢賢治）の本文冒頭に
        # 主題の語が出てこなくても、歯止めで全部落とさない。
        kenji = {"title": "宮沢賢治",
                 "excerpt": "宮沢賢治は、日本の詩人、童話作家である。",
                 "citation": "出典: 記事「宮沢賢治」"
                             "／Zカプセル日本語版（jawiki）"}
        bodies = {"宮沢賢治": "銀河鉄道の夜の作者は宮沢賢治です。"}
        ans, rec = shiori_vlm.answer_with_vlm(
            "銀河鉄道の夜の作者は誰ですか？", [kenji],
            body_maker_factory(bodies), integrator=FakeIntegrator())
        self.assertEqual(rec.get("guard_fallback"), "role_question")
        self.assertIsNotNone(ans)
        self.assertIn("宮沢賢治", ans)

    def test_all_off_topic_unknown(self):
        bodies = {"日本": "日本の首都は東京です。"}
        ans, rec = shiori_vlm.answer_with_vlm(
            "富士山の標高は何メートルですか？", [OFFTOPIC],
            body_maker_factory(bodies), integrator=FakeIntegrator())
        self.assertIsNone(ans)
        self.assertEqual(rec["on_topic"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
