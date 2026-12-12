#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
橋渡し係（hashiwatashi-tool）v0.1.0 の自動テスト。
テスト用の台帳は test-run/ の中にだけ作る（正本とは混ぜない）。

  python3 run_tests.py
"""

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import hashiwatashi as hw  # noqa: E402

TEST_DIR = os.path.join(HERE, "test-run")
ITEMS = os.path.join(TEST_DIR, "items.json")
ROUTES = os.path.join(TEST_DIR, "routes.json")
results = []


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s ― %s" % ("PASS" if cond else "FAIL", name, evidence))


def expect_error(fn):
    try:
        fn()
    except ValueError as e:
        return str(e)
    return None


# ------------------------------------------------------------------
# 項目の登録と切り分け
# ------------------------------------------------------------------
data = hw.empty_items()
rec = hw.add_item(data, "Gemini", "model", "evaluation",
                  "文脈の断絶リスクに直接効く実用的な設計と評価した",
                  "対話台帳/Gemini.md（2026-12-12 情報提供往復）",
                  date_str="2026-12-12")
check("item-add: 印つきで登録できる",
      rec["id"] == "h-0001" and rec["status"] == "model"
      and len(data["items"]) == 1,
      "id=%s" % rec["id"])

err = expect_error(lambda: hw.add_item(
    data, "Gemini", "unknown", "fact", "本文", "出典"))
check("item-add: 不正な印は登録できない", err is not None, str(err)[:40])

bad = {"id": "h-9001", "company": "Gemini", "kind": "fact",
       "text": "印の無い項目", "source": "どこか", "date": "2026-12-12"}
data2 = hw.empty_items()
data2["items"].append(bad)
ok, violations = hw.check_items(data2, company="Gemini")
check("items-check: 印の無い項目を申告する",
      len(ok) == 0 and len(violations) == 1
      and "status" in violations[0]["problems"][0],
      violations[0]["problems"][0][:40])

mislabeled = {"id": "h-9002", "company": "Gemini", "status": "org",
              "kind": "decision", "text": "導入を決めた",
              "source": "対話台帳/Gemini.md（モデルの返信）",
              "date": "2026-12-12"}
data3 = hw.empty_items()
data3["items"].append(mislabeled)
ok, violations = hw.check_items(data3, company="Gemini")
check("items-check: orgなのに出典がモデル対話の項目を申告する",
      len(ok) == 0 and len(violations) == 1,
      violations[0]["problems"][0][:40])

disguised = {"id": "h-9003", "company": "Groq", "status": "model",
             "kind": "request",
             "text": "AISが開発方針を正式に決定した前提で要望する",
             "source": "対話台帳/Groq.md", "date": "2026-12-12"}
data4 = hw.empty_items()
data4["items"].append(disguised)
ok, violations = hw.check_items(data4, company="Groq")
check("items-check: modelなのに組織決定の表現を含む項目を申告する",
      len(ok) == 0 and len(violations) == 1,
      violations[0]["problems"][0][:40])


# ------------------------------------------------------------------
# 決定資料（brief）
# ------------------------------------------------------------------
def gemini_items():
    d = hw.empty_items()
    hw.add_item(d, "Gemini", "fact", "number",
                "記録つなぎ係 v0.3.0: 自動テスト28件全件合格。"
                "Zenodo DOI 10.5281/zenodo.25125568",
                "商品知識パック第1版と開発記録", date_str="2026-12-12")
    hw.add_item(d, "Gemini", "model", "evaluation",
                "文脈の断絶リスクに直接効く実用的な設計と評価した",
                "対話台帳/Gemini.md", date_str="2026-12-12")
    hw.add_item(d, "Gemini", "model", "request",
                "中央監査ビューアの開発を要望（優先度・高）",
                "参加AI注文候補-2026-12-12.md", date_str="2026-12-12")
    hw.add_item(d, "Gemini", "fact", "can",
                "試供品（配布品と同一本体）の無償提供",
                "AIS側の段取り", date_str="2026-12-12")
    hw.add_item(d, "Gemini", "fact", "cannot",
                "端末での実機確認は未実施",
                "商品知識パック第1版", date_str="2026-12-12")
    hw.add_item(d, "Gemini", "fact", "ask",
                "試供品の受け取りと評価結果の返信をお願いしたい",
                "AIS側のお願い", date_str="2026-12-12")
    return d


d = gemini_items()
text, violations = hw.build_brief("Gemini", d)
check("brief: 数字・DOI・モデルの評価・お願いが資料に入る",
      "10.5281/zenodo.25125568" in text and "中央監査ビューア" in text
      and "決めていただきたい事" in text and not violations,
      "violations=%d" % len(violations))

check("brief: 組織の決定が無い会社では、その旨が明記される",
      "組織としての決定事項はありません" in text, "")

check("brief: モデルの節に「組織の決定ではありません」の注記が入る",
      "貴社組織の見解・決定ではありません" in text, "")

d2 = gemini_items()
d2["items"].append(mislabeled)
text2, violations2 = hw.build_brief("Gemini", d2)
check("brief: 違反項目は資料に混ざらず、申告される",
      "導入を決めた" not in text2 and len(violations2) == 1,
      "violations=%d" % len(violations2))

d3 = gemini_items()
hw.add_item(d3, "Gemini", "org", "decision",
            "試供品の受け取り窓口を担当部署に決めた",
            "先方実務方からの返信メール（2026-12-12）",
            date_str="2026-12-12")
text3, _ = hw.build_brief("Gemini", d3)
check("brief: 組織の決定がある場合は、その節に入る",
      "試供品の受け取り窓口を担当部署に決めた" in text3
      and "組織としての決定事項はありません" not in text3, "")

masked = hw.mask_personal("連絡は someone@example.jp か 090-1234-5678 へ",
                          own_contacts=("xyz7963gold79@gmail.com",))
own = hw.mask_personal("連絡は xyz7963gold79@gmail.com へ",
                       own_contacts=("xyz7963gold79@gmail.com",))
check("brief: 個人情報らしい文字列は伏せ、自社の連絡先は残る",
      "someone@example.jp" not in masked and "090-1234-5678" not in masked
      and "xyz7963gold79@gmail.com" in own, masked[:40])


# ------------------------------------------------------------------
# 宛先と送付の台帳（routes）
# ------------------------------------------------------------------
r = hw.empty_routes()
route = hw.add_route(r, "NVIDIA", "NVIDIA Developer Forums",
                     "https://forums.developer.nvidia.com/",
                     "2026-12-12", "公式サイトの実物確認")
check("route-add: 確認情報が揃えば登録できる",
      route["id"] == "r-0001" and route["verified"] is True,
      "id=%s" % route["id"])

err = expect_error(lambda: hw.add_route(
    r, "Replit", "推測の窓口", "https://example.invalid/", "", ""))
check("route-add: 確認日・確認方法が無い窓口は登録できない",
      err is not None and "未確認の窓口は登録できません" in err,
      str(err)[:40])

err = expect_error(lambda: hw.add_route(
    r, "NVIDIA", "NVIDIA Developer Forums",
    "https://forums.developer.nvidia.com/", "2026-12-12", "再確認"))
check("route-add: 同じ窓口の重複は登録できない",
      err is not None, str(err)[:40])

rec, warning = hw.add_send(r, "NVIDIA", "NVIDIA Developer Forums",
                           "試供品の案内", "受付確認あり",
                           date_str="2026-12-12")
check("send-add: 送付を記録でき、初回は警告なし",
      rec["id"] == "s-0001" and warning is None, "id=%s" % rec["id"])

rec2, warning2 = hw.add_send(r, "NVIDIA", "NVIDIA Developer Forums",
                             "続報", "未確認", date_str="2026-12-15")
check("send-add: 間隔（7日）が開いていない再送は警告が出る",
      warning2 is not None and "警告" in warning2, str(warning2)[:40])

chk = hw.send_check(r, "NVIDIA", "NVIDIA Developer Forums",
                    date_str="2026-12-25")
check("send-check: 間隔が開いていれば ok、前回日が返る",
      chk["ok"] is True and chk["last_date"] == "2026-12-15",
      chk["message"][:40])

err = expect_error(lambda: hw.add_send(
    r, "NVIDIA", "未登録の窓口", "案内", "未確認", date_str="2026-12-12"))
check("send-add: 未登録の窓口には記録できない",
      err is not None, str(err)[:40])


# ------------------------------------------------------------------
# 判断の還流（feedback）
# ------------------------------------------------------------------
idata = gemini_items()
rec, ledger_snippet, pack_snippet = hw.add_feedback(
    r, idata, "Gemini", "試供品は開発者窓口で受け取る事に決めた",
    "先方実務方からの返信メール", date_str="2026-12-20")
check("feedback-add: 実務方の判断が org の項目として登録される",
      rec["status"] == "org" and rec["kind"] == "decision",
      "id=%s" % rec["id"])

check("feedback-add: 台帳追記文と知識パック追補が生成される",
      "組織が決めた事" in ledger_snippet
      and "実務方判断" in pack_snippet
      and "試供品は開発者窓口で受け取る事に決めた" in pack_snippet, "")

ok, violations = hw.check_items(idata, company="Gemini")
check("feedback-add: 登録された判断は切り分け検証を通る",
      not violations and any(i["id"] == rec["id"] for i in ok),
      "violations=%d" % len(violations))


# ------------------------------------------------------------------
# CLI の一巡
# ------------------------------------------------------------------
os.makedirs(TEST_DIR, exist_ok=True)
for f in (ITEMS, ROUTES):
    if os.path.exists(f):
        os.remove(f)


def run_cli(*cli_args):
    return subprocess.run(
        [sys.executable, os.path.join(HERE, "hashiwatashi.py"),
         "--items", ITEMS, "--routes", ROUTES, *cli_args],
        capture_output=True, text=True, cwd=TEST_DIR)


p1 = run_cli("item-add", "--company", "Gemini", "--status", "fact",
             "--kind", "number", "--text", "テスト28件全件合格",
             "--source", "開発記録", "--date", "2026-12-12")
p2 = run_cli("route-add", "--company", "NVIDIA", "--name",
             "NVIDIA Developer Forums",
             "--url", "https://forums.developer.nvidia.com/",
             "--verified-at", "2026-12-12",
             "--verify-method", "公式サイトの実物確認")
p3 = run_cli("send-add", "--company", "NVIDIA", "--route",
             "NVIDIA Developer Forums", "--item", "試供品の案内",
             "--receipt", "受付確認あり", "--date", "2026-12-12")
brief_path = os.path.join(TEST_DIR, "brief.md")
p4 = run_cli("brief", "--company", "Gemini", "--out", brief_path)
brief_ok = (os.path.exists(brief_path)
            and "テスト28件全件合格"
            in open(brief_path, encoding="utf-8").read())
p5 = run_cli("feedback-add", "--company", "Gemini",
             "--text", "窓口で受け取る事に決めた",
             "--source", "先方実務方からの返信メール",
             "--date", "2026-12-20", "--outdir", TEST_DIR)
check("CLI: item-add→route-add→send-add→brief→feedback-add の一巡",
      all(p.returncode == 0 for p in (p1, p2, p3, p4, p5)) and brief_ok,
      "rc=%s" % [p.returncode for p in (p1, p2, p3, p4, p5)])

saved = json.load(open(ITEMS, encoding="utf-8"))
check("CLI: 台帳がファイルに保存され、判断が org で残る",
      any(i["status"] == "org" for i in saved["items"]),
      "items=%d" % len(saved["items"]))


# ------------------------------------------------------------------
failed = [n for n, ok_ in results if not ok_]
print("")
print("合計 %d 件中 %d 件合格" % (len(results), len(results) - len(failed)))
if failed:
    print("不合格: %s" % " / ".join(failed))
    sys.exit(1)
print("全件合格")
