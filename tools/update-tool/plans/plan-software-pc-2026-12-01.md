# 更新手順書：ソフトウェアパソコン

（2026-12-01 生成。アップデート係 update_check.py --plan software-pc）

現在の版：社内版 0.2.0
／販売版 0.2.0
／Zenodo 0.2.0（DOI 10.5281/zenodo.24730356）

## 手順

- [ ] 1. 社内版（ai-pc）を変更し、版を上げる
- [ ] 2. versions.json の写しを新しい版に直す
- [ ] 3. `python3 update_check.py` を回し、影響範囲（版のずれ）を確認する
- [ ] 4. 販売パッケージ（your_files/販売パッケージ/ソフトウェアパソコン）のファイルを差し替え、ZIP を作り直す
- [ ] 5. ZIP の中身と版が社内版と一致することを確かめる（update_check.py で再確認）
- [ ] 6. Zenodo へ新版を出す（※公開は指示と承認を受けてから。自動では行わない）
- [ ] 7. 状態ファイル（your_files/販売パッケージ/ソフトウェアパソコン/zenodo-state.json）の版と DOI を更新し、公開 API で published を確認する
- [ ] 8. BOOTH の商品ファイルを差し替える（※ブラウザでの手作業。商品ページ: https://ais-douguten.booth.pm/items/9271800）
- [ ] 9. 整備係（maintenance-tool/maint.py）を回し、台帳と実物のずれが無いことを確かめる

