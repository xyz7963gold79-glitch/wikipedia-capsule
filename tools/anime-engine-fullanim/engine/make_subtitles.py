# make_subtitles.py
import sys, os, json

GAP = 0.1

def format_time(sec):
    ms_total = int(round(sec * 1000))
    if ms_total < 0:
        ms_total = 0
    h = ms_total // 3600000
    m = (ms_total % 3600000) // 60000
    s = (ms_total % 60000) // 1000
    ms = ms_total % 1000
    return f"{h:02}:{m:02}:{s:02},{ms:03}"

def parse_line(line):
    line = line.strip()
    if not line:
        return None
    if ": " in line:
        idx = line.find(": ")
        sp = line[:idx].strip()
        tx = line[idx+2:].strip()
    elif ":" in line:
        idx = line.find(":")
        sp = line[:idx].strip()
        tx = line[idx+1:].strip()
    else:
        sp = ""
        tx = line
    return sp, tx

def load_dialogues(txt_path):
    dialogues = []
    with open(txt_path, encoding="utf-8") as f:
        for raw in f:
            p = parse_line(raw)
            if p:
                dialogues.append(p)
    return dialogues

def main():
    if len(sys.argv) < 3:
        print("使い方: python3 make_subtitles.py 仕様書.json 出力.srt [--speaker]")
        sys.exit(1)
    spec_path = sys.argv[1]
    out_path = sys.argv[2]
    with_speaker = "--speaker" in sys.argv[3:]

    with open(spec_path, encoding="utf-8") as jf:
        spec = json.load(jf)

    scenes = spec.get("scenes", [])
    base_dir = os.path.dirname(os.path.abspath(spec_path))

    total_duration = sum(float(sc.get("duration", 0)) for sc in scenes)

    entries = []  # (start_sec, end_sec, speaker, text)
    cur_time = 0.0

    for sc in scenes:
        dur = float(sc.get("duration", 0))
        audio = sc.get("audio", "")
        # audio -> .txt
        root, _ = os.path.splitext(audio)
        txt_rel = root + ".txt"
        if os.path.isabs(txt_rel):
            txt_path = txt_rel
        else:
            txt_path = os.path.join(base_dir, txt_rel) if base_dir else txt_rel
            # 仕様書がカレントの相対パスの場合も探す
            if not os.path.exists(txt_path):
                alt = os.path.join(os.path.dirname(spec_path), txt_rel) if os.path.dirname(spec_path) else txt_rel
                if os.path.exists(alt):
                    txt_path = alt

        if not os.path.exists(txt_path):
            print(f"警告: {txt_path} が見つかりません、飛ばします")
            cur_time += dur
            continue

        dialogues = load_dialogues(txt_path)
        n = len(dialogues)
        if n == 0:
            cur_time += dur
            continue

        char_counts = [len(t) for _, t in dialogues]
        total_chars = sum(char_counts)

        eff_gap = GAP if n > 1 and dur > GAP * (n - 1) else (0.0 if n > 1 else 0.0)
        if n > 1 and dur <= GAP * (n - 1):
            eff_gap = 0.0
        available = dur - eff_gap * (n - 1)
        if available < 0:
            available = dur
            eff_gap = 0.0

        if total_chars == 0:
            ratios = [1.0 / n] * n
        else:
            ratios = [c / total_chars for c in char_counts]

        durs = [available * r for r in ratios]

        # 浮動誤差で最後がずれないよう調整
        t = cur_time
        for i in range(n):
            sp, tx = dialogues[i]
            st = t
            # 最後の行は場面終了に合わせる
            if i == n - 1:
                en = cur_time + dur
            else:
                en = st + durs[i]
            entries.append((st, en, sp, tx))
            t = en + eff_gap

        cur_time += dur

    # SRT書き出し
    with open(out_path, "w", encoding="utf-8") as out:
        for idx, (st, en, sp, tx) in enumerate(entries, start=1):
            if with_speaker and sp:
                body = f"{sp}: {tx}"
            else:
                body = tx
            out.write(f"{idx}\n")
            out.write(f"{format_time(st)} --> {format_time(en)}\n")
            out.write(f"{body}\n\n")

    last_end = entries[-1][1] if entries else 0.0
    diff = last_end - total_duration
    print(f"字幕総数: {len(entries)}")
    print(f"最後の終了: {format_time(last_end)} / 合計duration: {total_duration:.3f}s 差: {diff:.3f}s")

if __name__ == "__main__":
    main()
