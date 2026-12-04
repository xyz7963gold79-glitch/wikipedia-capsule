# AISインサイト・法人向け 仕様書

## 概要

記録フォルダ（`insight_config.json` の `records_dir`、既定 `records`）に置かれた
記録ファイルを読み、集計（insight_corp_data.json／insight_corp_summary.json）と
成績表（Markdown）を出す。記録ファイルが無い項目は「記録なし」になる。
個人向け（AISインサイト）の記録形式に、セグメントの次元を足した物。

## セグメント

### segments.json（セグメントの定義）

```json
{
  "segments": [
    {"id": "honten", "name": "本店"},
    {"id": "shiten", "name": "支店"}
  ]
}
```

- `id`：記録に付ける短い識別子（英数字とハイフン推奨）
- `name`：成績表に出す表示名

### 記録への付け方

- `sales_registry.json` の各件に `"segment": "honten"` を足す
- `income.md` の記録欄の表に4列目「区分」を足し、セグメントの id を書く
- `api_calls.jsonl` の各行に `"segment": "honten"` を足す
- `meetings.json` の各会議に `"segment": "honten"` を足す

セグメントが付いていない記録は「未振り分け（common）」として数えます。
セグメント別の合計は、必ず全体の合計と一致します（テストで突き合わせています）。

セグメントに分けない項目：BOOTH（booth.json）、返信（replies.json）、
発信（posts.json）、認証（auth_ledger.jsonl）は組織全体の記録として扱います。

## 記録ファイルの形式（個人向けと共通の分）

### sales_registry.json（営業台帳）

```json
{
  "updated": "2026-12-04",
  "items": [
    {"stage": "返事待ち", "kind": "提案", "updated": "2026-12-03", "segment": "honten"}
  ]
}
```

### income.md（収入の記録）

- 目標は `目標：売上200,000円` の形の行から読む
- 実績は `## 記録欄` の見出しの下の表から読む。列は「日付／内容／金額／区分（任意）」
- 区分の列が無い・空の行は「未振り分け」になる

### estimate.md（見積もり）

- `期待値の合計：約120,000円`、`堅い見込み | 60,000円`、`伸びた場合 | 約150,000〜200,000円`、`時点：2026-12-04`

### booth.json（BOOTHの記録）

```json
{"orders": 3, "free_downloads": 20, "listed_items": 15}
```

ページ閲覧数はBOOTHの仕様で存在しないため、常に「記録なし（仕様で存在しない）」と出す。

### api_calls.jsonl（API呼び出し記録）

```json
{"at": "2026-12-03T10:00:00+09:00", "api": "/system/sales", "provider": "gemini", "segment": "honten"}
```

### meetings.json（会議の記録）

```json
{
  "meetings": [
    {"date": "2026-12-03T19:00:00+09:00", "participants": ["gemini", "groq"], "rounds": 2, "decisions": 3, "segment": "honten"}
  ]
}
```

### auth_ledger.jsonl（認証の台帳）

```json
{"ts": "2026-12-02T10:00:00+09:00", "event": "issue", "number": 1}
```

### replies.json（返信の確認記録）

```json
{"as_of": "2026-12-04", "substantive": 5, "auto": 7}
```

### posts.json（発信の記録）

```json
{"facebook_weekly": {"date": "2026-12-03", "ok": 74}, "note_articles": 5, "reactions": null}
```

## 出力

- `insight_corp_data.json`：全項目の集計（セグメント別を含む）
- `insight_corp_summary.json`：要約（全体＋セグメント別）
- 成績表：全体の成績表に「セグメント別の成績」の節が付く。`--segment ID` で単独の成績も出せる

## 禁止語の点検

集計・要約・成績表に、入れてはいけない言葉（他人の個人的事情が読み取れる言葉）が
含まれていたら、例外を出して生成を止める（fail-closed）。
対象の言葉は insight_corp.py の FORBIDDEN に定義する。
