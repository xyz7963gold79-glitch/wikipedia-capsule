# AIS API ブリッジ（下請けモデル共用）

各下請けモデルに共通の道具 `capsule_lookup` を渡し、モデルが道具を選んだら
実際にAIS API（Zカプセル日本語版のタイトル引き）を呼んで結果を返す仕組み。
Gemini版（製作中）とは別フォルダに置いた、Gemini以外の接続済みAPI用。

## 道具（全社共通）
- 名前：capsule_lookup
- 実体：GET https://ais-api.xyz7963gold79.workers.dev/capsule/lookup?title=<タイトル>
- 戻り：記事の冒頭800字＋出典（Zカプセル日本語版・記事タイトル・DOI 10.5281/zenodo.24330325）
- 呼ばれた記録は ais_calls.log に残る（証跡）

## 使い方
```
python3 ask.py <provider> "<質問>" [--model <model-id>]
```
provider: groq / openrouter / nvidia / mistral / cloudflare
認証は各コネクタの登録済み資格（dynamic_credentialsのサロゲート経由）を使う。
鍵そのものはこのフォルダのどこにも書かれていない。
Cloudflareを使う場合は、アカウントIDを環境変数 CLOUDFLARE_ACCOUNT_ID に置く（プログラムには書かれていない）。

## 動作確認（2026-12-04、質問「地球は誕生してから約何年経過していると推定されていますか？」）
| 相手 | モデル | 結果 |
|---|---|---|
| Groq | openai/gpt-oss-120b | 成功。道具を呼び「地球」found、約46億年と出典・DOIつきで回答 |
| OpenRouter | nvidia/nemotron-3.5-lightning:free | 成功。同上 |
| NVIDIA | nvidia/nemotron-3.5-lightning-30b-a3b | 成功。同上 |
| Cloudflare Workers AI | @cf/meta/llama-3.3-70b-instruct-fp8-fast | 成功。1回目のタイトル指定が乱れて not_found、正しいタイトルで引き直して回答 |
| Mistral | mistral-small-latest | 未対応。生成自体が HTTP 402（billing_no_api_budget_configured）のため不可。課金登録が前提で、無料枠の範囲では使えない（コネクタ記録どおり） |
