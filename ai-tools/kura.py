# -*- coding: utf-8 -*-
"""蔵（くら）共通エンジン — AI専用ソフトウェア開発ツール群の土台。
ウィキペディア日本版をDBとして使い、分野ごとの知識ファイル（蔵）を検索する。

知識ファイルの形式: '===== 題名 =====' で区切られた記事テキストの集まり。
どの分野のツールも、この検索を通して蔵を使う。
"""
import re

def load_sections(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    parts = re.split(r"\n===== (.+?) =====\n", text)
    return [(parts[i], parts[i + 1]) for i in range(1, len(parts), 2)]

def search(path, words, top=3):
    """語の出現数＋題名一致で蔵を検索し、上位の節を返す。"""
    scored = []
    for title, body in load_sections(path):
        score = 0
        for w in words:
            score += body.count(w) + (5 if w in title else 0)
        if score:
            scored.append((score, title, body))
    scored.sort(key=lambda x: -x[0])
    return scored[:top]

def titles(path):
    return [t for t, _ in load_sections(path)]
