#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import sys
import os
import json
import re

def error_exit(msg):
    print(f"エラー: {msg}", file=sys.stderr)
    sys.exit(1)

def main():
    if len(sys.argv) != 4:
        error_exit(f"使い方が違います。正しくは: python3 {os.path.basename(sys.argv[0])} 声の登録.json 脚本.md 出力.md")

    koe_path = sys.argv[1]
    script_path = sys.argv[2]
    output_path = sys.argv[3]

    if not os.path.exists(koe_path) or not os.path.isfile(koe_path):
        error_exit(f"入力ファイルが見つかりません: {koe_path}")
    if not os.path.exists(script_path) or not os.path.isfile(script_path):
        error_exit(f"入力ファイルが見つかりません: {script_path}")

    try:
        with open(koe_path, 'r', encoding='utf-8') as f:
            koe_data = json.load(f)
    except json.JSONDecodeError as e:
        error_exit(f"JSONの形式が壊れています: {koe_path} ({e})")
    except OSError as e:
        error_exit(f"入力ファイルを読めません: {koe_path} ({e})")

    if not isinstance(koe_data, dict):
        error_exit(f"声の登録ファイルの形式が違います: {koe_path} は名前と声の辞書である必要があります")

    try:
        with open(script_path, 'r', encoding='utf-8') as f:
            script_lines = f.read().splitlines()
    except OSError as e:
        error_exit(f"入力ファイルを読めません: {script_path} ({e})")

    pattern_speaker = re.compile(r'^\s*([^「\s]+)\s*「')

    speaker_counts = {}
    speaker_order = []

    for line in script_lines:
        m = pattern_speaker.search(line)
        if m:
            name = m.group(1).strip()
            if name == "" or name.startswith("【"):
                continue
            if name not in speaker_counts:
                speaker_counts[name] = 0
                speaker_order.append(name)
            speaker_counts[name] += 1

    def is_empty_voice(v):
        if v is None:
            return True
        if isinstance(v, str) and v.strip() == "":
            return True
        return False

    main_list = []
    warning_list = []
    undetermined_list = []
    silent_list = []

    for name, voice in koe_data.items():
        if name in speaker_counts and not is_empty_voice(voice):
            main_list.append((name, voice, speaker_counts[name]))

    for name in speaker_order:
        if name not in koe_data:
            warning_list.append(name)
        else:
            voice = koe_data[name]
            if is_empty_voice(voice):
                undetermined_list.append(name)

    for name, voice in koe_data.items():
        if not is_empty_voice(voice) and name not in speaker_counts:
            silent_list.append((name, voice))

    base_name = os.path.basename(script_path)
    out = []
    out.append(f"# 声の割り当て表 — {base_name}")
    out.append("")
    out.append("## 話者と声")
    if main_list:
        for name, voice, cnt in main_list:
            out.append(f"- {name}：{voice}（{cnt}行セリフあり）")
    else:
        out.append("- （なし）")
    out.append("")
    out.append("## 警告（登録のない話者）")
    if warning_list:
        for name in warning_list:
            out.append(f"- {name}：登録がありません")
    else:
        out.append("- （なし）")
    out.append("")
    out.append("## 声はあるが、今回は話さない人物")
    if silent_list:
        for name, voice in silent_list:
            out.append(f"- {name}：{voice}")
    else:
        out.append("- （なし）")
    out.append("")
    out.append("## 声が未定の話者")
    if undetermined_list:
        for name in undetermined_list:
            out.append(f"- {name}：未定")
    else:
        out.append("- （なし）")
    out.append("")

    final_text = "\n".join(out)

    try:
        with open(output_path, 'w', encoding='utf-8') as wf:
            wf.write(final_text)
    except OSError as e:
        error_exit(f"出力ファイルに書き込めません: {output_path} ({e})")

if __name__ == "__main__":
    main()
