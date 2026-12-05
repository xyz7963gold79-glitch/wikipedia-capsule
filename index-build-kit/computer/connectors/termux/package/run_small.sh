#!/data/data/com.termux/files/usr/bin/bash
# 小さい言語を1件ずつ処理する（run_small.py の入口）
# 例: bash run_small.sh --lane 1 --lanes 3
# 例: bash run_small.sh --lane 1 --lanes 3 --limit 3   （試しに3件だけ）
set -u
cd "$(dirname "$0")"
exec python3 run_small.py "$@"
