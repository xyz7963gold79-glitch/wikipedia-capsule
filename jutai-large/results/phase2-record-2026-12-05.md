# 第2段の実地確認の記録（2026-12-05）

## テスト
- 自動テスト（疑似モデル＋疑似 fetch、ネットワークなし）：全28件合格
  （第1段11件＋第2段17件。第2段は tests/test_phase2.py）
- 実行コマンド： python3 -m unittest discover -s tests -v

## 実APIでの一巡（多段構成＋カプセル接続）
- 設定： results/config-phase2.json
  （蔵＝Gemini、三諦＝Gemini、点検＝Groq、清浄＝Gemini、根本＝Gemini、カプセル有効）
- 引けた例： 「富士山の高さはどのくらいですか」
  - カプセルが記事「富士山」を引き、抜粋（標高3775.56 m、最高地点3776.12 m）を材料に回答
  - 回答の末尾にプログラム側で出典を付与：
    出典: 記事「富士山」／Zカプセル日本語版（jawiki）／DOI 10.5281/zenodo.24330325
  - 記録： results/phase2-found-fujisan.json
- 引けなかった例： 「星海鉄道カプセル便の第13話の題名は何ですか」
  - タイトル候補「星海鉄道カプセル便」を引いたが API は not_found
  - モデル段を呼ばず、プログラム側で「分からない」と返した
  - 記録： results/phase2-notfound.json
  - 注記： 1回目は取得時に通信エラー（Remote end closed）で not_found 扱いに
    なったため、再実行して API の not_found 本体で確認し直した（上記の記録は再実行分）

## 進化の仕組みの実地確認
- 実行の記録3件が evolution-ledger.json に自動で残った（found 1件、not_found 2件）
- 振り返り報告書： results/evolution-review-2026-12-05.md
- 改良案2件を作成： prop-001（引き方の改良）、prop-002（知識の不足の切り分け）
- prop-001： submit → check（規則点検：合格）→ adopt（採用の記録あり）
- prop-002： submit → check（合格）まで。採用の判断はまだ
- 採用された改良案のプログラムへの適用は、この道具では行わない（軍師の別作業）
