# 十諦論・大規模AI（jutai-large）

十諦論アーキテクチャを、層ごとに分かれた部品（モジュール）として実装し直した開発の置き場所。
開発は段階分けで進めている（第1段：層別モジュール化と土台の差し替え／
第2段：カプセル接続と多段構成の標準化／第3段：評価の拡大と公開）。
現在の段階：第2段まで実装済み。制作：AIS。
ここで公開している物は「配布品」です（配布と記録のための公開で、サポートは付きません）。
利用条件は同梱のライセンス.mdに従います。

## 構成

- providers.py ― 土台モデルの差し替え窓口。
  Gemini・Groq・OpenRouter・NVIDIA は既存の接続ヘルパー経由で切り替え可能。
  Cloudflare は生成用ヘルパーが無いため未接続（呼ぶと理由を返して止まる。正直な線引き）。
  制限（429）にかかったら再試行せず止まる。それ以外の一時的失敗は最大3回まで再試行する。
- layers/ ― 層別モジュール
  - input_layer.py：入力層（第1〜5識）。加工せず受け取る。
  - kura.py：蔵層（第8識）。内の蔵（knowledge.md）を文字2-gramで引くのに加え、
    第2段で世界カプセル（AIS API のタイトル引き）との併用ができる。
  - capsule.py：世界カプセル接続。土台モデルにタイトル候補だけを出させ、
    AIS API の /capsule/lookup で引き、出典（記事タイトル／データベース／DOI）を付ける。
  - reason.py：処理層（第6識）。三諦で下書きを作る。カプセルの抜粋がある時は、
    事実は抜粋だけを根拠にするよう指示する。
  - check.py：点検層（第7識）。偏りを点検する。別の土台を割り当てると「別のモデルによる点検」になる。
  - purify.py：清浄層（第9識）。尊厳の物差しで確かめ、直す。
  - root.py：根本層（第10識）。「宇宙である事」「事実である事」を根本に仕上げる。
- pipeline.py ― 実行順に束ねる：入力→蔵→三諦→点検→清浄→根本→回答。
  段ごとに別の土台を割り当てる設定（多段構成）を受ける。
  カプセル有効時、どちらの蔵からも材料が引けない質問には、モデルに推測させず
  プログラム側で「分からない」と返す。カプセルの出典は回答の末尾に必ず付ける。
- evolution.py ＋ evolution-ledger.json ― 進化の仕組み。
  記録（実行の自動記録）→振り返り（弱点の一覧）→改良案→点検（規則点検）→採用。
  点検を通った改良案だけが採用にできる。本体が自分を書き換える事はない
  （採用された案の適用は軍師の別作業で、その結果を台帳に追記する）。
- config.example.json ― 設定の見本（カプセル有効＋点検だけ Groq に割り当てた多段構成）。
- jutai_large.py ― 実行入口（--capsule でカプセル併用、実行は台帳へ自動記録）。
- knowledge.md ― 蔵（jutai-architecture の物を複製）。
- tests/ ― 自動テスト（疑似モデル＋疑似 fetch、ネットワークなし）。第1段・第2段で全28件。
- results/ ― 実地確認の記録。

## 使い方

    python3 jutai_large.py "質問"
    python3 jutai_large.py "質問" --config config.example.json
    python3 jutai_large.py "質問" --provider groq
    python3 jutai_large.py "質問" --capsule

出力は JSON（回答／層の記録／設定）。

## 進化の台帳の使い方

    python3 evolution.py review [--out 報告書.md]
    python3 evolution.py propose
    python3 evolution.py submit prop-001
    python3 evolution.py check prop-001
    python3 evolution.py adopt prop-001 --by 軍師 --note "点検済み"
    python3 evolution.py list

## テスト

    python3 -m unittest discover -s tests -v

## 正直な線引き

- 土台は既存の大きなモデル（各社の無料API）であり、モデルその物を学習させる開発ではない。
- 第9識・第10識の物差しは指示文として与える価値基準であり、出力を形式的に保証する仕組みはない。
- 点検層は別のモデルに割り当てる事で独立性は上がるが、第三者の人間の検証ではない。
- 進化の点検は規則による点検（根拠の実在・具体性・自己書き換えの有無）であり、
  改良案の良し悪しそのものを保証するものではない。
- 検証の記録は results/ に、良い結果も悪い結果もそのまま残す。
