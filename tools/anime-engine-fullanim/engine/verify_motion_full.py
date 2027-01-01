#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_motion_full.py — フルアニメ方式の動き検証（画面全体の実測）

完成品または場面動画について、0.5秒おきのフレーム間差分を画面全体で測る。
リグ方式の点検で起きた失敗（小さな部品の枠内だけを見て「動いている」と
判定した）の再発を防ぐため、判定は画面全体の数値だけで行う。

測る物:
  - 全画面差分: グレースケールのフレーム間平均絶対差（中央値と平均）
  - 変化画素率: 絶対差が閾値（既定10）以上の画素の割合（中央値）
  - 動きのあるマス: 画面を4x6=24マスに分け、マス内平均差分が2.0を超えた
    マスの数（平均）

基準（2027-01-02の実物調査・同一方法の実測）:
  - ルクス第1話 25.03 / 54.6% / 23.8マス、第2話 27.71 / 57.9% / 23.9、
    第3話 22.66 / 53.5% / 23.9（いずれもフルアニメ方式）
  - リグ方式の第4話は 6.26 / 14.7% / 18.6マス、場面内実測では
    差分3.5前後・変化画素率7%台まで落ちる
  判定の目安: 場面ごとに 全画面差分（中央値）>= 10 かつ 変化画素率 >= 25%
  を満たさない場面は「静止画的」として作り直し対象にする。

使い方:
  python3 verify_motion_full.py 動画.mp4 [--spec spec.json] [--json out.json]
  --spec を付けると場面表の秒数で場面ごとに切り分けて測る。
  場面の切り替わり・フェードの影響を避けるため、各場面の先頭と末尾の
  0.75秒は測定から除く。
"""
import argparse
import json
import sys

import cv2
import numpy as np

STEP = 0.5
CHANGED_THRESH = 10
CELL_THRESH = 2.0
SCENE_DIFF_MIN = 10.0
SCENE_RATIO_MIN = 0.25
EDGE_TRIM = 0.75


def load_gray_frames(path, t0, t1):
    """t0〜t1 を STEP 間隔で抜く。ランダムシークは遅いので先頭から
    順次デコードし、目的時刻のフレームだけ保持する。"""
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    targets = []
    t = t0
    while t <= t1:
        targets.append(round(t, 3))
        t += STEP
    wanted = {int(round(tt * fps)): tt for tt in targets}
    frames = {}
    idx = 0
    last = max(wanted) if wanted else -1
    while idx <= last:
        ok, fr = cap.read()
        if not ok:
            break
        if idx in wanted:
            frames[wanted[idx]] = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
        idx += 1
    cap.release()
    return frames


def measure_range(path, t0, t1):
    frames = load_gray_frames(path, t0, t1)
    keys = sorted(frames)
    diffs, ratios, cells = [], [], []
    for a, b in zip(keys, keys[1:]):
        if round(b - a, 3) > STEP + 0.01:
            continue
        fa, fb = frames[a], frames[b]
        if fa.shape != fb.shape:
            fb = cv2.resize(fb, (fa.shape[1], fa.shape[0]))
        d = cv2.absdiff(fa, fb)
        diffs.append(float(np.mean(d)))
        ratios.append(float(np.mean(d >= CHANGED_THRESH)))
        h, w = d.shape
        active = 0
        for gy in range(4):
            for gx in range(6):
                cell = d[gy * h // 4:(gy + 1) * h // 4,
                         gx * w // 6:(gx + 1) * w // 6]
                if float(np.mean(cell)) > CELL_THRESH:
                    active += 1
        cells.append(active)
    if not diffs:
        return None
    return {
        'diff_median': round(float(np.median(diffs)), 2),
        'diff_mean': round(float(np.mean(diffs)), 2),
        'changed_ratio_median': round(float(np.median(ratios)), 3),
        'active_cells_mean': round(float(np.mean(cells)), 1),
        'samples': len(diffs),
    }


def probe_duration(path):
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    n = cap.get(cv2.CAP_PROP_FRAME_COUNT)
    cap.release()
    return n / fps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('video')
    ap.add_argument('--spec', default='')
    ap.add_argument('--json', default='')
    args = ap.parse_args()

    dur = probe_duration(args.video)
    result = {'video': args.video, 'duration': round(dur, 2)}
    whole = measure_range(args.video, EDGE_TRIM, dur - EDGE_TRIM)
    result['whole'] = whole
    print('全体: %s' % whole)
    still = []
    if args.spec:
        spec = json.load(open(args.spec))
        scenes = []
        t = 0.0
        for sc in spec['scenes']:
            d = float(sc['duration'])
            m = measure_range(args.video, t + EDGE_TRIM, t + d - EDGE_TRIM)
            ok = bool(m and m['diff_median'] >= SCENE_DIFF_MIN
                      and m['changed_ratio_median'] >= SCENE_RATIO_MIN)
            scenes.append({'name': sc.get('name', ''), 'start': round(t, 1),
                           'duration': d, 'motion': m, 'ok': ok})
            if not ok:
                still.append(sc.get('name', ''))
            print('場面 %-20s %s -> %s'
                  % (sc.get('name', '')[:20], m, 'OK' if ok else '静止画的'))
            t += d
        result['scenes'] = scenes
    result['still_scenes'] = still
    result['judge'] = '合格' if not still else '不合格（静止画的な場面あり）'
    print('判定: %s' % result['judge'])
    if args.json:
        with open(args.json, 'w') as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
    return 0 if not still else 1


if __name__ == '__main__':
    sys.exit(main())
