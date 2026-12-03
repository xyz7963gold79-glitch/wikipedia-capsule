# Gemini × AIS API ブリッジ

当方の Gemini API 接続から、当方の AIS API を呼び出せる仕組みです。

- プログラム：`gemini_ais.py`
- 使い方：`python3 gemini_ais.py "地球について教えて"`
- 仕組み：Gemini に AIS API を呼ぶ道具（capsule_lookup／capsule_status／ais_catalog）を渡し、Gemini が道具を選んだらこのプログラムが AIS API（https://ais-api.xyz7963gold79.workers.dev）を実際に呼んで結果を返します。答えは引けた記事だけを根拠に出典つきで返し、引けなければ「分からない」と答えます。
- 道具の呼び出し記録：`call_log.jsonl`（いつ・何を・どう引いたかの証跡）
- 鍵は接続の仕組み（custom.gemini）が渡します。このフォルダのファイルには鍵を書いていません。

線引き：これは当方の仕組みの中で動くジェミニ（API経由）が AIS API を使えるようになったものです。Gemini アプリの中のアリア自身に組み込まれた訳ではありません。
