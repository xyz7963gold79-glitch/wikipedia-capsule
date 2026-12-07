#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
拡張アプリ作成ソフトウェア（extension-app-builder）v0.1.0 の自動テスト。
テストは道具と見本の本体のコピーを一時フォルダに置いて行う。
正本（このフォルダと sample-host/）は汚さない（前後で照合する）。

  python3 run_tests.py
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
results = []


def check(name, cond, evidence):
    results.append(bool(cond))
    print("%s %s ― %s" % ("PASS" if cond else "FAIL", name, evidence))


def run(cmd, cwd=None):
    return subprocess.run(cmd, capture_output=True, text=True, cwd=cwd, timeout=60)


def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def tree_hash(root):
    h = hashlib.sha256()
    for base, dirs, files in os.walk(root):
        dirs.sort()
        for fn in sorted(files):
            p = os.path.join(base, fn)
            h.update(os.path.relpath(p, root).encode())
            h.update(open(p, "rb").read())
    return h.hexdigest()


def main():
    builder_src = os.path.join(HERE, "build_ext.py")
    host_src = os.path.join(HERE, "sample-host")
    host_src_hash = tree_hash(host_src)

    tmp = tempfile.mkdtemp(prefix="extbuilder-test-")
    try:
        work = os.path.join(tmp, "tool")
        os.makedirs(work)
        builder = os.path.join(work, "build_ext.py")
        shutil.copy(builder_src, builder)
        examples = os.path.join(work, "examples")
        os.makedirs(examples)
        for fn in ("ais-note.yaml", "echo-stamp.yaml"):
            shutil.copy(os.path.join(HERE, "examples", fn), os.path.join(examples, fn))
        host = os.path.join(tmp, "host")
        shutil.copytree(host_src, host)
        host_py = os.path.join(host, "mini_host.py")

        def builder_run(*a):
            return run([sys.executable, builder] + list(a))

        def host_run(*a):
            return run([sys.executable, host_py] + list(a))

        # 1. 仕様の読み込みと点検（正常）
        r = builder_run("validate", os.path.join(examples, "ais-note.yaml"))
        check("仕様の点検（正常な仕様）", r.returncode == 0, r.stdout.strip())

        # 2. 悪い仕様の検出（id不正・中核コマンド衝突・連絡先混入）
        bad = os.path.join(tmp, "bad.yaml")
        with open(bad, "w", encoding="utf-8") as f:
            f.write('id: Bad_ID!\ntitle: 悪い見本\ntype: command\ncommand: echo\n'
                    'message: test@example.com へ連絡\n')
        r = builder_run("validate", bad)
        check("悪い仕様の検出", r.returncode != 0 and r.stdout.count("NG:") >= 3,
              r.stdout.strip().replace("\n", " / "))

        # 3. ホストAPI条件の判定
        sys.path.insert(0, work)
        import build_ext
        ok = (build_ext.api_satisfied("1.0", ">=1.0,<2.0")
              and not build_ext.api_satisfied("1.0", ">=2.0")
              and build_ext.api_satisfied("1.5", ">=1.0,<2.0"))
        check("ホストAPI条件の判定", ok, ">=1.0,<2.0 は 1.0/1.5 可、>=2.0 は 1.0 不可")

        # 4. コマンド型拡張の生成
        dist = os.path.join(work, "dist")
        r = builder_run("build", os.path.join(examples, "ais-note.yaml"), "--out", dist)
        ext_note = os.path.join(dist, "ais-note")
        files = sorted(os.listdir(ext_note)) if os.path.isdir(ext_note) else []
        check("コマンド型拡張の生成", r.returncode == 0 and
              files == ["README.md", "extension.json", "extension.py", "run_tests.py"],
              str(files))

        # 5. 生成した拡張自身のテスト
        r = run([sys.executable, os.path.join(ext_note, "run_tests.py")])
        check("生成物の単体テスト", r.returncode == 0 and "3/3 passed" in r.stdout,
              r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr.strip())

        # 6. 上書き防止（同じ仕様の再生成）
        r = builder_run("build", os.path.join(examples, "ais-note.yaml"), "--out", dist)
        check("生成先の上書き防止", r.returncode != 0, r.stdout.strip())

        # 7. 依存不足の組み込み拒否（echo-stamp は ais-note に依存）
        r = builder_run("build", os.path.join(examples, "echo-stamp.yaml"), "--out", dist)
        ext_stamp = os.path.join(dist, "echo-stamp")
        r2 = builder_run("install", ext_stamp, "--host", host)
        check("依存不足の組み込み拒否", r.returncode == 0 and r2.returncode != 0
              and "依存" in r2.stdout, r2.stdout.strip())

        # 8. 組み込みと動作（コマンドが本体で動く）
        base = host_run("selftest").stdout
        r = builder_run("install", ext_note, "--host", host)
        out = host_run("ais-note", "買い物")
        check("組み込みと拡張コマンドの動作", r.returncode == 0
              and "メモを受け取りました 買い物" in out.stdout,
              out.stdout.strip())

        # 9. 組み込み後の本体 selftest 不変
        after = host_run("selftest").stdout
        check("組み込み後も本体の中核は不変", after == base, "selftest出力が一致")

        # 10. フック型の組み込み（依存が満たされた状態）と echo の変化
        r = builder_run("install", ext_stamp, "--host", host)
        out = host_run("echo", "こんにちは")
        check("フック型の組み込みと echo の変化", r.returncode == 0
              and out.stdout.strip() == "こんにちは [stamped]", out.stdout.strip())

        # 11. 依存されている拡張の取り外し拒否
        r = builder_run("uninstall", "ais-note", "--host", host)
        check("依存されている拡張の取り外し拒否", r.returncode != 0
              and "依存" in r.stdout, r.stdout.strip())

        # 12. 壊れた拡張の隔離（本体は動き続ける）
        broken = os.path.join(host, "extensions", "broken-one")
        os.makedirs(broken)
        with open(os.path.join(broken, "extension.json"), "w", encoding="utf-8") as f:
            json.dump({"id": "broken-one", "title": "壊れた拡張", "version": "0.1.0",
                       "entry": "extension.py", "host_api": ">=1.0",
                       "depends": [], "provides": {"commands": [], "hooks": []}}, f)
        with open(os.path.join(broken, "extension.py"), "w", encoding="utf-8") as f:
            f.write("def register(host):\n    raise RuntimeError('わざと壊しています')\n")
        r = host_run("selftest")
        e = host_run("extensions")
        check("壊れた拡張の隔離", r.returncode == 0 and "SELFTEST OK" in r.stdout
              and "error: broken-one" in e.stdout, e.stdout.strip().replace("\n", " / "))
        shutil.rmtree(broken)

        # 13. ホストAPI不一致の組み込み拒否
        future = os.path.join(tmp, "future.yaml")
        with open(future, "w", encoding="utf-8") as f:
            f.write('id: future-ext\ntitle: 未来の拡張\ntype: command\ncommand: future-cmd\n'
                    'message: 未来\nhost_api: ">=9.0"\ndepends: []\n')
        builder_run("build", future, "--out", dist)
        r = builder_run("install", os.path.join(dist, "future-ext"), "--host", host)
        check("ホストAPI不一致の組み込み拒否", r.returncode != 0
              and "ホストAPI" in r.stdout, r.stdout.strip())

        # 14. 取り外しで本体が元どおり（フック→依存元の順）
        r1 = builder_run("uninstall", "echo-stamp", "--host", host)
        out = host_run("echo", "こんにちは")
        r2 = builder_run("uninstall", "ais-note", "--host", host)
        final = host_run("selftest").stdout
        gone = host_run("ais-note").returncode != 0
        check("取り外しで本体が元どおり", r1.returncode == 0 and r2.returncode == 0
              and out.stdout.strip() == "こんにちは" and final == base and gone,
              "echo復帰・selftest基準一致・拡張コマンド消滅")

        # 15. 正本が汚れていない
        check("正本の見本本体が不変", tree_hash(host_src) == host_src_hash,
              "sample-host/ のツリーハッシュ一致")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("== %d/%d passed ==" % (sum(results), len(results)))
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
