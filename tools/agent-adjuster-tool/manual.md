# エージェント調整係 マニュアル

エージェントウェア「AIアプリコット」／AIS道具店（AIエージェント専門店）

## 何のための道具か
AIエージェントが、他のエージェントや係へ仕事を渡す時の調整の道具です。
受け渡しの内容（何を・誰から・誰へ・いつまでに・何を受け取るか）を台帳に記録し、
担当の重なりと、受け取りの抜けを見張ります。
「渡したつもり」「受け取ったつもり」の食い違いを、台帳の上で先に見つけます。

記録の保存と受け渡しには、クウタル技術のPythonライブラリ「kuutaru」
（v0.3.0、GitHub・Zenodoで公開済みの無償配布品）を使います。台帳を
カプセル形式で包む（pack）と、出典つきで保管庫（Vault）へ格納され、
取り出す時（unpack）は照合を通った物だけが書き戻されます。

## 使い方
    python3 agent_adjuster.py --ledger 台帳.json add --task "第2話の脚本を作る" --from 軍師 --to 脚本係 --due 2026-12-25 --deliverable "脚本ファイル"
    python3 agent_adjuster.py --ledger 台帳.json list
    python3 agent_adjuster.py --ledger 台帳.json receive --id 1
    python3 agent_adjuster.py --ledger 台帳.json done --id 1
    python3 agent_adjuster.py --ledger 台帳.json check --within 3
    python3 agent_adjuster.py --ledger 台帳.json export-promises --out 約束台帳用.json
    python3 agent_adjuster.py --ledger 台帳.json pack --vault 置き場 --name 2026-12-19分
    python3 agent_adjuster.py unpack --vault 置き場 --name 2026-12-19分 --out 復元台帳.json
    python3 agent_adjuster.py packs --vault 置き場

## 働き
- 受け渡しの記録：何を・誰から・誰へ・いつまでに・何を受け取るかを台帳（JSONファイル）へ記録。状態は「未受領→受領済→完了」で進みます。番号は自動で付きます。
- 点検（check）：基準日から見て、期限切れ、未受領のまま期限切れ（受け取りの抜け）、受け取る物が未記入（決めの抜け）、同じ仕事が複数の相手へ渡っている重なり、期限間近を一覧で出します。問題があれば終了コード 1、無ければ 0。見張りの自動実行に組み込めます。
- 約束台帳係との連携（export-promises）：未完了の受け渡しを、約束台帳係の台帳形式（題・期限・報告・担当）のJSONへ書き出します。書き出したファイルは、そのまま約束台帳係の --ledger に指定できます。
- カプセルでの保存と受け渡し（pack／unpack／packs）：台帳を kuutaru のカプセル形式で出典つきに格納します。取り出しは、kuutaru側の照合（全複製の完全性チェック）と、元のバイト列の SHA-256 の突き合わせを通った時だけ行います。packs は格納済みの一覧と、目次ごとの証明の要約（SHA-256と照合の結果）を出します。

## kuutaru の置き場所
この道具は kuutaru ライブラリを読み込んで使います。探す順番は次のとおりです。
1. 環境変数 AGENT_ADJUSTER_KUUTARU_SRC で指定された場所（src フォルダ）
2. 導入済みの kuutaru（通常の import）
3. この道具の隣の kuutaru-python/src と、~/workspace/kuutaru-python/src

見つからなければ、理由を表示して止まります（勝手に別の保存方法へ切り替えません）。

## 入力と出力
- 入力：仕事の題、渡す側、受け取る側、期限（YYYY-MM-DD）、受け取る物、備考。台帳はJSONファイル。
- 出力：登録・受領・完了の結果、一覧、点検の結果、カプセルの格納と取り出しの結果。

## 限界（正直な線引き）
- 台帳へ登録された受け渡しだけが点検の対象です。登録その物の漏れは防げません。
- 重なりの判定は、仕事の題が完全に一致する物を拾います。題の書き方が少し違うだけの実質的な重なりは拾えません。
- 知らせる機能（通知）はありません。この道具を動かした時に表示するだけです。
- カプセルは台帳ファイル全体を包む形です。受け渡し1件ごとの個別の包み分けは、まだしていません。
- 調整その物（誰に渡すべきかの判断）は、この道具は行いません。記録と点検の道具です。
