#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
照合係 v0.1.0 の自動テスト。
一時フォルダ内だけで行い、正本の shogo.json は一切触りません。
  python3 run_tests.py
"""
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import glob

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT_SRC = os.path.join(HERE, "shogo.py")
REAL_LEDGER = os.path.join(HERE, "shogo.json")
results = []


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s - %s" % ("PASS" if cond else "FAIL", name, evidence))


def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def main():
    real_hash_before = file_hash(REAL_LEDGER) if os.path.exists(REAL_LEDGER) else None
    tmp = tempfile.mkdtemp(prefix="shogo-test-")
    script = os.path.join(tmp, "shogo.py")
    shutil.copy(SCRIPT_SRC, script)
    ledger = os.path.join(tmp, "shogo-test.json")
    root = os.path.join(tmp, "target")
    os.makedirs(os.path.join(root, "sub"))

    def run_cli(*args):
        cmd = [sys.executable, script, "--ledger", ledger] + list(args)
        proc = subprocess.run(cmd, capture_output=True, text=True)
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()

    def load_ledger():
        with open(ledger, encoding="utf-8") as f:
            return json.load(f)

    def write_file(rel, data_bytes):
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data_bytes)
        return p

    try:
        # --- 1. add + scan でファイルが記録される ---
        write_file("a.txt", b"hello")            # 5 bytes
        write_file("sub/b.txt", b"world!")        # 6 bytes
        code_add, out_add, _ = run_cli("add", "--root", root, "--name", "test")
        code, out, _ = run_cli("scan", "--name", "test")
        data = load_ledger()
        target = data["targets"][0] if data.get("targets") else {}
        files = target.get("files", {})
        check("1. add+scan でファイルが記録される（件数・サイズ一致）",
              code_add == 0 and code == 0 and len(files) == 2
              and files.get("a.txt", {}).get("size") == 5
              and files.get("sub/b.txt", {}).get("size") == 6
              and target.get("last_scan"),
              "add=%d, scan=%d, 件数=%d" % (code_add, code, len(files)))

        # --- 2. 変更なしで check → 不足なし・終了コード0 ---
        code, out, _ = run_cli("check", "--name", "test")
        check("2. 変更なしで check → 不足なし・終了コード0",
              code == 0 and "不足なし" in out, "exit=%d" % code)

        # --- 3. ファイル削除 → missing 検出 ---
        os.remove(os.path.join(root, "a.txt"))
        code, out, _ = run_cli("check", "--name", "test")
        check("3. ファイル削除 → missing 検出",
              code == 1 and "missing" in out and "a.txt" in out, "exit=%d" % code)
        write_file("a.txt", b"hello")
        # 時刻を台帳の記録へ戻して、以後のテストを素の状態にする
        entry = load_ledger()["targets"][0]["files"]["a.txt"]
        os.utime(os.path.join(root, "a.txt"), (entry["mtime"], entry["mtime"]))
        code, out, _ = run_cli("check", "--name", "test")
        check("3b. 復旧後は不足なしに戻る", code == 0 and "不足なし" in out, "exit=%d" % code)

        # --- 4. ファイル追加 → extra 検出 ---
        write_file("c.txt", b"new")
        code, out, _ = run_cli("check", "--name", "test")
        check("4. ファイル追加 → extra 検出",
              code == 1 and "extra" in out and "c.txt" in out, "exit=%d" % code)
        os.remove(os.path.join(root, "c.txt"))

        # --- 5. サイズ変更 → size-diff 検出 ---
        write_file("a.txt", b"hello world, longer")
        code, out, _ = run_cli("check", "--name", "test")
        check("5. サイズ変更 → size-diff 検出",
              code == 1 and "size-diff" in out and "a.txt" in out, "exit=%d" % code)

        # --- 6. 同サイズ・中身変更 → --deep でハッシュ不一致を検出 ---
        write_file("a.txt", b"AAAA")
        run_cli("scan", "--name", "test", "--hash")
        entry = load_ledger()["targets"][0]["files"]["a.txt"]
        check("6a. scan --hash でハッシュが記録される",
              bool(entry.get("sha256")) and entry.get("size") == 4,
              "sha256=%s" % (entry.get("sha256", "")[:12]))
        p = write_file("a.txt", b"BBBB")  # 同サイズ・別の中身
        os.utime(p, (entry["mtime"], entry["mtime"]))  # 時刻も元に戻す
        code_plain, out_plain, _ = run_cli("check", "--name", "test")
        code, out, _ = run_cli("check", "--name", "test", "--deep")
        check("6. 同サイズ・中身変更 → --deep でハッシュ不一致を検出",
              code_plain == 0 and code == 1 and "hash-diff" in out and "a.txt" in out,
              "通常=%d, deep=%d" % (code_plain, code))

        # --- 7. sqlite の中身チェック ---
        db_path = os.path.join(root, "data.sqlite")
        conn = sqlite3.connect(db_path)
        conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
        conn.executemany("INSERT INTO items (name) VALUES (?)", [("x",), ("y",), ("z",)])
        conn.commit()
        conn.close()
        run_cli("scan", "--name", "test")
        code, out, _ = run_cli("check", "--name", "test", "--content")
        entry = load_ledger()["targets"][0]["files"].get("data.sqlite", {})
        content = entry.get("content", {})
        check("7a. sqlite を --content で確認し、行数が記録される",
              content.get("kind") == "sqlite" and content.get("ok") is True
              and content.get("tables") == 1 and content.get("rows") == 3,
              "tables=%s, rows=%s, ok=%s" % (content.get("tables"), content.get("rows"), content.get("ok")))
        with open(db_path, "r+b") as f:
            f.write(b"NOTSQLITEHEADER!")  # 先頭16バイトを書き換えて壊す（サイズ不変）
        code, out, _ = run_cli("check", "--name", "test", "--content")
        check("7b. 壊れた sqlite を --content で中身NGとして検出",
              code == 1 and "content-ng" in out and "data.sqlite" in out, "exit=%d" % code)
        os.remove(db_path)

        # --- 8. 壊れた .json を --content で検出 ---
        write_file("bad.json", b"{this is not json")
        run_cli("scan", "--name", "test")
        code, out, _ = run_cli("check", "--name", "test", "--content")
        check("8. 壊れた .json ファイルを --content で検出",
              code == 1 and "content-ng" in out and "bad.json" in out, "exit=%d" % code)
        os.remove(os.path.join(root, "bad.json"))
        run_cli("scan", "--name", "test")

        # --- 9. 台帳を壊す → .broken- 退避 → rebuild で復旧 ---
        with open(ledger, "w", encoding="utf-8") as f:
            f.write("{broken json,,,")
        code, out, _ = run_cli("status")
        broken_files = glob.glob(ledger + ".broken-*")
        check("9a. 壊れた台帳は .broken- へ自動退避され、警告が出る",
              len(broken_files) == 1 and "警告" in out and "退避" in out,
              "退避=%d件, exit=%d" % (len(broken_files), code))
        code, out, _ = run_cli("rebuild", "--name", "test", "--root", root)
        data = load_ledger() if os.path.exists(ledger) else {}
        target = data["targets"][0] if data.get("targets") else {}
        files = target.get("files", {})
        code_check, out_check, _ = run_cli("check", "--name", "test")
        check("9b. rebuild で実物から台帳が復旧する",
              code == 0 and len(files) == 2 and "a.txt" in files and "sub/b.txt" in files
              and target.get("first_seen") and code_check == 0,
              "rebuild=%d, 件数=%d, check=%d" % (code, len(files), code_check))

        # --- 10. report の出力に要約が含まれる ---
        report_path = os.path.join(tmp, "report.md")
        code, out, _ = run_cli("report", "--name", "test", "--out", report_path)
        text = open(report_path, encoding="utf-8").read() if os.path.exists(report_path) else ""
        check("10. report の出力に要約（件数・不足なし/要確認）が含まれる",
              code == 0 and "全件数" in text and "2件" in text and "不足なし" in text
              and "対象フォルダ" in text,
              "exit=%d, out有無=%s" % (code, os.path.exists(report_path)))

        # --- status の表示 ---
        code, out, _ = run_cli("status")
        check("10b. status（対象・件数・最終チェックの要約）",
              code == 0 and "test" in out and "台帳 2件" in out and "不足なし" in out,
              "表示=%s" % out[:60])

        real_hash_after = file_hash(REAL_LEDGER) if os.path.exists(REAL_LEDGER) else None
        check("正本の台帳は不変", real_hash_before == real_hash_after,
              "前後一致=%s" % (real_hash_before == real_hash_after))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    passed = sum(1 for _, ok in results if ok)
    print("")
    print("結果：%d/%d PASS" % (passed, len(results)))
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
