# -*- coding: utf-8 -*-
"""
統合・点検モジュール。

複数の経路の答え（候補）を、1つの答えへ統合する部品。
統合の決めは、代表の承認した設計決定（2026-12-19）に従う:

  1. 多数決にしない。票の数で答えを決める事はしない。
  2. 出典のある答えを優先する。出典のある答えと無い答えが
     食い違う時は、出典のある側を採り、食い違いは記録する。
  3. 出典のある答え同士が食い違う時は、まず出典との照合
     （答えの中の数値が出典の本文に在るか）で確かめられる物を探す。
     照合で1つに定まらなければ、答えは出さず「分からない」に倒し、
     食い違いを記録する。
  4. 出典の無い答え同士の場合は、全ての答えが一致した時だけ
     その答えを出す（一致が「確か」の根拠。一部だけの一致は
     多数決になるため採らない）。食い違えば記録して
     「分からない」に倒す。
  5. 候補が1つだけの時は、その候補を出すが、根拠の弱さを
     結果に明記する（出典ありは照合を通った場合のみ）。

「一致」の判定は、数値の集合の一致と、本文の2グラム重なりの
近似判定であり、意味の完全な同一を保証する物ではない
（正直な限界として設計書にも明記する）。
"""
import re
import unicodedata

AGREE_THRESHOLD = 0.30  # 2グラム Jaccard の一致しきい値

_NUM_RE = re.compile(r"\d+(?:[.,]\d+)?")


def extract_numbers(text):
    """テキスト中の数値を正規化して集合で返す。"""
    out = set()
    for m in _NUM_RE.findall(text or ""):
        out.add(m.replace(",", ""))
    return out


def _normalize(text):
    t = unicodedata.normalize("NFKC", text or "").lower()
    # LaTeX 記法（\text{...} 等）とマークダウンの飾りを落とす
    t = re.sub(r"\\[a-zA-Z]+\{", "", t)
    t = t.replace("}", "")
    t = re.sub(r"[\s、。，．・:：;；!！?？「」『』()（）\[\]【】\-―_~〜$*#`×=]", "", t)
    return t


def _bigrams(t):
    return {t[i:i + 2] for i in range(len(t) - 1)} if len(t) >= 2 else {t}


def similarity(a, b):
    """正規化した本文同士の2グラム Jaccard。"""
    na, nb = _normalize(a), _normalize(b)
    if not na or not nb:
        return 0.0
    if na in nb or nb in na:
        return 1.0
    ga, gb = _bigrams(na), _bigrams(nb)
    if not ga or not gb:
        return 0.0
    return len(ga & gb) / len(ga | gb)


_CHUNK_RE = re.compile(r"[ぁ-んァ-ヶ一-龥]{2,}")


def _chunks(text):
    """要点の塊（漢字・かなの連なり）の集合。"""
    return set(_CHUNK_RE.findall(_normalize(text)))


def agree(a_text, b_text, question_numbers=frozenset()):
    """2つの答えが「一致」するか。

    数値が食い違えば不一致。本文の重なりが小さければ不一致。
    短い答え同士では、要点の塊が互いに相手に無い形で食い違う
    場合（例: 東京 と 京都）も不一致とする。片方がもう片方の
    塊を全て含む場合は、詳しさの違いとして一致に数える。

    質問文に含まれる数字は、答えが反復しても主張の食い違い
    には数えない（question_numbers として照合から除く）。
    数字が一致している時は、数字を除いた残りでも比べる
    （「92」と「23かける4は92です」を一致として扱うため）。
    """
    na = extract_numbers(a_text) - set(question_numbers)
    nb = extract_numbers(b_text) - set(question_numbers)
    if na and nb and na != nb:
        return False
    if na and nb and na == nb:
        ra = re.sub(r"[0-9]", "", _normalize(a_text))
        rb = re.sub(r"[0-9]", "", _normalize(b_text))
        if not ra or not rb:
            return True
        # 数字が一致している時は、残りの文章の重なりだけで見る
        # （要点の塊の判定は、数字のない短い答え同士の経路で使う）
        return similarity(ra, rb) >= 0.25
    if similarity(a_text, b_text) < AGREE_THRESHOLD:
        return False
    if len(_normalize(a_text)) <= 24 and len(_normalize(b_text)) <= 24:
        ca, cb = _chunks(a_text), _chunks(b_text)
        if ca and cb and not (ca <= cb or cb <= ca):
            return False
    return True


