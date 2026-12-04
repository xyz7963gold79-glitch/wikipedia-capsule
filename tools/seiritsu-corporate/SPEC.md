# 仕様書（SPEC）― 成立点認証システム・法人向け v0.1

この文書は、配布品にも含まれる公開の仕様です。
検証の仕組みを、受け取る側が自分の手で確かめられるように書きます。

## 1. 全体の形

- 発給側（組織の環境）：seiritsu_corp.py が台帳と認証書を管理する。
  署名用の秘密鍵は発給側の中だけにあり、外に出ない。
- 検証側（第三者）：verify_public.py と公開用バンドルだけで検証する。
  秘密鍵も、発給側への通信も要らない。

## 2. 台帳（ハッシュチェーン）

台帳は1行1レコードのJSON（ledger.jsonl）。各レコードの項目は次の通りで、
個人データは含まれない。

| 項目 | 意味 |
|---|---|
| seq | 0から単調に増える通し番号 |
| ts | 出来事の日時（JST、ISO形式） |
| event | org_init／product_register／certify／revoke |
| cert_no | 対象の認証書番号（無い出来事は空） |
| product_id | 対象の製品ID（無い出来事は空） |
| cert_hash | 認証書の内容ハッシュ（certify／revoke の時） |
| prev | 直前のレコードの hash |
| hash | このレコードのハッシュ |

hash の計算：

    hash = SHA-256( prev をASCII文字列にした物 || canonical(レコードから hash を除いた物) )

canonical は、JSONを「キーを辞書順・区切りは , と :・日本語はそのまま」
で並べたバイト列です。台帳の最後のレコードの hash が現在の root です。
1件でも書き換えると、それ以降の照合が全て崩れて検出できます。

## 3. 認証書

認証書はJSONファイル（certs/CERT-YYYY-NNNN.json）です。

| 項目 | 意味 |
|---|---|
| cert_no | 認証書番号（CERT-西暦-通し番号） |
| org | 発給した組織名 |
| product_id／product_name | 製品 |
| version | 版 |
| artifact.file_count | 成果物のファイル数 |
| artifact.files[] | 各ファイルの path（相対）・size・sha256 |
| artifact.manifest_sha256 | files 一覧全体の SHA-256（canonical のハッシュ） |
| issued_at | 発給日時 |
| issuer_unit／issuer_handler | 発給した部署コード・担当コード |
| note | 備考（任意） |
| ledger_seq | 台帳の certify レコードの seq |
| cert_hash | 認証書本体（cert_hash・verify_code・sig を除いた物）の SHA-256（canonical） |
| verify_code | cert_no + "-" + cert_hash の先頭12桁（大文字） |
| sig | 発給側の秘密鍵による HMAC-SHA-256（canonical が対象） |

成果物の集め方：フォルダを指定すると、その中を再帰的に集め、
パスはそのフォルダからの相対パス（/ 区切り）で記録します。
ファイルを指定すると、ファイル名だけをパスとして記録します。
一覧はパス順に並べます。

## 4. 公開用バンドル

export-public で書き出す public_bundle.json の中身：

- org（組織名）・exported_at・root
- records：台帳の全レコード（そのまま）
- cert_index：認証書の一覧（番号・製品・版・manifest_sha256・
  cert_hash・ledger_seq・verify_code・状態）

秘密鍵と認証書の sig は含まれません。

## 5. 第三者検証の手順（verify_public.py の実装どおり）

1. バンドルの records を最初から計算し直し、チェーンがつながり、
   最後の hash がバンドルの root と一致する事を確かめる
2. 認証書本体のハッシュを計算し直し、cert_hash と一致する事を確かめる
3. records の ledger_seq の位置に、その認証書の certify レコードが
   あり、cert_hash が一致する事を確かめる
4. その認証書番号の revoke レコードが無い事を確かめる
5. 成果物が手元にある場合は、ファイル一覧とハッシュを計算し直し、
   manifest_sha256 と一致する事を確かめる

検証コードだけの簡易確認では、cert_index の cert_hash 先頭12桁と
照合し、あわせて失効の有無を見ます。

## 6. 検証が示す範囲（正直な線引き）

- 示せる事：認証書が、その組織の改ざん検出つき台帳に記録されている事。
  成果物が認証書の記録と一致する事。失効していない事。
- 示せない事：組織その物の実在・身元。認証書の内容（完成の事実その物）
  の真偽。台帳の root を組織の公式な場所（ウェブサイト等）で公開し、
  受け取った側がその値と照合する運用をあわせると、台帳ごと差し替え
  られる余地を小さくできます。
- sig（HMAC）は発給側の内部検証でのみ使います。第三者は鍵を持たない
  ため、第三者検証はチェーンと root の照合で成り立っています。
