#!/data/data/com.termux/files/usr/bin/bash
# Termux 初回設定（世界百科事典・小さい言語担当）
# 使い方: bash setup.sh
set -e
cd "$(dirname "$0")"

echo "== 1/4 パッケージを更新します =="
pkg update -y
pkg upgrade -y || true

echo "== 2/4 必要な物を入れます（python / curl） =="
pkg install -y python curl termux-api || pkg install -y python curl

echo "== 3/4 Python の部品（zstandard）を入れます =="
python3 -m pip install --upgrade pip
python3 -m pip install zstandard

echo "== 4/4 動作を確認します =="
python3 -c "import sys, zstandard, sqlite3, lzma, bz2; print('python OK:', sys.version.split()[0]); print('zstandard OK')"
mkdir -p out langs work
ls -l

echo ""
echo "設定は完了です。次は README の手順で実行してください。"
echo "例（1台目）: bash run_small.sh --lane 1 --lanes 3"
