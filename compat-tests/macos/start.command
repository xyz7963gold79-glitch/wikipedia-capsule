#!/bin/sh
# Software PC launcher for Mac (start.command)
# Double-click this file in Finder to run ai-pc/start.py.
cd "$(dirname "$0")" || exit 1
if command -v python3 >/dev/null 2>&1; then
  python3 "ai-pc/start.py"
else
  echo "Python3 が見つかりませんでした。"
  echo "手順書の「1. Pythonを入れる」を見て、Pythonを入れてください。"
fi
echo ""
echo "=== 終わりました。Enterキーを押すと、この画面は閉じます。 ==="
read _
