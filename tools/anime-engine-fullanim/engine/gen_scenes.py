#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gen_scenes.py — フルアニメ方式・場面動画生成ドライバ（統合エンジンの中核）

場面絵を media-generation（/opt/hatch/bin/media-generation、
--media-subagent-output-type video）で全画面アニメーション化し、
場面ごとの生成動画（約10秒）を作る。『光の巨人ルクス』第1〜3話と
第4話フルアニメ版で実証された方式を一般化したもの。

使い方:
  python3 gen_scenes.py plan.json [--max N] [--only scene1,scene2]

生成計画（plan.json）の書式:
  {
    "project_dir": "作品フォルダ（相対パスの基準）",
    "scenes": [
      {"id": "scene1",
       "image": "img/scene1.webp",          // 場面絵（必須）
       "refs": ["refs/lux.webp"],           // 基準絵（任意・姿の保持用）
       "prompt": "Animate only the first image ... Scene: ...",
       "out": "videos/scene1.mp4"}         // 保存先（必須）
    ]
  }

仕組みに入れた配慮（生成の1時間上限＝実測約11件への対処）:
  - 生成済み（保存先があり尺5秒以上）の場面は自動で飛ばす。
    中断しても再実行すれば続きから進む（再開対応）。
  - 1回の実行で実際に行う生成は --max 件まで（既定8件）。
    定時作業などと枠を分け合う前提の上限。
  - 上限到達（429 / limit を含む応答）を受けたら、その回の生成は
    即座に打ち切る（終了コード3）。再試行の繰り返しはしない。
  - 進捗は project_dir/generation.log に時刻つきで残す。
  - 場面ごとの作業フォルダ work/<id>/ に会話JSONと生成生データを残す。

終了コード: 0=全場面そろった / 1=上限以外の失敗あり / 3=上限到達で打ち切り
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

CLI = '/opt/hatch/bin/media-generation'
MIN_OK_DURATION = 5.0


def log(project_dir, msg):
    line = '%s %s' % (time.strftime('%Y-%m-%d %H:%M:%S'), msg)
    print(line, flush=True)
    with open(os.path.join(project_dir, 'generation.log'), 'a') as f:
        f.write(line + '\n')


def probe_duration(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries',
                        'format=duration', '-of', 'csv=p=0', path],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except Exception:
        return None


def is_rate_limited(text):
    t = text.lower()
    return ('429' in t or 'limit_exceeded' in t or 'hourly_limit' in t
            or 'rate_limit' in t or 'too many requests' in t)


def gen_scene(project_dir, sc):
    """1場面を生成する。戻り値: 'ok' / 'fail' / 'limited'"""
    out_path = os.path.join(project_dir, sc['out'])
    workdir = os.path.join(project_dir, 'work', sc['id'])
    os.makedirs(workdir, exist_ok=True)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    conv = [{'image': os.path.join(project_dir, sc['image'])}]
    for ref in sc.get('refs', []):
        conv.append({'image': os.path.join(project_dir, ref)})
    conv.append({'text': sc['prompt']})
    conv_json = json.dumps(conv, ensure_ascii=False)
    with open(os.path.join(workdir, 'conv.json'), 'w') as f:
        f.write(conv_json)
    r = subprocess.run(
        [CLI, '--media-subagent-output-type', 'video',
         '--orientation', 'landscape', '--timeout-secs', '900',
         '--output-dir', workdir, '--conversation-json', conv_json],
        capture_output=True, text=True, cwd=workdir)
    mp4s = [os.path.join(workdir, f) for f in os.listdir(workdir)
            if f.startswith('media-generation-') and f.endswith('.mp4')]
    if mp4s:
        src = max(mp4s, key=os.path.getmtime)
        shutil.copyfile(src, out_path)
        dur = probe_duration(out_path)
        log(project_dir, '%s OK (%.1fs)' % (sc['id'], dur or -1))
        return 'ok'
    tail = (r.stdout + r.stderr).strip()
    if is_rate_limited(tail):
        log(project_dir, '%s RATE LIMITED: %s'
            % (sc['id'], tail.splitlines()[-1][:200] if tail else ''))
        return 'limited'
    log(project_dir, '%s FAILED: %s'
        % (sc['id'], tail.splitlines()[-1][:200] if tail else 'no output'))
    return 'fail'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('plan')
    ap.add_argument('--max', type=int, default=8,
                    help='1回の実行で行う生成の上限（既定8）')
    ap.add_argument('--only', default='',
                    help='対象場面idのカンマ区切り（任意）')
    args = ap.parse_args()

    plan = json.load(open(args.plan))
    project_dir = os.path.abspath(os.path.expanduser(plan['project_dir']))
    only = set(s for s in args.only.split(',') if s)
    generated = 0
    failed = []
    for sc in plan['scenes']:
        if only and sc['id'] not in only:
            continue
        out_path = os.path.join(project_dir, sc['out'])
        if os.path.exists(out_path) \
                and (probe_duration(out_path) or 0) >= MIN_OK_DURATION:
            log(project_dir, '%s skip (exists)' % sc['id'])
            continue
        if generated >= args.max:
            log(project_dir, 'max generations per run reached (%d); '
                'remaining scenes left for next run' % args.max)
            break
        res = gen_scene(project_dir, sc)
        generated += 1
        if res == 'limited':
            log(project_dir, 'STOP: hourly generation limit reached; '
                'run aborted, resume later')
            return 3
        if res == 'fail':
            failed.append(sc['id'])
    if failed:
        log(project_dir, 'FAILED scenes: %s' % ', '.join(failed))
        return 1
    log(project_dir, 'DONE (generated %d this run)' % generated)
    return 0


if __name__ == '__main__':
    sys.exit(main())
