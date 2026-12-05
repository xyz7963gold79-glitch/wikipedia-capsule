# Lightning AI 接続部品（世界百科事典アプリ 索引づくり・再建造係）

世界版Wikipediaカプセル（348言語）の題名索引を、Lightning AI の無料Studioで
少しずつ作るための部品。全体の分業（取得係→再建造係→照合係→索引係→回収係）
の中で、主に一番重い「再建造」の段階を担う。

## 大事な前提（調査結果）

- 無料Studioは **4時間ごとの再起動が必須**。そのため1セッションを
  約3.5時間（既定の予算200分）とし、時間予算で区切って回す。
- 再起動しても作業が消えないよう、**このフォルダ一式を Studio の保存領域
  （永続化されるストレージ）に置く事**。一時領域に置くと、状態ファイルも
  建造途中のデータも消えてしまう。
- 照合（Merkleルート／SHA-256）が一致しない言語は索引を作らず、その言語
  だけ失敗として記録する（元のキットの決めどおり）。
- frwiki は本元の試行中のため対象外。キューに入っていても自動で飛ばす。
  本格稼働は frwiki の照合が一致してから（運用ルール）。

## 中身

| ファイル | 役割 |
|---|---|
| `lightning_session.py` | セッションランナー。キューを時間予算で区切りながら回し、状態を残す |
| `queue.txt` | 言語キュー（1行に1言語コード） |
| `bundle/` | 建造キット一式（zdot.py／world_build.py／build_index_remote.py／remote_build_one.py／remote_records.json）と時間予算つきランナー chunk_build_one.py。作業データ（langs／work／out）と状態ファイル（session_state.json）はここに出来る |
| `STATUS.json` | この部品の接続状態 |

## 登録（代表の手）

1. https://lightning.ai/ でアカウントを作る。
   **クレジットカードは不要**。登録には**電話番号が必要**（確認に使う）。
2. ログインできたら Studio を1つ作る（下記）。

アカウントの作成と電話番号の確認は代表本人が行う。この部品は登録を
代行しない。

## Studio の作り方

1. Lightning AI にログインし、「New Studio」で Studio を新規作成する。
2. 無料枠のマシンを選ぶ（GPUは不要。索引づくりは CPU の作業）。
3. Studio が開いたら、このフォルダ一式（lightning フォルダの中身）を
   Studio の保存領域にアップロードする。置き場所の例：
   `~/ais-index-lightning/`（lightning_session.py と bundle/ と queue.txt が
   同じ階層に並ぶ形）。
4. ターミナルで Python 3 が使える事を確認する（`python3 --version`）。
   zstandard は初回実行時にランナーが自動で入れようとする。

## 回し方

1. `queue.txt` に、作りたい言語コードを1行に1つ書く。
   大きい言語ほど時間がかかるので、1セッションで終わる量を目安に
   数言語ずつ入れる。
2. ターミナルで実行する:

   ```
   cd ~/ais-index-lightning
   python3 lightning_session.py
   ```

   既定はセッション予算200分・1回の区切り30分。変える場合は
   `--budget-min N`（セッション全体）と `--chunk-min N`（区切り）。
3. 動き方:
   - 言語ごとに chunk_build_one.py を区切って回す。区切りの予算が尽きた
     言語は「未完」になり、同じセッション内でも次の区切りで続きを建造する
     （world_build.py のブロック単位の再開機能を使う）。
   - セッション予算が尽きたら終了コード75で終わる。**状態は
     bundle/session_state.json に保存済み**なので、Studio を再起動した後、
     同じコマンドをもう一度打てば続きから再開する。
   - 成功した言語は bundle/out/ に索引と result-<言語>.json が出来る。
   - 照合不一致などの失敗は、その言語だけ「失敗」として記録し、キューは
     次へ進む。内訳は bundle/out/result-<言語>.json にある。

## 成果物の取り出し方

1. Studio のファイル画面で `bundle/out/` を開く。
2. 中のファイル（<言語>_index.sqlite／<言語>_segments.json／
   result-<言語>.json）をダウンロードする。
3. 本元（この機械）側では `collect_results.py --dir <フォルダ>` で
   取り込む。照合が全て一致した物だけが data/ に入る。

## 状態の見方

- `bundle/session_state.json`：言語ごとの状態
  （pending／in_progress／done／failed、試行回数、最後の終了コード）。
- 建造の途中経過そのものは `bundle/langs/<言語>.buildstate.json` に
  world_build.py が残す（ランナーが自動で使うので、手で触らない）。

## 注意

- 4時間の再起動間隔を超えて回し続けない事。予算200分はそのための余裕。
- ディスクを使う量は言語による（最大級の言語では材料と成果物で
  10GB前後）。queue には一度に大きな言語を並べすぎない事。
- 無料枠の条件は提供側の都合で変わり得る。
