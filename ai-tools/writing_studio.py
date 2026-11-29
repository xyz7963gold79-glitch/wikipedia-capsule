#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse
import os
import re


def load_kura_articles(filepath):
    """蔵ファイルを読み込み、記事のリスト（タイトル、本文）を返す。"""
    with open(filepath, 'r', encoding='utf-8') as f:
        content = f.read()
    articles = []
    current_title = None
    current_body = []
    sep_pattern = re.compile(r"^===== .+ =====$")
    for line in content.split('\n'):
        stripped = line.strip()
        if sep_pattern.match(stripped):
            if current_title is not None:
                articles.append((current_title, '\n'.join(current_body)))
            title = re.match(r"^===== (.+) =====$", stripped).group(1)
            current_title = title
            current_body = []
        else:
            if current_title is not None:
                current_body.append(line)
    if current_title is not None:
        articles.append((current_title, '\n'.join(current_body)))
    return articles


def calculate_scores(articles, keywords):
    """キーワードに基づいて記事にスコアを付け、上位3件を返す。"""
    results = []
    for title, body in articles:
        score = 0
        body_lower = body.lower()
        title_lower = title.lower()
        for kw in keywords:
            kw_lower = kw.lower()
            count = body_lower.count(kw_lower)
            score += count
            if kw_lower in title_lower:
                score += 5
        results.append((score, title, body))
    results.sort(key=lambda x: x[0], reverse=True)
    return results[:3]


def cmd_search(keywords, articles):
    """コマンド「search」を実行する。"""
    top = calculate_scores(articles, keywords)
    for score, title, body in top:
        preview = body[:300] if len(body) > 300 else body
        print(f"タイトル: {title}")
        print(f"本文冒頭300文字: {preview}")
        print("---")


def cmd_outline(theme_words, articles):
    """コマンド「outline」を実行し、骨組みパックを作成・表示する。"""
    top = calculate_scores(articles, theme_words)
    trimmed_bodies = []
    for score, title, body in top:
        trimmed = body[:1200] if len(body) > 1200 else body
        trimmed_bodies.append(trimmed)

    ketsu_text = "三つの記事を組み合わせた骨組みです。"

    md_content = f"# {' '.join(theme_words)}\n\n"
    md_content += f"## 起\n{trimmed_bodies[0]}\n\n"
    md_content += f"## 承\n{trimmed_bodies[1]}\n\n"
    md_content += f"## 転\n{trimmed_bodies[2]}\n\n"
    md_content += f"## 結\n{ketsu_text}\n"

    script_dir = os.path.dirname(os.path.abspath(__file__))
    output_dir = os.path.join(script_dir, 'promptpacks')
    os.makedirs(output_dir, exist_ok=True)

    safe_theme = re.sub(r'[^\w\s-]', '', ' '.join(theme_words)).strip().replace(' ', '_')
    output_path = os.path.join(output_dir, f'{safe_theme}.md')
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write(md_content)

    print(md_content)


def main():
    parser = argparse.ArgumentParser(description='蔵庫検索・骨組み作成ツール')
    subparsers = parser.add_subparsers(dest='command', help='コマンド')

    search_cmd = subparsers.add_parser('search', help='蔵から上位3件を検索')
    search_cmd.add_argument('keywords', nargs='+', help='検索する語')

    outline_cmd = subparsers.add_parser('outline', help='骨組みパックを作成')
    outline_cmd.add_argument('theme', nargs='+', help='テーマとなる語を並べる')

    args = parser.parse_args()

    script_dir = os.path.dirname(os.path.abspath(__file__))
    kura_path = os.path.join(script_dir, 'kura', 'knowledge_writing.md')
    articles = load_kura_articles(kura_path)

    if args.command == 'search':
        cmd_search(args.keywords, articles)
    elif args.command == 'outline':
        cmd_outline(args.theme, articles)


if __name__ == '__main__':
    main()