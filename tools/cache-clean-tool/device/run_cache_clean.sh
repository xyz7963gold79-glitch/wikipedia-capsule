#!/bin/sh
# キャッシュ消去係・端末版の実行（端末で実行します）。
#
# 動き: 同じフォルダの cache_clean.py を、端末用の対象リスト
# （targets.device.json）で実行します。消すのはキャッシュだけです。
# 共有ストレージ（ドライブ便の届く Download 含む）には触りません。
#
# 使い方:
#   sh run_cache_clean.sh            実際に消去します（記録が残ります）
#   sh run_cache_clean.sh --dry-run  消す物の一覧だけ出します
#   sh run_cache_clean.sh report     直近の消去記録を見ます（引数をそのまま渡します）
set -e
cd "$(dirname "$0")"
if [ "$1" = "report" ]; then
  shift
  exec python3 cache_clean.py report --config targets.device.json "$@"
fi
exec python3 cache_clean.py clean --config targets.device.json "$@"
