# -*- coding: utf-8 -*-
"""Box係（box-install-tool）の自動テスト。

この機械の上で、Boxの組み立て→導入→照合の一巡と、改ざんの検出、
冪等な再導入、端末側インストーラの動きを確認します。
実部品のファイルは読み取り（照合値の計算と複写）だけを行い、
部品側のプログラムは実行しません。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "box_install.py")
DEVICE = os.path.join(HERE, "device", "box_device.py")
RESULTS = []


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("OK  " if cond else "NG  ") + name + ((" ― " + detail) if detail and not cond else ""))


def main():
    tmp = tempfile.mkdtemp(prefix="box-test-")
    try:
        # 1. 目録の確認
        r = run([sys.executable, TOOL, "catalog", "--json"])
        check("目録が読める", r.returncode == 0)
        box = json.loads(r.stdout)
        ids = [c["id"] for c in box["components"]]
        for want in ("reader", "shiori", "haruka", "engine", "megacloud", "device-control"):
            check("部品 %s が目録にある" % want, want in ids)
        enc = next(c for c in box["components"] if c["id"] == "encyclopedia-ja")
        check("カプセル本体は別便（同梱なし）", enc["delivery"] == "separate")

        # 2. 組み立て
        zip_path = os.path.join(tmp, "ais-box-001.zip")
        r = run([sys.executable, TOOL, "build", "--out", zip_path, "--json"])
        check("組み立てが成功する", r.returncode == 0, r.stdout + r.stderr)
        built = json.loads(r.stdout)
        check("同梱ファイルが1件以上ある", built["files"] > 0, str(built["files"]))
        with zipfile.ZipFile(zip_path) as z:
            names = z.namelist()
        check("zipに目録とmanifestが入っている",
              "box.json" in names and "box-manifest.json" in names)
        check("zipに端末側インストーラが入っている",
              "device/box_device.py" in names and "device/install_box.sh" in names)
        check("別便の部品はzipに入っていない",
              not any(n.startswith("data/jawiki") for n in names))

        # 3. 導入と照合
        target = os.path.join(tmp, "installed")
        r = run([sys.executable, TOOL, "install", "--zip", zip_path, "--to", target, "--json"])
        check("導入が成功する", r.returncode == 0, r.stdout + r.stderr)
        rep = json.loads(r.stdout)
        check("導入後の照合がOK", rep["verify"]["ok"] is True)
        states = {c["id"]: c["state"] for c in rep["verify"]["components"]}
        check("必須部品が全てok", all(states[i] == "ok" for i in
              ("reader", "shiori", "haruka", "engine", "megacloud", "device-control")),
              json.dumps(states, ensure_ascii=False))
        check("別便の部品は未着と正直に記録される", states["encyclopedia-ja"] == "not_delivered")
        check("導入の記録が残る", os.path.isfile(os.path.join(target, "box-report.json")))

        # 4. 冪等な再導入
        r = run([sys.executable, TOOL, "install", "--zip", zip_path, "--to", target, "--json"])
        rep2 = json.loads(r.stdout)
        check("再導入は冪等（展開を省く）", r.returncode == 0 and rep2["skipped_reinstall"] is True)

        # 5. 改ざんの検出
        victim = os.path.join(target, "apps", "reader", "reader_ja_test.html")
        with open(victim, "a", encoding="utf-8") as f:
            f.write("tampered")
        r = run([sys.executable, TOOL, "verify", "--dir", target, "--json"])
        v = json.loads(r.stdout)
        check("改ざんを検出する", r.returncode == 1 and v["ok"] is False and len(v["problems"]) >= 1)

        # 6. 端末側インストーラの一巡
        target2 = os.path.join(tmp, "device-home", "ais-box")
        r = run([sys.executable, DEVICE, "--zip", zip_path, "--to", target2])
        check("端末側インストーラが成功する", r.returncode == 0, r.stdout + r.stderr)
        check("端末側の記録が残る", os.path.isfile(os.path.join(target2, "box-report.json")))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    ng = [x for x in RESULTS if not x[1]]
    print("\nテスト %d/%d 合格" % (len(RESULTS) - len(ng), len(RESULTS)))
    return 1 if ng else 0


if __name__ == "__main__":
    sys.exit(main())
