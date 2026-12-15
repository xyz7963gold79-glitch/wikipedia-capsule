# サンクチュアリAI 統括プログラム（shared_llm.py）

サンクチュアリAI（ニューハイパー・マルチモーダル共有LLM）の振り分け層
（版 0.2.0）。設計書は
~/workspace/your_files/ニューハイパー・マルチモーダル共有LLM-2026-12-15/設計書.md、
試験結果は同フォルダの 試験結果.md。ロゴも同フォルダ
（sanctuary-ai-logo.png／sanctuary-ai-logo.svg／sanctuary-ai-logo-dark.svg）。

## 使い方

```
python3 shared_llm.py --status [--json]
python3 shared_llm.py --evolve-report [--json]
python3 shared_llm.py "質問" [--mode auto|tool|knowledge|education|chat|ensemble]
                             [--tool deadline|budget|dandori|kioku|summary|dict|megacloud]
                             [--provider gemini|groq|openrouter|nvidia|cloudflare]
                             [--level ハルカの段階] [--json]
```

- auto の振り分け（CLAUDE_RULESET 版1.0）：道具の合図 → 該当する係
  （R1）／学びの言葉 → ハルカ（R2）／知識の問いの形 → しおり（R3）／
  それ以外 → 単独モデル（R4、既定 Gemini）。
- ensemble は Gemini・Groq・OpenRouter へ並行に聞き、統合役
  （Gemini）が Claude の定めた統合手順で束ねる。統合の実施者は
  synthesis_by に明記される（Claude本人ではない）。
- 全応答は点検 review() を通り、結果が応答と sanctuary_review.jsonl に
  残る。--evolve-report は記録を集計し、規則見直しの候補を出す。

## 公開・登録

- GitHub：https://github.com/xyz7963gold79-glitch/wikipedia-capsule/tree/main/sanctuary-ai
- Zenodo（版0.2.0、2026-12-15登録）：DOI 10.5281/zenodo.25239001
  （概念DOI 10.5281/zenodo.25239000、https://zenodo.org/records/25239001 ）
