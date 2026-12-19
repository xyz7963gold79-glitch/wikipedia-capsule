# kuutaru — クウタル技術のPythonライブラリ

クウタル・メガクラウド（v0.4.0）の仕組みを、他のプログラムから
`import` して使えるPythonパッケージとして切り出したものです。
狙いは、Pythonでの情報処理（知識・データの格納、圧縮、暗号化、
出典・証明つきの取り出し、多連装の振り分け）を効率化する部品に
することです。

- 置き場所：`~/workspace/kuutaru-python/`（パッケージ本体は `src/kuutaru/`）
- 版：0.4.0（0.3.0で MegaStore を追加。設計は `docs/1TBストレージ設計.md`。0.4.0で経路カプセル（relay）を追加。設計は `docs/経路の再解釈.md`）
- ライセンス：CC BY 4.0（無償提供。`LICENSE` 参照）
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

# 鍵の保管の定型（0.2.0）: パスフレーズで包んだ鍵ファイル。
# 鍵その物は平文では書かれない
crypto.save_key_file("./key.json", key, "合言葉")
v3 = Vault.with_key_file("./secret-data", "./key.json", "合言葉")

# 大きなデータは逐次（ストリーミング）で。全体をメモリに載せない
v.put_file("大きなファイル", "./big.bin", source="...")
data = b"".join(v.get_stream("大きなファイル"))

# 削除と掃除（0.2.0）
v.delete("鍵つき")          # マニフェストと全複製を消す
v.collect_garbage()         # どの索引からも参照されないカプセルを掃除

# 多連装: 領域ごとの Vault への振り分け
f = Fleet("./fleet-data", domains=["理科", "国語", "社会"])
f.put("天気", b"...", source="...", domain="理科")
data, report = f.get("天気")      # report["domain"] に担当領域が入る

# 1TB規模の大規模格納（0.3.0）: 区間（セグメント）に割って
# 複数シャードへ振り分け、容量の集計と上限の管理まで行う
from kuutaru import MegaStore
ms = MegaStore("./mega-data", n_shards=4,
               total_capacity_bytes=1 << 40)   # 合計1TBを宣言
