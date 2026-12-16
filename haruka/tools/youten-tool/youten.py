#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""youten.py — 要点係（文章の要点の抽出・照合・圧縮）

長い文章（根拠の材料など）を小さなモデルへ渡す前に、要点を落とさず
短くし、出来た答えが要点を含んでいるかを照合するための小さな道具です。
AISの道具群に「要点」を扱う係が無かったため、ハルカの改良のために
2026-12-16に新しく作りました（代表の許可による）。

【正直な線引き】
- 要点の抽出は、語の頻出と文の位置に基づく単純な方法です。
  文章の意味を理解して要約する仕組みではありません。
- 圧縮は、要点の語を多く含む文を残す方法です。大事な文でも、
  要点の語が少ない文は落ちる事があります。
- 照合は「要点の語が答えに含まれているか」を見るだけです。
  答えの正しさそのものを保証するものではありません。

使い方：
  python3 youten.py points 文章ファイル [-n 6]
  python3 youten.py check 材料ファイル 答えファイル
  python3 youten.py compress 文章ファイル [--max-chars 900]

部品として使う場合：
  from youten import extract_points, coverage_of, compress_text
"""
import argparse
import json
import re
import sys

_STOP = {
    "とは", "について", "ください", "です", "ます", "こと", "もの", "ため",
    "これ", "それ", "この", "その", "ある", "いる", "なる", "れる", "られる",
    "から", "まで", "など", "よう", "とき", "ところ", "さん", "たち",
    "the", "what", "is", "are", "and", "for",
}
# 要点の語に混ぜない、働きだけの言葉の欠片
_BAD_PARTS = ("とは", "です", "ます", "こと", "もの", "ため", "なり", "なっ",
              "られ", "して", "しい", "という", "における", "によって",
              "について", "として", "にある", "がある", "て")
_EDGE = set("はがをにのへとでもや、。に！？てなれさ")
_RUN = re.compile(r"[一-龠ぁ-んァ-ンー]+|[A-Za-z0-9]{2,}")


def extract_points(text, limit=6):
    """要点の語を最大 limit 個返す。

    日本語は分かち書きが無いため、2〜4文字の部分文字列を候補にし、
    「頻度×長さ」と現れた位置で順位を付ける。働きだけの欠片や、
    助詞で始まる・終わる欠片は除く。意味の理解はしていない（正直な線引き）。
    """
    text = text or ""
    freq = {}
    first_pos = {}
    # 助詞と句読点で区切った断片の中だけで欠片を作る（節をまたいだ
    # 変な欠片を作らないため）。「の」は名詞のつながりに残す。
    segments = []
    pos = 0
    for seg in re.split(r"[はがをにへとでや、。！？\n]", text):
        segments.append((pos, seg))
        pos += len(seg) + 1
    for base, run in segments:
        if not run:
            continue
        if re.fullmatch(r"[A-Za-z0-9]{2,}", run):
            w = run.lower()
            if w in _STOP:
                continue
            freq[w] = freq.get(w, 0) + 1
            first_pos.setdefault(w, base)
            continue
        for n in (2, 3):
            for i in range(len(run) - n + 1):
                g = run[i:i + n]
                if g[0] in _EDGE or g[-1] in _EDGE:
                    continue
                if any(b in g for b in _BAD_PARTS) or g in _STOP:
                    continue
                freq[g] = freq.get(g, 0) + 1
                first_pos.setdefault(g, base + i)
    scored = []
    for w, c in freq.items():
        score = c * 400 + (len(w) - 1) * 120 - first_pos.get(w, 0)
        scored.append((score, w))
    scored.sort(reverse=True)
    points = []
    for _s, w in scored:
        if any(w != p and (w in p or p in w) for p in points):
            continue
        points.append(w)
        if len(points) >= limit:
            break
    return points


def coverage_of(answer, points):
    """答えが要点の語をどれだけ含むか。{points, covered, missing, coverage}

    言い換えに弱くならないよう、要点の語その物が無くても、その要点の
    2文字の芯が答えにあれば半分だけ数える（部分点）。
    """
    ans = answer or ""
    covered, missing = [], []
    total = 0.0
    for p in points:
        if p in ans:
            covered.append(p)
            total += 1.0
            continue
        cores = [p[i:i + 2] for i in range(len(p) - 1)] if len(p) >= 3 else []
        cores = [c for c in cores
                 if not any(b in c for b in _BAD_PARTS)]
        if cores and any(c in ans for c in cores):
            covered.append(p + "（芯のみ）")
            total += 0.5
            continue
        missing.append(p)
    cov = round(total / len(points), 3) if points else 1.0
    return {"points": points, "covered": covered, "missing": missing,
            "coverage": cov}


def split_sentences(text):
    parts = re.split(r"(?<=[。！？\n])", text or "")
    return [p for p in (s.strip() for s in parts) if p]


def compress_text(text, max_chars=900):
    """要点の語を多く含む文を残して、max_chars 以内に圧縮する。
    先頭の文は必ず残す。文の順序は元のとおりに保つ。"""
    if not text or len(text) <= max_chars:
        return text
    points = extract_points(text, limit=10)
    sents = split_sentences(text)
    if len(sents) <= 1:
        return text[:max_chars]
    scored = []
    for i, s in enumerate(sents):
        score = sum(1 for p in points if p in s)
        if i == 0:
            score += 100  # 先頭の文は必ず残す
        scored.append((i, s, score))
    chosen = []
    total = 0
    for i, s, _sc in sorted(scored, key=lambda x: -x[2]):
        if total + len(s) <= max_chars or not chosen:
            chosen.append(i)
            total += len(s)
    chosen.sort()
    return "".join(sents[i] for i in chosen)


def _read(path):
    if path == "-":
        return sys.stdin.read()
    with open(path, encoding="utf-8") as f:
        return f.read()


def main():
    p = argparse.ArgumentParser(description="要点係：要点の抽出・照合・圧縮")
    sub = p.add_subparsers(dest="cmd")
    pp = sub.add_parser("points", help="要点の語を抽出する")
    pp.add_argument("file")
    pp.add_argument("-n", type=int, default=6)
    pc = sub.add_parser("check", help="答えが要点を含むか照合する")
    pc.add_argument("material")
    pc.add_argument("answer")
    pz = sub.add_parser("compress", help="要点を残して圧縮する")
    pz.add_argument("file")
    pz.add_argument("--max-chars", type=int, default=900)
    args = p.parse_args()
    if args.cmd == "points":
        print(json.dumps(extract_points(_read(args.file), args.n),
                         ensure_ascii=False))
    elif args.cmd == "check":
        pts = extract_points(_read(args.material))
        print(json.dumps(coverage_of(_read(args.answer), pts),
                         ensure_ascii=False, indent=1))
    elif args.cmd == "compress":
        print(compress_text(_read(args.file), args.max_chars))
    else:
        p.print_help()
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())


def terms_of(text, limit=20):
    """質問文から、検索に使う語の候補を取り出す（順序つき、最大 limit）。

    助詞で区切った断片から、2〜3文字の欠片と、1文字の漢字・かな
    （雨・雲のような内容語）、断片その物（6文字まで）を候補にする。
    働きだけの欠片は除く。意味の理解はしていない。
    """
    text = text or ""
    out = []
    seen = set()

    def add(w):
        if w and w not in seen and w not in _STOP:
            seen.add(w)
            out.append(w)

    for seg in re.split(r"[はがをにへとでや、。！？\n\s]", text):
        if not seg:
            continue
        # 質問の型（どうして・なぜ・ですか等）は内容語ではないので落とす
        seg = re.sub(r"どうして|どうやって|なぜ|ですか|ますか|でしょう", "", seg)
        # 「〜のですか」が「で」で割れて残る尻尾（「降るの」「すか」）も落とす
        seg = seg.rstrip("の")
        if not seg or seg in ("すか", "か"):
            continue
        if re.fullmatch(r"[A-Za-z0-9]{2,}", seg):
            add(seg.lower())
            continue
        if len(seg) == 1 and re.fullmatch(r"[一-龠ぁ-んァ-ン]", seg):
            add(seg)
            continue
        if 2 <= len(seg) <= 6:
            add(seg)
        for n in (3, 2):
            for i in range(len(seg) - n + 1):
                g = seg[i:i + n]
                if g[0] in _EDGE or g[-1] in _EDGE:
                    continue
                if any(b in g for b in _BAD_PARTS):
                    continue
                add(g)
        if len(out) >= limit:
            break
    return out[:limit]
