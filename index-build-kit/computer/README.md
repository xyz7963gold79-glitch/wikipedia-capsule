# 計算機ソフトウェア（索引づくりの分散計算）

バージョン 0.2.0（2026-12-06）

世界百科事典アプリの索引づくりを、借りられる全ての計算資源に
分散して回すソフトウェア一式。設計は `DESIGN.md`。

## 目玉：リサイクル計算（0.2.0 で追加）

無料枠の計算資源は、時間の区切りで止まったり、枠を使い切ったりと、
断続的にしか使えない物が多い。リサイクル計算は、そういう
止まりやすい計算資源をつないで、長い仕事を完走させるための仕組み。

- 担当を固定しない。司令塔が持つ共有の仕事キューから、空いた
  リソースが次の仕事（1言語 × 次の1段階）を1つずつ受け取る。
  終わったリソースへ、同じ計算の続きを立て続けに流し込む
- 長い段階（再建造）が時間予算で未完に終わったら、途中状態を
  「継ぎ手包み」にしてキューへ戻す。次に受け取ったリソースは、
  どの機械でも包みを開けて続きから再開できる
- 引き継いでも中身は変わらない。途中状態は内容由来の値だけ
  （ブロック証明＝内容の SHA-256、到達位置）で、照合は中身の
  証明（記事数・本文バイト数・Merkleルート）で決めるため、
  別リソースが完成させても証明は一致する。合成ダンプ
  （40,000記事）での動作確認では、別キットへ引き継いで完走した
  完成品の証明が、中断なしの基準建造と完全一致した
  （`test_recycle.py`、全11件合格）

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

リサイクル計算（`recycle.py`）：

```
python3 recycle.py next --worker <名前>            次のチケットを1枚受け取る
python3 recycle.py work --worker <名前> [--slice-min N] [--loop-min N]
                                                   終わるたびに次を受け取り続ける
```

仕事の優先順位は、再建造の「続き」（途中状態がある物）が最優先。
再建造が未完に終わると途中状態は自動で継ぎ手包み
（`yard/<言語>/handoff/`）になり、キューへ戻る。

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
