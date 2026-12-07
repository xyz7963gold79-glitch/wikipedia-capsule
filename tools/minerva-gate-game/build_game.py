# -*- coding: utf-8 -*-
"""game_template.html に、タイムラインゲート定義（gates.json）と
十諦論演算エンジンの生成結果（engine_outputs/）を流し込み、
index.html（単一ファイルのゲーム）を組み立てる。
蔵（第8識）の抜粋は長さ300字までに切り、全文は engine_outputs/ に残す。
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def load_engine():
    data = {}
    for key in ["q1_library", "q2_school", "q3_fountain"]:
        with open(os.path.join(HERE, "engine_outputs", key + ".json"), encoding="utf-8") as f:
            d = json.load(f)
        log = d.get("log", {})
        kura = log.get("蔵（第8識）", [])
        if isinstance(kura, list):
            kura = "\n".join(kura)
        if len(kura) > 300:
            kura = kura[:300] + "…（続きは生成記録の全文にあります）"
        data[key] = {
            "question": d.get("question", ""),
            "kura": kura,
            "sandai": log.get("三諦（第6識）", ""),
            "tenken": log.get("点検（第7識）", "") + "（結果：" + log.get("点検（第7識）の結果", "") + "）",
            "seijo": log.get("清浄（第9識）", ""),
            "konpon": log.get("根本（第10識）", ""),
            "provider": d.get("config", {}).get("default_provider", ""),
        }
    return data


def main():
    with open(os.path.join(HERE, "game_template.html"), encoding="utf-8") as f:
        tpl = f.read()
    with open(os.path.join(HERE, "gates.json"), encoding="utf-8") as f:
        gates = json.load(f)["gates"]
    engine = load_engine()
    html = tpl.replace("/*__GATES__*/[]", json.dumps(gates, ensure_ascii=False))
    html = html.replace("/*__ENGINE_DATA__*/{}", json.dumps(engine, ensure_ascii=False))
    assert "__GATES__" not in html and "__ENGINE_DATA__" not in html
    out = os.path.join(HERE, "index.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    print("built:", out, len(html), "bytes")


if __name__ == "__main__":
    main()
