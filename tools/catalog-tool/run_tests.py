#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
目次係 v0.1.0 の自動テスト。
テストは一時フォルダの中だけで実施する。実フォルダや実データは触らない。
scan-drive は、取得用コマンドの出力を差し替えたモックで確認する。

  python3 run_tests.py
"""

import csv
import hashlib
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "catalog.py")

results = []


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s - %s" % ("PASS" if cond else "FAIL", name, evidence))


def run_cli(*args, env_extra=None, cwd=None):
    env = dict(os.environ)
    if env_extra:
        env.update(env_extra)
    proc = subprocess.run([sys.executable, SCRIPT] + list(args),
                          capture_output=True, text=True, env=env, cwd=cwd)
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def main():
    tmp = tempfile.mkdtemp(prefix="catalog-test-")
    target = os.path.join(tmp, "target")
    os.makedirs(os.path.join(target, "sub"))
    with open(os.path.join(target, "a.txt"), "w", encoding="utf-8") as f:
        f.write("hello catalog")
    with open(os.path.join(target, "sub", "b.txt"), "wb") as f:
        f.write(b"\x00\x01\x02" * 10)
    size_a = os.path.getsize(os.path.join(target, "a.txt"))
    size_b = os.path.getsize(os.path.join(target, "sub", "b.txt"))
    hash_a = hashlib.sha256(b"hello catalog").hexdigest()

    catalog_path = os.path.join(tmp, "catalog.json")

    # 1. scan：目次が出来る（件数・合計サイズ・ハッシュが正しい）
    code, out, _ = run_cli("scan", target, "--out", catalog_path)
    cat = {}
    if os.path.exists(catalog_path):
        with open(catalog_path, encoding="utf-8") as f:
            cat = json.load(f)
    by_path = {e["path"]: e for e in cat.get("files", [])}
    check("scan（目次の作成・件数・合計サイズ・ハッシュ）",
          code == 0 and cat.get("count") == 2
          and cat.get("total_size") == size_a + size_b
          and by_path.get("a.txt", {}).get("hash") == hash_a
          and by_path.get("a.txt", {}).get("hash_type") == "sha256"
          and "sub/b.txt" in by_path
          and bool(cat.get("created")) and cat.get("source"),
          "exit=%d, count=%s, total=%s" % (code, cat.get("count"), cat.get("total_size")))

    # 2. scan --no-hash：ハッシュが省略される
    nohash_path = os.path.join(tmp, "catalog-nohash.json")
    code, out, _ = run_cli("scan", target, "--out", nohash_path, "--no-hash")
    cat2 = {}
    if os.path.exists(nohash_path):
        with open(nohash_path, encoding="utf-8") as f:
            cat2 = json.load(f)
    check("scan --no-hash（ハッシュの省略）",
          code == 0 and cat2.get("count") == 2
          and all(e.get("hash") is None and e.get("hash_type") is None
                  for e in cat2.get("files", [])),
          "exit=%d, count=%s" % (code, cat2.get("count")))

    # 3. search：ヒットする
    code, out, _ = run_cli("search", catalog_path, "a.txt")
    check("search（ヒット）",
          code == 0 and "a.txt" in out and "1件" in out,
          "exit=%d, out=%s" % (code, out.splitlines()[0] if out else ""))

    # 4. search：ヒットしない
    code, out, _ = run_cli("search", catalog_path, "sonzai-shinai")
    check("search（ヒットなし）",
          code == 0 and "ありませんでした" in out,
          "exit=%d, out=%s" % (code, out))

    # 5. verify：変更なしは一致する
    code, out, _ = run_cli("verify", catalog_path, target)
    check("verify（変更なしは一致）",
          code == 0 and "一致しました" in out,
          "exit=%d, out=%s" % (code, out.splitlines()[0] if out else ""))

    # 6. verify：変更を検出する
    with open(os.path.join(target, "a.txt"), "a", encoding="utf-8") as f:
        f.write("!")
    code, out_changed, _ = run_cli("verify", catalog_path, target)
    with open(os.path.join(target, "a.txt"), "w", encoding="utf-8") as f:
        f.write("hello catalog")
    check("verify（変わった物を検出）",
          code == 1 and "変わった物" in out_changed and "a.txt" in out_changed,
          "exit=%d" % code)

    # 7. verify：削除を検出する
    os.unlink(os.path.join(target, "sub", "b.txt"))
    code, out_missing, _ = run_cli("verify", catalog_path, target)
    with open(os.path.join(target, "sub", "b.txt"), "wb") as f:
        f.write(b"\x00\x01\x02" * 10)
    check("verify（無くなった物を検出）",
          code == 1 and "無くなった物" in out_missing and "sub/b.txt" in out_missing,
          "exit=%d" % code)

    # 8. verify：追加を検出する
    with open(os.path.join(target, "c.txt"), "w", encoding="utf-8") as f:
        f.write("new file")
    code, out_added, _ = run_cli("verify", catalog_path, target)
    os.unlink(os.path.join(target, "c.txt"))
    check("verify（増えた物を検出）",
          code == 1 and "増えた物" in out_added and "c.txt" in out_added,
          "exit=%d" % code)

    # 9. export：CSVが書き出せる
    csv_path = os.path.join(tmp, "out.csv")
    code, out, _ = run_cli("export", catalog_path, "--format", "csv", "--out", csv_path)
    rows = []
    if os.path.exists(csv_path):
        with open(csv_path, encoding="utf-8", newline="") as f:
            rows = list(csv.reader(f))
    check("export（CSV書き出し）",
          code == 0 and len(rows) == 3 and rows[0][0] == "path"
          and any(r[0] == "a.txt" for r in rows[1:]),
          "exit=%d, rows=%d" % (code, len(rows)))

    # 10. scan-drive：モックで目次が作れる（再帰・MD5・ページ送り相当）
    mock = os.path.join(tmp, "fake_gws.py")
    mock_code = (
        "import json, sys\n"
        "params = {}\n"
        "for i, a in enumerate(sys.argv):\n"
        "    if a == '--params':\n"
        "        params = json.loads(sys.argv[i+1])\n"
        "q = params.get('q', '')\n"
        "if \"'root123' in parents\" in q:\n"
        "    data = {'files': [\n"
        "        {'id': 'f1', 'name': 'top.txt', 'size': '5', 'mimeType': 'text/plain', 'modifiedTime': '2026-01-01T00:00:00.000Z', 'md5Checksum': 'abc123'},\n"
        "        {'id': 'd1', 'name': 'sub', 'mimeType': 'application/vnd.google-apps.folder', 'modifiedTime': '2026-01-01T00:00:00.000Z'},\n"
        "    ]}\n"
        "elif \"'d1' in parents\" in q:\n"
        "    data = {'files': [\n"
        "        {'id': 'f2', 'name': 'inner.txt', 'size': '7', 'mimeType': 'text/plain', 'modifiedTime': '2026-01-02T00:00:00.000Z', 'md5Checksum': 'def456'},\n"
        "    ]}\n"
        "else:\n"
        "    data = {'files': []}\n"
        "print(json.dumps(data))\n"
    )
    with open(mock, "w", encoding="utf-8") as f:
        f.write(mock_code)
    os.chmod(mock, 0o755)
    # モックは python スクリプトなので、実行用ラッパ経由で呼べる形にする
    wrapper = os.path.join(tmp, "fake_gws")
    with open(wrapper, "w", encoding="utf-8") as f:
        f.write("#!/bin/sh\nexec %s %s \"$@\"\n" % (sys.executable, mock))
    os.chmod(wrapper, 0o755)
    drive_catalog = os.path.join(tmp, "drive-catalog.json")
    code, out, err = run_cli("scan-drive", "root123", "--out", drive_catalog,
                             env_extra={"CATALOG_GWS_CLI": wrapper})
    dcat = {}
    if os.path.exists(drive_catalog):
        with open(drive_catalog, encoding="utf-8") as f:
            dcat = json.load(f)
    dpaths = {e["path"]: e for e in dcat.get("files", [])}
    check("scan-drive（モックで目次が作れる・再帰・MD5明示）",
          code == 0 and dcat.get("count") == 2 and dcat.get("total_size") == 12
          and dpaths.get("top.txt", {}).get("hash_type") == "md5"
          and dpaths.get("top.txt", {}).get("hash") == "abc123"
          and "sub/inner.txt" in dpaths
          and dcat.get("source_type") == "drive",
          "exit=%d, count=%s, out=%s, err=%s" % (code, dcat.get("count"), out, err))

    # 11. scan-drive：CLIが無い場合は明確なエラーが出る
    code, out, err = run_cli("scan-drive", "root123", "--out", os.path.join(tmp, "x.json"),
                             env_extra={"CATALOG_GWS_CLI": os.path.join(tmp, "no-such-cli")})
    check("scan-drive（CLIが無い場合はエラー表示）",
          code == 1 and "見つかりません" in (out + err),
          "exit=%d, out=%s" % (code, out.splitlines()[0] if out else ""))

    # 12. 版が 0.1.0 になっている
    check("版（0.1.0）", cat.get("version") == "0.1.0", "version=%s" % cat.get("version"))

    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    passed = sum(1 for _, ok in results if ok)
    print("")
    print("結果：%d/%d PASS" % (passed, len(results)))
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
