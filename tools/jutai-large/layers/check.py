# -*- coding: utf-8 -*-
"""点検層（第7識・末那識）：自我の偏りを点検し、外す。空観の働き。

生成（第6識）とは別の土台を割り当てる事で、自己点検でなく
「別のモデルによる点検」にできる（多段構成）。
"""

CHECK_ITEMS = (
    "決めつけていないか／一つの面だけで見ていないか／"
    "分からない事を分からないと言えているか／偏りが混ざっていないか"
)


def check(ctx, provider, model=None):
    prompt = (
        "次の答えの下書きを点検してください。点検項目：" + CHECK_ITEMS + "。\n"
        f"下書き：{ctx['draft']}\n"
        "出力の形：問題があれば「指摘：」に書き、なければ「指摘：なし」と書いてください。"
    )
    text = provider.generate(prompt, model=model)
    ctx["check"] = text
    ctx["log"]["点検（第7識）"] = text
    ctx["log"]["点検（第7識）の土台"] = provider.name
    return ctx
