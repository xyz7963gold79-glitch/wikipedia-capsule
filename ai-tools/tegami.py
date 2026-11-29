#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import sys
import os
import json

def error_exit(msg):
    print(f"エラー: {msg}", file=sys.stderr)
    sys.exit(1)

def main():
    if len(sys.argv) != 3:
        error_exit(f"使い方が違います。正しくは: python3 {os.path.basename(sys.argv[0])} 入力.json 出力.md")

    input_path = sys.argv[1]
    output_path = sys.argv[2]

    if not os.path.exists(input_path) or not os.path.isfile(input_path):
        error_exit(f"入力ファイルが見つかりません: {input_path}")

    try:
        with open(input_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        error_exit(f"JSONの形式が壊れています: {input_path} ({e})")
    except OSError as e:
        error_exit(f"入力ファイルを読めません: {input_path} ({e})")

    required = ["date", "to", "from", "subject", "body"]
    missing = []
    for key in required:
        if key not in data or data[key] is None:
            missing.append(key)
        else:
            v = data[key]
            if isinstance(v, str) and v.strip() == "":
                missing.append(key)

    if missing:
        uniq = []
        for m in missing:
            if m not in uniq:
                uniq.append(m)
        error_exit(f"必要な項目が欠けています: {', '.join(uniq)}")

    date = data["date"]
    to = data["to"]
    from_ = data["from"]
    subject = data["subject"]
    body = data["body"]
    credit = data.get("credit")

    lines = []
    lines.append(f"# {subject}")
    lines.append(f"- 日付：{date}")
    lines.append("")
    lines.append(f"{to}へ")
    lines.append("")
    lines.append(body)
    lines.append("")
    lines.append(f"{from_}")
    if credit is not None and isinstance(credit, str) and credit.strip() != "":
        lines.append(credit)
    elif credit is not None and not isinstance(credit, str):
        lines.append(str(credit))
    lines.append("")

    final_text = "\n".join(lines)

    try:
        with open(output_path, 'w', encoding='utf-8') as out:
            out.write(final_text)
    except OSError as e:
        error_exit(f"出力ファイルに書き込めません: {output_path} ({e})")

if __name__ == "__main__":
    main()
