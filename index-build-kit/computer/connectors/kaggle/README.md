# Kaggle接続部品（再建造係の補助）

世界百科事典アプリの題名索引づくりを Kaggle の無料枠に分散するための一式。
状態は `STATUS.json` を参照（現在は「用意できた・未接続」＝部品の用意までで、
実サービスでの実行はまだしていない）。

## 中身

| ファイル | 役割 |
|---|---|
| `kaggle_build.py` | カーネル本体。冒頭の `LANGS` に言語コードを書いて回す |
| `kernel-metadata.json` | Kaggle CLI 用のひな形。`id` はプレースホルダ（`YOUR_KAGGLE_USERNAME/index-build`）のまま |
| `STATUS.json` | この接続部品の状態 |
| `README.md` | このファイル |

## 前提・上限（無料枠の目安）

- セッション（1回の実行）の上限は約12時間。スクリプト内の全体予算は
  660分（11時間）に設定し、手前で止まる形にしてある。
- 同時に走らせられるカーネルは2本程度が目安。
- 長い言語は時間予算つきランナー（chunk_build_one.py）が途中で区切り
  （終了コード75）、次回の実行で続きから建造する。
- 枠や上限は変わる事があるため、本格稼働の前に Kaggle 公式で確認する。

## カーネルの作り方

1. Kaggle にサインインし、Code → New Notebook でノートブックを作る
   （または Kaggle CLI を使う場合は、このフォルダで
   `kaggle kernels push` する。その前に `kernel-metadata.json` の
   `id` を自分のユーザー名に書き換える）。
2. ノートブックの種類を Script にし、`kaggle_build.py` の中身を貼る
   （CLI の場合はそのまま使う）。
3. `kaggle_build.py` 冒頭の `LANGS` に、作る言語コードを書く
   （1回で1〜3言語が目安。frwiki は入れない）。
4. 非公開（Private）のカーネルにする。

## インターネット有効化

- 右側の設定パネルで「Internet」をオンにする（電話番号認証が求められる
  場合がある。その認証は代表本人が行う）。
- インターネットが無いと、建造キット（GitHub）と Wikimedia ダンプ、
  archive.org の本体を取得できないため必須。

## 実行と成果物の取り出し方

1. 「Run All」／「Save Version → Save & Run All」で実行する。
2. 終わったらカーネルの Output から `/kaggle/working/kit/out/` の中身を
   ダウンロードする:
   - `<db>_index.sqlite` / `<db>_segments.json`（索引本体）
   - `result-<db>.json`（結果と照合の内訳）
   - `summary-kaggle.json`（言語ごとの終了コードの集計）
3. この機械側で取り込む:
   `python3 ~/workspace/world-capsule-app/collect_results.py --dir <ダウンロードしたフォルダ>`
   照合が全て一致した物だけが `data/` に入る。

## 終了コードの読み方

0=成功 / 3=照合不一致 / 4=本体の照合不一致 / 2=取得・建造の失敗 /
75=予算切れで未完（同じ言語でもう一度実行すれば続きから建造する）。

## 残る代表の手（本格稼働まで）

- Kaggle アカウントの用意と、インターネット有効化に伴う電話番号認証。
- `kernel-metadata.json` の `id` を実ユーザー名に書き換える事の承認。
- 建造キットを GitHub リポジトリ（wikipedia-capsule の `index-build-kit/`）へ
  置く事（chunk_build_one.py も一緒に置くと時間予算つきで回せる）。
- frwiki の試行の照合が一致するまでは本格稼働しない（運用ルール）。
