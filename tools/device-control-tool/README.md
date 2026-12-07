# 端末管理係（device-control-tool）v0.2.0

端末（Pixel 8a／TCLタブレット／Galaxy A23）の管理・コントロールを、
軍師側（司令塔の機械）から行うための道具です。

代表の事情に合わせた形です：端末側の手作業は、昨日のブースター設定で
入れた仕組みのままにして、繰り返しの手作業を増やしません。軍師側の
コンソールから指示を出すと、端末側の受け手がブースターと同じ
「claim（占有）→実行→result（結果返却）」の流れで処理します。

## 構成

| 物 | 場所 |
|---|---|
| 軍師側コンソール | `device_console.py`（このフォルダ） |
| 端末の登録簿 | `devices.json`（pixel8a／tablet／a23） |
| 指示キューAPI（サーバー側） | `~/workspace/device-control-api/`（Worker＋D1） |
| 端末側の受け手 | `device_control.py`（このフォルダが正本。端末パッケージ megacloud-device にも同梱） |
| 自動テスト | `run_tests.py`（モックAPI＋端末パッケージの写しで一巡） |

## 出来る事（コンソールの命令）

- `devices` ― 端末の一覧と最終応答の時刻
- `send --device pixel8a --kind ping` ― 指示を1件入れる
- `send --device tablet --kind compute --question "…"` ― 演算の仕事を1件
- `status` ― キュー全体の状態（待ち／実行中／完了、端末ごとの最終応答）
- `results --device a23` ― 結果を見る（detail を含む）
- `wait --cmd <指示ID>` ― 結果が返るまで待つ（動作確認用）
- `check` ― 異常と注意の検出（異常があれば終了コード1）。日次点検
  （ais-ops の check_all.sh）にも組み込み済み
- `modules` ― DB内蔵モジュールの目録を見る（v0.2.0で追加）

指示の種類：`ping`（状態スナップショット）／`fleet_start`（演算
モジュール群の開始）／`fleet_stop`（停止）／`fleet_status`（状態）／
`compute`（演算の仕事1件）／`link_status`・`link_install`（連携導入）／
`engine_install`・`engine_status`（DB内蔵モジュールの取得・組み込みと
状態確認。v0.2.0で追加）。

## DB内蔵モジュール（v0.2.0）

十諦論メガモジュールエンジン一式は、端末ごとにファイルを配る形
ではなく、device-control-api の DB（D1）に内蔵してあります
（モジュール名 `jutai-mega-engine`）。受け手は `engine_install` の
指示で DB から目録と実物（16KBごとの分割）を取得し、SHA-256 で
照合してから連携インストーラで ~/ais-link へ組み込みます。
実物の置き場は D1 本体です：R2 は現在の接続トークンに権限が無い
（403 を確認済み）ため使いません。登録と読み戻し照合は連携導入係
（renkei-install-tool）の `module-register` が担います。
回線の揺れ（応答の途中切断）への備えとして、受け手は分割ごとに
最大5回まで取り直します。鍵その物はモジュールにも DB にも
入れません。端末版の土台は fake のままです。

## 仕組み

- 通信は booster-queue-api と同じ作法です：別ワーカー＋専用D1、
  全エンドポイントで鍵ヘッダ `X-Booster-Key` 必須、端末ワーカーは
  User-Agent `booster-worker/1.0` を明示。鍵はブースターと同じ物で、
  端末に第2の鍵は要りません。
- 指示は宛先の端末を指定し、その端末の受け手だけが claim できます。
  claimed のまま10分を過ぎた指示は再claim可能（受け手が落ちても
  指示は失われません）。
- 受け手が結果の送信に失敗した時は、控え（control_outbox.jsonl）に
  残して次回の見回りで再送します（結果は失われません）。
- 接続が途中で切れる事があるため、接続レベルの失敗だけ最大3回
  試し直します（HTTPの応答が返った場合は試し直しません）。

## 正直な線引き

- 端末の電源が切れている・Termux が完全に止まっている場合は、
  軍師側から端末を起こす事は出来ません。その間の指示はキューに
  残り、端末が次に起きた時に自動で拾われます。これが到達点です。
- 受け手（device_control.py）の開始その物は、端末側で1回だけ
  要ります（`bash run_control.sh pixel8a`）。開始してしまえば、
  以後の管理・コントロールは軍師側から行えます。
- 受け手へ鍵を渡す段取り（鍵ファイルの置き方）は、ブースターAPI
  方式と同じ未決事項です。鍵その物はパッケージに入れません。
- 端末で動く演算の土台は、端末版パッケージの既定どおり fake です
  （実モデルの鍵は端末へ送っていないため）。

## テストと実地確認（2026-12-07）

- 自動テスト：全17件合格（APIの契約、宛先の振り分け、ping／compute／
  fleet_start／fleet_status／fleet_stop の一巡、控えの再送、check の判定）。
- 実地確認：本番API経由で、この機械上に立てた端末役（vm-sim）に対し
  ping→compute→fleet_start→fleet_status（2/2基稼働）→fleet_stop の
  一巡が全て ok で返る事を確認。実機（3台）での受け手の開始は未実施
  （D-0038 の残り）。
