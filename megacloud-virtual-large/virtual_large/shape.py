# -*- coding: utf-8 -*-
"""
採用の整えモジュール（2026-12-20、v0.6.0 改良）。

統合で採用した候補の本文を、問いに答える形へ整える部品。
12コア試行の実測で、出典の抜粋の断片その物（文の途中で切れた
文章や、出典本文の丸写し）が答えとして採用される例があった。

整えの範囲は「抽出」と「書式」だけに限る。新しい文を作る事は
しない（出典の捏造につながるため）。

  1. 書式の整え: LaTeX 記法（$\\text{H}_2\\text{O}$ 等）や
     マークダウンの飾り（** 等）を、読みやすい素の表記へ直す。
     中身の語や数値は変えない。
  2. 抜粋の整え: 本文が抜粋の断片らしく（冒頭や末尾が文の
     途中で切れている）場合に限り、本文の中にある完結した文
     のうち、質問と関係の深い文を選んで答えとする。選べる
     文が無ければ、元の本文をそのまま返す。
"""
import re
import unicodedata

_LATEX_WRAP_RE = re.compile(r"\\(?:text|mathrm|mathbf|mathit)\{([^{}]*)\}")
_SUB_SUP_RE = re.compile(r"[_^]\{([^{}]*)\}|[_^]([0-9A-Za-z])")
_SENTENCE_RE = re.compile(r"[^。！？!?\n]+[。！？!?]?")
_CHUNK_RE = re.compile(r"[ぁ-んァ-ヶ一-龥A-Za-z]{2,}")
_COMPLETE_END_RE = re.compile(
    r"(です|ます|でした|ました|でしょう|である|だった|だ|した|する|"
    r"なる|ある|いる|ない|きます|います|あります|なります|されます|"
    r"れます|ました|でした|たい|ください|た|く|り|う|よう)$")


def _clean_format(text):
    """LaTeX 記法とマークダウンの飾りを素の表記へ直す。"""
    t = text or ""
    t = _LATEX_WRAP_RE.sub(r"\1", t)
    t = _SUB_SUP_RE.sub(lambda m: m.group(1) or m.group(2) or "", t)
    t = t.replace("$", "")
    t = re.sub(r"\*\*([^*]+)\*\*", r"\1", t)
    t = re.sub(r"__([^_]+)__", r"\1", t)
    t = t.replace("`", "")
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r"\n{2,}", "\n", t)
    return t.strip()


def _sentences(text):
    return [s.strip() for s in _SENTENCE_RE.findall(text or "")
            if s.strip()]


def _is_complete(sentence):
    """文として完結しているか（文末の形の近似判定）。"""
    s = (sentence or "").strip().rstrip("」』）)】〉>")
    if not s:
        return False
    if s[-1] in "。！？!?":
        return True
    return bool(_COMPLETE_END_RE.search(s))


_QUESTION_TAIL_RE = re.compile(
    r"(ですか|ますか|でしょうか|教えてください|ください|とは|"
    r"について|何ですか|何でしょう).*$")
_QUESTION_SPLIT_RE = re.compile(r"[はがをにのへとからまでよりもや、，\s]+")
_QUESTION_STOP = {"何", "どこ", "いつ", "誰", "いくつ", "どの",
                  "どんな", "なぜ", "どう"}


def _question_chunks(question):
    """質問の手がかり語を、焦点の重みつきで返す（{語: 重み}）。

    質問文を助詞で割り、定型の尾を取り除いた残りを手がかりに
    する。後ろに出る語ほど質問の焦点に近い事が多いため、
    位置が後ろの語に大きい重みを付ける。
    """
    t = unicodedata.normalize("NFKC", question or "")
    t = _QUESTION_TAIL_RE.sub("", t)
    parts = [p for p in _QUESTION_SPLIT_RE.split(t) if p]
    chunks = {}
    for i, part in enumerate(parts):
        for c in _CHUNK_RE.findall(part):
            if c in _QUESTION_STOP or len(c) < 2:
                continue
            chunks[c] = max(chunks.get(c, 0), i + 1)
    return chunks


def _score(sentence, chunks):
    score = 0
    for c, weight in chunks.items():
        if c in sentence:
            score += 2 * weight
    if re.search(r"\d", sentence):
        score += 1
    if _is_complete(sentence):
        score += 1
    return score


def has_complete_sentence(text):
    """本文に、文として完結した文が1つでもあるか。"""
    return any(_is_complete(s) for s in _sentences(text or ""))


def shape_answer(text, question="", extract=False):
    """採用候補の本文を整える。

    戻り値: (整えた本文, 整えの記録 or None)。
    整えなかった場合は (元の本文, None)。

    extract=True の時は、本文が断片らしくなくても文の抽出を
    行う（採用文が使えない時に、出典本文から文を取り出すための
    呼び出し方）。
    """
    original = text or ""
    cleaned = _clean_format(original)
    notes = []
    if cleaned != original.strip():
        notes.append("書式（LaTeX・マーカー）を素の表記へ")
    body = cleaned
    sentences = _sentences(body)
    fragmentary = bool(sentences) and (
        not _is_complete(sentences[0])
        or not _is_complete(sentences[-1]))
    if (fragmentary or extract) and len(sentences) >= 1:
        chunks = _question_chunks(question)
        scored = [(_score(s, chunks), i, s)
                  for i, s in enumerate(sentences)]
        scored = [x for x in scored if _is_complete(x[2])]
        if scored:
            scored.sort(key=lambda x: (-x[0], x[1]))
            best_score, best_idx, best = scored[0]
            if best_score >= 2 and best != body:
                picked = best
                # 選んだ文が短く、次の文も完結していれば続ける
                if len(picked) < 40 and best_idx + 1 < len(sentences):
                    nxt = sentences[best_idx + 1]
                    if (_is_complete(nxt)
                            and len(picked) + len(nxt) <= 220):
                        picked = picked + nxt
                if picked != body:
                    body = picked
                    notes.append("抜粋の断片から、質問に関係する"
                                 "完結した文を抽出")
    if not notes:
        return original, None
    return body, "／".join(notes)


__all__ = ["shape_answer", "has_complete_sentence"]
