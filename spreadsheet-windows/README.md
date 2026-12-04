# 表計算作成AI — Windowsアプリ試作

Microsoft Store 向け試作のためのビルド用リポジトリです。

- `spreadsheet_ai.py` — 本体（計算とファイル生成）
- `spreadsheet_app.py` — 画面版（Tkinter）と自己点検モード
- `run_tests.py` — 本体の動作テスト（全28件）
- `samples/` — 見本データ5件
- `make_assets.py` — MSIX 用アイコンの生成
- `AppxManifest.xml` — MSIX パッケージマニフェスト（試作用）
- `.github/workflows/build.yml` — Windows でのビルドと検証

push すると GitHub Actions（windows-latest）が動き、テスト、exe 化、
exe の実走確認、MSIX 化までを行って、成果物を Release に添付します。

注意: ここにある MSIX の署名は試作用の自己署名です。実際に
Microsoft Store へ提出する時は、提出時にストア側で署名されます。
