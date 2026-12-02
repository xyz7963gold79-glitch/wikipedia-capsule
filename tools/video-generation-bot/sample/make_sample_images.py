#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
見本の絵（場面1〜3）を作る道具。動画生成ボットの見本材料用。
単色の背景に、場面の番号と短い言葉を大きく描いただけの、素朴な見本絵です。

  python3 make_sample_images.py
"""

import os

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "img")
FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"

W, H = 1080, 1920

SCENES = [
    ("scene1.png", (38, 84, 124), "場面 1", "動画生成ボット"),
    ("scene2.png", (46, 110, 74), "場面 2", "場面表から組み立て"),
    ("scene3.png", (124, 84, 38), "場面 3", "おわり"),
]


def font(size):
    return ImageFont.truetype(FONT, size)


def draw_center(d, y, text, fnt, fill=(255, 255, 255)):
    bbox = d.textbbox((0, 0), text, font=fnt)
    tw = bbox[2] - bbox[0]
    d.text(((W - tw) / 2, y), text, font=fnt, fill=fill)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    for name, color, big, small in SCENES:
        img = Image.new("RGB", (W, H), color)
        d = ImageDraw.Draw(img)
        # 丸い飾り（ロボットの顔のつもり）
        d.ellipse([340, 560, 740, 960], outline=(255, 255, 255), width=10)
        d.ellipse([440, 680, 520, 760], fill=(255, 255, 255))
        d.ellipse([560, 680, 640, 760], fill=(255, 255, 255))
        d.arc([440, 740, 640, 900], start=20, end=160, fill=(255, 255, 255), width=10)
        draw_center(d, 1060, big, font(120))
        draw_center(d, 1240, small, font(64))
        path = os.path.join(OUT_DIR, name)
        img.save(path)
        print("made", path)


if __name__ == "__main__":
    main()
