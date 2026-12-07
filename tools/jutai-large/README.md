# 十諦論・大規模AI（jutai-large）

十諦論アーキテクチャを、層ごとに分かれた部品（モジュール）として実装し直した開発の置き場所。
開発計画は ~/workspace/your_files/十諦論・大規模AI開発計画-2026-12-05.md。
設計図は一念三千法門（十界×十界互具×十如是×三世間）。一巡を一念として扱い、
十層は互いの物差しを内に含む形にし、五蘊の段は三世間のうち五陰世間に当たる段として置く。
現在の段階：第4段（演算エンジン化）まで実装済み。バージョン 0.4.0。

## 構成

- providers.py ― 土台モデルの差し替え窓口。
  Gemini・Groq・OpenRouter・NVIDIA は既存の接続ヘルパー経由で切り替え可能。
  Cloudflare は生成用ヘルパーが無いため未接続（呼ぶと理由を返して止まる。正直な線引き）。
  制限（429）にかかったら再試行せず止まる。それ以外の一時的失敗は最大3回まで再試行する。
- layers/ ― 層別モジュール
  - input_layer.py：入力層（第1〜5識）。加工せず受け取る。
  - goun.py：五蘊の段（色・受・想・行・識）。第3段で追加。入力が経験として
    立ち上がる過程を明示する段で、入力層の直後・蔵層の前に置く。
    「想」で名付けた主題は蔵引きの手がかりになり、「識」で束ねた
    「受け取られた問い」は三諦へ渡る。設定で有効にした時だけ動く
    （既定は無効）。設計は 五蘊モジュール設計書.md を参照。
  - kura.py：蔵層（第8識）。内の蔵（knowledge.md）を文字2-gramで引くのに加え、
    第2段で世界カプセル（AIS API のタイトル引き）との併用ができる。
  - capsule.py：世界カプセル接続。土台モデルにタイトル候補だけを出させ、
    AIS API の /capsule/lookup で引き、出典（記事タイトル／データベース／DOI）を付ける。
  - reason.py：処理層（第6識）。三諦で下書きを作る。カプセルの抜粋がある時は、
    事実は抜粋だけを根拠にするよう指示する。
  - check.py：点検層（第7識）。偏りを点検する。別の土台を割り当てると「別のモデルによる点検」になる。
    第3段で、指摘の有無をプログラム側で取り出して記録し、清浄層へ明示して渡すようにした（台帳 prop-004）。
  - purify.py：清浄層（第9識）。尊厳の物差しで確かめ、直す。
  - root.py：根本層（第10識）。「宇宙である事」「事実である事」を根本に仕上げる。
- pipeline.py ― 実行順に束ねる：入力→蔵→三諦→点検→清浄→根本→回答。
  五蘊の段が有効な時は、入力の直後に五蘊が入る
  （入力→五蘊→蔵→三諦→点検→清浄→根本→回答）。
  段ごとに別の土台を割り当てる設定（多段構成）を受ける。
  カプセル有効時、どちらの蔵からも材料が引けない質問には、モデルに推測させず
  プログラム側で「分からない」と返す。カプセルの出典は回答の末尾に必ず付ける。
- evolution.py ＋ evolution-ledger.json ― 進化の仕組み。
  記録（実行の自動記録）→振り返り（弱点の一覧）→改良案→点検（規則点検）→採用。
  点検を通った改良案だけが採用にできる。本体が自分を書き換える事はない
  （採用された案の適用は軍師の別作業で、その結果を台帳に追記する）。
  第3段で、実行記録に五蘊の段の土台も残すようにし（prop-003）、
  エラー記録からも改良案の候補が出るようにした（prop-005）。
  カプセルで引けなかった時の切り分け（知識の不足／取得エラー）も
  記録に残る（prop-002、capsule.py と kura.py）。
- config.example.json ― 設定の見本（カプセル有効＋五蘊有効＋点検だけ Groq に割り当てた多段構成）。
- jutai_large.py ― 実行入口（--capsule でカプセル併用、--goun で五蘊の段を有効化、実行は台帳へ自動記録）。
- knowledge.md ― 蔵（jutai-architecture の物を複製）。
- 五蘊モジュール設計書.md ― 第3段の設計書（五蘊の教義整理と10層との対応、位置づけの判断）。
- jutai_engine/ ― 演算エンジン（第4段で追加）。十諦論の処理を、再利用できる
  部品として呼び出すための統一した呼び出し口。JutaiEngine.compute（一巡の演算）、
  perceive／answer（部分演算：入力→五蘊／材料→三諦→点検→清浄→根本）、
  stages()（十層と段の対応表）。処理の中身は pipeline／layers が担い、二重開発はしていない。
  コマンドライン入口（python3 -m jutai_engine）と、標準入出力の JSON 行 API
  （serve モード）も持つ。設計は 演算エンジン設計書.md を参照。
  しおり（capsule-ai）の心は、このエンジンの部分演算を通して大規模版を使う形に
  改めた（jutai_heart.py、公開関数と例外の意味は従来どおり）。
- 演算エンジン設計書.md ― 第4段の設計書（エンジンの形・呼び出し口・現状維持の判断3点）。
- tests/ ― 自動テスト（疑似モデル＋疑似 fetch、ネットワークなし）。第1段〜第4段で全56件。
- results/ ― 実地確認の記録。

## 使い方

    python3 jutai_large.py "質問"
    python3 jutai_large.py "質問" --config config.example.json
    python3 jutai_large.py "質問" --provider groq
    python3 jutai_large.py "質問" --capsule
    python3 jutai_large.py "質問" --goun

出力は JSON（回答／層の記録／設定）。

演算エンジンとしての使い方（第4段）：

    python3 -m jutai_engine "質問" [--capsule] [--goun] [--provider fake]
    python3 -m jutai_engine serve        # 標準入出力の JSON 行 API

ライブラリとして：

    from jutai_engine import JutaiEngine
    engine = JutaiEngine()                      # 設定は dict／JSON ファイルでも渡せる
    result = engine.compute("質問")             # 一巡の演算 → EngineResult
    ctx = engine.perceive("質問")               # 部分演算：入力層→五蘊の段
    result = engine.answer(ctx, 材料, citation=出典)  # 部分演算：三諦→点検→清浄→根本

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
  第3段の五蘊の組み込みも、教義の整理と設計への組み込みであり、土台の訓練ではない。
- 五蘊の「受」は、問いが何を求めているかの感じ取りとして実装しており、
  機械に感情や苦楽があるという主張ではない。
- 第9識・第10識の物差しは指示文として与える価値基準であり、出力を形式的に保証する仕組みはない。
- 点検層は別のモデルに割り当てる事で独立性は上がるが、第三者の人間の検証ではない。
- 進化の点検は規則による点検（根拠の実在・具体性・自己書き換えの有無）であり、
  改良案の良し悪しそのものを保証するものではない。
- 検証の記録は results/ に、良い結果も悪い結果もそのまま残す。
