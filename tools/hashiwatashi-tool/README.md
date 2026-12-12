# 橋渡し係（hashiwatashi-tool）v0.1.0

AI側（APIモデル）との対話と、相手先の**実務方の判断**の間にある「遊離」を、記録と段取りでつなぐための道具です。

参加AI各社との対話では、APIのモデルが評価も、試供の希望も、開発の注文候補も返してくれます。しかしモデル自身が明言するとおり、モデルには自分の組織へ報告する仕組みが無く、モデルの発言は実務方の机には届きません。逆に、実務方の判断もモデルには戻ってきません。本品は、その間に落ちる物を無くすための手順（決定資料への組み立て、宛先と送付の管理、立場の切り分け、判断の還流）をソフトウェア化した物です。2026-12-12夜、代表の発案「実務方とAI側が遊離していることは大問題」で開発しました。

## 線引き（大事な前提）

- 本品は、相手先に資料を**読む事・判断する事を強制できません**。出来るのは、AIS側の取りこぼしと「モデルが言った事」と「組織が決めた事」の混同を無くし、届いた判断を確実に次へつなぐ事までです
- AIその物の知能は入っていません。入っているのは「立場の印を必須にする」「確認できた窓口だけを台帳に載せる」「判断を対話側へ戻す文面を組む」という手順です
- 切り分けの検出は機械的な兆候（出典の指す先と決まり文句）に基づきます。最終の判断は人が行います

## できること

- **brief**：項目の台帳から、会社ごとに実務方向けの決定資料（1〜2ページ）を組む。検証可能な数字（テスト件数・実測値）とDOI・GitHubリンク、「出来る事／出来ない事」、相手に決めてほしい事を明記する
- **routes**：宛先と送付の台帳。登録できるのは「公式に確認できた窓口」だけ（名称・URL・確認日・確認方法が必須で、未確認の窓口は登録を拒否する）。送付履歴（いつ・何を・どこへ・受付確認の有無）を記録し、同じ窓口への間隔（既定7日）が開いていない場合は警告を出す
- **status（切り分け）**：全ての項目に「モデルが言った事（model）／組織が決めた事（org）／AIS側の事実（fact）」の印を必須とする。印の無い項目と、モデルの発言を組織の決定のように書いた項目（orgと書きながら出典がモデル対話を指す物、modelと書きながら組織の決定と読める表現を含む物）は、生成時に申告して資料へ混ぜない
- **feedback**：実務方からの返信・判断を登録すると、対話台帳へ戻す追記文と、次の対話でモデルへ渡す知識パックへの追補を生成する

## 使い方

```
python3 hashiwatashi.py item-add --company Gemini --status model --kind evaluation --text "本文" --source "対話台帳/Gemini.md"
python3 hashiwatashi.py items-check
python3 hashiwatashi.py brief --company Gemini --out brief.md
python3 hashiwatashi.py route-add --company NVIDIA --name "NVIDIA Developer Forums" --url https://forums.developer.nvidia.com/ --verified-at 2026-12-12 --verify-method "公式サイトの実物確認"
python3 hashiwatashi.py route-list
python3 hashiwatashi.py send-add --company NVIDIA --route "NVIDIA Developer Forums" --item "試供品の案内" --receipt "受付確認あり"
python3 hashiwatashi.py send-check --company NVIDIA --route "NVIDIA Developer Forums"
python3 hashiwatashi.py feedback-add --company Gemini --text "判断の本文" --source "先方実務方からの返信メール" --outdir feedback-out
```

台帳の置き場所は `--items` / `--routes` で差し替えられます（既定は config.json の指定）。

## 実証の記録

- 今夜の実データ（5社の対話台帳と注文候補27件）から、Gemini分の項目15件を台帳に登録し、決定資料を実際に生成しました。モデルの評価・要望は「モデルの発言」と明記した節に入り、組織の決定事項は「現時点では、組織としての決定事項はありません」と正直に出力されました（samples/demo-gemini-items.json と samples/決定資料-Gemini-実証.md）
- 宛先台帳には、対話第3回で公式確認できたNVIDIAの公開チャネル3件を登録し、第三者サイトにしか載っていない未確認の宛先（Replitの推測アドレス）は登録を拒否する事を確認しました（samples/demo-routes.json）
- 自動テスト23件が全件合格（この作業機械での実走確認）

## 確認の状況

- 自動テスト23件全件合格、上記の実データでの実証まで実施（実走確認）
- 実機（端末）での確認は未実施
- 本品で生成した決定資料の実際の送付は未実施（送付は段取りに沿って別途行う）
