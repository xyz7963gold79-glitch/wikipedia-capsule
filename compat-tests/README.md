# 対応型パッケージ 動作確認（compat-tests）

ソフトウェアパソコンの対応型パッケージ（Windows対応版／Mac対応版）が、
それぞれのOSの上で実際に動くかを確かめるための置き場です。

- `windows/` : Windows対応版の一式（start.bat 入り）
- `macos/` : Mac対応版の一式（start.command 入り）
- 確認の実行は GitHub Actions（`.github/workflows/compat-test.yml`）が行います。
  Windows は windows-latest、Mac は macos-latest のランナーで、
  起動係（start.py）を直接実行した場合と、起動ファイル
  （start.bat／start.command）経由で実行した場合の両方を記録します。
- 結果は、ブランチ `compat-results-windows` / `compat-results-macos` の
  `compat-results/` フォルダに、各ジョブが書き戻します。

## 正直な線引き

- GitHub Actions のランナーは「本物のOSが動く仮想環境」であり、
  物理的な実機そのものではありません。実機でしか分からない点
  （ダブルクリックの体感、警告画面の出方など）は、第1号機の到着後に確かめます。
- ランナーには Python が最初から入っていない場合があるため、
  ワークフロー内で setup-python により Python 3.12 を用意してから実行しています。
  実機では、手順書のとおり Python の導入が前提になります。
- Chromebook は GitHub Actions に環境が無いため対象外です（実機待ち）。
- 起動係は台帳（manifest.json）が指す部品の有無を表示する道具です。
  この包みに含まれていない部品は「見当たりません」と表示され、
  終了コードは 1 になります。これは故障ではなく、この包みの範囲では
  期待どおりの正直な表示です（手順書にも明記しています）。
