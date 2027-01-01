#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""longform_fullanim.py — 長尺対応フルアニメ制作エンジン（統合版）

2時間級の長尺作品を「章（chapter／ユニット）→場面（scene）」の2階層で
管理する上位オーケストレーター。旧 longform_engine.py v1.0.0 の管理層
（章単位の保存・状態記録・再開・結合・字幕組み立て・実測）の設計を継ぎ、
場面の描画方式だけをリグ方式からフルアニメ方式へ置き換えたもの。
リグ方式（full_anim.py）は一切呼ばない。

中核の流れ:
  1. gen    : 場面絵を gen_scenes.py で生成動画化する。
              生成済みは自動で飛ばし、上限（429）に当たったらその回の
              生成を打ち切る。状態は project_state.json に場面ごとに保存。
  2. build  : 生成がそろった章から、章スペックを組み立て make_full.py
              v2.3 で章動画を作り、音声（場面音声または章ミックス）を当て、
              章ごとに完成ファイルを保存する。済んだ章は使い回す。
  3. assemble: 章を結合し、字幕（SRT）を場面の開始時刻から組み立て、
              長さ・解像度・音量（LUFS）を実測して完成品にする。
  4. verify : verify_motion_full.py で画面全体の動きを場面ごとに測り、
              静止画的な場面が無い事を確かめる。

マニフェスト（manifest.json）の書式:
  {
    "title": "作品名",
    "output": "final.mp4",               // プロジェクトフォルダ相対
    "refs": ["refs/a.webp", ...],        // 基準絵（全場面共通・任意）
    "prompt_base": "Animate only the first image ... ",  // 共通指示文
    "chapters": [
      {"id": "ch00", "title": "第1章",
       "audio_mix": "work/ch00/mix_norm.wav",   // 章音声（任意）
       "scenes": [
         {"id": "scene1", "name": "場面名", "duration": 19,
          "image": "img/scene1.webp",
          "prompt": "Scene: ...",              // 場面の内容（prompt_baseに連結）
          "audio": "audio/scene1.wav",          // 場面音声（任意）
          "sub_ja": "字幕の日本語文", "sub_en": "English line",
          "telops": []}                         // make_full形式（任意）
       ]}
    ]
  }

使い方:
  python3 longform_fullanim.py plan     manifest.json --project DIR
  python3 longform_fullanim.py gen      manifest.json --project DIR [--max 8]
  python3 longform_fullanim.py build    manifest.json --project DIR
  python3 longform_fullanim.py assemble manifest.json --project DIR
  python3 longform_fullanim.py status   --project DIR
  python3 longform_fullanim.py verify   manifest.json --project DIR

保存先と復旧の段取り:
  成果物と状態は全てプロジェクトフォルダ内に置く（生成動画 videos/、
  章完成品 chapters/、状態 project_state.json、ログ build.log）。
  どの段階で落ちても、同じコマンドの再実行で済んだ所から再開する。
