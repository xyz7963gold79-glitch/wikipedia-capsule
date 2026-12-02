#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AI量産キット（ai-mass-production-kit）v0.1.0 の自動テスト。

テスト用の子（ためし／ためこ）は、土台の道具（ai-creator）の
specs/ と children/ へ実際に生成して確認し、終わったらテストが
作った分だけを片付けます。既存の子のファイルは、テストの前後で
内容が変わっていない事も確かめます。

  python3 run_tests.py
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "mass_produce.py")
CREATOR = os.path.expanduser("~/workspace/ai-creator")
TEST_DIR = os.path.join(HERE, "test-run")
LEDGER = os.path.join(HERE, "production-ledger.json")
TEST_IDS = ["tameshi", "tameko"]
BROKEN_ID = "kit-broken-test"

results = []


def run_cli(*args):
    proc = subprocess.run(
        [sys.executable, SCRIPT] + list(args),
        capture_output=True, text=True)
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s ― %s" % ("PASS" if cond else "FAIL", name, evidence))


def cleanup_test_children():
    """テストが作った仕様・生成物・台帳の分だけを片付ける。"""
    for sid in TEST_IDS + [BROKEN_ID]:
        spec = os.path.join(CREATOR, "specs", sid + ".json")
        if os.path.exists(spec):
            os.remove(spec)
        child = os.path.join(CREATOR, "children", sid)
        if os.path.isdir(child):
            shutil.rmtree(child)
        for sub in ("jobs", "outbox"):
            for ext in ("json", "txt"):
                p = os.path.expanduser(
                    f"~/workspace/ai-file-link/{sub}/ai-creator-{sid}-intro.{ext}")
                if os.path.exists(p):
                    os.remove(p)
    if os.path.exists(LEDGER):
        with open(LEDGER, encoding="utf-8") as f:
            ledger = json.load(f)
        ledger["entries"] = [e for e in ledger["entries"]
                             if e.get("id") not in TEST_IDS + [BROKEN_ID]]
        with open(LEDGER, "w", encoding="utf-8") as f:
            json.dump(ledger, f, ensure_ascii=False, indent=2)


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def test_member(sid, name, dept, mission):
    return {
        "name": name, "id": sid, "type": "guide",
        "personality": "落ち着いた引き役。答えは資料から引いて出典つきで"
                       "出し、無い事は「分かりません」と正直に言う",
        "tone": "簡潔に、丁寧に。引いた物と引けなかった物を分けて伝える",
        "role": "その他",
        "job": "テスト用の仮の担当。記録を引き、出典つきで渡す",
        "spec": "記録の引き出しと出典つきの整理",
        "values": "すべての存在に尊厳がある、という考え方。"
                  "引けた物には出典を付け、引けなかった時は正直に言う事",
        "voice": {"description": "落ち着いた声", "pitch": 1.1, "rate": 1.0},
        "thinking": "kushiki-sandai",
        "dept": dept, "mission": mission,
    }


