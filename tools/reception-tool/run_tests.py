#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""受け付け応対係の自動テスト。

一時フォルダに道具一式を写し、実コマンドを動かして確かめます。
実行：python3 run_tests.py
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = ["reception.py", "catalog.json", "faq.json"]

results = []


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(("合格" if cond else "不合格") + f"：{name}" + (f"（{detail}）" if detail and not cond else ""))


def run(tmp, *args, stdin_text=None):
    env = dict(os.environ)
    env["RECEPTION_DIR"] = tmp
    p = subprocess.run(
        [sys.executable, os.path.join(tmp, "reception.py"), *args],
        capture_output=True, text=True, env=env, input=stdin_text,
    )
    return p.stdout + p.stderr


def main():
    tmp = tempfile.mkdtemp(prefix="reception-test-")
    try:
        for f in FILES:
            shutil.copy(os.path.join(HERE, f), os.path.join(tmp, f))

        # 1. 商品の値段に答える
        out = run(tmp, "ask", "表計算作成AIの値段は？")
        check("商品の値段（表計算作成AI 3,000円）", "3,000" in out, out)

        # 2. 商品の説明に答える
        out = run(tmp, "ask", "郵便受け管理係について教えて")
        check("商品の説明（郵便受け管理係）", "郵便" in out and "10,000" in out, out)

        # 3. 無料版の質問に答える
        out = run(tmp, "ask", "無料版はありますか")
        check("無料版の案内", "無料版" in out and "0円" in out, out)

        # 4. 商品と配布品の区別に答える
        out = run(tmp, "ask", "GitHubの配布品と商品は何が違いますか")
        check("商品と配布品の区別", "配布品" in out and "サポート" in out, out)

        # 5. 値引きは代表へ上げる
        out = run(tmp, "ask", "値引きできますか")
        check("値引きは上げる（代表）", "代表" in out, out)
        esc = json.load(open(os.path.join(tmp, "escalations.json"), encoding="utf-8"))
        check("値引きが台帳に記録される", any(r["kind"] == "値段" and r["dest"] == "代表" for r in esc))

        # 6. 返金は代表へ上げる
        out = run(tmp, "ask", "返金してもらえますか")
        check("返金は上げる（代表）", "代表" in out, out)

        # 7. 分からない質問は軍師へ上げて「確認して返します」
        out = run(tmp, "ask", "明日の天気はどうですか")
        check("未回答は確認して返します", "確認して返します" in out, out)
        esc = json.load(open(os.path.join(tmp, "escalations.json"), encoding="utf-8"))
        check("未回答が台帳に記録される（軍師）", any(r["kind"] == "未回答" and r["dest"] == "軍師" for r in esc))

        # 8. 販売見合わせの商品は、売る形で案内しない
        out = run(tmp, "ask", "星の工房サウンドパックは買えますか")
        check("BGM素材集は販売見合わせの案内", "見合わせ" in out, out)

        # 9. 未発売の商品は、未発売と案内する
        out = run(tmp, "ask", "システムプログラマーAIの値段は？")
        check("未発売の案内", "発売していません" in out, out)

        # 10. 取材表の聞き取り（ファイルから答えを読む）
        answers = {
            "caller": "テストのお客様",
            "kind": "動画",
            "content": "店の紹介動画を作りたい",
            "form": "明るい雰囲気",
            "place": "SNS",
            "deadline": "来週まで",
            "budget": "2万円くらい",
            "sample": "なし",
        }
        apath = os.path.join(tmp, "answers.json")
        json.dump(answers, open(apath, "w", encoding="utf-8"), ensure_ascii=False)
        out = run(tmp, "interview", "--answers", apath)
        check("取材表の記録", "取材表を記録しました" in out, out)
        iv = json.load(open(os.path.join(tmp, "interviews.json"), encoding="utf-8"))
        check("取材表の台帳に1件入る", len(iv) == 1 and iv[0]["caller"] == "テストのお客様")
        check("取材表に連絡先の欄が無い", not any("contact" in k and k != "contact_rule" for k in iv[0].keys()))

        # 11. 個人データらしい文字列は記録しない
        answers2 = dict(answers)
        answers2["content"] = "連絡は taro@example.co.jp へ"
        json.dump(answers2, open(apath, "w", encoding="utf-8"), ensure_ascii=False)
        run(tmp, "interview", "--answers", apath)
        iv = json.load(open(os.path.join(tmp, "interviews.json"), encoding="utf-8"))
        check("メールアドレスは記録されない", "example.co.jp" not in json.dumps(iv, ensure_ascii=False))

        # 12. 上げ記録の一覧が出る
        out = run(tmp, "escalations")
        check("上げ記録の一覧", "値段" in out and "未回答" in out, out)

        # 13. カタログの値段が価格表と一致する（主な物）
        catalog = json.load(open(os.path.join(HERE, "catalog.json"), encoding="utf-8"))
        by_id = {p["id"]: p for p in catalog["products"]}
        expected = {
            "spreadsheet-ai": 3000,
            "mail-keeper": 10000,
            "stream-materials": 1500,
            "setting-book": 1500,
            "character-song": 800,
            "seiritsu-corp": 300000,
            "ais-insight": 20000,
            "sales-friend": 30000,
            "vtuber-sales": 20000,
            "network-key": 30000,
            "set-3keepers": 48000,
            "reception-tool": 20000,
        }
        ok = all(by_id[k]["price"] == v for k, v in expected.items())
        check("カタログの値段が価格表と一致", ok)

        # 14. 商品の一覧が出る
        out = run(tmp, "list")
        check("商品の一覧", "表計算作成AI" in out and "ねじこキャラクターソング" in out, out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(1 for _, ok, _ in results if ok)
    print(f"\n{passed}/{len(results)} 件合格")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
