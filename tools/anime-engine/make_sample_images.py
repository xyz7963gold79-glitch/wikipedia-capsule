#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
見本の絵（プレースホルダ）を作る補助道具です。

アニメ制作エンジン本体は絵を作りません。ここで作るのは、
動作を試すための「見本の材料」の絵（色のグラデーション＋場面番号の文字）
だけです。本番の絵は、作る方が用意してください。

使い方：
  python3 make_sample_images.py [出力フォルダ] [場面数]
"""

import os
import subprocess
import sys

COLORS = ["0x2b4a7a", "0x7a4a2b", "0x2b7a4f", "0x5a2b7a", "0x7a2b3f"]


def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "sample", "img")
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    os.makedirs(out_dir, exist_ok=True)
    font = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
    for i in range(1, count + 1):
        out = os.path.join(out_dir, "scene%d.png" % i)
        color = COLORS[(i - 1) % len(COLORS)]
        vf = ("gradients=s=1920x1080:c0=%s:c1=0x101418:x0=0:y0=0:x1=1920:y1=1080,"
              "drawtext=fontfile=%s:text='見本の絵 場面%d':fontsize=72:"
              "fontcolor=white:x=(w-text_w)/2:y=(h-text_h)/2" % (color, font, i))
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                        "-i", vf, "-frames:v", "1", out], check=True)
        print("作りました：%s" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