"""
import argparse
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MAKE_FULL = os.path.join(HERE, 'make_full.py')
GEN_SCENES = os.path.join(HERE, 'gen_scenes.py')
VERIFY = os.path.join(HERE, 'verify_motion_full.py')
STATE_NAME = 'project_state.json'


def now_str():
    return time.strftime('%Y-%m-%dT%H:%M:%S%z')


def load_manifest(path):
    with open(path) as f:
        return json.load(f)


def state_path(project):
    return os.path.join(project, STATE_NAME)


def load_state(project):
    p = state_path(project)
    if os.path.exists(p):
        with open(p) as f:
            return json.load(f)
    return {'scenes': {}, 'chapters': {}, 'updated': None}


def save_state(project, state):
    state['updated'] = now_str()
    with open(state_path(project), 'w') as f:
        json.dump(state, f, ensure_ascii=False, indent=1)


def log(project, msg):
    line = '%s %s' % (time.strftime('%Y-%m-%d %H:%M:%S'), msg)
    print(line, flush=True)
    with open(os.path.join(project, 'build.log'), 'a') as f:
        f.write(line + '\n')


def all_scenes(manifest):
    for ch in manifest['chapters']:
        for sc in ch['scenes']:
            yield ch, sc


def scene_video_rel(ch, sc):
    return os.path.join('videos', ch['id'], sc['id'] + '.mp4')


def probe_duration(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries',
                        'format=duration', '-of', 'csv=p=0', path],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except Exception:
        return None


def cmd_plan(manifest, project):
    total = 0.0
    nsc = 0
    for ch in manifest['chapters']:
        d = sum(float(sc['duration']) for sc in ch['scenes'])
        total += d
        nsc += len(ch['scenes'])
        print('%s %-24s %3d場面 %7.1f秒'
              % (ch['id'], ch.get('title', ''), len(ch['scenes']), d))
    print('合計: %d章 %d場面 %.1f秒（%.2f時間）'
          % (len(manifest['chapters']), nsc, total, total / 3600.0))
    return 0


def cmd_gen(manifest, project, max_gen):
    plan = {'project_dir': project, 'scenes': []}
    for ch, sc in all_scenes(manifest):
        plan['scenes'].append({
            'id': '%s_%s' % (ch['id'], sc['id']),
            'image': sc['image'],
            'refs': manifest.get('refs', []),
            'prompt': manifest.get('prompt_base', '') + sc.get('prompt', ''),
            'out': scene_video_rel(ch, sc),
        })
    plan_path = os.path.join(project, 'gen_plan.json')
    with open(plan_path, 'w') as f:
        json.dump(plan, f, ensure_ascii=False, indent=1)
    r = subprocess.run(['python3', GEN_SCENES, plan_path,
                        '--max', str(max_gen)])
    state = load_state(project)
    for ch, sc in all_scenes(manifest):
        vp = os.path.join(project, scene_video_rel(ch, sc))
        key = '%s/%s' % (ch['id'], sc['id'])
        if os.path.exists(vp) and (probe_duration(vp) or 0) >= 5.0:
            state['scenes'][key] = 'generated'
        else:
            state['scenes'].setdefault(key, 'pending')
    save_state(project, state)
    done = sum(1 for v in state['scenes'].values() if v == 'generated')
    log(project, 'gen: %d/%d 場面の生成動画がそろっています'
        % (done, len(state['scenes'])))
    return r.returncode


def build_chapter(manifest, project, ch, state):
    scenes = []
    for sc in ch['scenes']:
        entry = {'name': sc.get('name', sc['id']),
                 'duration': float(sc['duration']),
                 'video': scene_video_rel(ch, sc)}
        if sc.get('audio'):
            entry['audio'] = sc['audio']
        if sc.get('telops'):
            entry['telops'] = sc['telops']
        scenes.append(entry)
    spec = {'title': '%s %s' % (manifest['title'], ch.get('title', '')),
            'output': 'work/%s_video.mp4' % ch['id'],
            'fade_in': 0.7, 'fade_out': 1.4, 'scenes': scenes}
    spec_path = os.path.join(project, '%s_spec.json' % ch['id'])
    with open(spec_path, 'w') as f:
        json.dump(spec, f, ensure_ascii=False, indent=1)
    subprocess.run(['python3', MAKE_FULL, spec_path], check=True,
                   cwd=project)
    video = os.path.join(project, 'work', '%s_video.mp4' % ch['id'])
    out = os.path.join(project, 'chapters', '%s.mp4' % ch['id'])
    os.makedirs(os.path.dirname(out), exist_ok=True)
    if ch.get('audio_mix'):
        mix = os.path.join(project, ch['audio_mix'])
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', video,
                        '-i', mix, '-map', '0:v', '-map', '1:a',
                        '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k',
                        '-shortest', out], check=True)
    else:
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', video,
                        '-c', 'copy', out], check=True)
    state['chapters'][ch['id']] = {
        'status': 'built', 'duration': probe_duration(out),
        'built_at': now_str()}
    save_state(project, state)
    log(project, '%s built -> %s' % (ch['id'], out))
    return out


def cmd_build(manifest, project):
    state = load_state(project)
    for ch in manifest['chapters']:
        if state['chapters'].get(ch['id'], {}).get('status') == 'built' \
                and os.path.exists(os.path.join(
                        project, 'chapters', '%s.mp4' % ch['id'])):
            log(project, '%s skip (built)' % ch['id'])
            continue
        missing = [sc['id'] for sc in ch['scenes']
                   if not os.path.exists(
                       os.path.join(project, scene_video_rel(ch, sc)))]
        if missing:
            log(project, '%s は生成動画が不足（%s）ため飛ばします'
                % (ch['id'], ', '.join(missing)))
            continue
        build_chapter(manifest, project, ch, state)
    return 0


def fmt_srt_time(sec):
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return '%02d:%02d:%02d,%03d' % (h, m, s, ms)


def build_srt(manifest, project, lang):
    lines = []
    t = 0.0
    idx = 1
    for ch in manifest['chapters']:
        for sc in ch['scenes']:
            d = float(sc['duration'])
            text = sc.get('sub_' + lang)
            if text:
                lines.append('%d\n%s --> %s\n%s\n'
                             % (idx, fmt_srt_time(t), fmt_srt_time(t + d),
                                text))
                idx += 1
            t += d
    out = os.path.join(project, 'final.%s.srt' % lang)
    with open(out, 'w') as f:
        f.write('\n'.join(lines))
    return out


def cmd_assemble(manifest, project):
    state = load_state(project)
    ch_files = []
    for ch in manifest['chapters']:
        p = os.path.join(project, 'chapters', '%s.mp4' % ch['id'])
        if not os.path.exists(p):
            log(project, '章ファイルが不足: %s' % p)
            return 1
        ch_files.append(p)
    list_path = os.path.join(project, 'concat_list.txt')
    with open(list_path, 'w') as f:
        for p in ch_files:
            f.write("file '%s'\n" % p)
    final = os.path.join(project, manifest['output'])
    tmp = os.path.join(project, 'work', 'concat_raw.mp4')
    os.makedirs(os.path.dirname(tmp), exist_ok=True)
    # 章は同一条件で作られている前提で copy 連結を試し、駄目なら再エンコード
    r = subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'concat',
                        '-safe', '0', '-i', list_path, '-c', 'copy', tmp])
    if r.returncode != 0 or not os.path.exists(tmp):
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'concat',
                        '-safe', '0', '-i', list_path,
                        '-c:v', 'libx264', '-c:a', 'aac', tmp], check=True)
    # 音量を -14 LUFS に正規化する（第4話フルアニメ版の実測 -14.2 LUFS に
    # 合わせた納品基準。音声が無い作品では映像だけ通す）
    has_audio = subprocess.run(
        ['ffprobe', '-v', 'error', '-select_streams', 'a',
         '-show_entries', 'stream=index', '-of', 'csv=p=0', tmp],
        capture_output=True, text=True).stdout.strip()
    if has_audio:
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', tmp,
                        '-c:v', 'copy',
                        '-af', 'loudnorm=I=-14:TP=-1.5:LRA=11',
                        '-c:a', 'aac', '-b:a', '192k', final], check=True)
    else:
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', tmp,
                        '-c', 'copy', final], check=True)
    for lang in ('ja', 'en'):
        build_srt(manifest, project, lang)
    dur = probe_duration(final)
    loud = subprocess.run(
        ['ffmpeg', '-i', final, '-af', 'loudnorm=print_format=json',
         '-f', 'null', '-'], capture_output=True, text=True)
    lufs = None
    try:
        i = loud.stderr.rindex('{')
        j = loud.stderr.index('}', i) + 1
        lufs = float(json.loads(loud.stderr[i:j])['input_i'])
    except Exception:
        pass
    state['final'] = {'output': manifest['output'], 'duration': dur,
                      'lufs': lufs, 'assembled_at': now_str()}
    save_state(project, state)
    log(project, 'assemble done -> %s (%.1fs, LUFS=%s)' % (final, dur, lufs))
    return 0


def cmd_verify(manifest, project):
    final = os.path.join(project, manifest['output'])
    if not os.path.exists(final):
        print('完成品がありません: %s' % final)
        return 1
    # 全章を通した場面表を作り、verify_motion_full.py で場面ごとに測る
    scenes = []
    for ch in manifest['chapters']:
        for sc in ch['scenes']:
            scenes.append({'name': '%s/%s' % (ch['id'], sc.get('name',
                                                                sc['id'])),
                           'duration': float(sc['duration'])})
    spec = {'scenes': scenes}
    spec_path = os.path.join(project, 'verify_spec.json')
    with open(spec_path, 'w') as f:
        json.dump(spec, f, ensure_ascii=False, indent=1)
    out_json = os.path.join(project, 'verify_motion.json')
    r = subprocess.run(['python3', VERIFY, final, '--spec', spec_path,
                        '--json', out_json])
    return r.returncode


def cmd_status(manifest, project):
    state = load_state(project)
    gen = sum(1 for v in state.get('scenes', {}).values()
              if v == 'generated')
    print('生成動画: %d/%d 場面' % (gen, len(state.get('scenes', {}))))
    for cid, c in state.get('chapters', {}).items():
        print('章 %s: %s' % (cid, c))
    if state.get('final'):
        print('完成品: %s' % state['final'])
    print('最終更新: %s' % state.get('updated'))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['plan', 'gen', 'build', 'assemble',
                                    'verify', 'status'])
    ap.add_argument('manifest', nargs='?')
    ap.add_argument('--project', required=True)
    ap.add_argument('--max', type=int, default=8)
    args = ap.parse_args()
    project = os.path.abspath(os.path.expanduser(args.project))
    os.makedirs(project, exist_ok=True)
    if args.cmd == 'status':
        return cmd_status(None, project)
    manifest = load_manifest(args.manifest)
    if args.cmd == 'plan':
        return cmd_plan(manifest, project)
    if args.cmd == 'gen':
        return cmd_gen(manifest, project, args.max)
    if args.cmd == 'build':
        return cmd_build(manifest, project)
    if args.cmd == 'assemble':
        return cmd_assemble(manifest, project)
    if args.cmd == 'verify':
        return cmd_verify(manifest, project)
    return 2


if __name__ == '__main__':
    sys.exit(main())
