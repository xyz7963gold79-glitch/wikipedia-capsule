# -*- coding: utf-8 -*-
"""入力層（第1〜5識）：相手の言葉を、決めつけず、そのまま受け取る。

加工はしない。受け取った原文を文脈（ctx）に入れて次の層へ渡す。
"""


def receive(question):
    if question is None or not str(question).strip():
        raise ValueError("質問が空です")
    return {"question": str(question), "log": {"入力（第1〜5識）": str(question)}}
