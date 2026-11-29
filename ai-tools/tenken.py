#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import sys
import os
import json
import re
import datetime

def error_exit(msg):
    print(f"エラー: {msg}", file=sys.stderr)
    sys.exit(1)

def main():
    if len(sys.argv) != 4:
        error_exit(f"使い方が違います。正しくは: python3 {os.path.basename(sys.argv[0])} 脚本.md 決まり.json 出力レポート.md")

    script_path = sys.argv[1]
    rules_path = sys.argv[2]
    output_path = sys.argv[3]

    if not os.path.exists(script_path) or not os.path.isfile(script_path):
        error_exit(f"入力ファイルが見つかりません: {script_path}")

    if not os.path.exists(rules_path) or not os.path.isfile(rules_path):
        error_exit(f"入力ファイルが見つかりません: {rules_path}")

    try:
        with open(script_path, 'r', encoding='utf-8') as f:
            script_text = f.read()
            script_lines = script_text.splitlines()
    except OSError as e:
        error_exit(f"入力ファイルを読めません: {script_path} ({e})")

    try:
        with open(rules_path, 'r', encoding='utf-8') as f:
            rules = json.load(f)
    except json.JSONDecodeError as e:
        error_exit(f"JSONの形式が壊れています: {rules_path} ({e})")
    except OSError as e:
        error_exit(f"入力ファイルを読めません: {rules_path} ({e})")

    required_words = []
    if isinstance(rules, dict):
        rw = rules.get("required_words", [])
        if isinstance(rw, list):
            required_words = rw

    # 1. 固有名詞チェック
    missing_words = []
    for w in required_words:
        if w and w not in script_text:
            missing_words.append(w)

    # 2. 外国語の混入チェック（半角英字8文字以上連続）
    pattern_foreign = re.compile(r'[A-Za-z]{8,}')
    foreign_lines = []
    for idx, line in enumerate(script_lines, start=1):
        if pattern_foreign.search(line):
            foreign_lines.append(idx)

    # 3. 場面の数と 4. 空の場面
    # 場面表より後ろは数えない（Claudeの組み入れ修正）
    scan_lines = script_lines
    for i, line in enumerate(script_lines):
        if "場面表" in line:
            scan_lines = script_lines[:i]
            break
    pattern_scene = re.compile(r'^場面\s*(\d+)')
    scene_positions = []  # list of (line_index, scene_num)
    for idx, line in enumerate(scan_lines):
        m = pattern_scene.search(line.strip())
        if m:
            try:
                num = int(m.group(1))
                scene_positions.append((idx, num))
            except ValueError:
                continue

    scene_count = len(scene_positions)

    empty_scenes = []
    for i, (pos, num) in enumerate(scene_positions):
        if i + 1 < len(scene_positions):
            next_pos = scene_positions[i + 1][0]
            between = scan_lines[pos + 1: next_pos]
        else:
            between = scan_lines[pos + 1:]
        has_content = False
        for l in between:
            if l.strip() != "":
                has_content = True
                break
        if not has_content:
            empty_scenes.append(num)

    # 出力作成
    today = datetime.date.today().isoformat()
    base_name = os.path.basename(script_path)

    out = []
    out.append(f"# 点検レポート — {base_name}")
    out.append(f"- 点検した日：{today}")
    out.append("")
    out.append("## 1. 固有名詞")
    if missing_words:
        out.append(f"- 結果：不合格（無い言葉：{'、'.join(missing_words)}）")
    else:
        out.append("- 結果：合格")
    out.append("")
    out.append("## 2. 外国語の混入")
    if foreign_lines:
        out.append(f"- 結果：不合格（{'、'.join(f'{n}行目' for n in foreign_lines)}）")
    else:
        out.append("- 結果：合格")
    out.append("")
    out.append("## 3. 場面の数")
    out.append(f"- {scene_count}場面")
    out.append("")
    out.append("## 4. 空の場面")
    if empty_scenes:
        out.append(f"- 結果：不合格（{'、'.join(f'場面{n}' for n in empty_scenes)}）")
    else:
        out.append("- 結果：合格")
    out.append("")
    out.append("## 総合")
    if missing_words or foreign_lines or empty_scenes:
        out.append("- 不合格あり")
    else:
        out.append("- 合格")
    out.append("")

    final_text = "\n".join(out)

    try:
        with open(output_path, 'w', encoding='utf-8') as wf:
            wf.write(final_text)
    except OSError as e:
        error_exit(f"出力ファイルに書き込めません: {output_path} ({e})")

if __name__ == "__main__":
    main()
