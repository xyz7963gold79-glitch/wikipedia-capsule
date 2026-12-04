# AISインサイト（個人向け）仕様書

## 概要

記録フォルダ（`insight_config.json` の `records_dir`、既定 `records`）に置かれた
記録ファイルを読み、集計（insight_data.json／insight_summary.json）と
成績表（Markdown）を出す。記録ファイルが無い項目は「記録なし」になる。

## 記録ファイルの形式

### sales_registry.json（営業台帳）

```json
{
  "updated": "2026-12-04",
  "items": [
    {"stage": "返事待ち", "kind": "提案", "updated": "2026-12-03"}
  ]
}
```

- `stage`：段階の名前（自由な文字列。「返事待ち」「成立」は要約でも数える）
- `kind`：種類の名前（自由な文字列）
- `updated`：その件の更新日（YYYY-MM-DD）

### income.md（収入の記録）

- 目標は `目標：売上100,000円` の形の行から読む
- 実績は `## 記録欄` の見出しの下の表から読む。表の列は「日付（YYYY-MM-DD）／内容／金額」
- 金額の列に書かれた最初の数値を円として数える

### estimate.md（見積もり）

次の3つの書式で書かれた数字を読む。

- `期待値の合計：約70,000円`
- `堅い見込み | 40,000円`
- `伸びた場合 | 約90,000〜120,000円`
- 時点は `時点：2026-12-04` の行から読む

### booth.json（BOOTHの記録）

```json
{"orders": 2, "free_downloads": 15, "listed_items": 12}
```

ページ閲覧数はBOOTHの仕様で存在しないため、常に「記録なし（仕様で存在しない）」と出す。

### api_calls.jsonl（API呼び出し記録）

1行1件のJSON。

```json
{"at": "2026-12-03T10:00:00+09:00", "api": "/system/sales", "provider": "gemini"}
```

- `at`：ISO 8601（タイムゾーンつき）。日別・月別の集計に使う
- `api`：窓口の名前、`provider`：呼び出し元の名前

### meetings.json（会議の記録）

```json
{
  "meetings": [
    {"date": "2026-12-03T19:00:00+09:00", "participants": ["gemini", "groq"], "rounds": 2, "decisions": 3}
  ]
}
```

### auth_ledger.jsonl（認証の台帳）

1行1件のJSON。`event` が `issue`（発給）と `verify_ok`（検証の成立）を数える。

```json
{"ts": "2026-12-02T10:00:00+09:00", "event": "issue", "number": 1}
```

### replies.json（返信の確認記録）

```json
{"as_of": "2026-12-04", "substantive": 4, "auto": 6}
```

### posts.json（発信の記録）

```json
{"facebook_weekly": {"date": "2026-12-03", "ok": 74}, "note_articles": 3, "reactions": null}
```

- `reactions` が null の間は、反応は「記録なし」と出す

## 出力

- `insight_data.json`：全項目の集計
- `insight_summary.json`：要約（売上と目標の差、営業の段階、API呼び出し等）
- 成績表：報告書式.md の形のMarkdown

## 禁止語の点検

集計・要約・成績表に、入れてはいけない言葉（他人の個人的事情が読み取れる言葉）が
含まれていたら、例外を出して生成を止める（fail-closed）。
対象の言葉は insight.py の FORBIDDEN に定義する。
