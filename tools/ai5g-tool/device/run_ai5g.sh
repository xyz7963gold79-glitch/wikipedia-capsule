#!/bin/sh
# ソフトウェアAI 5G・端末版の実行（端末で実行します）。
#
# 動き: 同じフォルダの ai5g.py を、端末用の設定（config.device.json）で
# 実行します。引数なしの時は optimize（計測→判断→適用の一巡）です。
# 電波の規格は変わりません。整えるのは回線の使い方だけです。
#
# 使い方:
#   sh run_ai5g.sh                 自動調整（計測→判断→適用）
#   sh run_ai5g.sh measure         計測だけ
#   sh run_ai5g.sh status          現在の設定と直近の計測
#   sh run_ai5g.sh report          直近の記録
set -e
cd "$(dirname "$0")"
if [ $# -eq 0 ]; then
  set -- optimize
fi
exec python3 ai5g.py --config config.device.json "$@"