ms.put_file("大きな資料", "./big.bin", source="...")
print(ms.stats()["total_used_bytes"])          # 実測の使用量
```

## API一覧

### Vault（保管庫）
| メソッド | 働き |
|---|---|
| `Vault(base_dir, n_nodes=4, replication=2, key=None, compress=True)` | 置き場所を開く（無ければ作る） |
| `put(name, data: bytes, source="")` | 格納。受領書（大きさ・SHA-256・格納量・カプセル数）を返す |
| `put_file(name, path, source="")` / `put_text(name, text, source="")` | ファイル／文字列の格納（put_file は逐次に読む） |
| `put_stream(name, chunks, source="")` | バイト列の反復子から逐次に格納（0.2.0）。全体をメモリに載せない |
| `get(name)` | `(data, report)` を返す。複製を照合し、全体のSHA-256まで確認した取り出し |
| `get_data(name)` / `get_text(name)` | データだけ／文字列で取り出す |
| `get_stream(name)` | 取り出しの逐次形（0.2.0）。復元したブロックを順に返す反復子 |
| `verify(name)` | 全カプセルの全複製を照合（組み立てはしない。暗号化データでも鍵なしで可） |
| `prove(name)` | 証明書（出典・全体ハッシュ・カプセルごとのMerkleルート・照合結果） |
| `delete(name)` | マニフェストと全カプセルの全複製を消す（0.2.0）。再格納時の置き残しも自動で片づける |
| `collect_garbage()` | どのマニフェストからも参照されていないカプセルを掃除する（0.2.0） |
| `Vault.with_key_file(base_dir, key_file, passphrase)` | パスフレーズで包んだ鍵ファイルから開く（0.2.0） |
| `list()` | 格納済みの一覧 |

### Fleet（多連装）
| メソッド | 働き |
|---|---|
| `Fleet(base_dir, domains=[...], **vault_kw)` | 領域ごとのVault群 |
| `put(name, data, source="", domain=None)` | 領域指定、または名前のハッシュで決定的に振り分け |
| `get(name, domain=None)` / `get_data(...)` | 領域が分からなくても全領域から探せる |
| `delete(name, domain=None)` | 担当領域で削除する（0.2.0） |
| `verify(name, ...)` / `prove(name, ...)` / `list()` | 担当領域へ中継（一覧は全領域分） |
| `route(name)` | 名前がどの領域へ行くか |

### MegaStore（大規模格納、0.3.0）
1オブジェクトを区間（既定64MiB）に割り、各区間をシャード（Vault の
組）へ逐次に格納する。目次（カタログ）は区間の単位でだけ持ち、
カプセルの目次は各シャードの Vault に任せる。設計と正直な線引きは
`docs/1TBストレージ設計.md`。

| メソッド | 働き |
|---|---|
| `MegaStore(base_dir, shards=None, n_shards=4, total_capacity_bytes=None, segment_bytes=64MiB, segment_replicas=1, **vault_kw)` | 置き場所を開く。vault_kw は各シャードの Vault へ渡す |
| `put / put_stream / put_file / put_text` | 区間に割って逐次に格納。容量が足りなければ `QuotaError` で、途中分は片づけてから返す |
| `get / get_data / get_text / get_stream` | 区間を連番順に取り出す（get_stream は逐次形。全体の照合つき） |
| `verify(name, full=False)` | 区間ごとに ok / degraded / missing を数える（full=True で全複製まで） |
| `prove(name)` | 証明書（カタログの写し＋区間ごとの grand_total＋照合結果） |
| `delete(name)` | 全区間の全置き場所とカタログを消す |
| `collect_garbage()` | 各シャードの置き残しを掃除する |
| `stats()` | シャードごとの容量・使用量・空きと全体の集計（使用量は実測の積み上げ） |
| `list()` | 格納済みの一覧 |

### 経路カプセル（relay、0.4.0）
あかりと仮想大規模モデルが使う各経路（無料API経路・手元の出典引き）の
呼び出しと受け渡しを、要求・材料・応答の3種類のカプセルとして扱う
再解釈の層。設計と正直な線引きは `docs/経路の再解釈.md`。

| メソッド | 働き |
|---|---|
| `RouteCapsuleStore(base_dir, vault=None)` | 経路カプセルの置き場（Vault の上に3種類の入れ方・取り方を定める） |
| `put_request(route, messages, source, field=None, mode=None)` / `get_request(name)` | 経路への入力の格納・照合つき取り出し |
| `put_material(route, material, source=None)` / `get_material(name)` | 出典引きの材料（題名・引用・本文）の格納・取り出し。出典は省略時に引用その物 |
| `put_response(route, response, source=None, material_names=None, request_name=None)` / `get_response(name)` | 経路の出力の格納・取り出し（材料・要求への参照つき） |
| `verify(name)` / `prove(name)` / `list(kind=None)` | 照合・証明・一覧（Vault の写し） |
| `wrap_backend(backend, store, source)` | 既存のバックエンド `(route_key, messages) -> (本文, モデル名, 出典の列)` を、カプセルで受け渡す形に包む（戻りは4要素、4番目にカプセルの参照） |

### その他
- `kuutaru.crypto`: `generate_key()`、`key_to_text()` / `key_from_text()`、
  `encrypt_block()` / `decrypt_block()`（AES-256-GCM）、
  `save_key_file()` / `load_key_file()`（パスフレーズで包む鍵ファイル、
  0.2.0）、`key_from_env()`（環境変数から鍵を読む、0.2.0）
- `kuutaru.codec`: 四値ブロック分割と総和トークンZ、適応圧縮
- 例外: `KuutaruError` / `NotFoundError` / `IntegrityError` / `CryptoError`
  / `QuotaError`（0.3.0、容量の上限で格納できない時）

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
  圧縮形で格納する適応方式。見本（0.2.0から先頭・中央・末尾の
  多点見本、判定は軽い設定）で効きを先に測り、効かないデータには
  全体の圧縮試行をしない。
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

## v0.2 の実測（2026-12-17、このVM・共有CPUで実走）

`python3 bench/bench_v02.py` の結果（`bench/results-v02.json`）。
時間は旧形と新形を交互に5回ずつ測った中央値。

- 見本判定の当たり外れ: 評価集合60ブロック（5種類×12）で、
  v0.1 の判定の誤り 24件 → v0.2 は 0件。判定の合計時間も約3分の1。
- put 時間と格納量:

| データ | v0.1 put | v0.2 put | 格納量（v0.1 → v0.2） |
|---|---|---|---|
| 日本語テキスト 686,400B | 0.108s | 0.097s | 0.40% → 0.40% |
| ランダム 1MiB | 0.194s | 0.098s | 100% → 100% |
| 混在（先頭ランダム・後半テキスト）2MiB | 0.218s | 0.574s | 100% → 13.04% |
| 混在（先頭テキスト・後半ランダム）2MiB | 2.215s | 2.005s | 89.03% → 89.03% |

  混在（先頭ランダム）の行は、v0.1 が圧縮を取りこぼしていた所を
  v0.2 が圧縮する形で、put は遅くなる代わりに格納量が約7.7分の1
  になった（トレードオフ）。
- メモリ（24MiBの格納、tracemalloc の peak、格納のみ）:
  圧縮なしでは一括形 約42.5MB → 逐次形 約18.4MB。逐次形の peak は
  データ量を 12MiB / 24MiB と変えても約18.4MB で変わらない
  （カプセルの組み立て分で決まる）。圧縮ありでは、lzma.compress
  （preset 6）1回の呼び出し自体の一時的な割り当て（実測
  約97.6MB、呼び出しごとに解放）に支配され、一括形 約122.9MB /
  逐次形 約99.8MB。

## テスト

```
python3 run_tests.py   # 31件（往復・圧縮・暗号化・改ざん検出・多連装・逐次・削除・鍵ファイル
                       #  ＋ MegaStore の多区間往復・容量管理・区間複製・大規模の等価試験ほか）
```

## 土台との関係

- 形式と方式の土台はクウタル・メガクラウド v0.4.0
  （`~/workspace/kuutaru-megacloud/`）。本ライブラリは新規の置き場所に
  独立して作ってあり、既存の本番（ハルカ受け口・メガクラウドの
  データ保管先）には触れていない。
- 相違点: カプセル形式は v2（ブロックごとのフラグと格納長を追加）、
  適応圧縮を追加、S3互換ノード・仮キー認証・HTTP受け口・演算連装は
  本ライブラリには含めていない（メガクラウド側の担当）。
