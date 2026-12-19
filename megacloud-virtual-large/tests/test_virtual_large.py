# -*- coding: utf-8 -*-
"""仮想大規模モデルの自動テスト（偽バックエンド。回線・実モデル不要）。"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from virtual_large import VirtualLargeModel  # noqa: E402
from virtual_large.fields import classify  # noqa: E402
from virtual_large.integrate import integrate  # noqa: E402
from virtual_large.record import Recorder  # noqa: E402
from virtual_large.router import Router  # noqa: E402
from virtual_large.routes import ProviderError, RateLimited  # noqa: E402

FAILURES = []


def check(name, cond, detail=""):
    if cond:
        print("ok - %s" % name)
    else:
        print("NG - %s %s" % (name, detail))
        FAILURES.append(name)


def cand(route, text, sources=None, status="ok"):
    return {"route": route, "status": status, "text": text, "model": "fake",
            "sources": sources or [], "elapsed_s": 0.01, "detail": ""}


SRC_FUJI = [{"title": "富士山", "citation": "出典: 記事「富士山」",
             "text": "富士山の標高は3776メートルである。"}]


def fake_backend(table):
    def backend(route, messages):
        v = table[route]
        if isinstance(v, Exception):
            raise v
        if isinstance(v, tuple):
            return v  # (text, model, sources)
        return (v, "fake-model", [])
    return backend


def test_router_offline():
    r = Router(routes=["gemini", "local", "local-grounded"], offline=True)
    plan = r.plan()
    check("router offline は local 系だけ",
          plan["routes"] == ["local", "local-grounded"], str(plan))


def test_integrate_sourced_wins():
    cands = [cand("gemini", "富士山の標高は3000メートルです"),
             cand("local-grounded", "標高は3776メートルです",
                  sources=SRC_FUJI)]
    res = integrate(cands, route_order=["gemini", "local-grounded"])
    check("出典ありが優先される", res["chosen_route"] == "local-grounded",
          str(res))
    check("出典なしとの食い違いが記録される",
          len(res["disagreements"]) == 1, str(res["disagreements"]))


def test_integrate_sourced_disagree_unknown():
    src_a = [{"title": "A", "citation": "出典A", "text": "高さは100である。"}]
    src_b = [{"title": "B", "citation": "出典B", "text": "高さは200である。"}]
    cands = [cand("local-grounded", "高さは100です", sources=src_a),
             cand("local", "高さは200です", sources=src_b)]
    res = integrate(cands)
    check("出典同士が食い違い照合も定まらなければ分からない",
          res["answer"] is None, str(res))
    check("食い違いが記録される", len(res["disagreements"]) >= 1)


def test_integrate_sourced_grounding_decides():
    src_a = [{"title": "A", "citation": "出典A", "text": "高さは100である。"}]
    src_b = [{"title": "B", "citation": "出典B", "text": "別の話題である。"}]
    cands = [cand("local-grounded", "高さは100です", sources=src_a),
             cand("local", "高さは200です", sources=src_b)]
    res = integrate(cands)
    check("照合を通った1件が採用される",
          res["answer"] == "高さは100です", str(res))


def test_integrate_plain_all_agree():
    cands = [cand("gemini", "日本の首都は東京です"),
             cand("groq", "日本の首都は東京です")]
    res = integrate(cands)
    check("出典なし全一致なら出す", res["answer"] is not None, str(res))


def test_integrate_plain_no_majority():
    # 2件が一致し1件が食い違っても、多数決では決めない
    cands = [cand("gemini", "日本の首都は東京です"),
             cand("groq", "日本の首都は東京です"),
             cand("openrouter", "日本の首都は京都です")]
    res = integrate(cands)
    check("多数決にしない（2対1でも分からない）",
          res["answer"] is None, str(res))
    check("食い違いが記録される", len(res["disagreements"]) == 1)


def test_model_parallel_end_to_end():
    table = {
        "gemini": "富士山の標高は3000メートルです",
        "local-grounded": ("標高は3776メートルです", "fake", SRC_FUJI),
        "local": "富士山は高い山です",
    }
    model = VirtualLargeModel(
        routes=["gemini", "local-grounded", "local"],
        backend=fake_backend(table), record_enabled=False)
    res = model.ask("富士山の標高は？")
    check("モデル: 出典つきが採用される",
          res["chosen_route"] == "local-grounded", str(res))
    check("モデル: 出典が返る", len(res["sources"]) == 1)


def test_model_all_fail_and_ratelimit():
    table = {"gemini": RateLimited("上限"), "local": ProviderError("故障")}
    model = VirtualLargeModel(routes=["gemini", "local"],
                              backend=fake_backend(table),
                              record_enabled=False)
    res = model.ask("質問")
    check("モデル: 全滅なら分からない表示",
          res["answer"] is None and res["display_answer"] == "分からない",
          str(res))


def test_model_offline_local_only():
    table = {"local": "東京です", "gemini": "東京です"}
    model = VirtualLargeModel(routes=["gemini", "local"], offline=True,
                              backend=fake_backend(table),
                              record_enabled=False)
    res = model.ask("首都は？")
    used = [c["route"] for c in res["candidates"]]
    check("モデル: offline は local だけ使う", used == ["local"], str(used))


def test_recorder_local_fallback():
    with tempfile.TemporaryDirectory() as td:
        log = os.path.join(td, "records.jsonl")
        rec = Recorder(vault=None, local_log=log)
        rec._tried = True  # kuutaru を探さない（フォールバックの検証）
        rec._kuutaru = None
        out = rec.record({"question": "テスト"})
        check("記録: ローカル受け皿に記録される",
              out["recorded"] and os.path.exists(log), str(out))


def test_recorder_with_fake_vault():
    class FakeVault:
        def __init__(self):
            self.items = {}

        def put_text(self, name, text, source=""):
            self.items[name] = (text, source)
            return {"name": name}

    vault = FakeVault()
    rec = Recorder(vault=vault)
    out = rec.record({"question": "テスト"})
    check("記録: Vault へ格納される",
          out["recorded"] and out["via"] == "kuutaru-vault"
          and len(vault.items) == 1, str(out))


def test_integrate_latex_variants_agree():
    # 記法の揺れ（LaTeX・下付き数字）は一致として扱う
    cands = [cand("gemini", "水の化学式は $\\text{H}_2\\text{O}$ です"),
             cand("groq", "水の化学式は **H₂O** です"),
             cand("cloudflare", "水の化学式はH2Oです")]
    res = integrate(cands)
    check("記法の揺れは一致として扱う", res["answer"] is not None, str(res))


def test_integrate_question_number_echo():
    # 質問の数字の反復は食い違いに数えない
    cands = [cand("gemini", "23かける4は92です"),
             cand("groq", "92"),
             cand("cloudflare", "23×4=92です")]
    res = integrate(cands, question_numbers={"23", "4"})
    check("質問の数字の反復は一致を妨げない",
          res["answer"] is not None, str(res))
    # ただし答えの数字その物が食い違えば不一致
    cands2 = [cand("gemini", "23かける4は92です"),
              cand("groq", "23かける4は93です")]
    res2 = integrate(cands2, question_numbers={"23", "4"})
    check("答えの数字の食い違いは不一致",
          res2["answer"] is None, str(res2))


def test_fields_classify():
    cases = [
        ("私の飼い猫の体重は何キロですか？", "personal"),
        ("次の文章を要約してください。", "summary"),
        ("光合成とは何ですか？簡潔に説明してください。", "education"),
        ("富士山の標高は何メートルですか？", "fact"),
        ("こんにちは、元気ですか？", "conversation"),
        ("何か面白い話をして", "general"),
    ]
    for q, want in cases:
        got = classify(q)
        check("分野判定: %s → %s" % (q[:12], want),
              got["field"] == want, str(got))
        check("分野判定の根拠が残る: %s" % q[:12],
              bool(got["reasons"]), str(got))


def test_router_field_plans():
    r = Router()
    plan = r.plan(field="fact")
    check("分野 fact の経路は3つに絞られる",
          plan["routes"] == ["local-grounded", "gemini", "groq"]
          and plan["mode"] == "parallel", str(plan))
    plan = r.plan(field="conversation")
    check("分野 conversation は逐次",
          plan["mode"] == "sequential", str(plan))
    plan = r.plan(field="personal")
    check("分野 personal は出典必須",
          plan["require_sources"] is True
          and plan["routes"] == ["local-grounded"], str(plan))
    plan = r.plan(field="general")
    check("分野 general は従来どおり",
          plan["routes"] == ["gemini", "groq", "openrouter",
                             "cloudflare", "local-grounded"], str(plan))


def test_router_field_offline():
    r = Router(offline=True)
    plan = r.plan(field="fact")
    check("分野 fact offline は local 系だけ",
          plan["routes"] == ["local-grounded"], str(plan))
    plan = r.plan(field="conversation")
    check("分野 conversation offline は local を補う",
          plan["routes"] == ["local"], str(plan))


def test_model_field_fact_narrows_routes():
    table = {
        "gemini": "富士山の標高は3000メートルです",
        "groq": "富士山の標高は3000メートルです",
        "local-grounded": ("標高は3776メートルです", "fake", SRC_FUJI),
        "openrouter": "使われないはず",
        "cloudflare": "使われないはず",
    }
    model = VirtualLargeModel(backend=fake_backend(table),
                              record_enabled=False)
    res = model.ask("富士山の標高は何メートルですか？")
    used = [c["route"] for c in res["candidates"]]
    check("モデル分野: fact は経路を絞る",
          used == ["local-grounded", "gemini", "groq"], str(used))
    check("モデル分野: 分野が結果に残る",
          res["field"] == "fact" and bool(res["field_reasons"]), str(res))
    check("モデル分野: 出典つきが採用される",
          res["chosen_route"] == "local-grounded", str(res))


def test_model_field_personal_requires_sources():
    # 材料（出典）が引けない個人的な質問は、答えを作らず分からない
    table = {"local-grounded": "だいたい4キロくらいだと思います"}
    model = VirtualLargeModel(backend=fake_backend(table),
                              record_enabled=False)
    res = model.ask("私の飼い猫の体重は何キロですか？")
    check("モデル分野: personal は材料なしで分からない",
          res["answer"] is None and res["field"] == "personal", str(res))
    # 材料が引ければ答える
    table2 = {"local-grounded": ("体重は4キロです", "fake", SRC_FUJI)}
    model2 = VirtualLargeModel(backend=fake_backend(table2),
                               record_enabled=False)
    res2 = model2.ask("私の飼い猫の体重は何キロですか？")
    check("モデル分野: personal は材料があれば答える",
          res2["answer"] is not None, str(res2))


def test_model_field_routing_off_is_legacy():
    table = {r: "東京です" for r in
             ("gemini", "groq", "openrouter", "cloudflare",
              "local-grounded")}
    model = VirtualLargeModel(backend=fake_backend(table),
                              record_enabled=False, field_routing=False)
    res = model.ask("日本の首都はどこですか？")
    check("モデル分野: 無効化すると従来の全経路",
          len(res["candidates"]) == 5 and res["field"] is None, str(res))


def test_adapter_chat_shape():
    from virtual_large.engine_adapter import VirtualLargeEngine
    table = {
        "gemini": "富士山の標高は3000メートルです",
        "local-grounded": ("標高は3776メートルです", "fake", SRC_FUJI),
        "local": "富士山は高い山です",
    }
    eng = VirtualLargeEngine(model=VirtualLargeModel(
        routes=["gemini", "local-grounded", "local"],
        backend=fake_backend(table), record_enabled=False))
    res = eng.chat([{"role": "user", "content": "富士山の標高は？"}])
    check("アダプタ: 成功の形が会話エンジン互換",
          res["ok"] and res["route"] == "local-grounded"
          and res["provider_name"] and res["model"]
          and isinstance(res["attempts"], list)
          and res["attempts"][0]["status"] == "ok", str(res))
    info = eng.route_info()
    check("アダプタ: route_info の形",
          len(info) == 3 and all("name" in r and "model" in r
                                 for r in info), str(info))


def test_adapter_unknown_is_not_ok():
    from virtual_large.engine_adapter import VirtualLargeEngine
    table = {"gemini": RateLimited("上限"), "local": ProviderError("故障")}
    eng = VirtualLargeEngine(model=VirtualLargeModel(
        routes=["gemini", "local"], backend=fake_backend(table),
        record_enabled=False))
    res = eng.chat([{"role": "user", "content": "質問"}])
    check("アダプタ: 定まらなければ ok=False で理由が返る",
          not res["ok"] and bool(res["error"])
          and len(res["attempts"]) == 2, str(res))
    check("アダプタ: 失敗時も provider_name と model が返る",
          bool(res.get("provider_name")) and bool(res.get("model")),
          str(res))


def main():
    test_router_offline()
    test_fields_classify()
    test_router_field_plans()
    test_router_field_offline()
    test_model_field_fact_narrows_routes()
    test_model_field_personal_requires_sources()
    test_model_field_routing_off_is_legacy()
    test_integrate_sourced_wins()
    test_integrate_sourced_disagree_unknown()
    test_integrate_sourced_grounding_decides()
    test_integrate_plain_all_agree()
    test_integrate_plain_no_majority()
    test_model_parallel_end_to_end()
    test_model_all_fail_and_ratelimit()
    test_model_offline_local_only()
    test_recorder_local_fallback()
    test_recorder_with_fake_vault()
    test_integrate_latex_variants_agree()
    test_integrate_question_number_echo()
    test_adapter_chat_shape()
    test_adapter_unknown_is_not_ok()
    print("----")
    if FAILURES:
        print("失敗: %d 件: %s" % (len(FAILURES), FAILURES))
        return 1
    print("全件合格")
    return 0


if __name__ == "__main__":
    sys.exit(main())
