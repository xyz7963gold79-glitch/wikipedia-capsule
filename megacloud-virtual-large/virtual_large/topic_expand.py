# -*- coding: utf-8 -*-
"""
主題の言い換え吸収モジュール（2026-12-20、ともしび改造で新設）。

基盤DB 第1段の実施記録の改善点1への対策:
「富士山の高さ」と聞くと、記事側の「標高」と語が合わず、正しい
記事「富士山」が主題違いとして落ちる（fields.source_on_topic の
歯止めの既存挙動）。歯止め自体は、主題を取り違えた材料を出典に
しないための物なので外さず、言い換えの対応表で判定を広げる。

やる事は2つだけ:
  1. 質問の主題の語（fields.question_focus）に、対応表にある
     言い換えの語を足す（例: 「高さ」→「標高」も主題の語にする）。
  2. source_on_topic_wide: 広げた語で fields.source_on_topic と
     同じ判定をする。主題が定まらない質問では従来どおり
     歯止めを掛けない（True）。

対応表は「量・寸法の言い換え」と「分類名の言い換え」だけに絞る。
答えを導く物ではなく、材料が主題に合っているかの判定を、
言い換えの範囲で広げるだけの物。広げ過ぎると主題違いの材料を
通してしまうため、同義と確かに言える組だけを入れる。

v0.9.3（2026-12-21）で対応表を拡充した: 量・寸法は 全高／深度／
重量／時速／気温・温度 を足し、分類名は 川・河川／島・島嶼／
海・海洋／砂漠・沙漠／橋・橋梁／山・山岳 を足した。いずれも
「記事側の表記が質問の口語とずれる」実在の組だけに限る。
"""
import re

from .fields import question_focus, source_on_topic

# 言い換えの対応表（どちらの向きでも使う）。
# 量・寸法: 質問の口語と記事の表記がずれる組。
_SYNONYM_GROUPS = (
    ("標高", "高さ", "全高"),
    ("面積", "広さ"),
    ("水深", "深さ", "深度"),
    ("全長", "長さ"),
    ("人口", "人数"),
    ("体重", "重さ", "重量"),
    ("速度", "速さ", "時速"),
    ("価格", "値段", "料金"),
    ("気温", "温度"),
    # 分類名: カプセルの記事名では別の表記が正題になる組
    # （あかり側の _CATEGORY_SYNONYMS と同じ考え方）。
    ("湖", "湖沼"),
    ("沼", "湖沼"),
    ("池", "湖沼"),
    ("川", "河川"),
    ("島", "島嶼"),
    ("海", "海洋"),
    ("砂漠", "沙漠"),
    ("橋", "橋梁"),
    ("山", "山岳"),
)

_SYNONYMS = {}
for _group in _SYNONYM_GROUPS:
    for _w in _group:
        _SYNONYMS.setdefault(_w, set()).update(
            x for x in _group if x != _w)


def expand_terms(terms):
    """主題の語の列に、言い換えの語を足して返す（重なりは除く）。"""
    out = []
    for t in terms or []:
        if t not in out:
            out.append(t)
        for s in sorted(_SYNONYMS.get(t, ())):
            if s not in out:
                out.append(s)
        # 主題の語の中に含まれる語の言い換えも足す
        # （例: 「一番大きい湖」の中の「湖」→「湖沼」）。
        for w, syns in _SYNONYMS.items():
            if len(w) >= 2 and w in t:
                for s in sorted(syns):
                    if s not in out:
                        out.append(s)
    return out


def focus_terms_wide(question):
    """言い換えを足した主題の語の列（定まらなければ空の列）。"""
    return expand_terms(question_focus(question))


def question_segments(question):
    """質問の主題の範囲を助詞で割った断片の列（全部）。

    fields.question_focus は最後の断片と末尾の名詞だけを主題の
    語にする（厳しい歯止め用）。こちらは断片を全部返す、緩い
    側の材料（例: 「銀河鉄道の夜の作者は誰ですか？」→
    ["銀河鉄道", "夜", "作者"]）。使う側で、厳しい判定の予備
    として使うための物（しおりの材料の歯止め等）。
    """
    from .fields import (_INTERROGATIVE_RE, _MEASURE_SEG_RE,
                         _REQUEST_SEG_RE, _TOPIC_SPLIT_RE,
                         _TOPIC_TRAILING_RE)
    q = re.sub(r"[\s　？?！!]", "", str(question or ""))
    if not q:
        return []
    m = _INTERROGATIVE_RE.search(q)
    topic = q[:m.start()] if m else q
    topic = _TOPIC_TRAILING_RE.sub("", topic)
    return [s for s in _TOPIC_SPLIT_RE.split(topic)
            if len(s) >= 2 and not _REQUEST_SEG_RE.search(s)
            and not _MEASURE_SEG_RE.match(s)]


def source_on_topic_wide(question, source):
    """言い換えを吸収した主題の歯止め。

    fields.source_on_topic と判定の形は同じ（題名か本文の冒頭
    800字に主題の語があれば主題に合っている）。違うのは、主題の
    語に対応表の言い換えを足す点だけ。主題が定まらない質問では
    True（歯止めを掛けない）。
    """
    if source_on_topic(question, source):
        return True
    terms = focus_terms_wide(question)
    if not terms:
        return True
    hay = "%s\n%s" % (source.get("title", "") or "",
                      (source.get("text", "") or "")[:800])
    return any(t in hay for t in terms)


__all__ = ["expand_terms", "focus_terms_wide", "source_on_topic_wide",
           "question_segments"]
