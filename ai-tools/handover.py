#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import sys
import json
import os

def error_exit(msg):
    print(f"エラー: {msg}", file=sys.stderr)
    sys.exit(1)

def main():
    if len(sys.argv) != 3:
        error_exit(f"使い方が違います。正しくは: python3 {os.path.basename(sys.argv[0])} 入力.json 出力.md")

    input_path = sys.argv[1]
    output_path = sys.argv[2]

    if not os.path.exists(input_path):
        error_exit(f"入力ファイルが見つかりません: {input_path}")

    try:
        with open(input_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        error_exit(f"JSONの形式が壊れています: {input_path} ({e})")
    except OSError as e:
        error_exit(f"入力ファイルを読めません: {input_path} ({e})")

    date = data.get('date', '')
    owner = data.get('owner', '')
    title = data.get('title', '')
    done = data.get('done', [])
    pending = data.get('pending', [])
    cautions = data.get('cautions', [])
    next_list = data.get('next', [])

    # リストでない場合は空リストとして扱う
    if not isinstance(done, list):
        done = []
    if not isinstance(pending, list):
        pending = []
    if not isinstance(cautions, list):
        cautions = []
    if not isinstance(next_list, list):
        next_list = []

    lines = []
    lines.append(f"# 引き継ぎ帳 — {title}")
    lines.append(f"- 日付：{date}")
    lines.append(f"- 担当：{owner}")
    lines.append("")
    lines.append("## 済んだ事")
    if len(done) == 0:
        lines.append("（なし）")
    else:
        for item in done:
            lines.append(f"- {item}")
    lines.append("")
    lines.append("## 途中な事")
    if len(pending) == 0:
        lines.append("（なし）")
    else:
        for item in pending:
            lines.append(f"- {item}")
    lines.append("")
    lines.append("## 注意")
    if len(cautions) == 0:
        lines.append("（なし）")
    else:
        for item in cautions:
            lines.append(f"- {item}")
    lines.append("")
    lines.append("## 次にやる事")
    if len(next_list) == 0:
        lines.append("（なし）")
    else:
        for item in next_list:
            lines.append(f"- {item}")
    lines.append("")

    content = "\n".join(lines)

    try:
        with open(output_path, 'w', encoding='utf-8') as out:
            out.write(content)
    except OSError as e:
        error_exit(f"出力ファイルに書き込めません: {output_path} ({e})")

if __name__ == "__main__":
    main()