def passes_grounding(candidate, question_numbers=frozenset()):
    """出典との照合: 答えの数値が全て出典本文に在るか。

    出典本文が無い（題だけ）候補は照合できないため、照合対象外
    として False を返す（=照合で確定はできない）。
    質問文の数字の反復は照合の対象から除く。
    数値を含まない答えは、出典本文との内容の重なりが少しでも
    あれば照合を通ったものとする。
    """
    texts = [s.get("text", "") for s in candidate.get("sources", [])]
    pool = "\n".join(t for t in texts if t)
    if not pool:
        return False
    nums = extract_numbers(candidate.get("text", "")) - set(question_numbers)
    if nums:
        pool_nums = extract_numbers(pool)
        return nums <= pool_nums
    return similarity(candidate.get("text", ""), pool) > 0.0


def _disagreement(kind, cands):
    return {
        "kind": kind,
        "routes": [c["route"] for c in cands],
        "texts": {c["route"]: (c.get("text", "") or "")[:300]
                  for c in cands},
    }


def integrate(candidates, route_order=None, question_numbers=frozenset()):
    """候補の列を1つの答えへ統合する。

    返す辞書:
      {"answer": 本文 or None, "basis": 根拠の説明,
       "chosen_route": 採用した経路 or None,
       "sources": 採用した候補の出典,
       "disagreements": [食い違いの記録],
       "checks": 点検の記録}
    answer が None の時は「分からない」に倒れた事を表す。
    """
    order = list(route_order or [c["route"] for c in candidates])
    ok = [c for c in candidates
          if c.get("status") == "ok" and (c.get("text") or "").strip()]
    ok.sort(key=lambda c: order.index(c["route"])
            if c["route"] in order else 99)
    result = {"answer": None, "basis": "", "chosen_route": None,
              "sources": [], "disagreements": [], "checks": []}
    if not ok:
        result["basis"] = "全ての経路が答えられませんでした"
        return result

    sourced = [c for c in ok if c.get("sources")]
    plain = [c for c in ok if not c.get("sources")]

    def choose(cand, basis):
        result["answer"] = cand["text"]
        result["basis"] = basis
        result["chosen_route"] = cand["route"]
        result["sources"] = cand.get("sources", [])
        return result

    if sourced:
        # 出典なし側と食い違う場合は記録（採用は出典側）
        for p in plain:
            if not any(agree(p["text"], s["text"], question_numbers) for s in sourced):
                result["disagreements"].append(_disagreement(
                    "出典のある答えと出典の無い答えの食い違い", sourced + [p]))
        if len(sourced) == 1:
            cand = sourced[0]
            if passes_grounding(cand, question_numbers):
                result["checks"].append("出典照合: 数値・内容が出典と一致")
                return choose(cand, "出典あり（照合済み）")
            result["checks"].append("出典照合: 出典本文で照合できず")
            return choose(cand, "出典あり（単独の出典。照合は未確定）")
        # 出典あり同士
        if all(agree(sourced[0]["text"], c["text"], question_numbers)
               for c in sourced[1:]):
            return choose(sourced[0], "出典あり（複数が一致）")
        result["disagreements"].append(_disagreement(
            "出典のある答え同士の食い違い", sourced))
        grounded = [c for c in sourced if passes_grounding(c, question_numbers)]
        result["checks"].append(
            "出典照合: 通った候補 %d 件" % len(grounded))
        if len(grounded) == 1:
            return choose(grounded[0],
                          "出典あり（食い違いの中で照合を通った1件）")
        result["basis"] = ("出典のある答え同士が食い違い、"
                           "照合でも1つに定まらないため分からない")
        return result

    # 出典なし同士: 全一致の時だけ出す（多数決にしない）
    if len(ok) == 1:
        return choose(ok[0], "出典なし（単独の経路。照合の相手なし）")
    if all(agree(ok[0]["text"], c["text"], question_numbers) for c in ok[1:]):
        return choose(ok[0], "出典なし（全ての経路が一致）")
    result["disagreements"].append(_disagreement(
        "出典の無い答え同士の食い違い", ok))
    result["basis"] = ("出典の無い答え同士が食い違うため分からない"
                       "（多数決では決めない）")
    return result


__all__ = ["integrate", "agree", "similarity", "extract_numbers",
           "passes_grounding", "AGREE_THRESHOLD"]
