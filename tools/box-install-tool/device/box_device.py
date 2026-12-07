#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Boxの端末側インストーラ（AISおすすめBox）

ドライブ便で届いた ais-box-001.zip を、端末の $HOME/ais-box へ
展開し、全ファイルの照合（SHA-256）と各部品の確認までを行って、
結果を $HOME/ais-box/box-report.json に残します。

使い方:
  python3 box_device.py [--zip <zipの場所>] [--to <導入先>]

zip の探し場所（引数が無い時）:
  1. このスクリプトと同じフォルダの ais-box-001.zip
  2. ~/storage/downloads/ドライブ便/ais-box-001.zip
     （FolderSync の届け先。端末の設定により場所が違う場合があります）
  3. ~/Download/ドライブ便/ais-box-001.zip
  4. カレントフォルダの ais-box-001.zip

冪等: 同じ版が入っていて照合が通れば、展開は省いて確認だけを行います。

正直な線引き:
  - この道具が確認するのは「ファイルが目録どおりそろい、照合値と
    一致する事」までです。各アプリの実動作は各アプリの手順で確認
    してください。
  - 別便の部品（日本語カプセル本体など）は Box に同梱されません。
    記録には not_delivered（未着）と正直に残ります。
  - 鍵その物は Box に含まれていません。受け手（端末管理・ブースター）
    の開始には、別途、鍵の渡し方が要ります。
"""
import hashlib
import json
import os
import sys
import zipfile

ZIP_NAME = "ais-box-001.zip"


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def find_zip(explicit):
    if explicit:
        return explicit
    here = os.path.dirname(os.path.abspath(__file__))
    home = os.path.expanduser("~")
    candidates = [
        os.path.join(here, ZIP_NAME),
        os.path.join(os.path.dirname(here), ZIP_NAME),
        os.path.join(home, "storage", "downloads", "ドライブ便", ZIP_NAME),
        os.path.join(home, "Download", "ドライブ便", ZIP_NAME),
        os.path.join(os.getcwd(), ZIP_NAME),
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    return None


def verify_tree(root, manifest):
    problems = []
    checked = 0
    for entry in manifest["files"]:
        p = os.path.join(root, entry["path"])
        if not os.path.isfile(p):
            problems.append({"path": entry["path"], "kind": "missing"})
        elif os.path.getsize(p) != entry["size"] or sha256_of(p) != entry["sha256"]:
            problems.append({"path": entry["path"], "kind": "mismatch"})
        else:
            checked += 1
    problem_paths = {pr["path"] for pr in problems}
    comp_status = []
    for comp in manifest["components"]:
        missing_checks = [cf for cf in comp["check_files"]
                          if not os.path.exists(os.path.join(root, cf))]
        own_problems = [f["path"] for f in manifest["files"]
                        if f["component"] == comp["id"] and f["path"] in problem_paths]
        if comp["delivery"] == "separate":
            state = "present" if not missing_checks else "not_delivered"
        elif missing_checks or own_problems:
            state = "ng"
        else:
            state = "ok"
        comp_status.append({"id": comp["id"], "name": comp["name"],
                            "required": comp["required"], "delivery": comp["delivery"],
                            "state": state, "missing_checks": missing_checks})
    required_ng = [c for c in comp_status if c["required"] and c["state"] == "ng"]
    return {"ok": not problems and not required_ng, "checked_files": checked,
            "problems": problems, "components": comp_status}


def main():
    args = sys.argv[1:]
    zip_path = None
    to = os.path.join(os.path.expanduser("~"), "ais-box")
    i = 0
    while i < len(args):
        if args[i] == "--zip":
            zip_path = args[i + 1]; i += 2
        elif args[i] == "--to":
            to = args[i + 1]; i += 2
        else:
            i += 1
    zip_path = find_zip(zip_path)
    if not zip_path:
        print("Boxのzipが見つかりません。ドライブ便で ais-box-001.zip が届いているか確認してください。")
        return 2
    os.makedirs(to, exist_ok=True)
    skipped = False
    state_path = os.path.join(to, "box-state.json")
    manifest_path = os.path.join(to, "box-manifest.json")
    if os.path.isfile(state_path) and os.path.isfile(manifest_path):
        try:
            manifest = json.load(open(manifest_path, encoding="utf-8"))
            if verify_tree(to, manifest)["ok"]:
                skipped = True
        except Exception:
            pass
    if not skipped:
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(to)
    manifest = json.load(open(manifest_path, encoding="utf-8"))
    v = verify_tree(to, manifest)
    import datetime
    state = {"box_id": manifest["box_id"], "version": manifest["version"],
             "installed_at": datetime.datetime.now().astimezone().isoformat(),
             "skipped_reinstall": skipped, "zip": zip_path}
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    report = {"box_id": manifest["box_id"], "version": manifest["version"],
              "install_dir": to, "verify": v, "skipped_reinstall": skipped}
    with open(os.path.join(to, "box-report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print("%s 版 %s を %s へ導入しました" % (manifest["name"], manifest["version"], to))
    print("照合: %s（確認 %d ファイル／問題 %d 件）%s" % (
        "OK" if v["ok"] else "NG", v["checked_files"], len(v["problems"]),
        "／展開は省略（冪等）" if skipped else ""))
    for c in v["components"]:
        print("・%s: %s" % (c["name"], c["state"]))
    print("記録: %s" % os.path.join(to, "box-report.json"))
    return 0 if v["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
