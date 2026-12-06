#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_tests.py — 受け渡し便の動作テスト（0.2.0）

delivery.py と ais_pipeline.py を一時フォルダへコピーして単体で動かし、
既存コマンドの回帰と、内容証明（send --files / verify / check）の
新機能を確かめます。実在の個人情報は使いません（架空の渡しだけ）。

使い方： python3 run_tests.py
全件合格なら終了コード0、1件でも失敗なら1を返します。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS = []


def record(name, ok, detail=""):
    RESULTS.append((name, ok, detail))
    print(("PASS " if ok else "FAIL ") + name + (("｜" + detail) if (detail and not ok) else ""))


def run(tool_dir, data, *argv):
    cmd = [sys.executable, os.path.join(tool_dir, "delivery.py"),
           "--data", data] + list(argv)
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def main():
    tmp = tempfile.mkdtemp(prefix="delivery-test-")
    try:
        tool = os.path.join(tmp, "delivery-tool")
        os.makedirs(tool)
        for f in ("delivery.py", "ais_pipeline.py"):
            shutil.copy(os.path.join(HERE, f), os.path.join(tool, f))
        data = os.path.join(tmp, "deliveries.json")
        proofs_file = os.path.join(tmp, "proofs.json")

        # 渡す物の実ファイル
        f1 = os.path.join(tmp, "報告書.txt")
        f2 = os.path.join(tmp, "別紙.txt")
        with open(f1, "w", encoding="utf-8") as fh:
            fh.write("これは試験用の報告書です。\n")
        with open(f2, "w", encoding="utf-8") as fh:
            fh.write("別紙の内容です。12345\n")

        # 1. 従来の send（証明なし）が使える（後方互換）
        rc, out = run(tool, data, "send", "--to", "テスト置き場",
                      "--item", "試験ファイル.md", "--route", "その他",
                      "--date", "2026-12-02")
        record("send（証明なし・従来どおり）", rc == 0 and "D-0001" in out, out)
        record("証明なしの send では proofs.json を作らない",
               not os.path.exists(proofs_file))

        # 2. receive と二重確認の拒否
        rc, out = run(tool, data, "receive", "--id", "D-0001", "--date", "2026-12-03")
        record("receive（受け取り確認）", rc == 0 and "D-0001" in out, out)
        rc, out = run(tool, data, "receive", "--id", "D-0001")
        record("receive（二重確認はエラー）", rc != 0, out)
        rc, out = run(tool, data, "receive", "--id", "D-9999")
        record("receive（無い番号はエラー）", rc != 0, out)

        # 3. list / pending（回帰）
        rc, out = run(tool, data, "list")
        record("list（一覧表示）", rc == 0 and "試験ファイル.md" in out
               and "受け取り確認済み" in out, out)
        rc, out = run(tool, data, "send", "--to", "テスト置き場",
                      "--item", "古い未確認の物.md", "--route", "Drive",
                      "--date", "2020-01-01")
        record("send（古い日付の未確認分）", rc == 0 and "D-0002" in out, out)
        rc, out = run(tool, data, "pending", "--days", "3")
        record("pending（未確認の抽出）", rc == 0 and "古い未確認の物.md" in out, out)

        # 4. 検証系の拒否（回帰）
        rc, out = run(tool, data, "send", "--to", "テスト置き場",
                      "--item", "dareka@example.com への資料", "--route", "その他")
        record("send（物の名前にメールらしい文字列→拒否）", rc != 0, out)
        rc, out = run(tool, data, "send", "--to", "テスト置き場",
                      "--item", "通常の物", "--route", "電報")
        record("send（無い経路→拒否）", rc != 0, out)

        # 5. send --files で内容証明が proofs.json に分かれて記録される
        rc, out = run(tool, data, "send", "--to", "テスト置き場",
                      "--item", "報告書一式", "--route", "Drive",
                      "--date", "2026-12-04", "--files", f1, f2)
        record("send --files（内容証明つき）", rc == 0 and "D-0003" in out
               and "内容証明を記録しました" in out, out)
        rows = json.load(open(data, encoding="utf-8"))
        row3 = [r for r in rows if r["delivery_id"] == "D-0003"][0]
        record("台帳の9項目ホワイトリストは不変（証明を混ぜない）",
               set(row3.keys()) == {"delivery_id", "to", "to_id", "dept",
                                    "item", "route", "sent_date", "status",
                                    "received_date"},
               str(sorted(row3.keys())))
        proofs = json.load(open(proofs_file, encoding="utf-8"))
        p3 = proofs.get("D-0003", {})
        size = os.path.getsize(f1) + os.path.getsize(f2)
        record("proofs.json に証明が記録される（件数・バイト数・Merkle）",
               p3.get("count") == 2 and p3.get("total_bytes") == size
               and len(p3.get("merkle_root", "")) == 64
               and set(p3.keys()) <= {"count", "total_bytes", "merkle_root",
                                      "file_hashes", "file_names"},
               json.dumps(p3, ensure_ascii=False)[:200])

        # 6. verify：同じ物は一致する
        rc, out = run(tool, data, "verify", "--id", "D-0003",
                      "--files", f1, f2)
        record("verify（同じ物→照合OK）", rc == 0 and "照合OK" in out, out)

        # 7. verify：中身が変わった物は不一致
        f1b = os.path.join(tmp, "報告書・改ざん.txt")
        with open(f1b, "w", encoding="utf-8") as fh:
            fh.write("これは試験用の報告書です。改ざん。\n")
        rc, out = run(tool, data, "verify", "--id", "D-0003",
                      "--files", f1b, f2)
        record("verify（中身が違う→照合NG）", rc != 0 and "照合NG" in out, out)

        # 8. verify：件数が違うと不一致
        rc, out = run(tool, data, "verify", "--id", "D-0003", "--files", f1)
        record("verify（件数が違う→照合NG）", rc != 0 and "照合NG" in out
               and "件数" in out, out)

        # 9. verify：証明のない渡し・無い番号はエラー
        rc, out = run(tool, data, "verify", "--id", "D-0001", "--files", f1)
        record("verify（証明なしの渡し→エラー）", rc != 0
               and "内容証明が記録されていません" in out, out)
        rc, out = run(tool, data, "verify", "--id", "D-9999", "--files", f1)
        record("verify（無い番号→エラー）", rc != 0, out)

        # 10. send --files：無いファイルはエラーで、台帳にも残らない
        before = len(json.load(open(data, encoding="utf-8")))
        rc, out = run(tool, data, "send", "--to", "テスト置き場",
                      "--item", "無い物", "--route", "その他",
                      "--files", os.path.join(tmp, "存在しない.bin"))
        after = len(json.load(open(data, encoding="utf-8")))
        record("send --files（無いファイル→エラー・未記録）",
               rc != 0 and before == after, out)

        # 11. check：正常な台帳＋証明はOK
        rc, out = run(tool, data, "check")
        record("check（正常→点検OK）", rc == 0 and "点検OK" in out
               and "内容証明は1件" in out, out)

        # 12. 合否は file_hashes（参考記録）では決まらない
        proofs = json.load(open(proofs_file, encoding="utf-8"))
        proofs["D-0003"]["file_hashes"]["報告書.txt"] = "0" * 64
        json.dump(proofs, open(proofs_file, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
        rc, out = run(tool, data, "verify", "--id", "D-0003",
                      "--files", f1, f2)
        record("verify（参考記録のハッシュが違っても合否は変わらない）",
               rc == 0 and "照合OK" in out, out)

        # 13. check：証明ファイルの改ざん（余分なキー／個人データらしいファイル名）を検出
        proofs["D-0003"]["file_hashes"]["報告書.txt"] = p3["file_hashes"]["報告書.txt"]
        proofs["D-0003"]["memo"] = "余分なキー"
        proofs["D-0003"]["file_names"] = ["dareka@example.com の資料.txt"]
        json.dump(proofs, open(proofs_file, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
        rc, out = run(tool, data, "check")
        record("check（証明の余分なキーと個人データらしい文字列を検出）",
               "決まった項目以外のキーがあります" in out
               and "個人データらしい文字列が含まれています" in out, out)

        # 14. check：台帳への余分なキーの混入を検出（回帰）
        rows = json.load(open(data, encoding="utf-8"))
        rows[0]["email"] = "dareka@example.com"
        json.dump(rows, open(data, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
        rc, out = run(tool, data, "check")
        record("check（台帳の余分なキーを検出）",
               "決まった項目以外のキーがあります" in out, out)

        # 15. バージョン表示
        r = subprocess.run([sys.executable, os.path.join(tool, "delivery.py"),
                            "--version"], capture_output=True, text=True)
        record("--version（0.2.0）", r.returncode == 0
               and "0.2.0" in (r.stdout + r.stderr), r.stdout + r.stderr)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    failed = [x for x in RESULTS if not x[1]]
    print(f"\n合計 {len(RESULTS)} 件／合格 {len(RESULTS) - len(failed)} 件／失敗 {len(failed)} 件")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
