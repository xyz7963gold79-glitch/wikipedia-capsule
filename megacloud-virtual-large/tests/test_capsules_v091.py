# -*- coding: utf-8 -*-
"""Z方程式の適用（v0.9.1）の自動テスト（2026-12-20）。

代表の指示「Z方程式を適用してください」による。ネットワークも
実モデルも実AIも使わない（受け口は偽物、Vault は一時ディレクトリ）。

確かめる事:
  - 連装カプセル: 候補の受け渡しが要求・材料・応答カプセル経由に
    なり、複製照合つきで取り直して一致を確かめる（verified）。
  - 総合システム: 事実の質問で、しおりの候補がカプセル経由で
    中央へ渡り、結果と台帳にカプセルの参照が残る。
  - 改ざんの検出: カプセルの複製を1つ壊すと verify が壊れを
    報告し、取り出しは健全な複製から成功する。
  - 台帳のチェーン: 記録に chain が付き、書き換えると
    verify_ledger が壊れた行を検出する。chain 導入前の行は
    legacy として数え、壊れとはしない。
  - 台帳の証明: prove_ledger で Vault へ格納でき、証明書
    （grand_total と照合結果）が返る。圧縮の実測（比）も返る。
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from virtual_large.center import CenterManager  # noqa: E402
from virtual_large.system import VirtualLargeSystem  # noqa: E402
from virtual_large.system_capsules import SystemCapsuleBus  # noqa: E402

FAILURES = []


def check(name, cond, detail=""):
    if cond:
        print("ok - %s" % name)
    else:
        print("NG - %s %s" % (name, detail))
        FAILURES.append(name)


class FakeIntegrator:
    def integrate_with_jutai(self, question, candidates, **kw):
        text = candidates[0]["text"] if candidates else ""
        return {"answer": text, "basis": "偽物の中心核",
                "checks": [], "disagreements": [],
                "jutai": {"used": False}}


def cand(module, status, answer=None, sources=None, note=""):
    return {"module": module, "status": status, "answer": answer,
            "sources": sources or [], "note": note,
            "raw_status": status}


class FakeAdapter:
    def __init__(self, result):
        self._result = result

    def answer(self, question, **kw):
        return dict(self._result)

    def probe(self):
        return "ready（偽物）"


class FakeBaseDB:
    def search(self, question, **kw):
        return {"status": "found",
                "sources": [{"title": "富士山",
                             "citation": "記事「富士山」",
                             "text": "富士山の標高は3775.56メートル。"}]}

    def probe(self):
        return "ready（偽物）"


class FakeVLM:
    def ask(self, question, field=None):
        return {"answer": None, "display_answer": "分からない",
                "sources": [], "basis": "偽物の経路群",
                "disagreements": []}


SRC = [{"title": "富士山", "citation": "記事「富士山」",
        "text": "富士山の標高は3775.56メートルです。"}]


def test_bus_roundtrip(tmp):
    bus = SystemCapsuleBus(os.path.join(tmp, "vault"))
    check("バス: 用意できる", bus.available, bus.unavailable_reason)
    req = bus.begin("shiori", "富士山の標高は？", field="fact")
    check("バス: 要求カプセルが出来る", bool(req), str(req))
    c = cand("shiori", "ok", "富士山の標高は3775.56メートルです。",
             sources=SRC, note="しおり: 出典引き")
    c2, refs, verified = bus.complete("shiori", c, request_name=req)
    check("バス: 照合つきで取り直して一致", verified)
    check("バス: 候補の中身は変えない",
          c2["answer"] == c["answer"] and c2["status"] == "ok")
    check("バス: 参照（要求・応答・材料）が揃う",
          refs["request"] == req and bool(refs["response"])
          and len([n for n in refs["materials"] if n]) == 1,
          str(refs))
    v = bus.verify(refs["response"])
    check("バス: 応答カプセルの全複製が照合ok",
          v["all_replicas_ok"] and v["grand_total_ok"], str(v)[:200])
    cert = bus.prove(refs["response"])
    check("バス: 証明書に grand_total がある",
          bool(cert.get("grand_total")))
    return bus, refs


def test_tamper(bus, refs, tmp):
    cert = bus.prove(refs["response"])
    cap = cert["capsules"][0]
    node = cap["nodes"][0]
    path = os.path.join(tmp, "vault", "nodes", node, "capsules",
                        cap["capsule_id"] + ".kcp")
    with open(path, "rb") as f:
        blob = bytearray(f.read())
    blob[len(blob) // 2] ^= 0xFF
    with open(path, "wb") as f:
        f.write(bytes(blob))
    v = bus.verify(refs["response"])
    results = [r["result"] for c in v["capsules"]
               for r in c["replicas"]]
    check("改ざん: verify が壊れた複製を報告する",
          any(r != "ok" for r in results), str(results))
    body = bus.store.get_response(refs["response"])
    check("改ざん: 取り出しは健全な複製から成功する",
          (body.get("payload") or {}).get("text", "").startswith("富士山"),
          str(body)[:200])


def test_system_handoff(tmp):
    bus = SystemCapsuleBus(os.path.join(tmp, "sys-vault"))
    adapters = {
        "shiori": FakeAdapter(cand(
            "shiori", "ok", "富士山の標高は3775.56メートルです。",
            sources=SRC, note="しおり: 出典引き")),
        "akari": FakeAdapter(cand("akari", "unknown")),
        "haruka": FakeAdapter(cand("haruka", "unknown")),
        "erika": FakeAdapter(cand("erika", "unknown")),
        "basedb": FakeBaseDB(),
    }
    system = VirtualLargeSystem(adapters=adapters, vlm=FakeVLM(),
                                integrator=FakeIntegrator(),
                                ledger_enabled=False,
                                capsule_bus=bus)
    res = system.ask("富士山の標高は何メートルですか？")
    check("総合: 答えが採用される", res["status"] == "ok",
          str(res.get("basis"))[:120])
    caps = res.get("capsules") or {}
    check("総合: しおりのカプセル参照が結果に残る",
          bool((caps.get("shiori") or {}).get("response")), str(caps))
    check("総合: カプセルの照合が verified",
          (caps.get("shiori") or {}).get("verified") is True,
          str(caps))
    check("総合: 基盤DBの材料カプセルも残る",
          len((caps.get("basedb") or {}).get("materials") or []) == 1,
          str(caps))


def _record(center, q, status="ok"):
    center.record({"question": q, "field": "fact",
                   "question_kind": "fact",
                   "dispatch": {"primary": "shiori"},
                   "modules_used": ["shiori", "core"],
                   "status": status, "elapsed_s": 1.0,
                   "answer": "答え",
                   "capsules": {"shiori": {
                       "request": "relay-request-x",
                       "response": "relay-response-x",
                       "materials": ["relay-material-x"],
                       "verified": True}}})


def test_ledger_chain(tmp):
    ledger = os.path.join(tmp, "ledger.jsonl")
    c = CenterManager(integrator=FakeIntegrator(), adapters={},
                      ledger_path=ledger)
    _record(c, "q1")
    _record(c, "q2")
    with open(ledger, encoding="utf-8") as f:
        lines = [json.loads(x) for x in f if x.strip()]
    check("台帳: chain が付く", all("chain" in r for r in lines))
    check("台帳: カプセル参照の要約が残る",
          (lines[0].get("capsules") or {}).get("shiori", {})
          .get("response") == "relay-response-x",
          str(lines[0].get("capsules")))
    v = c.verify_ledger()
    check("台帳: 照合が正常", v["ok"] and v["chained"] == 2
          and v["legacy"] == 0, str(v))
    # 1行目の中身を書き換える → その行が壊れとして検出される
    lines[0]["answer_head"] = "書き換えた"
    with open(ledger, "w", encoding="utf-8") as f:
        for r in lines:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    v = c.verify_ledger()
    check("台帳: 書き換えを検出する", not v["ok"] and 1 in v["broken"],
          str(v))


def test_ledger_legacy_and_prove(tmp):
    ledger = os.path.join(tmp, "ledger2.jsonl")
    with open(ledger, "w", encoding="utf-8") as f:
        f.write(json.dumps({"ts": "2026-12-20T00:00:00+09:00",
                            "question": "旧い行", "status": "ok"},
                           ensure_ascii=False) + "\n")
    c = CenterManager(integrator=FakeIntegrator(), adapters={},
                      ledger_path=ledger)
    _record(c, "q-new")
    v = c.verify_ledger()
    check("台帳: 導入前の行は legacy で壊れにしない",
          v["ok"] and v["legacy"] == 1 and v["chained"] == 1, str(v))
    out = c.prove_ledger(vault_dir=os.path.join(tmp, "ledger-vault"))
    cert = out["certificate"]
    check("証明: grand_total と照合結果がある",
          bool(cert.get("grand_total"))
          and cert["verification"]["all_replicas_ok"]
          and cert["verification"]["grand_total_ok"], str(cert)[:200])
    check("証明: チェーン照合も正常", out["chain"]["ok"], str(out["chain"]))
    check("証明: 圧縮の実測（比）が返る",
          out["size"] > 0 and out["stored_ratio"] is not None,
          "size=%s ratio=%s" % (out["size"], out["stored_ratio"]))


def main():
    tmp = tempfile.mkdtemp()
    bus, refs = test_bus_roundtrip(tmp)
    if bus.available:
        test_tamper(bus, refs, tmp)
    test_system_handoff(tmp)
    test_ledger_chain(tmp)
    test_ledger_legacy_and_prove(tmp)
    print("---")
    if FAILURES:
        print("失敗: %d件" % len(FAILURES))
        return 1
    print("全件合格")
    return 0


if __name__ == "__main__":
    sys.exit(main())
