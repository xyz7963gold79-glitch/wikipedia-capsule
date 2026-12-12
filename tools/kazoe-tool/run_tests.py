#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""月次締め係（kazoe-tool）の自動テスト。

一時フォルダに見本の台帳を作り、締め点検の判定・集計・申告を確かめる。
実物の台帳には触らない。
"""

import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kazoe  # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f" ― {detail}" if detail and not cond else ""))


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


GOOD_CSV = """日付,勘定科目,摘要,入金,出金
2026-11-03,売上,商品の売上,10000,0
2026-11-05,消耗品費,文房具,0,1200
2026-11-20,売上,商品の売上,5000,0
2026-10-31,売上,先月分,9999,0
"""

BAD_CSV = """日付,勘定科目,摘要,入金,出金
2026-11-03,売上,売上,10000,0
2026/11/05,消耗品費,日付の形式違い,0,500
2026-11-06,,科目が空,0,300
2026-11-07,雑費,金額が文字,abc,0
2026-11-08,雑費,両方に金額,100,100
2026-11-09,雑費,両方ゼロ,0,0
2026-11-03,売上,売上,10000,0
2026-11-10,雑費,負の金額,-50,0
"""


def main():
    tmp = tempfile.mkdtemp(prefix="kazoe-test-")

    # 1. 正常な台帳は締められる
    p = os.path.join(tmp, "good.csv")
    write(p, GOOD_CSV)
    res = kazoe.close_month(kazoe.load_ledger(p), "2026-11")
    check("正常な台帳は締められる", res["closable"])
    check("対象月の件数は3件", res["entry_count"] == 3, str(res["entry_count"]))
    check("対象月以外の行は1件と申告", res["out_of_month_count"] == 1)
    check("入金合計は15000", res["total_in"] == 15000, str(res["total_in"]))
    check("出金合計は1200", res["total_out"] == 1200)
    check("差引は13800", res["total_balance"] == 13800)
    uriage = [a for a in res["accounts"] if a["account"] == "売上"]
    check("科目別集計（売上2件・入金15000）",
          uriage and uriage[0]["count"] == 2 and uriage[0]["in"] == 15000)

    # 2. 壊れた台帳は締められない＋直し所と注意が分かれる
    p2 = os.path.join(tmp, "bad.csv")
    write(p2, BAD_CSV)
    res2 = kazoe.close_month(kazoe.load_ledger(p2), "2026-11")
    check("壊れた台帳は締められない", not res2["closable"])
    check("直し所は4件（日付・科目空・金額文字・負の金額）",
          len(res2["problems"]) == 4, str(res2["problems"]))
    check("注意は3件（両方金額・両方ゼロ・重複候補）",
          len(res2["warnings"]) == 3, str(res2["warnings"]))

    # 3. JSON台帳でも同じ結果になる
    entries = [
        {"date": "2026-11-03", "account": "売上", "summary": "商品の売上", "in": 10000, "out": 0},
        {"date": "2026-11-05", "account": "消耗品費", "summary": "文房具", "in": 0, "out": 1200},
        {"date": "2026-11-20", "account": "売上", "summary": "商品の売上", "in": 5000, "out": 0},
        {"date": "2026-10-31", "account": "売上", "summary": "先月分", "in": 9999, "out": 0},
    ]
    p3 = os.path.join(tmp, "good.json")
    write(p3, json.dumps(entries, ensure_ascii=False))
    res3 = kazoe.close_month(kazoe.load_ledger(p3), "2026-11")
    check("JSON台帳でも締められる", res3["closable"] and res3["total_in"] == 15000)

    # 4. 対象月の記録が無い場合は、正直に「ありません」
    res4 = kazoe.close_month(kazoe.load_ledger(p), "2026-12")
    check("記録の無い月は件数0で締められる（作らない）",
          res4["closable"] and res4["entry_count"] == 0 and res4["total_in"] == 0)
    rep4 = kazoe.render_report(res4, p)
    check("報告書に「記録はありませんでした」と書かれる",
          "対象月の記録はありませんでした" in rep4)

    # 5. 報告書の形（下書きの明記・税務の線引き・集計表）
    rep = kazoe.render_report(res, p)
    check("報告書は下書きと明記", "月次締め報告書（下書き）" in rep)
    check("報告書に税務は範囲外と明記", "税務の判断・申告はこの道具の範囲外" in rep)
    check("報告書に科目別集計表がある", "| 売上 | 2 | 10,000" not in rep and "| 売上 |" in rep)

    # 6. CLIでJSONが出る
    out = subprocess.run([sys.executable, os.path.join(HERE, "kazoe.py"),
                          "close", "--ledger", p, "--month", "2026-11", "--json"],
                         capture_output=True, text=True)
    data = json.loads(out.stdout)
    check("CLIのJSON出力が読める", out.returncode == 0 and data["closable"] is True)

    # 7. 台帳が無い場合はエラーで止まる（黙って作らない）
    out2 = subprocess.run([sys.executable, os.path.join(HERE, "kazoe.py"),
                           "close", "--ledger", os.path.join(tmp, "none.csv"),
                           "--month", "2026-11"],
                          capture_output=True, text=True)
    check("無い台帳はエラーになる", out2.returncode != 0 and "見つかりません" in out2.stderr)

    failed = [n for n, ok in RESULTS if not ok]
    print("---")
    print(f"合計 {len(RESULTS)} 件中 {len(RESULTS) - len(failed)} 件合格")
    if failed:
        print("失敗:", "／".join(failed))
        return 1
    print("全件合格")
    return 0


if __name__ == "__main__":
    sys.exit(main())
