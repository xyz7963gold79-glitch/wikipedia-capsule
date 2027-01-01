# fit_durations.py - 各場面の秒数を音声の実長に合わせる
import sys
import os
import json
import math
import shutil
import subprocess

def check_ffprobe():
    # ffprobe があるか確認
    if shutil.which("ffprobe") is None:
        print("ffprobe が見つかりません。ffmpeg をインストールしてください。")
        sys.exit(1)

def get_audio_duration(path):
    # ffprobe で長さを取得
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        path
    ]
    result = subprocess.run(cmd, text=True, capture_output=True)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip())
    return float(result.stdout.strip())

def ceil_half(x):
    # 0.5秒単位で切り上げ
    return math.ceil(x * 2.0) / 2.0

def main():
    if len(sys.argv) < 2:
        print("使い方: python3 fit_durations.py 仕様書.json")
        sys.exit(1)

    spec_path = os.path.abspath(sys.argv[1])
    spec_dir = os.path.dirname(spec_path)

    check_ffprobe()

    with open(spec_path, "r", encoding="utf-8") as f:
        spec = json.load(f)

    # 控えを作成
    bak_path = spec_path + ".bak"
    with open(bak_path, "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)

    total_old = 0.0
    total_new = 0.0

    for scene in spec.get("scenes", []):
        name = scene.get("name", "")
        old = float(scene.get("duration", 0))
        total_old += old

        audio_rel = scene.get("audio", "")
        if not audio_rel:
            print(f"[警告] {name}: audio なし、変更せず ({old}s)")
            total_new += old
            continue

        audio_path = audio_rel if os.path.isabs(audio_rel) else os.path.join(spec_dir, audio_rel)
        if not os.path.exists(audio_path):
            print(f"[警告] {name}: 音声なし {audio_rel}、変更せず ({old}s)")
            total_new += old
            continue

        try:
            audio_len = get_audio_duration(audio_path)
        except Exception as e:
            print(f"[警告] {name}: 計測失敗 {e}、変更せず ({old}s)")
            total_new += old
            continue

        # 新 duration = 音声+0.3 を0.5切り上げ、最小4秒
        new = ceil_half(audio_len + 0.3)
        if new < 4.0:
            new = 4.0

        scene["duration"] = new
        total_new += new
        print(f"{name}: {old} -> {new} (音声 {audio_len:.3f}s)")

    # 上書き保存
    with open(spec_path, "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)

    print(f"\n合計: {total_old} -> {total_new} (差 {total_new - total_old:+.1f}s)")
    print(f"控え: {bak_path}")

if __name__ == "__main__":
    main()
