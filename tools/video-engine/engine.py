#!/usr/bin/env python3
"""動画生成エンジンのコマンドライン入口。

使い方:
    python3 engine.py 場面表.json 出力.mp4

場面表は動画生成ボットの scenes.json と同じ形式:
    {
      "size": "vertical" | "horizontal",
      "music": {"file": "music/bgm.mp3", "volume": 0.05},
      "scenes": [
        {"image": "img/scene1.png", "duration": 3.5,
         "motion": "zoom_in", "telop": "字幕の文",
         "audio": "audio/voice1.wav",        （任意：場面の音声ファイル）
         "transition": "fade", "transition_duration": 0.5}
      ]
    }
パスの基準は場面表ファイルのあるフォルダ。
実行すると、実測（長さ・寸法・音量）を JSON で表示する。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from video_engine import build_video, scenes_from_dict


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    scene_file, output = argv[1], argv[2]
    base_dir = os.path.dirname(os.path.abspath(scene_file))
    with open(scene_file, encoding="utf-8") as f:
        data = json.load(f)
    scenes, size, music = scenes_from_dict(data, base_dir)
    info = build_video(scenes, output, size=size, music=music)
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
