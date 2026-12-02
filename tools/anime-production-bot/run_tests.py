#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
アニメ制作ボット（anime-production-bot）v0.1.0 の自動テスト。
テスト用の台帳は test-run/works.json にだけ作る（正本の台帳とは混ぜない）。
正本の works.json は、テストの前後で内容が変わっていない事も確かめる。

  python3 run_tests.py
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "anime.py")
REAL_DATA = os.path.join(HERE, "works.json")
TEST_DIR = os.path.join(HERE, "test-run")
TEST_DATA = os.path.join(TEST_DIR, "works.json")
SAMPLE_SCRIPT = os.path.join(HERE, "見本脚本.md")
SAMPLE_CHARS = os.path.join(HERE, "登場人物.json")

results = []


def run_cli(*args, data=TEST_DATA):
    proc = subprocess.run(
        [sys.executable, SCRIPT, "--data", data] + list(args),
        capture_output=True, text=True)
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s ― %s" % ("PASS" if cond else "FAIL", name, evidence))


def main():
    real_hash_before = file_hash(REAL_DATA)
    if os.path.exists(TEST_DIR):
        shutil.rmtree(TEST_DIR)
    os.makedirs(TEST_DIR, exist_ok=True)
    shutil.copy(REAL_DATA, TEST_DATA)

    # 1. list：見本の作品が出る
    code, out, err = run_cli("list")
    check("list（見本の作品）",
          code == 0 and "星海鉄道カプセル便" in out and "合計：1件" in out,
          out.replace("\n", " ")[:50])

    # 2. sheet：見本の場面表が出る（絵の内容・セリフ・声・音楽）
    code, out, err = run_cli("sheet", "A-0001")
    check("sheet（見本の場面表）",
          code == 0 and "絵の内容" in out and "セリフ" in out and "声：" in out
          and "音楽" in out and "場面3" in out,
          out.replace("\n", " ")[:60])

    # 3. sheet：声の対応が登場人物ファイル通り（ホシカ＝かなで）
    check("sheet（声の対応）",
          code == 0 and "ホシカ（声：かなで）" in out and "ナレーション（声：そら）" in out,
          out.replace("\n", " ")[:60])

    # 4. sheet --out：ファイルに書き出せる
    out_path = os.path.join(TEST_DIR, "場面表.txt")
    code, out, err = run_cli("sheet", "A-0001", "--out", out_path)
    file_ok = os.path.exists(out_path) and "場面表" in open(out_path, encoding="utf-8").read()
    check("sheet（ファイル書き出し）",
          code == 0 and file_ok, out.replace("\n", " ")[:50])

    # 5. progress：見本の集計（絵 完了1）
    code, out, err = run_cli("progress", "A-0001")
    check("progress（見本の集計）",
          code == 0 and "絵：完了 1" in out and "公開：未着手" in out,
          out.replace("\n", " ")[:50])

    # 6. add：新しい作品を登録できる（番号は A-0002）
    code, out, err = run_cli(
        "add", "--title", "テストの話", "--series", "テストシリーズ",
        "--music", "テスト曲", "--length", "120")
    check("add（作品の登録）",
          code == 0 and "A-0002" in out,
          out.replace("\n", " ")[:50])

    # 7. import：見本脚本から場面表を起こせる（3場面）
    code, out, err = run_cli(
        "import", "A-0002", "--script", SAMPLE_SCRIPT, "--characters", SAMPLE_CHARS)
    check("import（脚本から場面表）",
          code == 0 and "3場面" in out,
          out.replace("\n", " ")[:50])

    # 8. import後の sheet：場面1の絵の内容と見出しが入る
    code, out, err = run_cli("sheet", "A-0002")
    check("import（場面の内容）",
          code == 0 and "星の海を走る列車" in out and "光る星と列車" in out,
          out.replace("\n", " ")[:60])

    # 9. status：場面ごとの更新（場面2の絵を完了）
    code, out, err = run_cli("status", "A-0002", "--stage", "絵", "--value", "完了", "--scene", "2")
    code2, out2, err2 = run_cli("progress", "A-0002")
    check("status（場面ごとの更新）",
          code == 0 and "絵：完了 1" in out2,
          out2.replace("\n", " ")[:50])

    # 10. status --all：全場面の声を完了にできる
    code, out, err = run_cli("status", "A-0002", "--stage", "声", "--value", "完了", "--all")
    code2, out2, err2 = run_cli("progress", "A-0002")
    check("status（全場面まとめて更新）",
          code == 0 and "声：完了 3" in out2,
          out2.replace("\n", " ")[:50])

    # 11. status：公開を完了にすると公開日が付く
    code, out, err = run_cli("status", "A-0002", "--stage", "公開", "--value", "完了", "--date", "2026-12-03")
    check("status（公開の更新）",
          code == 0 and "公開日 2026-12-03" in out,
          out.replace("\n", " ")[:50])

    # 12. status：不正な値は止める
    code, out, err = run_cli("status", "A-0002", "--stage", "絵", "--value", "だいたい", "--all")
    check("status（不正な値で停止）",
          code == 1 and "進み具合は" in out,
          out.replace("\n", " ")[:50])

    # 13. status：場面の指定が無い場面更新は止める
    code, out, err = run_cli("status", "A-0002", "--stage", "絵", "--value", "完了")
    check("status（場面指定なしで停止）",
          code == 1 and "--scene" in out,
          out.replace("\n", " ")[:50])

    # 14. import：進み具合は引き継がれる（再importしても場面2の絵=完了のまま）
    code, out, err = run_cli(
        "import", "A-0002", "--script", SAMPLE_SCRIPT, "--characters", SAMPLE_CHARS)
    code2, out2, err2 = run_cli("progress", "A-0002")
    check("import（進み具合の引き継ぎ）",
          code == 0 and "絵：完了 1" in out2 and "声：完了 3" in out2,
          out2.replace("\n", " ")[:50])

    # 15. add：個人データらしい文字列があると登録を止める
    code, out, err = run_cli(
        "add", "--title", "連絡先つきの話", "--music", "申込は test@example.com まで")
    check("add（個人データで停止）",
          code == 1 and "個人データ" in out,
          out.replace("\n", " ")[:60])

    # 16. sheet：無い番号はエラー
    code, out, err = run_cli("sheet", "A-9999")
    check("sheet（無い番号はエラー）",
          code == 1 and "台帳にありません" in out,
          out[:40])

    # 17. check：台帳は合格
    code, out, err = run_cli("check")
    check("check（台帳の点検）",
          code == 0 and "点検OK" in out,
          out[:50])

    # 18. check：個人データが混ざった台帳を検出する
    with open(TEST_DATA, encoding="utf-8") as f:
        data = json.load(f)
    data["works"][0]["music"] = "電話は 090-1234-5678 まで"
    bad_data = os.path.join(TEST_DIR, "works-bad.json")
    with open(bad_data, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    code, out, err = run_cli("check", data=bad_data)
    check("check（個人データを検出）",
          code == 1 and "電話番号らしい文字列" in out,
          out.replace("\n", " ")[:60])

    # 19. 正本の台帳が汚れていない
    check("正本の台帳は不変",
          file_hash(REAL_DATA) == real_hash_before,
          "sha256 一致")

    failed = [n for n, ok in results if not ok]
    print("\n%d/%d PASS" % (len(results) - len(failed), len(results)))
    if failed:
        print("FAIL: %s" % ", ".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
