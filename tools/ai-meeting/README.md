# AI連携会議係（AI連携会議システム）

複数のAI同士が文字で会議を開く仕組みです。司会はプログラムが務め、議事録（決定事項／意見が分かれた点／次の行動／代表の判断が要る点）が自動で残ります。

## 入っている物

- `ai-meeting/meeting.py` ― 会議の本体（司会）。議事録は `ai-meeting/meetings/` に残ります
- `ais-peer-bridge/peer_ask.py` ― AI同士が個別に呼び合う橋渡し（`ask_colleague`）
- `ais-api-bridge/ask.py` ― 各社API（Gemini／Groq／OpenRouter／NVIDIA／Cloudflare Workers AI）への接続部品
- `run_tests.py` ― 動作テスト（ネットワークを使わない確認、全16件）
- `使い方マニュアル.md` ― 初めての方が一人で動かせる手順書
- `ライセンス.md` ― 使い方の約束ごと

## 始め方

```
cd ai-meeting
python3 meeting.py run --agenda "議題" --participants gemini,groq,nvidia
```

詳しい手順と動作環境は `使い方マニュアル.md` を見てください。フォルダの並び（ai-meeting／ais-peer-bridge／ais-api-bridge を横に並べる形）は変えないでください。

## 線引き

- 会議で決められるのは、参加したAI同士の運用レベルの合意までです。値段の変更・契約の確定・お金が動く操作は会議では確定させず、議事録の「代表の判断が要る点」に挙げるだけです。
- 参加させる各社APIの鍵は、この道具の中には書かれていません。Muse のコネクタ経由か、環境変数で渡します。
