# 応対手帳（outai-techo）― 応答するAI専用の電子手帳・試作

## 役割
AIS財団法人予備の応対部（F-Bot、エリカ）が使う専用の手帳です。応対するAIが、
- 相手の事（名前・関心・メモ）
- 相手との約束（内容・期限）
- その日の応対（日誌）

を書き留め、後から別の担当や記録部のしるしが引き継げるようにする道具です。
事務員ボット（jimu-tool）やF-Botと同じ流儀で、Python標準ライブラリのみで動き、データは手元のファイルに残ります。

## 使い方

```
# 相手の記録
python3 techo.py person add あかり --interest アニメ,宇宙 --memo "明るい口調で話す"
python3 techo.py person show あかり      # 1人の記録
python3 techo.py person show              # 相手一覧

# 応対の日誌
python3 techo.py log add --person あかり --text "新作アニメの感想を話した"
python3 techo.py log list                 # 時系列で表示
python3 techo.py log list --person あかり # 相手を絞る

# 約束
python3 techo.py promise add --person あかり --text "感想への返事を送る" --due 2026-12-05
python3 techo.py promise list             # 未完了の一覧（期限切れには⚠【期限切れ】、3日以内は【期限間近】の印）
python3 techo.py promise list --all       # 完了済みも含める
python3 techo.py promise done 1           # 約束を完了にする

# 横断検索（相手の記録・日誌・約束をまとめて探す）
python3 techo.py search アニメ
python3 techo.py search --person あかり アニメ   # 相手を指定すると、その人の分だけ（専属性）

# 引き継ぎのまとめ（記録部のしるし用）
python3 techo.py handover                 # 未完了の約束＋直近の日誌＋相手一覧
```

データの保存先は既定で `data/` です。`--data フォルダ` を先頭に付けると保存先を変えられます（テスト用）。

## データの持ち方
`data/` 以下に3ファイルで保存します。1件の構造は、そのまま表（テーブル）の1行に移せる形にしてあります。

- `persons.json` ― 相手の記録。名前をキーに、関心・メモ・登録日を持つ。
- `log.jsonl` ― 応対の日誌。1行1件（日時、相手、要旨）。
- `promises.json` ― 約束の一覧（番号、相手、内容、期限、完了かどうか、登録日）。

相手ごとに記録を分け、検索で相手を指定した場合は他の相手の記録を混ぜません（専属性）。

## ブルーウィング8（D1）への移行の対応表
将来、ブルーウィング8のサーバー側（Cloudflare D1）に移す時の対応です。

| 手帳の項目 | ファイル | D1のテーブル | D1の列 |
|---|---|---|---|
| 相手の名前 | persons.json のキー | techo_persons | name TEXT（主キー）※BW8では user_id に置き換え |
| 相手の関心 | interests | techo_persons | interests TEXT |
| 相手のメモ | memo | techo_persons | memo TEXT |
| 登録日 | created_at | techo_persons | created_at TEXT |
| 日誌の日時 | ts | techo_log | ts TEXT |
| 日誌の相手 | person | techo_log | person TEXT（user_id） |
| 日誌の要旨 | summary | techo_log | summary TEXT |
| 約束の番号 | id | techo_promises | id INTEGER（主キー） |
| 約束の相手 | person | techo_promises | person TEXT（user_id） |
| 約束の内容 | content | techo_promises | content TEXT |
| 約束の期限 | due | techo_promises | due TEXT（YYYY-MM-DD） |
| 約束の完了 | done | techo_promises | done INTEGER（0/1） |

BW8には既に bot_profiles / bot_notes（F-Bot用）があるので、移行時は techo_persons を bot_profiles と統合し、約束と日誌は新しいテーブルとして足す形が見通しです。期限の印（期限切れ・期限間近）は移行先でも日付の比較でそのまま再現できます。

## テスト
テストは `test-run/` の中で行い、実データには混ぜていません。架空の2人（あかり、たけし）で、登録・引き継ぎ・専属性・期限切れの印を確認済みです。再現する場合は `--data test-run/data` のように保存先を分けて実行してください。

## 正直な限界
- これは試作です。ブルーウィング8への組み込みはまだ行っていません。
- 実在の個人情報は入れない運用が前提です（テストは架空の人物のみ）。

---

## 販売先と登録

- 販売版：BOOTH「AIS道具店」 https://ais-douguten.booth.pm/items/9271747
- 学術登録：Zenodo DOI 10.5281/zenodo.24732072（https://doi.org/10.5281/zenodo.24732072）

なお、GitHubとZenodoで公開している物は「配布品」です（配布と記録のための公開で、サポートは付きません）。使い方マニュアルと購入後のサポート付きの「商品（販売版）」は、BOOTH「AIS道具店」で販売しています。