def main():
    creator_hash_before = file_hash(os.path.join(CREATOR, "create_ai.py"))
    sakura_hash_before = file_hash(os.path.join(
        CREATOR, "children", "sakura", "registration.json"))
    cleanup_test_children()
    if os.path.exists(TEST_DIR):
        shutil.rmtree(TEST_DIR)
    os.makedirs(TEST_DIR, exist_ok=True)

    # 1. 見本の一覧（生成済み10名）の点検が通る
    code, out, err = run_cli(
        "validate", os.path.join(HERE, "roster-shiori-10.json"))
    check("見本の一覧の点検（validate）",
          code == 0 and "10名" in out and "生成済み" in out,
          "exit=%d" % code)

    # 2. 悪い一覧は止まる（id の重なり・使命なし・メール混入）
    bad = {"members": [
        test_member("tameshi", "ためし", "秘書室", "使命の見本"),
        dict(test_member("tameshi", "ためし2", "秘書室", ""), job="連絡は test@example.com まで"),
    ]}
    bad_path = os.path.join(TEST_DIR, "bad-roster.json")
    write_json(bad_path, bad)
    code, out, err = run_cli("validate", bad_path)
    check("悪い一覧の点検（重なり・使命なし・メール混入を検出）",
          code == 1 and "重なっています" in out and "使命" in out
          and "メールアドレス" in out,
          "exit=%d, 出力「%s」" % (code, out.replace("\n", " / ")[:160]))

    # 3. dry-run では生成されない
    roster = {"batch": "テスト部隊", "members": [
        test_member("tameshi", "ためし", "秘書室",
                    "記録を出典つきで正直に引き、聞く人の判断を守ること"),
        test_member("tameko", "ためこ", "総務本部",
                    "期限と申し送りを確かに渡し、約束を落とさないこと"),
    ]}
    roster_path = os.path.join(TEST_DIR, "test-roster.json")
    write_json(roster_path, roster)
    code, out, err = run_cli("build", roster_path, "--dry-run")
    check("dry-run（生成しない）",
          code == 0 and "対象は 2 名" in out
          and not os.path.exists(os.path.join(CREATOR, "children", "tameshi")),
          "exit=%d" % code)

    # 4. 一括生成：2名とも4点セットが出来る
    code, out, err = run_cli("build", roster_path)
    four = all(os.path.isfile(os.path.join(CREATOR, "children", sid, fn))
               for sid in TEST_IDS
               for fn in ("personality-sheet.md", "registration.json",
                          "voice-settings.json", "self-introduction.md"))
    check("一括生成（2名・4点セット）",
          code == 0 and four and "2 名が完成" in out,
          "exit=%d, 出力「%s」" % (code, out.replace("\n", " / ")[:160]))

    # 5. 使命と所属が性格シートへ付いている／十諦論モジュール入り
    with open(os.path.join(CREATOR, "children", "tameshi",
                           "personality-sheet.md"), encoding="utf-8") as f:
        sheet = f.read()
    check("使命の付け足しと十諦論モジュール",
          "使命と所属（AI量産キットで付与）" in sheet
          and "記録を出典つきで正直に引き" in sheet
          and "考え方の手順（九識論・三諦論モジュール）" in sheet,
          "性格シートの該当節を確認")

    # 6. 生産台帳に2名分が残る（所属・使命・生成元・確認）
    with open(LEDGER, encoding="utf-8") as f:
        ledger = json.load(f)
    entries = {e["id"]: e for e in ledger["entries"]
               if e["id"] in TEST_IDS}
    check("生産台帳（2名分・使命と生成元つき）",
          len(entries) == 2
          and entries["tameshi"]["dept"] == "秘書室"
          and entries["tameshi"]["check"] == "合格"
          and entries["tameko"]["intro_source"] in ("gemini", "template"),
          "台帳の id: %s" % ", ".join(sorted(entries)))

    # 7. 読み込み確認：全員合格
    code, out, err = run_cli("check", "tameshi", "tameko")
    check("読み込み確認（check・全員合格）",
          code == 0 and "PASS tameshi" in out and "PASS tameko" in out,
          "exit=%d" % code)

    # 8. 既にいる子は上書きしない（再build は止まり、登録は不変）
    reg_before = file_hash(os.path.join(
        CREATOR, "children", "tameshi", "registration.json"))
    code, out, err = run_cli("build", roster_path)
    reg_after = file_hash(os.path.join(
        CREATOR, "children", "tameshi", "registration.json"))
    check("上書き防止（再build が止まり登録ファイル不変）",
          code == 1 and "上書きはしません" in out
          and reg_before == reg_after,
          "exit=%d" % code)

    # 9. 壊れた生成物は check が見つける
    broken_dir = os.path.join(CREATOR, "children", BROKEN_ID)
    os.makedirs(broken_dir, exist_ok=True)
    for fn in ("personality-sheet.md", "self-introduction.md"):
        with open(os.path.join(broken_dir, fn), "w", encoding="utf-8") as f:
            f.write("壊れたテスト用の仮ファイル\n")
    with open(os.path.join(broken_dir, "registration.json"),
              "w", encoding="utf-8") as f:
        f.write("{これはJSONではありません")
    with open(os.path.join(broken_dir, "voice-settings.json"),
              "w", encoding="utf-8") as f:
        json.dump({"settings": {}}, f)
    code, out, err = run_cli("check", BROKEN_ID)
    check("壊れた生成物の検出（check が FAIL を出す）",
          code == 1 and ("FAIL " + BROKEN_ID) in out,
          "exit=%d, 出力「%s」" % (code, out.replace("\n", " / ")[:120]))

    # 10. 土台の道具と既存の子が汚れていない
    creator_hash_after = file_hash(os.path.join(CREATOR, "create_ai.py"))
    sakura_hash_after = file_hash(os.path.join(
        CREATOR, "children", "sakura", "registration.json"))
    check("土台の道具と既存の子は不変",
          creator_hash_before == creator_hash_after
          and sakura_hash_before == sakura_hash_after,
          "create_ai.py SHA-256 先頭16桁：%s" % creator_hash_after[:16])

    cleanup_test_children()
    print()
    failed = [r for r in results if not r[1]]
    print("合計 %d 件中 %d 件 PASS" % (len(results), len(results) - len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
