# 計算機ソフトウェア（索引づくりの分散計算）

世界百科事典アプリの索引づくりを、借りられる全ての計算資源に
分散して回すソフトウェア一式。設計は `DESIGN.md`。

## 司令塔の使い方

前提：`env -u PYTHONNOUSERSITE PYTHONPATH=/home/hatch/.local/lib/python3.12/site-packages`

```
python3 computer.py status            全体の進み具合と接続状態
python3 computer.py plan              配分の計画（plan.json）
python3 computer.py work fetch   --worker local-1 --limit 5
python3 computer.py work rebuild --worker local-1 --budget-min 120
python3 computer.py work verify  --worker local-1
python3 computer.py work index   --worker local-1
python3 computer.py collect           索引の回収（data/ へ）
python3 computer.py test sgwiki       点検：1言語を全係通し
python3 computer.py dispatch-github   Actions 用の発注書を作る
```

本格稼働は frwiki の照合が一致してから（ゲート）。`work` は
ゲートが閉じている間は何もしない。`test` は点検用に1言語だけ
ゲートの外で回せる。

## 接続部品（connectors/）

各フォルダに、その計算資源への接続部品と `STATUS.json`
（用意できた／点検済み／未接続の区別）が入っている。

| フォルダ | 計算資源 | 役割 |
|---|---|---|
| github_actions | GitHub Actions | 再建造係の本命（最大20本程度） |
| kaggle | Kaggle 無料枠 | 再建造係の補助（2本程度） |
| codespaces | GitHub Codespaces | 再建造係の補助（月60時間まで） |
| colab | Google Colab 無料枠 | 再建造係の補助（見張りが要る） |
| lightning | Lightning AI 無料枠 | 再建造係の補助（4時間区切り） |
| aws | AWS 無料プラン | 再建造係の補助（6か月限り・未接続） |
| circleci | CircleCI 無料枠 | 1時間分割の再建造係（月クレジット内） |
| termux | 代表の端末3台 | 小さい言語142件の全係担当 |

## 共通部品（common/）

- `chunk_build_one.py`：時間予算つき建造ランナー。建造キットと
  同じフォルダに置いて使う。予算が尽きたら終了コード75で抜け、
  再実行で続きから進む。
