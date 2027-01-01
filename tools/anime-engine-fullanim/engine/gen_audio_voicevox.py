#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gen_audio_voicevox.py — VOICEVOX 音声生成（統合エンジン用・一般化版）

ルクス第4話の tools_gen_audio.py の方式を、作品非依存の形に一般化したもの。

使い方:
  python3 gen_audio_voicevox.py lines.json

lines.json の書式:
  {
    "project_dir": "作品フォルダ",
    "lines": [
      {"id": "scene1", "speaker": 16, "text": "セリフや narration",
       "out": "audio/scene1.wav"}
    ]
  }
  1場面に複数行ある場合は out を scene1_0.wav のように分け、呼び出し側で
  結合する（make_full の spec では場面ごとに1音声ファイルを指定する）。

決め:
  - 既に在る音声ファイルは飛ばす（再開対応）。
  - VOICEVOX（既定 http://127.0.0.1:50021、環境変数 VOICEVOX_URL で変更可）
    に繋がらない時は、その行を「声待ち（voice_pending）」として
    project_dir/voice_pending.json に記録し、終了コード4で終わる。
    無音を声のある事にはしない。
"""
import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request

VV = os.environ.get('VOICEVOX_URL', 'http://127.0.0.1:50021')


def synth(text, speaker, out_path):
    q = urllib.request.Request(
        VV + '/audio_query?' + urllib.parse.urlencode(
            {'text': text, 'speaker': speaker}),
        data=b'', method='POST')
    with urllib.request.urlopen(q, timeout=120) as r:
        query = json.load(r)
    req = urllib.request.Request(
        VV + '/synthesis?speaker=%d' % speaker,
        data=json.dumps(query).encode(),
        headers={'Content-Type': 'application/json'}, method='POST')
    with urllib.request.urlopen(req, timeout=300) as r:
        data = r.read()
    with open(out_path, 'wb') as f:
        f.write(data)


def duration(path):
    out = subprocess.run(
        ['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
         '-of', 'csv=p=0', path], capture_output=True, text=True)
    try:
        return float(out.stdout.strip())
    except Exception:
        return None


def main():
    plan = json.load(open(sys.argv[1]))
    project_dir = os.path.abspath(os.path.expanduser(plan['project_dir']))
    pending = []
    result = {}
    for ln in plan['lines']:
        out_path = os.path.join(project_dir, ln['out'])
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        if os.path.exists(out_path) and os.path.getsize(out_path) > 0:
            result[ln['id']] = duration(out_path)
            print(ln['id'], 'skip (exists)', flush=True)
            continue
        try:
            synth(ln['text'], int(ln['speaker']), out_path)
        except Exception as e:
            pending.append({'id': ln['id'], 'reason': str(e)[:200]})
            print(ln['id'], 'voice_pending:', str(e)[:120], flush=True)
            continue
        result[ln['id']] = duration(out_path)
        print(ln['id'], result[ln['id']], flush=True)
    with open(os.path.join(project_dir, 'audio', 'durations.json'), 'w') as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    if pending:
        with open(os.path.join(project_dir, 'voice_pending.json'), 'w') as f:
            json.dump(pending, f, ensure_ascii=False, indent=1)
        print('VOICE_PENDING:', ', '.join(p['id'] for p in pending))
        return 4
    print('ALL AUDIO DONE')
    return 0


if __name__ == '__main__':
    sys.exit(main())
