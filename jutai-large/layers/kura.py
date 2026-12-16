# -*- coding: utf-8 -*-
"""蔵層（第8識・阿頼耶識）：知識と記録を蓄え、必要な時に取り出す。

第1段では内の蔵（knowledge.md）を、文字2-gramの一致で引く
（jutai.py の search_kura と同じ方式）。
第2段で、世界カプセル（AIS API のタイトル引き）との併用を足した
（search_with_capsule。下の方に実装がある）。
検索の出どころ（source）を関数として差し替える口も残してある。
"""
import os
import re

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_KNOWLEDGE = os.path.join(BASE, "knowledge.md")


def _grams(s):
    s = re.sub(r"\s+", "", s)
    return {s[i:i + 2] for i in range(len(s) - 1)}


def load_paragraphs(path=DEFAULT_KNOWLEDGE):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    return [p.strip() for p in re.split(r"\n\s*\n", text)
            if len(p.strip()) > 30 and not p.startswith("# 蔵")]


def search_local(question, top=2, path=DEFAULT_KNOWLEDGE, min_shared=3):
    """内の蔵から、質問に関係する段落を引く。無ければ空の一覧。"""
    paras = load_paragraphs(path)
    qg = _grams(question)
    scored = sorted(paras, key=lambda p: -len(qg & _grams(p)))
    return [p for p in scored[:top] if len(qg & _grams(p)) >= min_shared]


def search(ctx, source=None, query=None):
    """文脈に蔵の引き結果を入れる。source を差し替えれば出どころを変えられる。

    query を渡すと、質問文の代わりにその文で引く（五蘊の段の「想」で
    名付けた主題を手がかりに足す時に使う）。
    """
    source = source or search_local
    hits = source(query or ctx["question"])
    ctx["kura"] = hits
    ctx["log"]["蔵（第8識）"] = hits
    return ctx


# ---------- 第2段：世界カプセルとの併用 ----------

from layers import capsule as _capsule


def search_with_capsule(ctx, provider=None, model=None, fetch=None,
                        api_base=_capsule.API_BASE, use_local=True):
    """内の蔵（knowledge.md）と世界カプセル（AIS API）を併用して引く。

    - カプセルで引けた材料には出典（記事タイトル／データベース／DOI）が付く
    - どちらの蔵からも材料が引けなければ ctx["unknown"]=True にし、
      呼び出し側（pipeline）がモデルに推測させず「分からない」と返す
    - 引けた／引けなかったの記録は ctx["capsule"] と層の記録に残す
    """
    hits = search_local(ctx["question"]) if use_local else []
    result = None
    citation = None
    if provider is not None:
        result = _capsule.search_capsule(ctx["question"], provider,
                                         model=model, fetch=fetch,
                                         api_base=api_base)
        if result.get("status") == "found":
            hits = hits + [_capsule.format_hit(result)]
            citation = result["citation"]
    ctx["kura"] = hits
    ctx["capsule"] = result
    ctx["citation"] = citation
    ctx["log"]["蔵（第8識）"] = hits
    if result is not None:
        summary = {"status": result["status"],
                   "candidates": result.get("candidates", []),
                   "tried": result.get("tried", [])}
        if result["status"] == "found":
            summary["title"] = result["title"]
            summary["citation"] = result["citation"]
        if result.get("diagnosis"):
            summary["diagnosis"] = result["diagnosis"]
        ctx["log"]["蔵（第8識）・世界カプセル"] = summary
    if not hits:
        ctx["unknown"] = True
    return ctx
