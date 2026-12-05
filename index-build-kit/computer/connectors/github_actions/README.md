# GitHub Actions 接続部品（再建造係の本命）

## 中身

- `bundle/`：建造キット一式（remote-kit のコピー＋時間予算つきランナー）。
  リポジトリ `xyz7963gold79-glitch/wikipedia-capsule` の
  `index-build-kit/` に、この中身をそのまま置く。
- `workflow/index-build.yml`：ワークフロー。リポジトリの
  `.github/workflows/index-build.yml` に置く。
  （`.github/workflows/` は GitHub App の権限では追加できないため、
  ウェブ画面から置く事。キット側は通常のファイルとして置ける。）
- `dispatch/`：司令塔（`computer.py dispatch-github`）が作る
  実行用バッチ（言語リストと Release タグの発注書）。

## 回し方（配置とゲートが済んだ後）

1. `computer.py dispatch-github` でバッチを作る
2. バッチの `languages_csv` と `tag` を使ってワークフローを手動実行する
   （GitHub の画面、または `gh workflow run index-build.yml
   -f languages=<csv> -f tag=<tag>`）
3. 向こうの機械が言語ごとに：取得→再建造→照合→索引 を回し、
   成果物（索引と result）を Release の資産として届ける
4. この機械で `collect_results.py --tag <tag>` を回し、
   照合を通った物だけを `data/` へ取り込む（回収係）

## 注意

- 公開リポジトリでは実行時間の課金はない。同時実行は最大20本程度。
- 1ジョブの上限6時間に対し、最大の言語でも再建造は約2時間の見込み。
- 本格稼働は frwiki の照合が一致してから（運用ルール）。
