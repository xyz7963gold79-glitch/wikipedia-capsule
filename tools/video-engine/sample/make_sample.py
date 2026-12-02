#!/usr/bin/env python3
"""見本材料を作る：色の違うグラデーション画像3枚と、短い音声（サイン波）。

外部の素材を使わず、ffmpeg だけで生成する（商用楽曲は扱わない）。
"""
import os
import subprocess

BASE = os.path.dirname(os.path.abspath(__file__))


def run(cmd):
    subprocess.run(cmd, check=True)


def main():
    img_dir = os.path.join(BASE, "img")
    aud_dir = os.path.join(BASE, "audio")
    os.makedirs(img_dir, exist_ok=True)
    os.makedirs(aud_dir, exist_ok=True)
    scenes = [
        ("scene1.png", "0x3366cc", "0x99ccff", "SCENE 1"),
        ("scene2.png", "0xcc6633", "0xffcc99", "SCENE 2"),
        ("scene3.png", "0x339966", "0xccffcc", "SCENE 3"),
    ]
    for name, c0, c1, label in scenes:
        run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
             "-i", f"gradients=s=720x1280:c0={c0}:c1={c1}:duration=0.1",
             "-frames:v", "1",
             "-vf", f"drawtext=fontfile=/usr/share/fonts/opentype/noto/"
                    f"NotoSansCJK-Regular.ttc:text='{label}':fontsize=64"
                    f":fontcolor=white:x=(w-text_w)/2:y=(h-text_h)/2",
             os.path.join(img_dir, name)])
    for name, freq in [("voice1.wav", 440), ("voice2.wav", 550),
                       ("voice3.wav", 660), ("music.wav", 220)]:
        dur = "6" if name == "music.wav" else "1.2"
        vol = "0.25" if name == "music.wav" else "0.5"
        run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
             "-i", f"sine=frequency={freq}:duration={dur}",
             "-af", f"volume={vol}", "-ar", "48000",
             os.path.join(aud_dir, name)])
    print("sample materials built in", BASE)


if __name__ == "__main__":
    main()
