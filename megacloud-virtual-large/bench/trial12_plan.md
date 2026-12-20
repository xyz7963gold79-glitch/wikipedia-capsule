# 12コア試行 構成案（2026-12-20、代表の指示）

仮想大規模モデル（v0.5.0）の多連装の経路（コア）を12本にして試す。
試行は bench 側の追加だけで行い、本番の既定（DEFAULT_ROUTES・
engine_adapter の既定など）は変更しない。中心の統合と点検は
十諦論エンジン（integrator="jutai"）が担う。

## 現在の経路（6本、routes.ROUTES）

| # | 経路 | 担い手 | 種類 |
|---|---|---|---|
| 1 | gemini | Gemini（gemini-3.5-flash-lite、会話エンジン経由） | api |
| 2 | groq | Groq（openai/gpt-oss-20b、会話エンジン経由） | api |
| 3 | openrouter | OpenRouter（google/gemma-4-26b-a4b-it:free） | api |
| 4 | cloudflare | Cloudflare Workers AI（llama-4-scout-17b） | api |
| 5 | local | 手元の小モデル（Qwen2.5-1.5B、端末内） | local |
| 6 | local-grounded | 手元モデル＋出典引き（世界カプセル・要点層・教科書群） | local・出典 |

## 試行で足す経路（6本、bench/trial12_backend.py が実行時だけ登録）

| # | 経路 | 担い手 | 種類 |
|---|---|---|---|
| 7 | nvidia | NVIDIA NIM（nvidia/nemotron-3.5-lightning-30b-a3b） | api |
| 8 | groq-alt | Groq（openai/gpt-oss-120b、ヘルパー直接・別モデル） | api |
| 9 | groq-qwen | Groq（qwen/qwen3.8-27b、ヘルパー直接・別モデル） | api |
| 10 | openrouter-alt | OpenRouter（z-ai/glm-5.3:free、別モデル） | api |
| 11 | capsule | しおり（世界カプセル出典特化のパイプライン） | local・出典 |
| 12 | akari | あかり（手元モデル＋出典引き＋数値の守り） | local・出典 |

新経路のうち API 経路（7〜10）は、既定バックエンドと同じく
答える前に世界カプセルから材料を引き、引けたら材料を添えて
出典つきで答えさせる（第1段の標準化に合わせる）。

## 数え方の正直な線引き

- 提供者の系統で数えると 7系統（Gemini／Groq／OpenRouter／
  Cloudflare／NVIDIA／手元モデル系／カプセル系）。12という数は
  「モデルまたはパイプラインの単位」で数えた経路数である。
- 8・9 は 2（Groq）、10 は 3（OpenRouter）と同じ提供者
  アカウントの無料枠を分け合う（モデルは別、枠は共通）。
  Groq 系が 3モデルで一番厚い。11・12 は土台の手元モデルを
  5・6 と共有する（パイプラインは別）。

## 試したが組めなかった経路（12に数えない）

- Mistral: モデル一覧は引けるが、生成（chat）が HTTP 402
  （Payment Required）で使えない（2026-12-20 実測）。
- GitHub Models: catalog／chat とも応答が JSON でなく失敗
  （2026-12-20 実測）。ヘルパー側の接続が現在の提供側の形に
  合っていない疑い。直すのはこの試行の範囲外。
- Hugging Face: ヘルパーが読み取り専用（whoami／get）で、
  生成の受け口が無いため経路にできない。
- Gemini ヘルパー直接（当初案の gemini-alt）: モデル一覧は
  引けるが、生成（generateContent）が全モデルで HTTP 404
  （2026-12-20 実測、gemini-2.5-flash／同 flash-lite／
  gemma-4-26b-a4b-it で確認）。ヘルパー側の接続の問題と
  見られ、代替として groq-qwen を採った。
- NVIDIA の別モデル: llama-3.3-70b は 410 Gone（提供終了）、
  gemma-3-12b-it は 404、nemotron-3-ultra は 400、
  kimi-k3.1-pro は応答が遅く時間切れ（2026-12-20 実測）。
  使えたのは nemotron-3.5-lightning のみのため、NVIDIA は
  1経路だけにした。
- Groq の llama-3.3-70b-versatile: 現在のモデル一覧に無く
  失敗（提供終了）。代わりに qwen/qwen3.8-27b を採った。
- 会話ソフトウェア（conv_cli）: 内部の経路が 1〜5 と同じ
  会話エンジンのため、独立したコアとしては数えない。

## 分野の振り分けとの関係

試行では経路を明示指定するため、分野の方針（fields）より
明示指定が優先され、全質問を全12経路へ並列に投げる。
分野の判定自体は記録に残る。分野毎に経路を絞る運用は
本番側の仕事で、この試行の対象外。

## 物差し

bench/questions.json の9件に1件（日本で一番大きい湖）を
足した10件（bench/questions12.json）。現行構成
（DEFAULT_ROUTES 5本・jutai統合）と12コア構成を同じ質問群で
測り、正しさ（期待キーワード／分からない判定）・出典の有無・
所要時間を比べる。

### 測定時の除外（2026-12-20）

煙テストで OpenRouter が HTTP 429（利用枠の上限）を返した
ため、この試行では OpenRouter への追加の呼び出しを止めた。
測定は両構成から OpenRouter 系（openrouter／openrouter-alt）
を除いた同条件で行う（試行構成10本 対 現行構成4本）。
openrouter-alt の煙テスト結果は「枠の上限で回答不可」として
記録に残す。枠が回復した時に12本そろえた測定をやり直せる。
