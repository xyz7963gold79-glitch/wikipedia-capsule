#!/bin/bash
# ハルカ受け口一式の起動：llama-server（小さなモデル）→ 受け口サーバー
# 使い方: bash start.sh [0.5b|1.5b]
set -u
MODEL="${1:-0.5b}"
BIN="$HOME/workspace/haruka-local/llama.cpp/build/bin/llama-server"
case "$MODEL" in
  0.5b) GGUF="$HOME/workspace/haruka-local/models/qwen2.5-0.5b-instruct-q4_k_m.gguf";;
  1.5b) GGUF="$HOME/workspace/haruka-local/models/qwen2.5-1.5b-instruct-q4_k_m.gguf";;
  *) echo "unknown model: $MODEL" >&2; exit 1;;
esac
pkill -f "llama-server" 2>/dev/null; sleep 1
nohup "$BIN" -m "$GGUF" --host 127.0.0.1 --port 8793 -c 4096 \
  > "$HOME/workspace/haruka-server/llama-server.log" 2>&1 &
for i in $(seq 1 60); do
  curl -s http://127.0.0.1:8793/health >/dev/null 2>&1 && break
  sleep 2
done
curl -s http://127.0.0.1:8793/health && echo " <- llama-server ($MODEL)"
cd "$HOME/workspace/haruka-server"
SHIORI_VKEY=0 nohup python3 haruka_server.py --port 8794 \
  > haruka-server.log 2>&1 &
sleep 3
curl -s http://127.0.0.1:8794/health && echo " <- haruka-server"
