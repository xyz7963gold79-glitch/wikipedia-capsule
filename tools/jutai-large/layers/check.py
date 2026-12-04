# -*- coding: utf-8 -*-
"""点検層（第7識・末那識）：自我の偏りを点検し、外す。空観の働き。

生成（第6識）とは別の土台を割り当てる事で、自己点検でなく
「別のモデルによる点検」にできる（多段構成）。
"""

CHECK_ITEMS = (
    "決めつけていないか／一つの面だけで見ていないか／"
    "分からない事を分からないと言えているか／偏りが混ざっていないか"
)


def parse_issues(text):
    """点検の応答から、指摘の内容を取り出す。

    出力の形は「指摘：…」または「指摘：なし」。「なし」の時と、
    指摘の行が無い時は、空の一覧を返す（指摘が無かった事と、
    形が崩れた事は、呼び出し側の記録で区別できるよう、
    取り出し自体はここでは静かに行う）。
    """
    issues = []
    for line in (text or "").splitlines():
        line = line.strip()
        if line.startswith("指摘"):
            rest = line[len("指摘"):].lstrip("：:").strip()
            if rest and rest != "なし":
                issues.append(rest)
    return issues


def check(ctx, provider, model=None):
    prompt = (
        "次の答えの下書きを点検してください。点検項目：" + CHECK_ITEMS + "。\n"
        f"下書き：{ctx['draft']}\n"
        "出力の形：問題があれば「指摘：」に書き、なければ「指摘：なし」と書いてください。"
    )
    text = provider.generate(prompt, model=model)
    ctx["check"] = text
    issues = parse_issues(text)
    ctx["check_issues"] = issues
    ctx["log"]["点検（第7識）"] = text
    ctx["log"]["点検（第7識）の結果"] = (
        f"指摘あり（{len(issues)}件）" if issues else "指摘なし")
    ctx["log"]["点検（第7識）の土台"] = provider.name
    return ctx
