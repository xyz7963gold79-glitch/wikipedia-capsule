import os
import glob
import argparse

# 蔵ファイルのパス
KURA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kura', 'knowledge_anime.md')
PROMPTPACKS_DIR = "promptpacks"

def load_knowledge():
    """蔵ファイルから記事を読み込み、題名と本文のリストを返す"""
    if not os.path.exists(KURA_FILE):
        return []
    
    with open(KURA_FILE, "r", encoding="utf-8") as f:
        content = f.read()

    articles = []
    # 「===== 題名 =====」で分割
    parts = content.split("=====")
    
    # 最初の空部分を除き、題名と本文のペアを作る
    for i in range(1, len(parts), 2):
        if i + 1 < len(parts):
            title = parts[i].strip()
            body = parts[i+1].strip()
            articles.append({"title": title, "body": body})
            
    return articles

def search_articles(query_words, articles):
    """語ごとにスコアを計算し、上位3件を返す"""
    scored = []
    for art in articles:
        score = 0
        title = art["title"]
        body = art["body"]
        
        for word in query_words:
            if not word:
                continue
            # 本文の出現回数
            count = body.count(word)
            score += count
            # 題名に含まれれば +5点
            if word in title:
                score += 5
                
        if score > 0:
            scored.append((score, art))
            
    # スコアの降順でソート
    scored.sort(key=lambda x: x[0], reverse=True)
    
    # 上位3件を返す
    return [art for score, art in scored[:3]]

def cmd_search(args):
    """searchコマンドの処理"""
    articles = load_knowledge()
    results = search_articles(args.words, articles)
    
    if not results:
        print("該当する記事は見つかりませんでした。")
        return

    print(f"--- 検索結果上位 {len(results)} 件 ---")
    for i, art in enumerate(results, 1):
        print(f"\n[{i}] 題名: {art['title']}")
        # 本文の先頭300字を表示
        snippet = art["body"][:300]
        print(snippet + ("..." if len(art["body"]) > 300 else ""))

def cmd_scene(args):
    """sceneコマンドの処理"""
    scene_desc = " ".join(args.description)
    query_words = args.description
    
    articles = load_knowledge()
    results = search_articles(query_words, articles)
    
    # 保存先フォルダの作成
    os.makedirs(PROMPTPACKS_DIR, exist_ok=True)
    
    # ファイル名の作成（場面説明の最初の数文字を利用、記号除去）
    safe_name = "".join(c for c in scene_desc[:15] if c.isalnum() or c.isspace()).strip().replace(" ", "_")
    if not safe_name:
        safe_name = "scene"
    filename = os.path.join(PROMPTPACKS_DIR, f"{safe_name}.md")
    
    # 場面パックの構築
    pack_lines = []
    pack_lines.append(f"# 場面パック: {scene_desc}")
    pack_lines.append("")
    pack_lines.append("## 絵の注文（英語）")
    pack_lines.append("<!-- 蔵の内容から英語で記述 -->")
    pack_lines.append("")
    pack_lines.append("## 音楽の雰囲気")
    pack_lines.append("<!-- 蔵の内容から記述 -->")
    pack_lines.append("")
    pack_lines.append("## 関連する蔵の資料")
    
    for i, art in enumerate(results, 1):
        pack_lines.append(f"\n### 参考 {i}: {art['title']}")
        # 本文を各1200字まで
        body_trimmed = art["body"][:1200]
        pack_lines.append(body_trimmed + ("..." if len(art["body"]) > 1200 else ""))
        
    pack_content = "\n".join(pack_lines)
    
    # ファイル保存
    with open(filename, "w", encoding="utf-8") as f:
        f.write(pack_content)
        
    print(f"場面パックを作成しました: {filename}\n")
    print(pack_content)

def main():
    parser = argparse.ArgumentParser(description="アニメスタジオ蔵管理ツール")
    subparsers = parser.add_subparsers(dest="command", required=True)
    
    # search コマンド
    parser_search = subparsers.add_parser("search", help="蔵を検索する")
    parser_search.add_argument("words", nargs="+", help="検索する語")
    parser_search.set_defaults(func=cmd_search)
    
    # scene コマンド
    parser_scene = subparsers.add_parser("scene", help="場面パックを作成する")
    parser_scene.add_argument("description", nargs="+", help="場面の説明（語を並べる）")
    parser_scene.set_defaults(func=cmd_scene)
    
    args = parser.parse_args()
    args.func(args)

if __name__ == "__main__":
    main()