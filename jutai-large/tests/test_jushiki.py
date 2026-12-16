# -*- coding: utf-8 -*-
"""十識エンジン（jutai_engine.jushiki）の自動テスト。

土台は疑似モデル（FakeProvider）で、ネットワークを使わない。
実行: python3 -m unittest discover -s tests -v  （jutai-large/ の中で）
"""
import os
import sys
import unittest

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import providers
from jutai_engine.jushiki import (
    LAYERS,
    JushikiEngine,
    build_trace,
    layers_table,
)


def make_engine(**kw):
    kw.setdefault("provider_factory", providers.get_provider)
    return JushikiEngine(config={"default_provider": "fake"}, **kw)


def by_index(trace):
    return {rec["index"]: rec for rec in trace}


class TestLayersTable(unittest.TestCase):
    def test_ten_layers(self):
        table = layers_table()
        self.assertEqual(len(table), 10)
        self.assertEqual([t["index"] for t in table],
                         list(range(1, 11)))
        for entry in table:
            self.assertTrue(entry["role"])
            self.assertTrue(entry["source"])

    def test_layer_names_from_originals(self):
        names = {t["index"]: t["shiki"] for t in LAYERS}
        self.assertEqual(names[7], "第7識（末那識）")
        self.assertEqual(names[8], "第8識（阿頼耶識）")
        self.assertEqual(names[9], "第9識（阿摩羅識）")
        self.assertEqual(names[10], "第10識（無限識＝宇宙識）")


class TestRunCompute(unittest.TestCase):
    def test_full_run_passes_all_layers(self):
        engine = make_engine()
        result = engine.run("すべての存在の尊厳について教えてください")
        self.assertFalse(result.unknown)
        self.assertIsNotNone(result.answer)
        self.assertEqual(len(result.layers), 10)
        recs = by_index(result.layers)
        for idx in range(1, 11):
            self.assertTrue(recs[idx]["ran"], f"第{idx}識が働いていない")
            self.assertIsNotNone(recs[idx]["log"], f"第{idx}識の記録が無い")
        # 実行順は 入力→蔵（第8識）→三諦（第6識）→点検→清浄→根本
        order = [rec["index"] for rec in result.layers]
        self.assertEqual(order, [1, 2, 3, 4, 5, 8, 6, 7, 9, 10])

    def test_unknown_keeps_line(self):
        # 「分からない」の線引きは、カプセル併用時にどちらの蔵からも
        # 材料が引けない場合に効く（pipeline 従来の仕様）。
        def fetch_not_found(title):
            return {"status": "not_found"}

        engine = make_engine(capsule_fetch=fetch_not_found)
        result = engine.run("量子コンピュータの株価予測の裏技を教えて",
                            capsule=True)
        self.assertTrue(result.unknown)
        self.assertEqual(result.answer.strip(), "分からない")
        recs = by_index(result.layers)
        self.assertTrue(recs[1]["ran"])   # 受け取りは働く
        self.assertTrue(recs[8]["ran"])   # 蔵は引く（材料なし）
        for idx in (6, 7, 9, 10):         # 判断の層は通らない
            self.assertFalse(recs[idx]["ran"], f"第{idx}識が働いてはいけない")


class TestPerceiveAnswer(unittest.TestCase):
    def test_pair(self):
        engine = make_engine()
        ctx, trace = engine.perceive("尊厳とは何ですか")
        recs = by_index(trace)
        self.assertTrue(recs[1]["ran"])
        self.assertFalse(recs[6]["ran"])  # まだ判断はしていない
        result, trace2 = engine.answer(
            ctx, ["材料：すべての存在は事実として存在する。"],
            citation="出典: テスト材料")
        self.assertIn("出典: テスト材料", result.answer)
        recs2 = by_index(trace2)
        for idx in (6, 7, 8, 9, 10):
            self.assertTrue(recs2[idx]["ran"], f"第{idx}識が働いていない")


class TestBuildTrace(unittest.TestCase):
    def test_empty_log(self):
        trace = build_trace({})
        self.assertEqual(len(trace), 10)
        self.assertTrue(all(not rec["ran"] for rec in trace))

    def test_excerpt_limit(self):
        trace = build_trace({"入力（第1〜5識）": "あ" * 500},
                            excerpt_limit=50)
        recs = by_index(trace)
        self.assertLessEqual(len(recs[1]["log"]), 51)


if __name__ == "__main__":
    unittest.main()



class TestReactionFrame(unittest.TestCase):
    """反応の枠組み（十如是論・五蘊世間論、五蘊モジュール設計書 2.1・2.2節）。"""

    def test_full_run_frame(self):
        from jutai_engine.jushiki import build_reaction_frame
        engine = make_engine()
        result = engine.run("すべての存在の尊厳について教えてください",
                            goun=True)
        frame = build_reaction_frame(result.log, answer=result.answer)
        self.assertEqual(len(frame["juunyoze"]), 10)
        factors = {f["factor"]: f for f in frame["juunyoze"]}
        self.assertIn("尊厳", factors["如是因"]["log"])
        self.assertIn("最終の答え", factors["如是報"]["log"])
        self.assertTrue(
            factors["如是本末究竟等"]["log"].startswith("入力から回答まで一貫"))
        self.assertIn("働いた層", factors["如是力"]["log"])
        sek = frame["sanseken"]
        self.assertTrue(sek["五陰世間"]["ran"])   # 五蘊の段が働いた
        self.assertTrue(sek["衆生世間"]["ran"])   # 清浄層の点検
        self.assertTrue(sek["国土世間"]["ran"])   # 蔵の材料

    def test_unknown_frame(self):
        from jutai_engine.jushiki import build_reaction_frame
        engine = make_engine(
            capsule_fetch=lambda title: {"status": "not_found"})
        result = engine.run("量子コンピュータの株価予測の裏技を教えて",
                            capsule=True)
        frame = build_reaction_frame(result.log, answer=result.answer,
                                     unknown=True)
        factors = {f["factor"]: f for f in frame["juunyoze"]}
        self.assertEqual(factors["如是報"]["log"], "分からない")
        self.assertIsNone(factors["如是果"]["log"])  # 下書きは無い
        self.assertIn("分からない」で一貫",
                      factors["如是本末究竟等"]["log"])
