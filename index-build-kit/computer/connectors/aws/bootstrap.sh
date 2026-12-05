#!/bin/bash
# AWS EC2 ユーザーデータ用ブートストラップ（再建造係の作業場の用意）
# 注意：このスクリプトは課金の確認をする物ではない。アカウント作成時に
# 支払方法（カード）を求められたら、その時点で中止する決めは手順書
# （README.md）側にある。クレジット残量の見張りは運用で行う事。
set -e
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y python3 python3-pip curl git
pip3 install --break-system-packages zstandard || pip3 install zstandard

KIT_DIR=/opt/index-kit
mkdir -p "$KIT_DIR"
# 建造キットは GitHub リポジトリの index-build-kit/ から取り寄せる
# （配置が済んでいる前提。済んでいない場合は、この機械から写す事）
REPO_RAW="https://raw.githubusercontent.com/xyz7963gold79-glitch/wikipedia-capsule/main/index-build-kit"
for f in zdot.py world_build.py build_index_remote.py remote_build_one.py remote_records.json chunk_build_one.py; do
  curl -fsSL -o "$KIT_DIR/$f" "$REPO_RAW/$f"
done
cd "$KIT_DIR"
python3 -c "import zstandard; print('zstandard OK')"
echo "用意ができた。言語の割り当ては司令塔（computer.py plan）に従う事"
echo "例: python3 chunk_build_one.py <dbname> --budget-min 300"
