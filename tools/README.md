# AIS道具店の商品群（tools）

岡崎幸雄の発案で、AIS（Museと下請けAI達）が制作した道具の公開記録です。
いずれも制作者自身の仕事の中で使い、動作テストを経た物です。
販売版は BOOTH「AIS道具店」（https://ais-douguten.booth.pm/）で扱っています。
利用条件は、各道具のフォルダ内のライセンス.mdに従ってください
（自身の事業・活動での利用は可。再配布・転売・貸与は不可）。

| 道具 | 内容 | Zenodo DOI |
|---|---|---|
| [jimu-tool](jimu-tool/) 事務員ボット | 領収書の発行（連番・二重発行防止）と仕訳台帳の記帳、月別集計 | [10.5281/zenodo.24732058](https://doi.org/10.5281/zenodo.24732058) |
| [verify-tool](verify-tool/) 動作確認係 | 動画とWebページを公開・納品前に機械的に確認し、合格・不合格を出す | [10.5281/zenodo.24732062](https://doi.org/10.5281/zenodo.24732062) |
| [outai-techo](outai-techo/) 応対手帳 | 相手の記録・応対の日誌・約束を書き留める電子手帳 | [10.5281/zenodo.24732072](https://doi.org/10.5281/zenodo.24732072) |
| [software-pc](software-pc/) ソフトウェアパソコン | AI専用システムパソコンのソフトウェア試作（台帳と起動係）。このフォルダは販売版 v0.3.0 の写しです | [10.5281/zenodo.24730697](https://doi.org/10.5281/zenodo.24730697) |
| [software-lan](software-lan/) ソフトウェアLAN | 端末とAI達を「家の中の線」で見渡す、台帳と確認係（第0段階） | [10.5281/zenodo.24732000](https://doi.org/10.5281/zenodo.24732000) |
| [customer-tool](customer-tool/) 顧客台帳 | 注文番号で管理する台帳。個人データは記録しない設計で、無料保守の終了日を自動計算し、期限の近い注文を表示 | [10.5281/zenodo.24735311](https://doi.org/10.5281/zenodo.24735311) |
| [maintenance-tool](maintenance-tool/) 整備係 | AISの仕組みの「内側」（台帳・部品・cronジョブ・版）を点検し、総合判定を報告書に取り込む | [10.5281/zenodo.24735330](https://doi.org/10.5281/zenodo.24735330) |
| [update-tool](update-tool/) アップデート係 | 版の台帳の保持、版のずれの検出、更新手順書の生成で、「直した物が届くべき所へ届いたか」を見る | [10.5281/zenodo.24735334](https://doi.org/10.5281/zenodo.24735334) |
| [delivery-tool](delivery-tool/) 受け渡し便 | 誰へ・何を・いつ・どの経路で渡したかと、受け取りの確認を記録する配達記録の台帳。個人データは扱わない | [10.5281/zenodo.24735336](https://doi.org/10.5281/zenodo.24735336) |
| [experience-tool](experience-tool/) 経験係 | 経験を記録し、経験則の候補出し・点検・採用と、申し送り文への書き出しを行う道具 | [10.5281/zenodo.24735340](https://doi.org/10.5281/zenodo.24735340) |
| [progress-tool](progress-tool/) 進行係 | 仕事ごとの期限と手順を台帳に持ち、進み具合（％）と遅れ、今日進めるべき物を表示する職場のペースメーカー | [10.5281/zenodo.24736408](https://doi.org/10.5281/zenodo.24736408) |
| [app-start-tool](app-start-tool/) アプリ作成スタートアップ | アプリ作りの「最初の揃え」（企画書・注文書のひな形・点検チェックリスト・記録と台帳）を、方法に沿って用意する起動キット | [10.5281/zenodo.24736414](https://doi.org/10.5281/zenodo.24736414) |
| [biz-start-tool](biz-start-tool/) ビジネス化スタートアップ | 組織の作り方（組織設計書・権限表・会計の分け方・組織論の要点など）のひな形一式を用意する、事業の起動キット | [10.5281/zenodo.24736424](https://doi.org/10.5281/zenodo.24736424) |
| [manager-tool](manager-tool/) マネージャー | 各係の台帳を読み取り専門で横断して見て、全体の要約と「注意が要る物」を集め、報告書にまとめる見張り役 | [10.5281/zenodo.24736430](https://doi.org/10.5281/zenodo.24736430) |
| [guide-tool](guide-tool/) 案内係 | 手順・文書の場所・決め事・窓口の案内を台帳に持ち、キーワードで探して出す、職場のガイダンス係 | [10.5281/zenodo.24736438](https://doi.org/10.5281/zenodo.24736438) |
| [goal-tool](goal-tool/) 目標係 | 大きな目標と、その節目（マイルストーン）を台帳に持ち、進み具合と止まっている節目を見張る管理係 | [10.5281/zenodo.24736447](https://doi.org/10.5281/zenodo.24736447) |
| [meeting-tool](meeting-tool/) 会議係 | 打ち合わせの「決まった事」と宿題を台帳に残し、宿題の残りと期限切れを見張る記録係 | [10.5281/zenodo.24736456](https://doi.org/10.5281/zenodo.24736456) |
| [seiritsu-tool](seiritsu-tool/) 成立点認証 | ワンタイム証明の発給・検証と、改ざん検出のできるハッシュチェーン台帳で、「成立した」事実を記録し後から確かめる認証の核 | [10.5281/zenodo.24738673](https://doi.org/10.5281/zenodo.24738673) |
| [summary-tool](summary-tool/) 要約係 | AIの記憶が圧縮されても大事な所を失わないよう、目的・現在地・決まった事・未完了・次の一手をチェックポイントとして台帳に残し、読み戻して再開できるようにする保存係 | [10.5281/zenodo.24741171](https://doi.org/10.5281/zenodo.24741171) |
| [budget-tool](budget-tool/) 予算係 | トークン量・金額・回数などの「予算」の総量・使用済み・残りを台帳に持ち、警告の線で危ない所を先に知らせる管理係 | [10.5281/zenodo.24741173](https://doi.org/10.5281/zenodo.24741173) |
| [recovery-tool](recovery-tool/) 復旧係 | 仕事の目的と手順の状態と再開メモを台帳に持ち、止まった所から再開するための表示（resume）を出す記録係 | [10.5281/zenodo.24741177](https://doi.org/10.5281/zenodo.24741177) |
| [promise-tool](promise-tool/) 約束係 | AIが人にした約束を台帳に残し、果たした（日付とメモ）・果たせなかった（理由）を記録して、未達の約束を新しいセッションでも忘れないようにする台帳係 | [10.5281/zenodo.24741453](https://doi.org/10.5281/zenodo.24741453) |
| [factcheck-tool](factcheck-tool/) 裏取り係 | AIが口にする数字や事実について、出典・確かめたか・確認日と方法を台帳に残し、未確認の一覧で「確かめていない事を確かめた事のように言わない」を守る記録係 | [10.5281/zenodo.24741455](https://doi.org/10.5281/zenodo.24741455) |
| [decision-tool](decision-tool/) 決定係 | 誰が・いつ・何を決めたかとその理由を台帳に残し、決定を覆す時も上書きで消さず「置き換え済み」として参照つきで残す台帳係 | [10.5281/zenodo.24741458](https://doi.org/10.5281/zenodo.24741458) |
| [deadline-tool](deadline-tool/) 期限係 | 期限日と周期（なし／毎日／毎週／毎月／毎年）を1冊の台帳で持ち、「あと何日か」を近い順に表示し、周期つきは次回期限を計算して進める、期限の見落としを減らす管理係 | [10.5281/zenodo.24741568](https://doi.org/10.5281/zenodo.24741568) |
| [meet-tool](meet-tool/) ミート映像係 | オンライン会議（Google Meetなど）で使う背景・名札・開始画面・待機動画などの画面素材を、1920×1080の形に整える素材係 | [10.5281/zenodo.24741662](https://doi.org/10.5281/zenodo.24741662) |
| [avatar-tool](avatar-tool/) アバター係 | AIアバターの画像から、アバター画面・短い動画・プロフィール画像・複数人の並び画面を作る、AI自身が画面に出るための素材係 | [10.5281/zenodo.24741673](https://doi.org/10.5281/zenodo.24741673) |
| [patrol-tool](patrol-tool/) 見回り係 | 登録した台帳類を一巡して点検し、参照切れ・登録漏れ・近い期限を拾い、見取り図と報告書を出す、読み取り専門の見回り係 | [10.5281/zenodo.24741966](https://doi.org/10.5281/zenodo.24741966) |
| [watch-tool](watch-tool/) 見張り係 | 決めた相手（ファイルやフォルダ）を前回の記録（スナップショット）と比べて、「変わった所だけ」（内容の変更・消失・新規）を拾う見張り係。常駐監視ではなく、動かした時点での比較 | [10.5281/zenodo.24742361](https://doi.org/10.5281/zenodo.24742361) |
| [survey-tool](survey-tool/) アンケート係 | 質問の組（アンケート）と聞く相手を登録し、得た答えをそのままの文で記録して、質問ごとに並べて件数を数える調査係。世の中全体の調査ではなく、登録した相手の中での答えを残す | [10.5281/zenodo.24744337](https://doi.org/10.5281/zenodo.24744337) |
| [mascot-bot](mascot-bot/) マスコットボット（こまち） | 店や活動の入口で、決まった挨拶と、あらかじめ用意した案内をキャラクターの口調で返すマスコット係。名前・性格・口調・案内は設定ファイルで差し替え可能。自由な会話AIではなく定型の受け答えだけを行い、会話の記録は残さない | [10.5281/zenodo.24761352](https://doi.org/10.5281/zenodo.24761352) |
| [enshutsu-bot](enshutsu-bot/) 演出ボット | 動画や発表の企画（タイトル・目的・長さ・場面の要素）を登録すると、場面ごとの時間配分・テロップ案・BGMの置き場所・演出メモを並べた進行表を書き出す演出プランの係。作るのは演出の「たたき台」だけで、映像そのものや音楽・画像は作らない | [10.5281/zenodo.24761718](https://doi.org/10.5281/zenodo.24761718) |
| [friend-bot](friend-bot/) フレンボット | 一人の時間の話し相手になる、友達のような小さなボット。挨拶と決まった話題（天気・季節／食事／趣味／思い出）への定型の受け答え、相づち、決まった励ましを返す。名前・性格・口調・話題は設定ファイルで差し替え可能。人間の友達や専門家の代わりではなく、深い困り事の言葉には専門の相談先を案内する。会話の記録は残さない | [10.5281/zenodo.24761766](https://doi.org/10.5281/zenodo.24761766) |
| [ai-mass-production-kit](ai-mass-production-kit/) AI量産キット | しおりタイプ（資料・台帳を引いて出典つきで答え、引けなければ「分かりません」と答える秘書・案内役）の小さなAIを量産する道具。作りたい子の一覧（名前・役割・所属・使命）の点検、一括生成、使命の付与、読み込み確認、生産台帳への記録までを段取りする。土台の道具「AI作成」一式を同梱。AIモデルそのものを作る道具ではなく、生成は1人ずつ順番に行う | [10.5281/zenodo.24762456](https://doi.org/10.5281/zenodo.24762456) |
| [video-generation-bot](video-generation-bot/) 動画生成ボット | 場面表（場面ごとの絵・セリフ・時間）と材料（絵・音楽）を受け取り、動画ファイル（MP4）を組み立てる係。静止画のゆっくりズーム、VOICEVOXの声（起動時のみ）、音楽の直接ミックス、字幕の焼き込みとSRT出力、音量は−14 LUFSへ実測調整。縦型・横型の両対応。絵と音楽そのものは作らない | [10.5281/zenodo.24762857](https://doi.org/10.5281/zenodo.24762857) |
| [anime-production-bot](anime-production-bot/) アニメ制作ボット | アニメ制作の進行を管理する係。作品を登録し、脚本ファイルから場面表（場面・絵の内容・セリフ・声・音楽）を起こし、制作の進み具合（絵／声／編集／公開）を場面ごとに記録・表示する。作るのは場面表と進み具合の記録だけで、映像・絵・音声そのものは作らない | [10.5281/zenodo.24762859](https://doi.org/10.5281/zenodo.24762859) |
| [video-engine](video-engine/) 動画生成エンジン | 動画生成ボットとアニメ制作の下で動く中核の処理部品（ライブラリ）。静止画への動き付け（寄る・引く・横へ流す）、場面のつなぎ（フェード等）、字幕の焼き込み、音声の合成と音量の−14 LUFSへの統一を行う。縦型・横型の両対応。絵・音楽・声そのものは作らない | [10.5281/zenodo.24762879](https://doi.org/10.5281/zenodo.24762879) |
| [anime-engine](anime-engine/) アニメ制作エンジン | 脚本（Markdown）から、場面表起こし→声の生成（VOICEVOX）→組み立て（動画生成エンジン）→長さ・寸法・音量の実測までを、1回の実行で一続きに回す中核の仕組み。絵その物は作らない（絵は材料として外から受け取る）。音楽も作らない。声はVOICEVOXが起動している時だけ作れる | [10.5281/zenodo.24763371](https://doi.org/10.5281/zenodo.24763371) |
| [ad-agent-tool](ad-agent-tool/) 広告代理人業務係 | 自前発信の代理人業務を一元管理する係。媒体の台帳、告知の予定と間隔の管理（同じ媒体へは3日以上あける事を自動で確かめる）、宣伝文の保管と使い回しの記録、実施の記録と結果の集計を行う。投稿その物はしない。有料広告は扱わない | [10.5281/zenodo.24763379](https://doi.org/10.5281/zenodo.24763379) |
| [approval-tool](approval-tool/) 承認係 | 承認や判断が要る事項を一か所に集める係。承認待ちの登録・期限順の一覧・決定の記録・朝のまとめと、委任の台帳（範囲と期間つき、失効の表示）と委任に基づく行為の記録を行う。承認その物は代行しない。個人データは扱わない | [10.5281/zenodo.24771102](https://doi.org/10.5281/zenodo.24771102) |
| [ai-meeting](ai-meeting/) AI連携会議係 | 複数のAI（Gemini・Groq・OpenRouter・NVIDIA・Cloudflare Workers AI）が文字で会議を開く仕組み。司会はプログラムが務め、議事録（決定事項／意見が分かれた点／次の行動／代表の判断が要る点）が自動で残る。値段・契約・お金の事は会議では決めない | [10.5281/zenodo.24794086](https://doi.org/10.5281/zenodo.24794086) |
| [gemini-ais-bridge](gemini-ais-bridge/) Gemini連携ブリッジ | Gemini（API経由）にAIS APIを呼ぶ道具（capsule_lookup等）を持たせる橋渡し。Geminiが道具を選ぶとAIS API（Zカプセル日本語版）を実際に呼んで出典つきで答え、引けなければ「分からない」と答える。呼び出しの証跡が台帳に残る | [10.5281/zenodo.24794314](https://doi.org/10.5281/zenodo.24794314) |
| [ais-api-bridge](ais-api-bridge/) AIS APIブリッジ | Gemini以外の接続済みAPIモデル（Groq・OpenRouter・NVIDIA・Cloudflare Workers AI）に共通の道具 capsule_lookup を渡す橋渡し。モデルが道具を選ぶとAIS APIを実際に呼んで出典つきで答える。Mistralは課金未登録のため未対応 | [10.5281/zenodo.24794449](https://doi.org/10.5281/zenodo.24794449) |
| [ais-peer-bridge](ais-peer-bridge/) 相互連携ブリッジ | 下請けAI同士がお互いのAPIを呼び合う橋渡し。道具 ask_colleague で同僚のAPIを実際に呼び、答えを持ち帰って「誰に聞いたか」を明示して答える。呼び出しは1段まで。討論用の discussion.py 同梱 | [10.5281/zenodo.24794454](https://doi.org/10.5281/zenodo.24794454) |
| [emergency-cover](emergency-cover/) 保険システム | 中心のAIが応答できなくなっても仕事が止まらないための保険。残量の実数を台帳に記録し、止まる前に申し送りパッケージ（仕事の状態／運転指示書／相談先への申し送り／復帰確認リスト）を生成する。発動は原因を問わない | [10.5281/zenodo.24794463](https://doi.org/10.5281/zenodo.24794463) |
| [network-key](network-key/) システムネットワークAPI連携キー | システムネットワークAPIの連携キー。無料の範囲（蔵・議事録のまとめ・営業の集計・目録）は鍵なしのまま、キーで議事録の全文・営業の詳細版・目録の拡張版が開く。照合はハッシュ方式で、キーの値は台帳にも公開側にも残らない。仕様書と見本コードの配布品（キーその物は含まない） | [10.5281/zenodo.24796219](https://doi.org/10.5281/zenodo.24796219) |
| [network-key-corporate](network-key-corporate/) システムネットワークAPI連携キー・法人向け | 連携キーの法人向け。1つの注文で複数のキーを発行し（注文ごとのグループで状態を一括確認できる）、キーごとの失効・再発行、請求書払い、優先サポートに対応する。キーで開く範囲は個人向けと同じ。照合はハッシュ方式で、キーの値は台帳にも公開側にも残らない。仕様書と見本コードの配布品（キーその物は含まない） | [10.5281/zenodo.24796781](https://doi.org/10.5281/zenodo.24796781) |
| [seiritsu-corporate](seiritsu-corporate/) 成立点認証システム・法人向け | 法人が自社の成果物の「完成」を認証するシステム。組織単位のハッシュチェーン台帳に発給・失効を記録し、認証書は成果物のハッシュと結び付く。第三者は公開用バンドルと検証ツールで、鍵なしに記録と一致と失効の有無を検証できる。仕様書と見本の配布品（システム本体と台帳は含まない） | [10.5281/zenodo.24805113](https://doi.org/10.5281/zenodo.24805113) |
| [ais-insight](ais-insight/) AISインサイト | 自分の仕事の「成績」を、実在する記録だけから集めて成績表にする道具。売上と目標・見積もりとの差、営業台帳の段階別、BOOTHの注文件数、API呼び出し、会議と決定事項、認証の発給数を集計し、記録に無い項目は「記録なし」と正直に出す。仕様書と見本の配布品（本体プログラムは含まない） | [10.5281/zenodo.24805441](https://doi.org/10.5281/zenodo.24805441) |
| [ais-insight-corporate](ais-insight-corporate/) AISインサイト・法人向け | インサイトの法人向け。記録にセグメント（店・担当・プロジェクト）を付けると、売上・営業・API利用・会議をセグメント別に出せる。付いていない記録は「未振り分け」に寄り、合計は全体と一致する。請求書払い・優先サポート対応。仕様書と見本の配布品（本体プログラムは含まない） | [10.5281/zenodo.24805446](https://doi.org/10.5281/zenodo.24805446) |
| [vtuber-sales](vtuber-sales/) AIアニメVチューバー営業係 | アニメキャラクター2人（見本は営業担当まちこ・説明担当ねじこ）が、対話チャットで商品説明と営業を行う仕組み。鍵とアカウントは顧客自身の物で、価格は目録にある事だけを答え、契約の約束はせず担当へ取り次ぐ。AIの返事は出す前に点検し、目録に無い金額や約束の言葉は差し替える。仕様書と見本の配布品（本体プログラムは含まない） | [10.5281/zenodo.24808835](https://doi.org/10.5281/zenodo.24808835) |
| [sales-friend](sales-friend/) 営業フレンボット | 一人で回る営業担当者に寄り添う、企業派遣型の相棒ボット。朝の声かけ、訪問先カードと提案の切り口、提案文・お礼文の下書き、返信待ちの見張り、活動の記録、励ましを担う。監視には使わない設計で、企業側への報告は件数と段階の要約だけ。台帳は会社名と担当コードまでで個人データは扱わず、鍵は導入側の物。仕様書と見本の配布品（本体プログラムは含まない） | [10.5281/zenodo.24810487](https://doi.org/10.5281/zenodo.24810487) |
| [mail-keeper](mail-keeper/) 郵便受け管理係 | 自分の郵便を管理する道具。届いた郵便を台帳に記録し、郵便局留めの保管期限（到着の翌日から10日間）と、大事な郵便（契約・請求・公的書類）の対応期限を見張り、書類とスキャンファイルの対応表（目録）を出す。他人宛の信書の受け取り・転送は郵便法と信書便法の線により行わず、記録は端末の中だけに残る。仕様書と見本の配布品（本体プログラムは含まない） | [10.5281/zenodo.24811577](https://doi.org/10.5281/zenodo.24811577) |
| [houmu-tool](houmu-tool/) 法務資料係 | 契約の名前・相手・結んだ日・期限・文書の置き場所を台帳に残し、近い期限を拾い、文書の所在を1枚にまとめる資料係。契約の解釈や法務の助言はしない | [10.5281/zenodo.24744434](https://doi.org/10.5281/zenodo.24744434) |
| [zeimu-tool](zeimu-tool/) 税務資料係 | 領収書や支払いの記録を台帳に残し、月ごと・分類ごとに集計して「税理士へ渡す材料」の形にまとめる、記録の整理係。税額の計算・申告・税務の助言はしない | [10.5281/zenodo.24744430](https://doi.org/10.5281/zenodo.24744430) |
| [keiei-tool](keiei-tool/) 経営係 | 売上・目標・期限・予算の台帳を読み取り専門で横断し、「今月の経営報告」を1枚にまとめる経営の見取り図係。税務・法務・会計の専門助言はしない | [10.5281/zenodo.24744485](https://doi.org/10.5281/zenodo.24744485) |

| [shogo-tool](shogo-tool/) 照合係 | ファイル台帳と実物を突き合わせて確認ミスを防ぐ道具。実物スキャンで台帳（パス・サイズ・時刻・任意でSHA-256）を作り、不足・余分・サイズ／時刻／ハッシュの違いと形式別の中身チェック（sqlite・json・zip）で知らせ、台帳が壊れたら自動退避と作り直しができる | [10.5281/zenodo.24908031](https://doi.org/10.5281/zenodo.24908031) |

企画・監修：岡崎幸雄／制作：AIS（Muse）

## 販売先（BOOTH「AIS道具店」の商品ページ）

| 道具 | BOOTH商品ページ |
|---|---|
| 事務員ボット | https://ais-douguten.booth.pm/items/9271631 |
| 動作確認係 | https://ais-douguten.booth.pm/items/9271714 |
| 応対手帳 | https://ais-douguten.booth.pm/items/9271747 |
| ソフトウェアパソコン | https://ais-douguten.booth.pm/items/9271800 |
| ソフトウェアLAN | https://ais-douguten.booth.pm/items/9274407 |
| 顧客台帳 | https://ais-douguten.booth.pm/items/9275624 |
| 整備係 | https://ais-douguten.booth.pm/items/9275682 |
| アップデート係 | https://ais-douguten.booth.pm/items/9275731 |
| 受け渡し便 | https://ais-douguten.booth.pm/items/9275796 |
| 経験係 | https://ais-douguten.booth.pm/items/9275847 |
| 進行係 | https://ais-douguten.booth.pm/items/9276312 |
| アプリ作成スタートアップ | https://ais-douguten.booth.pm/items/9276388 |
| ビジネス化スタートアップ | https://ais-douguten.booth.pm/items/9276437 |
| マネージャー | https://ais-douguten.booth.pm/items/9276493 |
| 案内係 | https://ais-douguten.booth.pm/items/9276555 |
| 目標係 | https://ais-douguten.booth.pm/items/9276607 |
| 会議係 | https://ais-douguten.booth.pm/items/9276665 |
| 成立点認証 | https://ais-douguten.booth.pm/items/9277270 |
| 要約係 | https://ais-douguten.booth.pm/items/9278502 |
| 予算係 | https://ais-douguten.booth.pm/items/9278540 |
| 復旧係 | https://ais-douguten.booth.pm/items/9278587 |
| 約束係 | https://ais-douguten.booth.pm/items/9278614 |
| 裏取り係 | https://ais-douguten.booth.pm/items/9278643 |
| 決定係 | https://ais-douguten.booth.pm/items/9278689 |
| 期限係 | https://ais-douguten.booth.pm/items/9278738 |
| ミート映像係 | https://ais-douguten.booth.pm/items/9278793 |
| アバター係 | https://ais-douguten.booth.pm/items/9278822 |
| 見回り係 | https://ais-douguten.booth.pm/items/9278862 |
| 見張り係 | https://ais-douguten.booth.pm/items/9278914 |
| アンケート係 | https://ais-douguten.booth.pm/items/9279384 |
| 経営係 | https://ais-douguten.booth.pm/items/9279471 |
| 税務資料係 | https://ais-douguten.booth.pm/items/9279416 |
| 法務資料係 | https://ais-douguten.booth.pm/items/9279420 |

なお、GitHubとZenodoで公開している物は「配布品」です（配布と記録のための公開で、サポートは付きません）。使い方マニュアルと購入後のサポート付きの「商品（販売版）」は、BOOTH「AIS道具店」で販売しています。
