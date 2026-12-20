# -*- coding: utf-8 -*-
"""
未来都市ミネルバ ― 蔵（Zカプセル日本語版）への読み出し窓口・第1段階

役割：記事タイトルで、カプセル（jawiki.zdot）から記事を引き、出典（記事タイトル）を
示して返す。読み取り専用。引けなかった時は推測で埋めず「分からない」と返す。

この網の決め（設計メモ capsule-window-memo.md 第2節）：
- カプセルから引けた記事だけを根拠にする。
- 引けなかった事は「分からない」と書く。

第1段階の範囲：日本語版のみ・記事タイトルの一致（表記のゆれとして
アンダースコアと空白の置き換えだけは試す）。

使い方：
  python3 capsule_window.py "日本"            → JSONで結果を出す
  python3 capsule_window.py --serve 8765      → 読み取り専用のHTTP窓口を起動
      GET /                 → 窓口の状態（JSON）
      GET /lookup?title=日本 → 記事引き（JSON）

環境変数：
  MINERVA_CAPSULE_PATH  カプセル本体の場所（既定：拠点キット0号の jawiki.zdot）
  MINERVA_ZDOT_DIR      zdot読み取りコードの場所（既定：~/workspace/z-wikipedia/zdot）

必要なもの：Python 3 と zstandard パッケージ（カプセルの読み取りコードが使う）。
外部への通信はしない（--serve の待ち受けを除く）。書き込みは一切しない。
"""
import json
import os
import sys

HOME = os.path.expanduser("~")
ZDOT_DIR = os.environ.get("MINERVA_ZDOT_DIR", os.path.join(HOME, "workspace", "z-wikipedia", "zdot"))
CAPSULE_PATH = os.environ.get(
    "MINERVA_CAPSULE_PATH",
    os.path.join(HOME, "workspace", "kyoten-kit-0", "capsule", "jawiki.zdot"),
)
DB_NAME = "Zカプセル日本語版（jawiki）"
DB_DOI = "10.5281/zenodo.24330325"
EXCERPT_CHARS = 800
CANDIDATE_MAX = 10

_z = None


def get_capsule():
    global _z
    if _z is None:
        sys.path.insert(0, ZDOT_DIR)
        from zdot import ZDot  # カプセルの読み取りコード（既存の正本）
        _z = ZDot(CAPSULE_PATH)
    return _z


def _variants(title):
    """タイトルの表記のゆれ（アンダースコア⇔空白）だけを候補にする。"""
    out = [title]
    if "_" in title:
        out.append(title.replace("_", " "))
    if " " in title:
        out.append(title.replace(" ", "_"))
    return out


def lookup(title):
    """タイトルで記事を引く。結果は dict（JSON化できる形）。"""
    q = (title or "").strip()
    base = {
        "service": "minerva-capsule-window",
        "stage": 1,
        "database": DB_NAME,
        "query": q,
    }
    if not q:
        base.update({"status": "not_found", "answer": "分からない",
                     "reason": "タイトルが指定されていません"})
        return base
    z = get_capsule()
    for cand in _variants(q):
        text = z.read_article(cand)
        if text is not None:
            base.update({
                "status": "found",
                "source": {
                    "database": DB_NAME,
                    "article_title": cand,
                    "doi": DB_DOI,
                },
                "article_chars": len(text),
                "excerpt": text[:EXCERPT_CHARS],
            })
            return base
    # 引けなかった：答えは作らない。題名の候補だけを「候補」と明示して添える。
    titles = z.titles_list()
    cands = [t for t in titles if q in t][:CANDIDATE_MAX]
    base.update({
        "status": "not_found",
        "answer": "分からない",
        "reason": "そのタイトルの記事はカプセルに引けませんでした",
        "title_candidates": cands,
        "title_candidates_note": "これは題名の候補の一覧であり、答えではありません",
    })
    return base


def status():
    z = get_capsule()
    return {
        "service": "minerva-capsule-window",
        "stage": 1,
        "ok": True,
        "mode": "read-only",
        "database": DB_NAME,
        "articles": z.count,
        "doi": DB_DOI,
        "how": "GET /lookup?title=<記事タイトル> 、または CLI でタイトルを指定",
        "rule": "引けた記事だけを根拠にし、引けなければ「分からない」と返します",
    }


def serve(port):
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from urllib.parse import urlparse, parse_qs

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            u = urlparse(self.path)
            if u.path == "/":
                body, code = status(), 200
            elif u.path == "/lookup":
                t = parse_qs(u.query).get("title", [""])[0]
                body, code = lookup(t), 200
            else:
                body, code = {"status": "not_found", "answer": "分からない",
                              "reason": "その道はありません"}, 404
            raw = json.dumps(body, ensure_ascii=False, indent=2).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *a):
            pass

    HTTPServer(("127.0.0.1", port), H).serve_forever()


def main():
    args = sys.argv[1:]
    if args and args[0] == "--serve":
        serve(int(args[1]) if len(args) > 1 else 8765)
        return
    if args and args[0] == "--status":
        print(json.dumps(status(), ensure_ascii=False, indent=2))
        return
    title = args[0] if args else ""
    print(json.dumps(lookup(title), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
