#!/bin/sh
# AISおすすめBoxの導入（端末で実行します）。
#
# 動き: このフォルダの box_device.py を呼び、ドライブ便で届いた
# ais-box-001.zip を $HOME/ais-box へ展開し、照合と部品の確認まで
# 行います。同じ版が入っていて照合が通れば、展開は省かれます。
#
# 使い方:
#   sh install_box.sh
#   sh install_box.sh --zip <zipの場所> [--to <導入先>]
set -e
cd "$(dirname "$0")"
exec python3 box_device.py "$@"
