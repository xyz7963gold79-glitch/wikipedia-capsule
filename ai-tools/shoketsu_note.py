#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import sys
import os
import datetime

def error_exit(msg):
    print(f"エラー: {msg}", file=sys.stderr)
    sys.exit(1)

def main():
    if len(sys.argv) != 3:
        error_exit(f"使い方が違います。正しくは: python3 {os.path.basename(sys.argv[0])} メモのフォルダ 出力.md")

    folder_path = sys.argv[1]
    output_path = sys.argv[2]

    if not os.path.exists(folder_path) or not os.path.isdir(folder_path):
        error_exit(f"フォルダが見つかりません: {folder_path}")

    try:
        all_entries = os.listdir(folder_path)
    except OSError as e:
        error_exit(f"フォルダを読めません: {folder_path} ({e})")

    target_files = []
    for name in all_entries:
        full = os.path.join(folder_path, name)
        if not os.path.isfile(full):
            continue
        lower = name.lower()
        if lower.endswith(".md") or lower.endswith(".txt"):
            target_files.append(name)

    target_files.sort()

    if len(target_files) == 0:
        error_exit(f"メモが1件もありません: {folder_path}")

    contents = {}
    empty_files = []
    total_chars = 0

    for fname in target_files:
        fpath = os.path.join(folder_path, fname)
        try:
            with open(fpath, 'r', encoding='utf-8') as f:
                text = f.read()
        except UnicodeDecodeError:
            try:
                with open(fpath, 'r', encoding='utf-8', errors='replace') as f:
                    text = f.read()
            except OSError as e:
                error_exit(f"ファイルを読めません: {fpath} ({e})")
        except OSError as e:
            error_exit(f"ファイルを読めません: {fpath} ({e})")

        contents[fname] = text
        total_chars += len(text)
        if text.strip() == "":
            empty_files.append(fname)

    today = datetime.date.today().isoformat()

    out = []
    out.append("# 焼結ノート")
    out.append(f"- 作った日：{today}")
    out.append(f"- 元のメモ：{len(target_files)}件")
    out.append("")
    out.append("## 目次")
    for fn in target_files:
        out.append(f"- {fn}")
    out.append("")

    for fn in target_files:
        if fn in empty_files:
            continue
        out.append("---")
        out.append(f"## {fn}")
        out.append(contents[fn].rstrip("\n"))
        out.append("")

    out.append("---")
    out.append("## 統計")
    out.append(f"- ファイル数：{len(target_files)}")
    out.append(f"- 合計文字数：{total_chars}")
    if len(empty_files) == 0:
        out.append("- 空だったファイル：なし")
    else:
        out.append(f"- 空だったファイル：{', '.join(empty_files)}")
    out.append("")

    final_text = "\n".join(out)

    try:
        with open(output_path, 'w', encoding='utf-8') as wf:
            wf.write(final_text)
    except OSError as e:
        error_exit(f"出力ファイルに書き込めません: {output_path} ({e})")

if __name__ == "__main__":
    main()
