# 遠隔建造キット（remote-kit）

世界百科事典アプリの索引を、この機械（VM）の外でも作れるようにする一式。
方式はこの機械の `parallel_driver.py` と同じ
（取得 → ZDOT再建造 → 証明照合 → 索引構築）。

## 中身

| ファイル | 役割 |
|---|---|
| `remote_build_one.py` | 1言語分の流れ全体（引数に言語コード） |
| `world_build.py` | ZDOT の再建造（元の建造と同じ物） |
| `zdot.py` | ZDOT の読み取りと Merkle 照合（要 `pip install zstandard`） |
| `build_index_remote.py` | 題名索引の構築（`build_index_lang.py` の遠隔版） |
| `remote_records.json` | 照合の記録 348言語分（記事数・本文・Merkle・SHA-256・本体とダンプの大きさ） |

## 置き場所（本格化の時）

- GitHub Actions: リポジトリ `xyz7963gold79-glitch/wikipedia-capsule` の
  `index-build-kit/` にこのフォルダの中身を置き、ワークフローは
  `~/workspace/world-capsule-app/ci/index-build.yml` を
  `.github/workflows/index-build.yml` として置く
  （`.github/workflows/` は GitHub App の権限では追加できないためウェブ画面から）。
- Kaggle: `~/workspace/world-capsule-app/ci/kaggle/` の一式を使う。

## 成果物の取り込み（この機械側）

`python3 ~/workspace/world-capsule-app/collect_results.py --tag <Releaseタグ>`
または Kaggle 出力なら `--dir <フォルダ>`。
照合が全て一致した物だけが `data/` に入り、状態ファイルに記録される。

## 開始条件

frwiki の試行の照合が一致するまでは、遠隔でも本格稼働しない。
