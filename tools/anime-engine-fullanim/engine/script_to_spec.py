# script_to_spec.py
import sys, os, re, json, math

def parse_title(line):
    t = line.lstrip("# 　\t").strip()
    t = t.replace("脚本（場面割り）", "").strip()
    return t

def extract_name(content):
    idx = content.find("。")
    if idx != -1:
        name = content[:idx+1]
    else:
        name = content
    # 括弧書きを除く
    name = re.sub(r'（[^）]*）|\([^)]*\)', '', name).strip()
    # 集成時の調整（Muse）: 末尾の「。」は場面名に含めない
    name = name.rstrip('。').strip()
    return name

def extract_dialogues(content):
    # 話者：セリフ を抜く（話者に。を含めないことで説明文を除外）
    pat = re.compile(r'([^：／。\n（）\(\)]+(?:（[^）]*）|\([^)]*\))?)\s*：\s*([^／\n]+)')
    res = []
    for m in pat.finditer(content):
        raw_spk = m.group(1).strip()
        speech = m.group(2).strip()
        if not raw_spk or not speech:
            continue
        clean_spk = re.sub(r'（[^）]*）|\([^)]*\)', '', raw_spk).strip()
        # 集成時の調整（Muse）: セリフ末尾の（…）は演出メモとして除く
        speech = re.sub(r'（[^）]*）\s*$', '', speech).strip()
        res.append((raw_spk, clean_spk, speech))
    return res

def estimate_duration(char_cnt):
    d = int(math.floor(char_cnt / 5.5 + 0.5)) + 2
    return d if d >= 8 else 8

def main():
    if len(sys.argv) < 3:
        print("使い方: python3 script_to_spec.py 脚本.md 出力フォルダ")
        sys.exit(1)
    in_path = sys.argv[1]
    out_dir = sys.argv[2]
    audio_dir = os.path.join(out_dir, "audio")
    os.makedirs(audio_dir, exist_ok=True)

    with open(in_path, encoding="utf-8") as f:
        lines = f.readlines()
    if not lines:
        print("入力が空です")
        sys.exit(1)

    title = parse_title(lines[0].strip())
    scenes = []
    scene_pat = re.compile(r'^\s*(\d+)\.\s*(.+)$')

    for line in lines[1:]:
        s = line.strip()
        if not s:
            continue
        if "全文（TTS用）" in s or s.startswith("全文"):
            continue
        m = scene_pat.match(s)
        if not m:
            continue
        num = int(m.group(1))
        content = m.group(2).strip()

        name = extract_name(content)
        dialogues = extract_dialogues(content)
        char_cnt = sum(len(sp) for _, _, sp in dialogues)
        dur = estimate_duration(char_cnt)

        scenes.append({
            "num": num,
            "raw": content,
            "name": name,
            "dialogues": dialogues,
            "char_cnt": char_cnt,
            "duration": dur
        })

    scenes.sort(key=lambda x: x["num"])

    # JSON出力
    spec = {
        "title": title,
        "output": "episode.mp4",
        "fade_in": 0.7,
        "fade_out": 1.4,
        "scenes": []
    }
    for sc in scenes:
        spec["scenes"].append({
            "name": sc["name"],
            "duration": sc["duration"],
            "audio": f"audio/scene{sc['num']}.mp3",
            "video": ""
        })

    json_path = os.path.join(out_dir, "spec_draft.json")
    with open(json_path, "w", encoding="utf-8") as jf:
        json.dump(spec, jf, ensure_ascii=False, indent=2)
        jf.write("\n")

    # sceneN.txt 出力
    for sc in scenes:
        txt_path = os.path.join(audio_dir, f"scene{sc['num']}.txt")
        with open(txt_path, "w", encoding="utf-8") as out:
            for _, clean_spk, speech in sc["dialogues"]:
                out.write(f"{clean_spk}: {speech}\n")

    # 報告
    total_dur = 0
    for sc in scenes:
        total_dur += sc["duration"]
        print(f"{sc['num']}. {sc['name']} 文字数:{sc['char_cnt']} duration:{sc['duration']}s")
    print(f"合計: {len(scenes)}場面, {total_dur}秒")

if __name__ == "__main__":
    main()
