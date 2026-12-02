# 整備係（maintenance-tool）

AISの仕組みの「内側」を点検する係。メンテナンスアプリ第1版。
設計書は `~/workspace/your_files/メンテナンスアプリ・設計書.md`。

見張り係（security-tool）が「外向き」（期限・公開ページ）を見るのに対し、
整備係は「内向き」（台帳・部品・cronジョブ・指示文・版）を見る。
整備係は見張り係を部品の1つとして呼び出し、総合判定を報告書に取り込む。
ソフトウェアLANの確認係（ai-lan/lan.py）も呼び出し、ノードの状態（件数と内訳）を報告書に取り込む。

## 構成

| ファイル | 役割 |
|---|---|
| `maint.py` | 本体。点検を集めて報告書を出す |
| `registry.json` | 整備係の台帳。cronジョブのあるべき姿と既知の問題 |
| `cron-snapshot.json` | cron.list の書き出し（エージェントが更新する） |
| `reports/` | 報告書（日付つき＋ latest-report.md） |

## 使い方

```bash
python3 maint.py                 # 全点検（見張り係・ソフトウェアLANの呼び出し込み）
python3 maint.py --skip-security # 見張り係を省略
python3 maint.py --skip-lan      # ソフトウェアLANの確認を省略
```

- 終了コード：異常があれば 1、注意のみ・全て正常なら 0。
- 第1版は点検と報告まで。自動で直すことはしない。

## スナップショットの更新

cronの実状態はプログラム単体では読めないため、エージェントが
cron.list を実行し、cron-snapshot.json を書き直す。2日以上古い
スナップショットは、報告書で「注意」になる。


---

## 販売先と登録

- 販売版：BOOTH「AIS道具店」 https://ais-douguten.booth.pm/items/9275682
- 学術登録：Zenodo DOI 10.5281/zenodo.24735330（https://doi.org/10.5281/zenodo.24735330）

なお、GitHubとZenodoで公開している物は「配布品」です（配布と記録のための公開で、サポートは付きません）。使い方マニュアルと購入後のサポート付きの「商品（販売版）」は、BOOTH「AIS道具店」で販売しています。
