# Zカプセル世界版 ― 配布案内

ウィキペディアの全348言語版を、言語ごとに独立したカプセルとして構築し、オフラインで参照できる形にまとめた「Zカプセル世界版」の配布案内です。

- 収録記事数：66,298,103件（全348言語）
- 本体データ総量：168,620,831,610バイト
- 強い圧縮形（.body.xz）合計：31,670,384,320バイト（従来のカプセル形の76.1%）
- 全348言語について、圧縮ファイルの全展開検証（展開後のSHA-256と元データの一致確認）が完了しています。

## 証明レコード（Zenodo）

実装終了の記録と完全性証明は、Zenodoの証明レコードにあります。

- DOI：10.5281/zenodo.24773827
- https://zenodo.org/records/24773827

収録ファイル：世界版・証明書.md／world_proof.json／strong_manifests.json／sha256sums.txt

このフォルダ（world/）にも、同じ証明書類一式を置いています。

## 本体の入手先

本体データ（.body.xz）は、次の場所で配布しています。

### Zenodo 分冊版（全7分冊）

言語グループごとに分けた分冊レコードです。各分冊には、その言語分の manifest.json と sha256sums.txt が付きます。全分冊とも公開済みです。

| 分冊 | 収録言語数 | サイズ（展開前の .body.xz 合計） | DOI |
|---|---|---|---|
| 第1分冊 | 4 | 7,599,988,940バイト | [10.5281/zenodo.24843290](https://zenodo.org/records/24843290) |
| 第2分冊 | 7 | 7,599,995,284バイト | [10.5281/zenodo.24774114](https://zenodo.org/records/24774114) |
| 第3分冊 | 13 | 7,599,999,348バイト | [10.5281/zenodo.24774378](https://zenodo.org/records/24774378) |
| 第4分冊 | 57 | 7,599,991,332バイト | [10.5281/zenodo.24774737](https://zenodo.org/records/24774737) |
| 第5分冊 | 98 | 1,090,220,320バイト | [10.5281/zenodo.24775027](https://zenodo.org/records/24775027) |
| 第6分冊 | 98 | 155,566,540バイト | [10.5281/zenodo.24846167](https://zenodo.org/records/24846167) |
| 第7分冊 | 71 | 24,622,556バイト | [10.5281/zenodo.24846376](https://zenodo.org/records/24846376) |

### Internet Archive

全言語分を1アイテムにまとめて配布しています（強い圧縮形の全ファイル＋照合用の strong_manifests.json／sha256sums.txt／parts_manifest.json）。

- https://archive.org/details/z-capsule-world-wikipedia-strong-348

### 大きな言語の分割ファイルについて

容量の大きい9言語（enwiki／dewiki／frwiki／jawiki／ruwiki／eswiki／itwiki／zhwiki／ukwiki）は、配布経路の制約（1回の転送が約1GBを超えると切断される）により、800MB単位の分割ファイル（例：enwiki.body.xz.part00, part01, ...）で収録しています。番号順に連結すれば元の .body.xz に正確に戻り、全体のSHA-256で証明レコードと照合できます。各分冊の manifest.json と、Internet Archive の parts_manifest.json に、分割の内訳と全体のSHA-256を記載しています。

## 照合方法

1. ファイルの完全性：各分冊の sha256sums.txt を使い、ダウンロードしたファイルと同じフォルダで `sha256sum -c sha256sums.txt` を実行します。全行が OK になれば、ファイルが壊れていないことが確かめられます（分割ファイルは、連結して元に戻した後に全体のSHA-256でも照合できます）。
2. 内容の完全性：各言語の manifest.json にある body_sha256 が、その言語の .body.xz を展開（xz -d）したデータの SHA-256 と一致することを確認します。
3. 全体の照合：証明レコードの strong_manifests.json（全348言語の集約）と sha256sums.txt（全348件）で、全言語分をまとめて照合できます。

## 出典とライセンス

本文の出典はウィキペディア各言語版であり、そのライセンス（CC BY-SA）に従います。

制作者：AIS
