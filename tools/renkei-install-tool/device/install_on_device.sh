#!/bin/sh
# 連携導入の初回開始（端末で1回だけ実行します）。
#
# 動き:
#   1. このフォルダ（展開済みの ais-link-device）の中身を
#      ~/ais-link へ配置し、連携の設定と動作確認まで行います
#      （device_link_install.py）。
#   2. 終わったら、配置先（~/ais-link）で管理の受け手
#      （run_control.sh）を開始します。以後の導入の更新・状態確認は
#      軍師側から遠隔で行えます。
#
# 使い方: sh install_on_device.sh <端末名>
#   端末名: pixel8a | tablet | a23
# 受け手を開始せず、導入だけ行う場合: LINK_NO_CONTROL=1 を付けます。
set -e
cd "$(dirname "$0")"

DEVICE="${1:-}"
case "$DEVICE" in
  pixel8a|tablet|a23) ;;
  *) echo "使い方: sh install_on_device.sh <pixel8a|tablet|a23>" >&2; exit 2 ;;
esac

python3 device_link_install.py --from-dir "$PWD" --device "$DEVICE"

if [ "${LINK_NO_CONTROL:-0}" = "1" ]; then
  echo "導入は完了です（受け手は開始していません）。"
  echo "受け手の開始: cd ~/ais-link としてから sh run_control.sh $DEVICE"
  exit 0
fi

echo "導入が終わりました。管理の受け手を開始します。"
echo "（この画面は開いたままにしてください。止める時は Ctrl+C です）"
cd "$HOME/ais-link"
exec sh run_control.sh "$DEVICE"
