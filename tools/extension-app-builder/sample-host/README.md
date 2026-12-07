# 見本の本体アプリ「ミニホスト」

拡張アプリ作成ソフトウェアの試作に同梱する、小さな見本の本体側アプリです。
拡張の差し込み口（ホストAPI v1）の形を、実際に動く物として示します。

## 使い方

```
python3 mini_host.py help        中核コマンドと拡張コマンドの一覧
python3 mini_host.py version     本体の版とホストAPIの版
python3 mini_host.py echo 文     文をそのまま出す（フック拡張で加工される）
python3 mini_host.py extensions  読み込めた拡張と、失敗した拡張と理由
python3 mini_host.py selftest    本体だけの動作確認（拡張の有無で出力不変）
```

## 差し込み口の約束

- 本体は起動時に `extensions/` フォルダ内の拡張を読み込みます。
- 拡張は `extension.json`（宣言）と `extension.py`（本体）で成り、
  `extension.py` の `register(host)` が呼ばれます。
- 拡張が使える窓口は `register_command` / `register_hook` / `log` /
  `api_version` だけです。フックは `startup` と `transform_echo` の2つ。
- 拡張の読み込みに失敗しても本体は止まらず、理由が記録されます。
- 本体の中核コマンド（help / version / echo / extensions / selftest）は
  拡張から上書きできません。
- `host.json` が本体の宣言です（api_version・中核コマンド・拡張の置き場）。
  拡張アプリ作成ソフトウェアの install / uninstall はこれを読みます。
