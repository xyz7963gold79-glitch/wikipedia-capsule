#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""jawiki要点層＋オンライン選択取得（ハルカ検索層の拡張、2026-12-16）。

【設計の決め（代表決定 2026-12-16）】
「あふれる情報は、外装（オンライン側）のウィキペディアから、選択して下さい」
- 手元（端末・知識層）に持つのは、選んだ記事の要点だけ。全記事を
  丸ごと抱え込まない。要点層はメガクラウド多連装の第4連装（capsule）
  に、出典と証明つきで格納する（オブジェクト名 haruka-jawiki-points-*）。
- 手元に無い記事は、必要に応じてオンライン側のウィキペディア
  （ja.wikipedia.org）から、その記事だけを選んで引く。引いた記事は
  出典（記事名・URL）を必ず残し、要点を手元へ登録して次回から
  手元で引けるようにする（選択取得の記録は台帳に残す）。

使い方：
  from jawiki_layer import JawikiLayer
  layer = JawikiLayer()            # 要点層を検証つきで読み込む
  hit = layer.search("光合成とは何ですか")   # 手元検索
  got = layer.select("アホロートル")          # 無ければオンライン選択取得
"""
import json, os, sys, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "tools", "youten-tool"))
from youten import extract_points, terms_of  # noqa: E402

POINTS_OBJ_PREFIX = "haruka-jawiki-points-"
LOCAL_COPY = os.path.join(HERE, "jawiki_points.json")
LEDGER = os.path.join(HERE, "jawiki-select-ledger.jsonl")
WIKI_API = "https://ja.wikipedia.org/w/api.php"


def fetch_online_article(title):
    """オンライン側のウィキペディアから1記事だけを選んで引く。
    戻り値：{title, text, url, citation} または None（記事が無い時）。"""
    q = urllib.parse.urlencode({
        "action": "query", "prop": "extracts", "explaintext": "1",
        "exsectionformat": "plain", "titles": title, "format": "json",
        "formatversion": "2"})
    req = urllib.request.Request(
        f"{WIKI_API}?{q}",
        headers={"User-Agent": "AIS-Haruka/0.1 (educational; offline-first)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        d = json.loads(r.read().decode("utf-8"))
    pages = d.get("query", {}).get("pages", [])
    if not pages or "missing" in pages[0] or not pages[0].get("extract"):
        return None
    p = pages[0]
    url = ("https://ja.wikipedia.org/wiki/" +
           urllib.parse.quote(p["title"].replace(" ", "_")))
    return {"title": p["title"], "text": p["extract"], "url": url,
            "citation": (f"出典: 記事「{p['title']}」／ウィキペディア"
                         f"日本語版（オンライン）／{url}")}


class JawikiLayer:
    def __init__(self, points=None):
        if points is None:
            with open(LOCAL_COPY, encoding="utf-8") as f:
                points = json.load(f)
        self.points = points
        self.by_title = {p["title"]: p for p in points}

    def search(self, question, limit=3):
        """質問の検索語で要点層を引く。戻り値：一致した記事の要点リスト。"""
        terms = terms_of(question)
        scored = []
        for p in self.points:
            score = sum(1 for t in terms
                        if t == p["title"] or t in p["points"])
            if p["title"] in question:
                score += 5
            if score:
                scored.append((score, p))
        scored.sort(key=lambda x: -x[0])
        return [{"title": p["title"], "domain": p["domain"],
                 "points": p["points"], "lead": p["lead"][:400],
                 "source": p["source"], "score": s}
                for s, p in scored[:limit]]

    def select(self, title, register=True):
        """手元に無ければオンラインから選択取得する（代表決定の実装）。
        戻り値：{"origin": "local"|"online", ...} または None。"""
        if title in self.by_title:
            p = self.by_title[title]
            return {"origin": "local", "title": p["title"],
                    "points": p["points"], "lead": p["lead"],
                    "source": p["source"]}
        got = fetch_online_article(title)
        if got is None:
            return None
        pts = extract_points(got["text"][:4000], limit=6)
        lead = "\n".join(x for x in got["text"].split("\n") if x.strip())[:900]
        entry = {"title": got["title"], "domain": "オンライン選択取得",
                 "points": pts, "lead": lead, "source": got["citation"]}
        if register:
            self.points.append(entry)
            self.by_title[entry["title"]] = entry
            with open(LOCAL_COPY, "w", encoding="utf-8") as f:
                json.dump(self.points, f, ensure_ascii=False, indent=1)
            with open(LEDGER, "a", encoding="utf-8") as f:
                f.write(json.dumps(
                    {"title": entry["title"], "url": got["url"],
                     "citation": got["citation"], "points": pts},
                    ensure_ascii=False) + "\n")
        return {"origin": "online", **entry}


if __name__ == "__main__":
    layer = JawikiLayer()
    print(f"要点層：{len(layer.points)} 記事")
    for q in ["光合成とは何ですか", "心臓はどんな働きをしていますか"]:
        hits = layer.search(q)
        print(q, "→", [(h["title"], h["score"]) for h in hits])
    got = layer.select("アホロートル")
    print("選択取得:", None if got is None else
          (got["origin"], got["title"], got["points"]))
