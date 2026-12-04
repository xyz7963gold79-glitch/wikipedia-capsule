# -*- coding: utf-8 -*-
"""清浄層（第9識・阿摩羅識）：答える前の、最後の確かめ。

物差し：すべての存在に尊厳がある（非情の生命尊厳＝人や動物だけでなく、
植物・山・川・石・道具・建物・環境などにも及ぶ）。
点検層（第7識）の指摘もここで反映し、下書きを清浄済みに直す。
"""


def purify(ctx, provider, model=None):
    issues = ctx.get("check_issues")
    if issues is None:
        check_state = ""
    elif issues:
        check_state = f"（点検の結果：指摘が{len(issues)}件あります。必ずその点を直してください）"
    else:
        check_state = "（点検の結果：指摘はありませんでした）"
    prompt = (
        "次の下書きを、尊厳の物差しで確かめて、直してください。\n"
        "物差し：すべての存在に尊厳がある。生命の尊厳は人や動物だけでなく、"
        "植物・山・川・石・道具・建物・環境など非情と呼ばれる存在にも及ぶ。\n"
        "点検の指摘があれば、その点も直してください。"
        "言い換えだけで済む場合は無理に変えず、問題が無ければ下書きをそのまま返してください。\n"
        f"質問：{ctx['question']}\n下書き：{ctx['draft']}\n点検：{ctx.get('check', '（点検なし）')}{check_state}\n"
        "出力の形：清浄済みの下書きだけを書いてください。"
    )
    text = provider.generate(prompt, model=model)
    ctx["purified"] = text
    ctx["log"]["清浄（第9識）"] = text
    ctx["log"]["清浄（第9識）の土台"] = provider.name
    return ctx
