# -*- coding: utf-8 -*-
"""根本層（第10識・無限識＝宇宙識）：答えが全体とつながっている事を保ち、仕上げる。

根本基盤：「宇宙である事」と「事実である事」。
全宇宙のあらゆる存在は、この共通項目として同じである。
"""


def finalize(ctx, provider, model=None):
    base = ctx.get("purified") or ctx["draft"]
    prompt = (
        "次の材料から、最終の答えを作ってください。決まり："
        "根本は「宇宙である事」と「事実である事」で、あらゆる存在はこの共通項目として同じ／"
        "すべての存在に尊厳がある事を物差しにする／"
        "分からない事は、分からないと正直に言う／"
        "子どもにも分かる言葉で、3〜5文。\n"
        f"質問：{ctx['question']}\n清浄済みの下書き：{base}\n答え："
    )
    text = provider.generate(prompt, model=model)
    ctx["answer"] = text
    ctx["log"]["根本（第10識）"] = text
    ctx["log"]["根本（第10識）の土台"] = provider.name
    ctx["log"]["回答"] = text
    return ctx
