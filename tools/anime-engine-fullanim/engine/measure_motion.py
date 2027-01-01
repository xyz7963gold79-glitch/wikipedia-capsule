#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""動きの実測：2つの clip のフレーム間差分を比べる。

使い方: python3 measure_motion.py <clipA> <clipB> [x0 y0 x1 y1]
- 0.5秒おきに、時刻 t と t+0.5 のフレーム差分（グレースケール平均絶対差）を
  測り、中央値と最大値を出す。領域は正規化座標（省略時は全画面）。
- カメラ移動の影響を避けるため、人物の写る領域を指定して使うのが本筋。
"""
import sys

import cv2
import numpy as np


def frames_at(path, times):
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    out = {}
    for t in times:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(t * fps))
        ok, fr = cap.read()
        if ok:
            out[t] = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
    cap.release()
    return out


def measure(path, region=None, step=0.5):
    cap = cv2.VideoCapture(path)
    dur = cap.get(cv2.CAP_PROP_FRAME_COUNT) / (cap.get(cv2.CAP_PROP_FPS) or 30.0)
    cap.release()
    times = [round(i * step, 3) for i in range(int((dur - step) / step))]
    fr = frames_at(path, times + [round(t + step, 3) for t in times])
    diffs = []
    for t in times:
        a, b = fr.get(t), fr.get(round(t + step, 3))
        if a is None or b is None:
            continue
        if region:
            h, w = a.shape
            x0, y0, x1, y1 = region
            a = a[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]
            b = b[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]
        diffs.append(float(np.mean(cv2.absdiff(a, b))))
    if not diffs:
        return None
    return {'median': round(float(np.median(diffs)), 3),
            'mean': round(float(np.mean(diffs)), 3),
            'max': round(float(np.max(diffs)), 3),
            'samples': len(diffs)}


if __name__ == '__main__':
    region = None
    if len(sys.argv) > 3:
        region = [float(v) for v in sys.argv[3:7]]
    for label, path in (('A', sys.argv[1]), ('B', sys.argv[2])):
        print(label, path)
        print('  ', measure(path, region))
