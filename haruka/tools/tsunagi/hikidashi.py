#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
引き出し係（hikidashi-tool）v0.1.0

AISの「しおりタイプ」のスタッフ全員が共通で担ってきた手順
「台帳・記録から、出典つきで記録を引き、材料シートにして渡す。
出典の無い事は推測で埋めない」を、そのまま部品にした道具です。

AIその物の知能は入っていません。入っているのは役割の手順です。
- 探す場所（台帳・文書）は config.json に登録しておく
- 記録は出典（ファイルの場所＋レコードの位置）と一緒にしか出さない
- 見つからなければ「見つかりませんでした」と正直に出す（作らない）
- 個人情報らしい内容（メールアドレス・電話番号）を含む記録は、
  顧客管理の鉄則に従い、内容を出さず「除外」として件数だけ数える

頭脳（何をどう判断するか）は外のモデルや人が担い、この道具は
「引く・出典を付ける・正直に数える」の手順だけを担います。

使い方:
  python3 hikidashi.py sources
  python3 hikidashi.py search --query 期限 申し送り
  python3 hikidashi.py search --query 品質 --source quality --mode or
  python3 hikidashi.py search --query 要約係 --json
"""

import argparse
import json
import os
import re
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
WORKSPACE = os.path.dirname(HERE)
VERSION = "0.1.0"

# 個人情報らしい内容の判定（顧客管理の鉄則：連絡先は扱わない）
GUARD_PATTERNS = [
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    re.compile(r"0\d{1,4}-\d{1,4}-\d{4}"),
    re.compile(r"0\d{9,10}"),
]

EXCERPT_LIMIT = 400


def load_config(path=None):
    path = path or os.path.join(HERE, "config.json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def resolve(rel):
    return os.path.join(WORKSPACE, rel)


def looks_personal(text):
    return any(p.search(text) for p in GUARD_PATTERNS)


def split_json_records(data):
    """JSONをレコードの並びにする。各レコードは (locator, title, text)。"""
    records = []

    def text_of(obj):
        return json.dumps(obj, ensure_ascii=False)

    def title_of(obj):
        if isinstance(obj, dict):
            for key in ("id", "name", "title", "item"):
                if obj.get(key):
                    return str(obj[key])
        return ""

    if isinstance(data, list):
        for i, item in enumerate(data):
            records.append((f"[{i}]", title_of(item), text_of(item)))
    elif isinstance(data, dict):
        for key, value in data.items():
            if isinstance(value, list):
                for i, item in enumerate(value):
                    records.append((f"{key}[{i}]", title_of(item), text_of(item)))
            else:
                records.append((key, str(key), text_of({key: value})))
    else:
        records.append(("(全体)", "", text_of(data)))
    return records


def split_md_records(text):
    """Markdownを見出し単位のセクションに分ける。(locator, title, text)。"""
    lines = text.splitlines()
    sections = []
    cur_title = "(冒頭)"
    cur_start = 1
    cur_lines = []
    for idx, line in enumerate(lines, start=1):
        if re.match(r"^#{1,6}\s", line) and cur_lines:
            sections.append((f"L{cur_start}-L{idx - 1}", cur_title,
                             "\n".join(cur_lines)))
            cur_title = line.lstrip("# ").strip()
            cur_start = idx
            cur_lines = [line]
        else:
            if re.match(r"^#{1,6}\s", line):
                cur_title = line.lstrip("# ").strip()
                cur_start = idx
            cur_lines.append(line)
    if cur_lines:
        sections.append((f"L{cur_start}-L{len(lines)}", cur_title,
                         "\n".join(cur_lines)))
    return sections


def split_text_records(text):
    lines = text.splitlines()
    return [(f"L{i}", "", line) for i, line in enumerate(lines, start=1) if line.strip()]


def load_source_records(source):
    """1つのソース定義から (表示用の出典パス, レコード並び) を返す。"""
    kind = source.get("kind", "json")
    rel = source["path"]
    abspath = resolve(rel)
    if kind == "dir-md":
        out = []
        if not os.path.isdir(abspath):
            raise FileNotFoundError(rel)
        for name in sorted(os.listdir(abspath)):
            if not name.endswith(".md"):
                continue
            sub = os.path.join(abspath, name)
            with open(sub, encoding="utf-8") as f:
                text = f.read()
            for locator, title, body in split_md_records(text):
                out.append((f"{rel}/{name}", locator, title, body))
        return out
    if not os.path.exists(abspath):
        raise FileNotFoundError(rel)
    with open(abspath, encoding="utf-8") as f:
        raw = f.read()
    if kind == "json":
        data = json.loads(raw)
        return [(rel, loc, title, body)
                for loc, title, body in split_json_records(data)]
    if kind == "md":
        return [(rel, loc, title, body)
                for loc, title, body in split_md_records(raw)]
    return [(rel, loc, title, body)
            for loc, title, body in split_text_records(raw)]


def excerpt_around(text, keywords, limit=EXCERPT_LIMIT):
    """最初のキーワードの周辺を抜き出す。無ければ先頭から。"""
    flat = re.sub(r"\s+", " ", text).strip()
    pos = -1
    for kw in keywords:
        p = flat.lower().find(kw.lower())
        if p >= 0 and (pos < 0 or p < pos):
            pos = p
    if pos < 0:
        return flat[:limit]
    start = max(0, pos - 80)
    end = min(len(flat), pos + limit - 80)
    piece = flat[start:end]
    if start > 0:
        piece = "…" + piece
    if end < len(flat):
        piece = piece + "…"
    return piece


def search(config, keywords, source_ids=None, mode="and", guard=True):
    """検索の本体。結果は dict で返す（材料シートの材料）。"""
    sources = config.get("sources", [])
    if source_ids:
        wanted = set(source_ids)
        sources = [s for s in sources if s.get("id") in wanted]
    hits = []
    excluded = 0
    searched = []
    errors = []
    per_keyword_found = {kw: 0 for kw in keywords}
    for source in sources:
        label = source.get("label", source.get("id", ""))
        try:
            records = load_source_records(source)
        except Exception as e:
            errors.append(f"{label}: {e}")
            continue
        searched.append(label)
        for path, locator, title, body in records:
            low = body.lower()
            matched = [kw for kw in keywords if kw.lower() in low]
            if mode == "and" and len(matched) < len(keywords):
                continue
            if mode == "or" and not matched:
                continue
            if guard and looks_personal(body):
                excluded += 1
                continue
            for kw in matched:
                per_keyword_found[kw] += 1
            hits.append({
                "source_label": label,
                "path": path,
                "locator": locator,
                "title": title,
                "matched": matched,
                "excerpt": excerpt_around(body, keywords),
            })
    missing_keywords = [kw for kw, n in per_keyword_found.items() if n == 0]
    return {
        "tool": "引き出し係",
        "version": VERSION,
        "query": keywords,
        "mode": mode,
        "searched_sources": searched,
        "errors": errors,
        "hit_count": len(hits),
        "excluded_count": excluded,
        "missing_keywords": missing_keywords,
        "hits": hits,
    }


def render_sheet(result):
    lines = []
    lines.append("# 材料シート（引き出し係）")
    lines.append("")
    lines.append(f"- 問い合わせ: {' '.join(result['query'])}"
                 f"（照合: {'全て含む' if result['mode'] == 'and' else 'いずれか含む'}）")
    lines.append(f"- 探した場所: {'、'.join(result['searched_sources']) or 'なし'}")
    lines.append(f"- 見つかった記録: {result['hit_count']}件")
    lines.append(f"- 除外した記録: {result['excluded_count']}件"
                 "（個人情報らしい内容を含むため、内容は出しません）")
    if result["errors"]:
        lines.append(f"- 読めなかった場所: {'、'.join(result['errors'])}")
    if result["missing_keywords"]:
        lines.append(f"- 見つからなかった言葉: {'、'.join(result['missing_keywords'])}")
    lines.append("")
    if result["hit_count"] == 0:
        lines.append("見つかりませんでした。出典の無い事は推測で埋めません。")
        lines.append("探す場所を変えるか、言葉を変えて、もう一度お試しください。")
    for i, hit in enumerate(result["hits"], start=1):
        lines.append(f"## 記録{i}: {hit['title'] or '（無題）'}")
        lines.append(f"- 出典: {hit['path']}（{hit['locator']}）／{hit['source_label']}")
        lines.append(f"- 当たった言葉: {'、'.join(hit['matched'])}")
        lines.append(f"- 抜粋: {hit['excerpt']}")
        lines.append("")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="引き出し係 v" + VERSION)
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("sources", help="登録されている探す場所の一覧")

    p_search = sub.add_parser("search", help="記録を出典つきで引く")
    p_search.add_argument("--query", nargs="+", required=True, help="探す言葉")
    p_search.add_argument("--source", nargs="*", default=None,
                          help="探す場所のid（省略時は全部）")
    p_search.add_argument("--mode", choices=["and", "or"], default="and")
    p_search.add_argument("--json", action="store_true", help="JSONで出す")
    p_search.add_argument("--out", default=None, help="材料シートの保存先")
    p_search.add_argument("--config", default=None, help="設定ファイルの場所")

    args = parser.parse_args(argv)
    config = load_config(getattr(args, "config", None))

    if args.cmd == "sources":
        for s in config.get("sources", []):
            exists = os.path.exists(resolve(s["path"]))
            print(f"{s.get('id')}: {s.get('label', '')} ― {s['path']}"
                  f"（{'あります' if exists else '見当たりません'}）")
        return 0

    if args.cmd == "search":
        result = search(config, args.query, source_ids=args.source,
                        mode=args.mode)
        if args.json:
            text = json.dumps(result, ensure_ascii=False, indent=2)
        else:
            text = render_sheet(result)
        print(text)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as f:
                f.write(text + "\n")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
