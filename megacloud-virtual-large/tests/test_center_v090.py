# -*- coding: utf-8 -*-
"""中央管理システム（center.py）の自動テスト（2026-12-20）。

代表の補足（2026-12-20 23:25）：中央部は十諦論アーキテクチャ
エンジン多連装モジュール型として、統合と点検だけでなく、
振り分けの決定・連装の組み立て・状態の把握・記録を担う
管理システムとする。ネットワークも実モデルも使わない。
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from virtual_large.center import CenterManager  # noqa: E402

FAILURES = []


def check(name, cond, detail=""):
    if cond:
        print("ok - %s" % name)
    else:
        print("NG - %s %s" % (name, detail))
        FAILURES.append(name)


class FakeIntegrator:
    def __init__(self, adopt=True):
        self.adopt = adopt

    def integrate_with_jutai(self, question, candidates, **kw):
        text = candidates[0]["text"] if candidates else ""
        return {"answer": text if self.adopt else None,
                "basis": "偽物の中心核", "checks": [],
                "disagreements": [], "jutai": {"used": False}}


class FakeAdapter:
    def probe(self):
        return "ready（偽物）"


def main():
    tmp = tempfile.mkdtemp()
    ledger = os.path.join(tmp, "ledger.jsonl")
    c = CenterManager(integrator=FakeIntegrator(), adapters={},
                      ledger_path=ledger)

    # --- 1. 振り分けの決定 ---
    p = c.plan("富士山の標高は何メートルですか？")
    check("計画: 事実→しおり", p["primary"] == "shiori")
    check("計画: 根拠が残る", len(p["reasons"]) >= 2)
    p = c.plan("光合成について教えてください")
    check("計画: 教育→ハルカ", p["primary"] == "haruka")
    p = c.plan("将来、宇宙飛行士になりたいのですが、どう思いますか")
    check("計画: 意見→あかり", p["primary"] == "akari")
    p = c.plan("富士山の標高を教えてください",
               {"channel": "external"})
    check("計画: 外部→エリカ", p["primary"] == "erika")

    # --- 2. 連装の組み立て ---
    p = c.plan("富士山の標高は何メートルですか？")
    mods = [s["module"] for s in p["chain"]]
    check("連装: しおり→中心核の順が入る",
          mods[0] == "shiori" and "core" in mods, str(mods))
    p = c.plan("光合成について教えてください")
    mods = [s["module"] for s in p["chain"]]
    check("連装: ハルカ不発時の補い（しおり）が入る",
          "shiori" in mods and "core" in mods, str(mods))
    p = c.plan("x", {"channel": "external"})
    mods = [s["module"] for s in p["chain"]]
    check("連装: エリカ→しおり取り次ぎ", mods == ["erika", "shiori"],
          str(mods))

    # --- 3. 統合と点検 ---
    cand = {"module": "shiori", "status": "ok",
            "answer": "富士山の標高は3775.56メートルです。",
            "sources": [{"title": "富士山", "citation": "",
                         "text": "標高3775.56"}]}
    out = c.supervise("富士山の標高は？", cand, kind="fact")
    check("監督: 採用", out["answer"] is not None)
    c2 = CenterManager(integrator=FakeIntegrator(False), adapters={},
                       ledger_path=ledger)
    out = c2.supervise("富士山の標高は？", cand, kind="fact")
    check("監督: 取り消しはそのまま伝わる", out["answer"] is None)

    # --- 5. 記録→4. 状態の集計 ---
    c.record({"question": "q1", "field": "fact",
              "question_kind": "fact",
              "dispatch": {"primary": "shiori"},
              "modules_used": ["shiori", "core"], "status": "ok",
              "elapsed_s": 1.0, "answer": "答え"})
    c.record({"question": "q2", "field": "education",
              "question_kind": "fact",
              "dispatch": {"primary": "haruka"},
              "modules_used": ["haruka"], "status": "unknown",
              "elapsed_s": 2.0, "answer": None})
    with open(ledger, encoding="utf-8") as f:
        lines = f.readlines()
    check("記録: 台帳へ2件", len(lines) == 2)
    st = c.state(adapters={"shiori": FakeAdapter()})
    check("状態: 直近の集計（担当別）",
          st["recent"]["by_primary"].get("shiori") == 1
          and st["recent"]["by_primary"].get("haruka") == 1,
          str(st["recent"]))
    check("状態: 中央の位置づけが入る",
          "管理システム" in st["center"])
    keys = {m["key"] for m in st["modules"]}
    check("状態: 台帳に全モジュール",
          keys == {"shiori", "akari", "haruka", "erika", "core",
                   "basedb", "routes"}, str(keys))

    print("---")
    if FAILURES:
        print("失敗: %d件" % len(FAILURES))
        return 1
    print("全件合格")
    return 0


if __name__ == "__main__":
    sys.exit(main())
