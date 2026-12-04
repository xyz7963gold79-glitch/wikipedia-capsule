#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_assets.py — MSIX パッケージ用のアセット（アイコン）を作る。

表計算のマス目を描いた絵を、必要な大きさで書き出します。
文字は描かないので、どの環境でも同じ絵になります。

使い方: python3 make_assets.py <出力フォルダ>
"""

import os
import sys

from PIL import Image, ImageDraw

BLUE = (68, 114, 196, 255)      # 本体の見出し色 #4472C4 と同じ
DARK_BLUE = (47, 84, 150, 255)
WHITE = (255, 255, 255, 255)
LIGHT = (217, 226, 243, 255)
GREEN = (112, 173, 71, 255)


def draw_icon(width, height):
    img = Image.new("RGBA", (width, height), BLUE)
    d = ImageDraw.Draw(img)
    # マス目（表）の絵: 外枠と、見出し行と、縦横の線
    mx = max(2, width // 9)
    my = max(2, height // 9)
    x0, y0 = mx, my
    x1, y1 = width - mx, height - my
    header_h = (y1 - y0) // 4
    d.rectangle([x0, y0, x1, y0 + header_h], fill=DARK_BLUE)
    cols = 3
    # 横線
    inner_h = y1 - (y0 + header_h)
    for i in range(1, 3):
        y = y0 + header_h + inner_h * i // 3
        d.line([x0, y, x1, y], fill=LIGHT, width=max(1, width // 90))
    # 縦線
    for j in range(1, cols):
        x = x0 + (x1 - x0) * j // cols
        d.line([x, y0, x, y1], fill=LIGHT, width=max(1, width // 90))
    # 外枠
    d.rectangle([x0, y0, x1, y1], outline=WHITE, width=max(2, width // 45))
    # 合計マスの印（右下に緑の丸）
    r = max(3, width // 12)
    cx, cy = x1 - r - max(1, width // 60), y1 - r - max(1, height // 60)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=GREEN, outline=WHITE,
              width=max(1, width // 90))
    return img


ASSETS = [
    ("Square44x44Logo.png", 44, 44),
    ("Square150x150Logo.png", 150, 150),
    ("StoreLogo.png", 50, 50),
    ("Wide310x150Logo.png", 310, 150),
]


def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else "Assets"
    os.makedirs(out_dir, exist_ok=True)
    for name, w, h in ASSETS:
        img = draw_icon(w, h)
        img.save(os.path.join(out_dir, name))
        print("wrote", os.path.join(out_dir, name))
    return 0


if __name__ == "__main__":
    sys.exit(main())
