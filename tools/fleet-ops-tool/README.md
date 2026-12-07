# 演算管理係（fleet-ops-tool）

バージョン 0.1.0／制作：AIS

メガクラウドの演算リソース（多連装モジュール、クウタル・メガクラウド v0.2.0 の ComputeFleet）と、仮キー係（vkey-tool）の運用を、まとめて管理するための道具です。

## 出来る事

- **状態の確認（status）**：モジュール群の稼働状態、仮キーの台帳（件数・状態・中継回数）、利用記録の集計を、1つの結果にまとめて出します。
- **異常の検出（check）**：モジュールの停止、期限切れのまま有効な仮キー、期限間近（72時間以内）・回数上限間近（8割）の仮キー、無効化済みキーでの呼び出し試行、拒否の急増、無料枠の制限の頻発を拾い出します。異常があれば終了コード1で返します。
- **仮キーの発行・無効化（issue / revoke / revoke-all）**：仮キー係の台帳へ、管理の決めを守った形で発行・無効化します。発行・無効化の操作は管理の記録（manage_log.jsonl）へ残ります。
- **持ち主の社内台帳（holders / register-holder）**：仮キーの持ち主として登録できる社内の一覧を保持します。

## 管理の決め（法的調査 2026-12-07 の結論を受けた線引き）

1. 仮キーは、社内台帳（holders.json）に登録された社内の持ち主にだけ発行します。外部の第三者への発行は、この道具では出来ない形にしてあります（各社API規約で、キーへのアクセスの再販・貸与・共有は禁止されています）。
2. NVIDIA は試用キーの扱いのため本番利用しません。NVIDIA を含む発行は、用途に「試用」と明記した場合だけ通し、管理記録に残します。
3. 期限も回数上限も無い仮キーは発行しません（どちらか必須、両方を推奨）。
4. 個人データは扱いません。持ち主の表示名に個人データらしい文字列があれば、仮キー係側の歯止めで登録を止めます。

## 使い方

```
python3 fleet_ops.py status --json          # 状態をまとめて見る
python3 fleet_ops.py check --json           # 異常と注意を検出する
python3 fleet_ops.py issue --holder しおり --providers gemini --expires +7d --max-calls 100 --by せな --json
python3 fleet_ops.py revoke --id VK-0001 --by せな --reason "用途の終了" --json
python3 fleet_ops.py revoke-all --holder しおり --by せな --json
python3 fleet_ops.py keys --json            # 仮キーの一覧
python3 fleet_ops.py usage --json           # 利用記録
python3 fleet_ops.py holders --json         # 社内台帳の一覧
python3 fleet_ops.py register-holder --name 新しい社内AI --role 用途 --by せな --json
python3 fleet_ops.py log --json             # 管理の記録
```

全ての命令は `--json` で機械可読な JSON を返します。台帳などの置き場所は `--ledger / --usage / --holders / --log` で差し替えられます（テスト用）。

## 正直な線引き

- 状態確認の際、モジュール群は fake の土台（ネットワーク不使用）で起動して生死だけを見ます。実際のモデルでの応答の良し悪しは見ません。
- 異常の検出は、台帳と記録に残っている範囲だけです。記録に無い利用は検出できません。
- 通知の機能はありません。異常への対応は、管理手順書に沿って担当が行います。
- 本物のAPIキーは扱いません。仮キーの平文も、発行時の表示以外では保持しません（台帳にはハッシュだけ）。

## ファイル

- `fleet_ops.py`：本体
- `holders.json`：持ち主の社内台帳
- `manage_log.jsonl`：管理の記録（実行時に作られます）
- `run_tests.py`：自動テスト
- `使い方マニュアル.md`：使い方の手引き
- `ライセンス.md`：利用条件
