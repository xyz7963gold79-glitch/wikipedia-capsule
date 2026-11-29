#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import sys
import os
import json
import datetime

def error_exit(msg):
    print(f"エラー: {msg}", file=sys.stderr)
    sys.exit(1)

def print_usage():
    error_exit(
        "使い方が違います。正しくは:\n"
        "  追加: python3 kioku_tana.py add 棚.json 題名 タグ1,タグ2 本文\n"
        "  検索: python3 kioku_tana.py search 棚.json キーワード\n"
        "  一覧: python3 kioku_tana.py list 棚.json"
    )

def load_shelf(path):
    if not os.path.exists(path) or not os.path.isfile(path):
        error_exit(f"棚ファイルが見つかりません: {path}")
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        error_exit(f"JSONの形式が壊れています: {path} ({e})")
    except OSError as e:
        error_exit(f"棚ファイルを読めません: {path} ({e})")
    if not isinstance(data, list):
        error_exit(f"棚ファイルの形式が違います: {path} はリストである必要があります")
    return data

def load_shelf_for_add(path):
    if not os.path.exists(path):
        return []
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        error_exit(f"JSONの形式が壊れています: {path} ({e})")
    except OSError as e:
        error_exit(f"棚ファイルを読めません: {path} ({e})")
    if not isinstance(data, list):
        error_exit(f"棚ファイルの形式が違います: {path} はリストである必要があります")
    return data

def parse_tags(tag_str):
    if not tag_str:
        return []
    parts = tag_str.split(',')
    tags = []
    for p in parts:
        t = p.strip()
        if t != "":
            tags.append(t)
    return tags

def format_items_markdown(items):
    sorted_items = sorted(items, key=lambda x: x.get("date", ""), reverse=True)
    for it in sorted_items:
        date = it.get("date", "")
        title = it.get("title", "")
        tags = it.get("tags", [])
        body = it.get("body", "")
        tags_str = ", ".join(tags) if isinstance(tags, list) else str(tags)
        if tags_str:
            print(f"- {date}: {title} [{tags_str}]")
        else:
            print(f"- {date}: {title}")
        if body:
            for line in body.splitlines():
                print(f"  {line}")
        else:
            print(f"  ")

def main():
    if len(sys.argv) < 3:
        print_usage()

    command = sys.argv[1]

    if command == "add":
        if len(sys.argv) < 6:
            print_usage()
        shelf_path = sys.argv[2]
        title = sys.argv[3]
        tags_str = sys.argv[4]
        body = " ".join(sys.argv[5:]) if len(sys.argv) > 6 else sys.argv[5]

        tags = parse_tags(tags_str)
        shelf = load_shelf_for_add(shelf_path)

        today = datetime.date.today().isoformat()
        new_item = {
            "date": today,
            "title": title,
            "tags": tags,
            "body": body
        }
        shelf.append(new_item)

        try:
            with open(shelf_path, 'w', encoding='utf-8') as f:
                json.dump(shelf, f, ensure_ascii=False, indent=2)
        except OSError as e:
            error_exit(f"棚ファイルに書き込めません: {shelf_path} ({e})")

        print(f"追加しました：{title}")

    elif command == "search":
        if len(sys.argv) != 4:
            print_usage()
        shelf_path = sys.argv[2]
        keyword = sys.argv[3]

        shelf = load_shelf(shelf_path)

        matched = []
        for it in shelf:
            title = it.get("title", "")
            tags = it.get("tags", [])
            body = it.get("body", "")
            tags_text = " ".join(tags) if isinstance(tags, list) else str(tags)
            combined = f"{title} {tags_text} {body}"
            if keyword in combined:
                matched.append(it)

        if not matched:
            print("見つかりませんでした")
        else:
            format_items_markdown(matched)

    elif command == "list":
        if len(sys.argv) != 3:
            print_usage()
        shelf_path = sys.argv[2]

        shelf = load_shelf(shelf_path)

        if len(shelf) == 0:
            print("棚は空です")
        else:
            format_items_markdown(shelf)

    else:
        print_usage()

if __name__ == "__main__":
    main()
