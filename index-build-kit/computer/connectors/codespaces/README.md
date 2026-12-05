# GitHub Codespaces接続部品（再建造係の補助）

世界百科事典アプリの題名索引づくりを GitHub Codespaces の無料枠に分散する
ための一式。状態は `STATUS.json` を参照（現在は「用意できた・未接続」＝
部品の用意までで、実サービスでの実行はまだしていない）。

## 中身

| ファイル | 役割 |
|---|---|
| `.devcontainer/devcontainer.json` | Codespace の定義。Python 3.12、起動後に `zstandard` を入れる |
| `run_codespace.py` | 言語キューを時間予算つきで回すランナー。冒頭の `LANGS` を書き換える |
| `bundle/` | 建造キット一式のコピー（remote-kit の中身＋ `chunk_build_one.py`） |
| `STATUS.json` | この接続部品の状態 |
| `README.md` | このファイル |

## 置き場所（前提）

このフォルダ一式を GitHub リポジトリに置く前提で作ってある。
置き方の目安:

- `.devcontainer/devcontainer.json` はリポジトリのルートの
  `.devcontainer/` に置く（Codespaces が自動で読む場所）。
- `run_codespace.py` と `bundle/` はリポジトリ内の同じフォルダに並べて置く。
- 候補リポジトリは wikipedia-capsule（キットの置き場所と同じ）。
  実際にどのリポジトリへ置くかは代表の判断で決める。

## Codespaceの開き方

1. GitHub で対象リポジトリを開く。
2. 緑の「Code」ボタン →「Codespaces」→「Create codespace on main」。
3. 機械の種類は **2コア** を選ぶ（無料枠の持ちが一番良い。下の注意参照）。
4. 起動後、自動で Python 3.12 の環境と `zstandard` が用意される
   （postCreateCommand）。
5. ターミナルで:
   - `python3 run_codespace.py --status`（残り時間の目安の確認）
   - `run_codespace.py` 冒頭の `LANGS` に言語を書いてから
     `python3 run_codespace.py`（実行。`--budget-min 240` のように
     今回の予算も指定できる）
6. 成果物は `bundle/out/` に出る（索引・`result-<db>.json`・
   `summary-codespaces.json`）。Codespace は消すと中身も消えるため、
   終わったら成果物をこの機械側へ持ち帰り、
   `python3 ~/workspace/world-capsule-app/collect_results.py --dir <フォルダ>`
   で取り込む。

## 枠の注意（無料枠）

- 無料枠は **月120コア時間**。2コアの機械なら壁時計で月60時間、
  4コアなら月30時間にしかならない。機械は2コアを選ぶ。
- `run_codespace.py` は `usage_state.json` に当月の使用見込みを記録し、
  残り時間の目安を表示する。予備30分を残して止まる形にしてある。
  ただしこれは目安であり、実際の使用量は GitHub の
  Settings → Billing で確認する事。
- Codespace は止め忘れると枠を消費し続ける。作業が終わったら
  必ず停止する（自動停止の既定は30分無操作）。
- 無料枠を超えると課金の対象になり得る。カード登録が要る手順は
  この部品には入れていない。課金設定の変更は代表本人の判断で行う。

## 終了コードの読み方

0=成功 / 3=照合不一致 / 4=本体の照合不一致 / 2=取得・建造の失敗 /
75=予算切れで未完（ランナーが残り時間の範囲で続きを回し、
終わらなければ次回の実行で buildstate から再開する）。

## 残る代表の手（本格稼働まで）

- 置き先のリポジトリの決定と、この一式をそこへ置く事の承認。
- 初回の Codespace 作成（GitHub 画面での操作）。
- frwiki の試行の照合が一致するまでは本格稼働しない（運用ルール）。
