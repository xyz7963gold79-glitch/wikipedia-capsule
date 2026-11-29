# -*- coding: utf-8 -*-
"""音楽ソフト 第1版 — 蔵（ウィキペディア日本版の音楽知識）を使って、
場面の注文から作曲の仕様書（MusicGen用プロンプト＋コード進行案）を作る道具。

使い方:
  python3 music_studio.py search 和音 コード進行
  python3 music_studio.py spec "星の港の別れ" --mood gentle --seconds 30
仕様書は specs/ に JSON で保存され、Kaggle の musicgen_job.py へ渡せる。
"""
import argparse, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
KURA = os.path.join(HERE, "knowledge_music.md")
SPECS = os.path.join(HERE, "specs")

def load_sections():
    with open(KURA, encoding="utf-8") as f:
        text = f.read()
    parts = re.split(r"\n===== (.+?) =====\n", text)
    sections = []
    for i in range(1, len(parts), 2):
        sections.append((parts[i], parts[i + 1]))
    return sections

def search(query_words, top=3):
    sections = load_sections()
    scored = []
    for title, body in sections:
        score = 0
        for w in query_words:
            score += body.count(w) * 1 + (5 if w in title else 0)
        if score:
            scored.append((score, title, body))
    scored.sort(reverse=True)
    return scored[:top]

# コード進行の型（蔵の「和音」「サビ」「Aメロ」等の知識に基づく定番）
PROGRESSIONS = {
    "gentle":  ("C - G - Am - F", "穏やかで温かい。王道進行。"),
    "sad":     ("Am - F - C - G", "切ない。マイナー始まり。"),
    "heroic":  ("C - F - G - C", "明るく力強い。特撮の主題歌向き。"),
    "cheerful":("C - Am - F - G", "軽やかで楽しい。旅の歌向き。"),
    "dreamy":  ("Cmaj7 - Am7 - Fmaj7 - G", "夢のよう。子守歌向き。"),
}
MOOD_PROMPT = {
    "gentle":  "gentle emotional piano and strings, anime background music, warm and hopeful",
    "sad":     "sad emotional piano and violin, anime background music, farewell scene, tender",
    "heroic":  "heroic but kind orchestral theme, brass and strings, tokusatsu hero, emotional",
    "cheerful":"cheerful orchestral anime background music, playful and bright, journey",
    "dreamy":  "dreamy music box and soft piano lullaby, sleepy and warm, anime ending",
}

def make_spec(scene, mood, seconds):
    if mood not in PROGRESSIONS:
        mood = "gentle"
    chords, note = PROGRESSIONS[mood]
    hits = search([scene, mood], top=2)
    spec = {
        "scene": scene,
        "mood": mood,
        "seconds": seconds,
        "musicgen_prompt": MOOD_PROMPT[mood] + ", scene: " + scene,
        "chord_progression": chords,
        "progression_note": note,
        "knowledge_refs": [t for _, t, _ in hits],
    }
    os.makedirs(SPECS, exist_ok=True)
    fname = os.path.join(SPECS, re.sub(r"[^\w\-]+", "_", scene)[:40] + ".json")
    with open(fname, "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)
    return spec, fname

def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search"); s.add_argument("words", nargs="+")
    p = sub.add_parser("spec"); p.add_argument("scene")
    p.add_argument("--mood", default="gentle"); p.add_argument("--seconds", type=int, default=30)
    a = ap.parse_args()
    if a.cmd == "search":
        for score, title, body in search(a.words):
            print("■", title, "(score", str(score) + ")")
            print(body[:300].replace("\n", " ") + "...\n")
    else:
        spec, fname = make_spec(a.scene, a.mood, a.seconds)
        print(json.dumps(spec, ensure_ascii=False, indent=2))
        print("saved:", fname)

if __name__ == "__main__":
    main()
