# -*- coding: utf-8 -*-
"""蔵の取り出し — 分野の題名リストから、ウィキペディア日本版カプセルの
本文（jawiki.body.xz＋索引）を取り出して、知識ファイルを作る共通道具。

使い方: python3 kura_extract.py domains/programming.txt
出力: kura/knowledge_<分野>.md（抜粋版・蔵） と kura/<分野>_full.md（全文）
題名リストは1行1題名。# で始まる行は注釈。
"""
import json, lzma, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
INDEX = "/home/hatch/workspace/z-wikipedia/ja-build/corpus_ja.index.jsonl"
BODY_XZ = "/home/hatch/workspace/z-wikipedia/world-build/langs/jawiki.body.xz"
TRIM = 3000

def main(spec_path):
    domain = os.path.splitext(os.path.basename(spec_path))[0]
    want = []
    with open(spec_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                want.append(line)
    targets = {}
    with open(INDEX, encoding="utf-8") as f:
        for line in f:
            e = json.loads(line)
            if e["t"] in want:
                targets[e["t"]] = (e["o"], e["l"])
    print("domain:", domain, "found:", len(targets), "/", len(want), flush=True)
    print("missing:", [w for w in want if w not in targets], flush=True)
    ordered = sorted(targets.items(), key=lambda kv: kv[1][0])
    texts, pos = {}, 0
    with lzma.open(BODY_XZ, "rb") as f:
        for title, (off, ln) in ordered:
            if off < pos:
                continue
            remaining = off - pos
            while remaining > 0:
                chunk = f.read(min(1 << 20, remaining))
                if not chunk: break
                pos += len(chunk); remaining -= len(chunk)
            data = b""
            while len(data) < ln:
                chunk = f.read(min(1 << 20, ln - len(data)))
                if not chunk: break
                data += chunk
            pos += len(data)
            texts[title] = data.decode("utf-8", errors="replace")
    os.makedirs(os.path.join(HERE, "kura"), exist_ok=True)
    with open(os.path.join(HERE, "kura", domain + "_full.md"), "w", encoding="utf-8") as f:
        f.write("# " + domain + " の知識 — ウィキペディア日本版より（全文）\n")
        for title in want:
            if title in texts:
                f.write("\n\n===== " + title + " =====\n\n" + texts[title])
    with open(os.path.join(HERE, "kura", "knowledge_" + domain + ".md"), "w", encoding="utf-8") as f:
        f.write("# " + domain + " の蔵 — ウィキペディア日本版より抜粋\n")
        for title in want:
            if title in texts:
                f.write("\n\n===== " + title + " =====\n\n" + texts[title][:TRIM])
    print("DONE", domain, len(texts), "articles", flush=True)

if __name__ == "__main__":
    main(sys.argv[1])
