# kuutaru — クウタル技術のPythonライブラリ

クウタル・メガクラウド（v0.4.0）の仕組みを、他のプログラムから
`import` して使えるPythonパッケージとして切り出したものです。
狙いは、Pythonでの情報処理（知識・データの格納、圧縮、暗号化、
出典・証明つきの取り出し、多連装の振り分け）を効率化する部品に
することです。

- 置き場所：`~/workspace/kuutaru-python/`（パッケージ本体は `src/kuutaru/`）
- 版：0.1.0
- 依存：標準ライブラリのみ。暗号化を使う時だけ `cryptography` が必要。
- 技術分類：多重多層圧縮処理技術工学（情報処理工学の一分野。2026-12-17、著者の確定）

## 使い方

```python
from kuutaru import Vault, Fleet, crypto

# 基本: 出典つきで格納し、検証つきで取り出す
v = Vault("./data")
v.put_text("天気の話", "空気が上空で冷えると雲ができます。",
           source="内蔵教科書『理科』「天気の変化」")
text = v.get_text("天気の話")
cert = v.prove("天気の話")        # 証明書（出典・SHA-256・照合結果）
print(v.verify("天気の話")["all_replicas_ok"])  # True

# 暗号化（AES-256-GCM）。鍵は使う側が保持し、ライブラリは保存しない
key = crypto.generate_key()
v2 = Vault("./secret-data", key=key)
v2.put("鍵つき", b"...", source="...")

# 多連装: 領域ごとの Vault への振り分け
f = Fleet("./fleet-data", domains=["理科", "国語", "社会"])
f.put("天気", b"...", source="...", domain="理科")
data, report = f.get("天気")      # report["domain"] に担当領域が入る
```

## API一覧

### Vault（保管庫）
| メソッド | 働き |
|---|---|
| `Vault(base_dir, n_nodes=4, replication=2, key=None, compress=True)` | 置き場所を開く（無ければ作る） |
| `put(name, data: bytes, source="")` | 格納。受領書（大きさ・SHA-256・格納量・カプセル数）を返す |
| `put_file(name, path, source="")` / `put_text(name, text, source="")` | ファイル／文字列の格納 |
| `get(name)` | `(data, report)` を返す。複製を照合し、全体のSHA-256まで確認した取り出し |
| `get_data(name)` / `get_text(name)` | データだけ／文字列で取り出す |
| `verify(name)` | 全カプセルの全複製を照合（組み立てはしない。暗号化データでも鍵なしで可） |
| `prove(name)` | 証明書（出典・全体ハッシュ・カプセルごとのMerkleルート・照合結果） |
| `list()` | 格納済みの一覧 |

### Fleet（多連装）
| メソッド | 働き |
|---|---|
| `Fleet(base_dir, domains=[...], **vault_kw)` | 領域ごとのVault群 |
| `put(name, data, source="", domain=None)` | 領域指定、または名前のハッシュで決定的に振り分け |
| `get(name, domain=None)` / `get_data(...)` | 領域が分からなくても全領域から探せる |
| `verify(name, ...)` / `prove(name, ...)` / `list()` | 担当領域へ中継（一覧は全領域分） |
| `route(name)` | 名前がどの領域へ行くか |

### その他
- `kuutaru.crypto`: `generate_key()`、`key_to_text()` / `key_from_text()`、
  `encrypt_block()` / `decrypt_block()`（AES-256-GCM）
- `kuutaru.codec`: 四値ブロック分割と総和トークンZ、適応圧縮
- 例外: `KuutaruError` / `NotFoundError` / `IntegrityError` / `CryptoError`

## 仕組み

- 層2（ブロック）: 64KiBごとに四値符号のブロックへ分け、総和トークン
  Z =（シンボル数, SHA-256）を付ける。
- 層1（カプセル）: 最大64ブロックを束ね、ブロックごとのフラグ
  （圧縮・暗号化）と格納バイト列へのSHA-256、束のMerkleルートを持つ
  （形式 KCP2 v2）。
- 層0（索引）: マニフェスト（名前・全体SHA-256・出典・時刻・全カプセルの
  Merkleルートを束ねた grand_total）。
- 分散配置: カプセルはIDのハッシュでノードを選び、既定で2重の複製を
  持つ。取り出しは健全な複製から組み立て、全複製が壊れていれば
  `IntegrityError` を投げる。
- 圧縮: ブロックごとに xz (LZMA) を試し、実際に小さくなる時だけ
  圧縮形で格納する適応方式。先頭8KiBの見本で効きを先に測り、
  効かないデータには全体の圧縮試行をしない。
- 暗号化: 圧縮の後にブロック単位で AES-256-GCM。照合は暗号文に対して
  計算されるため、verify / prove は鍵なしで可能。鍵の値はディスクへ
  書かない（マニフェストには照合用の控え key_hint のみ）。

## 実測（2026-12-16、このVM・共有CPUで実走）

`python3 bench/bench.py` の結果（`bench/results.json`）。
格納量はブロック本体の合計（複製・索引・カプセルの表は含まない）。

| データ | 元の大きさ | 圧縮あり格納量 | 割合 | put（圧縮あり／なし） |
|---|---|---|---|---|
| 日本語テキスト（反復の多い文章） | 686,400 | 3,296 | 0.48% | 0.417s ／ 0.012s |
| JSON行データ | 257,780 | 9,588 | 3.72% | 0.206s ／ 0.002s |
| ランダムデータ 1MiB | 1,048,576 | 1,048,576 | 100% | 0.113s ／ 0.006s |

読み方（正直な線引き）:
- 圧縮が効くのはテキスト系のデータで、格納量は大きく減る。代償として
  put は遅くなる（この実測では圧縮なしの数十倍の時間）。
- ランダムデータでは圧縮は効かず、格納量は減らない。見本による
  事前判定を入れる前は、無駄な圧縮試行で put が約2.3秒かかって
  いた（`bench/results-before-heuristic.json`）。判定を入れた後は
  0.113秒まで下がった（実測）。
- 四値符号化その物はデータ量を減らさない（保持形）。減るのは
  圧縮が効いた分だけ。
- get の時間は小さく、ばらつきが大きいため、上の表では主張に使わない。
- 実在のクラウド基盤・実機（Pixel 8a）での実測は未実施（未確認）。

## テスト

```
python3 run_tests.py   # 9件（往復・圧縮・暗号化・改ざん検出・多連装ほか）
```

## 土台との関係

- 形式と方式の土台はクウタル・メガクラウド v0.4.0
  （`~/workspace/kuutaru-megacloud/`）。本ライブラリは新規の置き場所に
  独立して作ってあり、既存の本番（ハルカ受け口・メガクラウドの
  データ保管先）には触れていない。
- 相違点: カプセル形式は v2（ブロックごとのフラグと格納長を追加）、
  適応圧縮を追加、S3互換ノード・仮キー認証・HTTP受け口・演算連装は
  本ライブラリには含めていない（メガクラウド側の担当）。
