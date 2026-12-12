#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
引き出し係（hikidashi-tool）v0.1.0 の自動テスト。
テスト用の台帳と文書は test-run/ の中にだけ作る（正本とは混ぜない）。
最後に、実在のソフトウェアパソコン台帳への読み取り専用の確認を1件だけ行う。

  python3 run_tests.py
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import hikidashi  # noqa: E402

TEST_DIR = os.path.join(HERE, "test-run")
WS_TEST = os.path.join(TEST_DIR, "ws")
results = []


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s ― %s" % ("PASS" if cond else "FAIL", name, evidence))


def write(rel, content):
    path = os.path.join(WS_TEST, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    return path


def main():
    os.makedirs(WS_TEST, exist_ok=True)
    # テスト用の作業場に読み替える（正本には触れない）
    hikidashi.WORKSPACE = WS_TEST

    ledger = {
        "name": "テスト台帳",
        "items": [
            {"id": "T-001", "title": "期限の確認", "detail": "申し送りの期限は12月31日です"},
            {"id": "T-002", "title": "品質の記録", "detail": "確認の段階は実走確認です"},
            {"id": "T-003", "title": "連絡先メモ", "detail": "担当は someone@example.jp まで"},
        ],
    }
    write("ledger.json", json.dumps(ledger, ensure_ascii=False, indent=2))
    doc = (
        "# テスト文書\n\n"
        "冒頭の文です。\n\n"
        "## 期限の節\n\n"
        "期限と申し送りの話をここに書きます。\n"
        "もう一行あります。\n\n"
        "## 別の節\n\n"
        "関係の無い話です。\n"
    )
    write("doc.md", doc)

    config = {
        "sources": [
            {"id": "ledger", "label": "テスト台帳", "path": "ledger.json", "kind": "json"},
            {"id": "doc", "label": "テスト文書", "path": "doc.md", "kind": "md"},
        ]
    }

    # 1. JSON台帳の検索：ヒットと出典（位置）の正確さ
    r = hikidashi.search(config, ["期限"])
    t1 = [h for h in r["hits"] if h["path"] == "ledger.json"]
    check("JSON台帳でヒットする", len(t1) == 1, f"hits={len(t1)}")
    check("出典の位置が正しい", t1 and t1[0]["locator"] == "items[0]",
          t1[0]["locator"] if t1 else "なし")
    check("出典のパスが付く", t1 and t1[0]["path"] == "ledger.json",
          t1[0]["path"] if t1 else "なし")

    # 2. Markdown文書の検索：見出し単位でヒットし、行範囲が付く
    r = hikidashi.search(config, ["申し送り"], source_ids=["doc"])
    check("MD文書でヒットする", r["hit_count"] == 1, f"hits={r['hit_count']}")
    check("MDの出典に行範囲が付く",
          r["hits"] and r["hits"][0]["locator"].startswith("L"),
          r["hits"][0]["locator"] if r["hits"] else "なし")
    check("MDの見出しが題になる",
          r["hits"] and r["hits"][0]["title"] == "期限の節",
          r["hits"][0]["title"] if r["hits"] else "なし")

    # 3. 0件の時は正直に出す（作らない）
    r = hikidashi.search(config, ["存在しない言葉"])
    sheet = hikidashi.render_sheet(r)
    check("0件は0件と出る", r["hit_count"] == 0, f"hits={r['hit_count']}")
    check("0件の文言が正直", "見つかりませんでした" in sheet, "材料シートに明記")
    check("見つからない言葉を申告する",
          "存在しない言葉" in r["missing_keywords"], str(r["missing_keywords"]))

    # 4. 個人情報ガード：連絡先を含む記録は内容を出さない
    r = hikidashi.search(config, ["連絡先"])
    sheet = hikidashi.render_sheet(r)
    check("個人情報らしい記録は除外される", r["excluded_count"] == 1,
          f"excluded={r['excluded_count']}")
    check("除外した内容はシートに出ない", "someone@example.jp" not in sheet,
          "メールアドレスが材料シートに無い")

    # 5. AND / OR の振る舞い
    r_and = hikidashi.search(config, ["期限", "品質"], mode="and")
    r_or = hikidashi.search(config, ["期限", "品質"], mode="or")
    check("ANDは絞れる", r_and["hit_count"] == 0, f"and={r_and['hit_count']}")
    check("ORは広がる", r_or["hit_count"] >= 2, f"or={r_or['hit_count']}")

    # 6. 材料シートの必須項目
    r = hikidashi.search(config, ["期限"])
    sheet = hikidashi.render_sheet(r)
    for label, needle in [("問い合わせ", "問い合わせ"), ("探した場所", "探した場所"),
                          ("件数", "見つかった記録"), ("出典", "出典:")]:
        check(f"材料シートに{label}がある", needle in sheet, needle)

    # 7. 実在の台帳への読み取り専用スモーク（正本は書き換えない）
    hikidashi.WORKSPACE = os.path.dirname(HERE)
    real_config = hikidashi.load_config()
    r = hikidashi.search(real_config, ["要約係"], source_ids=["aipc"])
    check("実在の台帳（ai-pc）から引ける", r["hit_count"] >= 1,
          f"hits={r['hit_count']}")
    check("実在の台帳の出典パスが正しい",
          r["hits"] and r["hits"][0]["path"] == "ai-pc/manifest.json",
          r["hits"][0]["path"] if r["hits"] else "なし")

    failed = [n for n, ok in results if not ok]
    print("-" * 60)
    print(f"全{len(results)}件中 {len(results) - len(failed)}件合格"
          + (f"／不合格: {failed}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
