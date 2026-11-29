import argparse
import os
import re
import sys
import textwrap

# 蔵ファイルを読み込む
KURA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kura', 'knowledge_programming.md')
PROMPTPACK_DIR = 'promptpacks'

def load_articles():
    """kura ファイルを記事ごとに分割してリストで返す"""
    if not os.path.isfile(KURA_PATH):
        print(f"蔵ファイル {KURA_PATH} が見つかりません。")
        sys.exit(1)
    with open(KURA_PATH, encoding='utf-8') as f:
        content = f.read()
    # 区切りは '===== 題名 =====' の行
    parts = re.split(r'^===== .*? =====\s*$', content, flags=re.MULTILINE)
    titles = re.findall(r'^===== (.*?) =====', content, flags=re.MULTILINE)
    articles = []
    for title, body in zip(titles, parts):
        body = body.strip()
        articles.append({'title': title.strip(), 'body': body})
    return articles

def score_article(article, words):
    """記事に対するスコアを計算する。"""
    score = 0
    title = article['title']
    body = article['body']
    for w in words:
        # 本文中の出現回数
        count = body.count(w)
        score += count
        # タイトルに含まれていれば5点
        if w in title:
            score += 5
    return score

def get_top_articles(articles, words, limit=3, max_chars=None):
    """スコア上位 limit 件を返す。body は max_chars 文字に切る。"""
    scored = [(score_article(a, words), a) for a in articles]
    scored.sort(key=lambda x: x[0], reverse=True)
    top = scored[:limit]
    result = []
    for score, art in top:
        body = art['body']
        if max_chars is not None and len(body) > max_chars:
            body = body[:max_chars]
        result.append({'title': art['title'], 'body': body, 'score': score})
    return result

def search_command(words):
    articles = load_articles()
    top = get_top_articles(articles, words, limit=3, max_chars=300)
    for i, art in enumerate(top, 1):
        print(f"{i}. {art['title']}")
        print(art['body'])
        print('-' * 40)

def slugify(text):
    """簡易スラッグ生成"""
    text = re.sub(r'\s+', '_', text)
    text = re.sub(r'[^\w\-_.]', '', text)
    return text[:50]

def plan_command(description):
    words = description.split()
    articles = load_articles()
    top = get_top_articles(articles, words, limit=3, max_chars=1200)
    # マークダウン本文を作る
    parts = [f"## 仕事の説明\n\n{description}\n"]
    for art in top:
        parts.append(f"### {art['title']}\n\n{art['body']}\n")
    markdown = '\n'.join(parts)
    # ファイル保存
    if not os.path.isdir(PROMPTPACK_DIR):
        os.makedirs(PROMPTPACK_DIR, exist_ok=True)
    filename = f"{slugify(description)}.md"
    filepath = os.path.join(PROMPTPACK_DIR, filename)
    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(markdown)
    # 画面に表示
    print(markdown)

def main():
    parser = argparse.ArgumentParser(description="蔵ファイル検索・プロンプト作成ツール")
    subparsers = parser.add_subparsers(dest='cmd', required=True)

    # search サブコマンド
    sp = subparsers.add_parser('search', help='語で検索')
    sp.add_argument('words', nargs='+', help='検索語（複数可）')

    # plan サブコマンド
    pp = subparsers.add_parser('plan', help='仕事説明からプロンプトパック作成')
    pp.add_argument('description', help='仕事の説明文')

    args = parser.parse_args()
    if args.cmd == 'search':
        search_command(args.words)
    elif args.cmd == 'plan':
        plan_command(args.description)

if __name__ == '__main__':
    main()