# -*- coding: utf-8 -*-
"""複数システムモジュール型（v0.9.0）の自動テスト（2026-12-20）。

ネットワークも実モデルも実AIも使わない（受け口は偽物に差し替え）。
次を確かめる:

  - 振り分け: 事実→しおり／教育→ハルカ／意見・会話・個人的な事
    →あかり／外部対応→エリカ。
  - 事実: しおりの答えが中心核の点検を通れば採用、中心核が
    取り消せば「分からない」に倒す（作り話で埋めない）。
  - 事実: しおりが定まらなければ経路群へ回す。
  - あかり: 答えを書き換えず最終形のまま返す。使えない時は
    経路群へ回す。
  - エリカ: 下書きだけを作り、送信しない（will_send=False）。
    事実の裏付けはしおりへ取り次ぐ。
  - 台帳: モジュール一覧に全モジュールが載り、稼働状態が付く。
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from virtual_large import modules as modreg  # noqa: E402
from virtual_large.system import VirtualLargeSystem  # noqa: E402

FAILURES = []


def check(name, cond, detail=""):
    if cond:
        print("ok - %s" % name)
    else:
        print("NG - %s %s" % (name, detail))
        FAILURES.append(name)


def cand(module, status, answer=None, sources=None, note=""):
    return {"module": module, "status": status, "answer": answer,
            "sources": sources or [], "note": note, "raw_status": status}


class FakeAdapter:
    def __init__(self, result):
        self._result = result
        self.calls = []

    def answer(self, question, **kw):
        self.calls.append(question)
        return dict(self._result)

    def probe(self):
        return "ready（偽物）"


class FakeBaseDB:
    def search(self, question, **kw):
        return {"status": "found",
                "sources": [{"title": "富士山", "citation": "記事「富士山」",
                             "text": "富士山の標高は3775.56メートル。"}]}

    def probe(self):
        return "ready（偽物）"


class FakeIntegrator:
    """中心核の偽物。adopt=False の時は採用を取り消す。"""

    def __init__(self, adopt=True):
        self.adopt = adopt
        self.calls = []

    def integrate_with_jutai(self, question, candidates, **kw):
        self.calls.append((question, candidates))
        text = candidates[0]["text"] if candidates else ""
        return {"answer": text if self.adopt else None,
                "basis": "偽物の中心核", "checks": [],
                "disagreements": [], "jutai": {"used": False},
                "chosen_route": candidates[0]["route"] if candidates
                else None}


class FakeVLM:
    def __init__(self, answer="経路群の答え"):
        self._answer = answer

    def ask(self, question, field=None):
        return {"answer": self._answer, "display_answer": self._answer,
                "sources": [], "basis": "経路群", "disagreements": []}


def make_system(adapters, integrator=None, vlm=None):
    # v0.9.1: 連装カプセルは既定で本物の置き場（data/system-vault）
    # へ書くため、このスイートでは無効にする（カプセル自体の確認は
    # test_capsules_v091 が一時ディレクトリで行う）。
    return VirtualLargeSystem(adapters=adapters, vlm=vlm or FakeVLM(),
                              integrator=integrator or FakeIntegrator(),
                              ledger_enabled=False,
                              capsules_enabled=False)


def base_adapters(**over):
    ad = {"shiori": FakeAdapter(cand(
              "shiori", "ok", "富士山の標高は3775.56メートルです。",
              sources=[{"title": "富士山", "citation": "記事「富士山」",
                        "text": "標高3775.56"}])),
          "akari": FakeAdapter(cand("akari", "ok", "あかりの答え")),
          "haruka": FakeAdapter(cand(
              "haruka", "ok", "光合成は、植物が光と水と二酸化炭素から酸素を作る働きです。",
              sources=[{"title": "光合成", "citation": "", "text": ""}])),
          "basedb": FakeBaseDB(),
          "erika": modreg.ErikaAdapter(
              delegate=lambda q: cand(
                  "shiori", "ok",
                  "富士山の標高は3775.56メートルです。",
                  sources=[{"title": "富士山", "citation": "",
                            "text": ""}])),
          }
    ad.update(over)
    return ad


def main():
    # --- 振り分け ---
    s = make_system(base_adapters())
    check("振り分け: 事実→しおり",
          s.dispatch("富士山の標高は何メートルですか？")["primary"]
          == "shiori")
    check("振り分け: 教育→ハルカ",
          s.dispatch("光合成について教えてください")["primary"]
          == "haruka")
    check("振り分け: 意見→あかり",
          s.dispatch("将来、宇宙飛行士になりたいのですが、"
                     "どう思いますか")["primary"] == "akari")
    check("振り分け: 個人的な事→あかり",
          s.dispatch("私の飼い猫の体重は何キロですか？")["primary"]
          == "akari")
    check("振り分け: 外部対応→エリカ",
          s.dispatch("富士山の標高を教えてください",
                     {"channel": "external"})["primary"] == "erika")

    # --- 事実: 中心核が通れば採用 ---
    s = make_system(base_adapters())
    r = s.ask("富士山の標高は何メートルですか？")
    check("事実: しおり＋中心核で採用", r["status"] == "ok"
          and "3775.56" in r["answer"]
          and r["modules_used"] == ["shiori", "core"], str(r)[:200])

    # --- 事実: 中心核が取り消せば分からない ---
    s = make_system(base_adapters(), integrator=FakeIntegrator(False))
    r = s.ask("富士山の標高は何メートルですか？")
    check("事実: 中心核の取り消しで分からない",
          r["status"] == "unknown" and r["answer"] is None)

    # --- 事実: しおりが定まらなければ経路群へ ---
    ad = base_adapters(shiori=FakeAdapter(cand("shiori", "unknown")))
    s = make_system(ad)
    r = s.ask("富士山の標高は何メートルですか？")
    check("事実: しおり不発→経路群", r["status"] == "ok"
          and r["answer"] == "経路群の答え"
          and "routes" in r["modules_used"])

    # --- あかり: 最終形のまま ---
    s = make_system(base_adapters())
    r = s.ask("将来、宇宙飛行士になりたいのですが、どう思いますか")
    check("意見: あかりの答えを書き換えない",
          r["status"] == "ok" and r["answer"] == "あかりの答え")

    # --- あかり不発（error）→ 経路群 ---
    ad = base_adapters(akari=FakeAdapter(cand("akari", "error")))
    s = make_system(ad)
    r = s.ask("こんにちは、元気ですか？")
    check("会話: あかり使用不可→経路群",
          r["answer"] == "経路群の答え" and "routes" in r["modules_used"])

    # --- 教育: ハルカ＋中心核 ---
    s = make_system(base_adapters())
    r = s.ask("光合成について教えてください")
    check("教育: ハルカ＋中心核で採用",
          r["status"] == "ok" and "haruka" in r["modules_used"]
          and "core" in r["modules_used"], str(r)[:200])

    # --- 教育: ハルカ使用不可→しおりへ回す ---
    ad = base_adapters(haruka=FakeAdapter(cand("haruka", "error")))
    s = make_system(ad)
    r = s.ask("光合成について教えてください")
    check("教育: ハルカ使用不可→しおり＋中心核",
          r["status"] == "ok" and "shiori" in r["modules_used"]
          and "ハルカから出典の専門へ" in str(r["basis"]),
          str(r)[:200])

    # --- エリカ: 下書きのみ・送信なし・取り次ぎ ---
    s = make_system(base_adapters())
    r = s.ask("富士山の標高を教えてください",
              context={"channel": "external"})
    check("外部: 下書きのみで送信しない",
          r["status"] == "draft" and r["will_send"] is False
          and r["answer"] is None and "3775.56" in r["draft"],
          str(r)[:200])

    # --- 台帳 ---
    st = make_system(base_adapters()).status()
    keys = {m["key"] for m in st["modules"]}
    check("台帳: 全モジュールが載る",
          keys == {"shiori", "akari", "haruka", "erika", "core",
                   "basedb", "routes"}, str(keys))
    ledger = modreg.render_ledger({m["key"]: m["probe"]
                                   for m in st["modules"]})
    check("台帳: 表に役目と版が載る",
          "出典と資料の専門" in ledger and "教育の専門" in ledger)

    print("---")
    if FAILURES:
        print("失敗: %d件" % len(FAILURES))
        return 1
    print("全件合格")
    return 0


if __name__ == "__main__":
    sys.exit(main())
