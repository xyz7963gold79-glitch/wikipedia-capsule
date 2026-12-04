# -*- coding: utf-8 -*-
"""処理層（第6識）：三諦の推論エンジンで考え、下書きを作る。

三諦＝空（決まった姿ではない）・仮（今の場ではこう働いている）・中（両方を合わせて）。
"""


def draft(ctx, provider, model=None):
    kura = ctx.get("kura") or []
    kura_text = "\n".join(kura) if kura else "（関係する知識は蔵にありませんでした）"
    grounding = ""
    cap = ctx.get("capsule") or {}
    if cap.get("status") == "found":
        grounding = (
            "蔵の知識の中に、世界カプセルから引いた記事の抜粋があります。"
            "事実については、その抜粋に書かれている事だけを根拠にし、"
            "抜粋に無い事は足さないでください。\n"
        )
    prompt = (
        "あなたは小さなAIです。次の手順で考え、最後に答えの下書きを書いてください。\n"
        "手順：(1)三諦で考える（空＝決まった姿ではない、仮＝今の場ではこう働いている、中＝両方を合わせて）。\n"
        f"{grounding}"
        f"質問：{ctx['question']}\n蔵の知識：{kura_text}\n"
        "出力の形：\n空：…\n仮：…\n中：…\n下書き：…"
    )
    text = provider.generate(prompt, model=model)
    ctx["draft"] = text
    ctx["log"]["三諦（第6識）"] = text
    ctx["log"]["三諦（第6識）の土台"] = provider.name
    return ctx
