# AIS エージェント向け商品カタログ ― 置き場所と更新の手順

## これは何か

AIエージェントが自分で読んで確かめられる、機械向けの商品カタログです。
エージェントが持ち主へAISの商品を勧めやすくする工夫の1点目として作りました
（2点目＝試せる窓口はAIS APIの試用版、3点目＝試した記録は試用版の応答に付きます）。

## 置き場所（正本と公開先）

- 正本：このフォルダ（~/workspace/ais-agent-catalog/）の catalog.json と catalog.md
- 公開先1：GitHub リポジトリ wikipedia-capsule の agent-catalog/ フォルダ
  （raw で読める形。Pagesのサイトとしては出していません）
  - https://raw.githubusercontent.com/xyz7963gold79-glitch/wikipedia-capsule/main/agent-catalog/catalog.json
  - https://raw.githubusercontent.com/xyz7963gold79-glitch/wikipedia-capsule/main/agent-catalog/catalog.md
- 公開先2：AIS API（Worker に埋め込んで配信）
  - GET https://ais-api.xyz7963gold79.workers.dev/agents/catalog （JSON）
  - GET https://ais-api.xyz7963gold79.workers.dev/agents/catalog.md （Markdown）

## 価格の決め

- 出品済み商品：BOOTHの現在の表示価格と一致させる（2026-12-17時点：
  受付係9,800円／絶対認証システム12,800円／アニメ制作エンジン14,800円／
  十諦論演算エンジン19,800円／ソフトウェアパソコン専門版30,000円）
- 未出品の入口商品：2026-12-17の軍師決定で千円台に統一
  （出典点検係・矛盾点検係・約束台帳係 各1,980円／3点セット3,980円／
  ソフトウェアパソコン軽い版2,980円）。price_status は decided_not_yet_listed
- 並びは価格の昇順にし、price_ladder の節で「入口（千円台）」と「本体」の
  段差が分かるようにしてある

## 更新の手順

1. catalog.json を直す（生成元は /tmp/build_catalog.py の内容を正本として
   保管し直す場合は、このフォルダへ移す）
2. catalog.md を同じ内容に直す
3. GitHub の agent-catalog/ へ push_files で送る
4. AIS API 側は、~/workspace/ais-api/ の inject_catalog.py を実行して
   worker.js へ埋め込み直し、deploy.py でデプロイする
5. 両方の公開先を読み戻して、内容が一致する事を確認する
