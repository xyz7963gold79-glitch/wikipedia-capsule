# 経験係（experience-tool）

経験を記録し、そこから経験則を取り出して、点検して採用し、AI達とシステムへ反映していくための道具です。
本人の言葉では「経験則によって、AI達とシステムを少しずつ良くしていく」ための仕組みです。

## 回す循環

1. **経験の記録**（`add`）：いつ・何が起きたか・どう対応したか・結果（成功／失敗／その他）・教訓を、台帳（`experiences.json`）へ記録します。
2. **経験則の候補出し**（`propose`）：同じ種類の経験が複数たまったら、「〜の時は〜する」という経験則の候補としてまとめます（台帳は `rules.json`）。
3. **点検と採用**（`submit` → `adopt`／`defer`）：候補を点検待ちにし、点検を通った物だけを採用にします。状態は「候補→点検待ち→採用／見送り」で管理し、採用された則には根拠になった経験への参照が残ります。
4. **反映の書き出し**（`export`）：採用済みの経験則を、AI達への申し送り文（Markdown）として書き出します。ai-creator のモジュールや AGENTS.md へ移すのは、人の手で行います。

## 正直な線引き

- これは、AIの頭脳そのものが自動で賢くなる仕組みでは**ありません**。経験を貯めて則にし、点検して反映する、人の組織の成長と同じ形です。
- 採用の判断は、軍師（Muse）の点検制です。この道具が、AI達の性格や決めを勝手に書き換えることはありません。
- `export` が書き出すのは申し送り文の下書きです。移すかどうかは、軍師と本人が決めます。

## 使い方

```
python3 exp.py add --category 公開確認 --event "何が起きたか" --action "どう対応したか" --result 成功 --lesson "教訓" --source "出典"
python3 exp.py list [--category 種類]
python3 exp.py search キーワード
python3 exp.py propose [--min 2]
python3 exp.py rules [--status 採用]
python3 exp.py rule-add --text "〜の時は〜する" --category 種類 --based-on exp-001,exp-002
python3 exp.py set-text rule-001 整えた本文
python3 exp.py submit rule-001
python3 exp.py adopt rule-001
python3 exp.py defer rule-001 --note 見送りの理由
python3 exp.py export [--out 書き出し先]
```

## 近い道具との役割分担

- **経験係（この道具）**：学びの蓄積。経験→経験則→反映の循環を回す。
- **整備係（maintenance-tool）**：状態の点検。部品・台帳・cron・版のずれを見る。
- **アップデート係（update-tool）**：版の実施。社内版と販売版の版の台帳と、更新の手順書を作る。

経験係で採用された則が、道具や手順の直しにつながる場合は、実施はアップデート係と整備係の側で行います。経験係は「何を学んだか」を持ち、直しの実施そのものは持ちません。

## 台帳

- `experiences.json`：経験の台帳（id・日付・種類・起きた事・対応・結果・教訓・出典）
- `rules.json`：経験則の台帳（id・種類・本文・下書き・状態・根拠の経験・作成日・更新日・備考）
- `adopted-rules.md`：`export` の書き出し先（既定）

版：0.1.0（2026-12-02）


---

## 販売先と登録

- 販売版：BOOTH「AIS道具店」 https://ais-douguten.booth.pm/items/9275847
- 学術登録：Zenodo DOI 10.5281/zenodo.24735340（https://doi.org/10.5281/zenodo.24735340）

なお、GitHubとZenodoで公開している物は「配布品」です（配布と記録のための公開で、サポートは付きません）。使い方マニュアルと購入後のサポート付きの「商品（販売版）」は、BOOTH「AIS道具店」で販売しています。
