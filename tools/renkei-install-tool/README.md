# 連携導入係（renkei-install-tool）

バージョン 0.2.0／制作：AIS

AISのソフトウェア群（十諦論演算エンジン／クウタル・メガクラウド／
橋渡し／仕事まわし／管理の受け手）を、端末3台（Pixel 8a／
TCLタブレット／Galaxy A23）へ一括で導入・連携設定するための
システムです。ばらばらの導入ではなく、1つの包み（パッケージ）を
届けて、端末側のインストーラが配置・連携設定・動作確認までを
一巡で行います。以後の更新と状態確認は、軍師側から遠隔で出来ます。

## 仕組み（3段）

1. **build**（軍師側）: 端末向けパッケージ ais-link-device.zip を
   組み立てる。端末パッケージ（megacloud-device）を源に、受け手
   （device_control.py）へ連携の指示（link_status／link_install）を
   扱う拡張を組み込み、端末側インストーラと手順書を同梱する。
   manifest.json に全ファイルの SHA-256 を載せ、端末側で照合する。
2. **deliver**（軍師側）: パッケージを Google Drive の「ドライブ便」
   フォルダへ置く。FolderSync（1時間ごと）で3台の端末へ自動で届く。
3. **dispatch**（軍師側）: 端末管理係の API（device-control-api）に
   link_status／link_install の指示を入れる。受け手が動いている
   端末が拾って実行し、結果を返す。API 側の指示の種類にも
   link_status／link_install を追加済み（2026-12-07 再配置）。

## DB内蔵モジュール（v0.2.0で追加）

パッケージ一式（十諦論メガモジュールエンジン）は、ドライブ便で
配る形とは別に、device-control-api の DB（D1）へも内蔵できます。

4. **module-register**（軍師側）: build したパッケージ zip を、
   モジュール名 `jutai-mega-engine`・版＝この道具の版で DB へ
   登録する。実物は 16KB ごとに分割して base64 で持ち、台帳に
   目録・版・SHA-256 を持つ。登録後は DB から読み戻して結合し、
   SHA-256 の一致まで確認する。module-list で目録を見られる。
5. **dispatch --kind engine_install**（軍師側）: 端末の受け手が
   DB からモジュールを取得し、照合して ~/ais-link へ組み込む。
   engine_status で組み込み状態を確認する。

実物の置き場は D1 本体です。R2 は現在の接続トークンに権限が
無い（403 を確認済み）ため使いません。鍵その物はモジュールにも
DB にも入れません。

端末側のインストーラ（device_link_install.py）は冪等です。状態を
link_install_state.json に残し、同じ版の再実行では配置を省いて
照合と動作確認だけを行います。失敗した段は結果
（link_install_result.json）に正直に残ります。

## 動作確認の範囲

- エンジン: 端末用設定（config.device.json、土台は fake）で一巡
- 演算リソース: fleet_pass.py --status でモジュール群の稼働確認
- 受け手: 連携の指示に対応している事の確認

## 正直な線引き

- 受け手が一度も開始されていない端末では、軍師側から導入を
  始める事は出来ません。初回だけ端末側の開始が要ります
  （device/README-端末導入.md の最小手順。案内付きで進めます）。
- 端末版の土台は fake（疑似の土台）です。実モデル（Gemini 等）の
  接続ヘルパーと鍵は端末へ配りません。鍵その物はパッケージにも
  この道具にも含まれていません。
- 端末の電源が切れている・Termux が完全に止まっている場合は、
  軍師側から起こす事は出来ません。指示はキューに残り、端末が
  次に起きた時に自動で拾われます。

## ファイル

- link_install.py … 軍師側コンソール（build／deliver／dispatch／
  status／verify-local／module-register／module-list）
- device/device_link_install.py … 端末側インストーラ（パッケージ同梱）
- device/install_on_device.sh … 端末の初回開始（パッケージ同梱）
- device/README-端末導入.md … 端末側の手順と線引き（パッケージ同梱）
- run_tests.py … 自動テスト
- dist/ … build の成果物（ais-link-device.zip と展開形）

## テスト

    python3 run_tests.py

全件合格を確認してから公開しています（結果は完了報告に記載）。
