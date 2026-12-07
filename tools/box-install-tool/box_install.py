#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Box係（box-install-tool）― AISおすすめBoxの組み立て・導入・確認

おすすめのアプリ一式（セット）を1つの「Box」にまとめ、そのBoxを
入れるとアプリセット一式がまとめて導入される仕組みです。

この道具の仕事は3つです:
  build    box.json（目録の正本）に従って部品を集め、照合用の
           manifest（全ファイルの SHA-256）付きで ais-box-001.zip
           を組み立てる。
  install  Box（zip）を指定の置き場所へ展開し、全ファイルの照合と
           各部品の確認ファイルの点検まで行い、導入の記録
           （box-report.json）を残す。同じ版が入っていて照合が
           通れば、置き直しは省く（冪等）。
  verify   導入済みの置き場所を manifest と突き合わせて照合する。

使い方:
  python3 box_install.py catalog [--json]
  python3 box_install.py build [--out <zipのパス>] [--json]
  python3 box_install.py install --zip <zip> --to <導入先> [--json]
  python3 box_install.py verify --dir <導入済みの置き場所> [--json]

正直な線引き:
  - この道具が確認するのは「ファイルが目録どおりそろい、組み立て時
    の照合値と一致する事」までです。各アプリの実動作の確認は、
    各アプリ側の確認手順（端末版 README 等）で行います。
  - delivery が separate の部品（大きなカプセル本体など）は Box に
    同梱しません。導入の記録には「未同梱・別便」として正直に残し、
    置き場所に実物があれば照合の対象にします。
  - 鍵その物は Box にもこの道具にも含まれません。
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import zipfile

VERSION = "0.1.0"
HERE = os.path.dirname(os.path.abspath(__file__))
WORKSPACE = os.path.dirname(HERE)
BOXDEF = os.path.join(HERE, "box.json")
DEFAULT_OUT = os.path.join(HERE, "dist", "ais-box-001.zip")
DEVICE_FILES = ["install_box.sh", "box_device.py"]


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_boxdef():
    with open(BOXDEF, encoding="utf-8") as f:
        return json.load(f)


def emit(obj, as_json, human=None):
    if as_json:
        print(json.dumps(obj, ensure_ascii=False, indent=2))
    else:
        print(human if human is not None else json.dumps(obj, ensure_ascii=False, indent=2))


def cmd_catalog(args):
    box = load_boxdef()
    lines = ["%s（%s）版 %s" % (box["name"], box["box_id"], box["version"]),
             box["description"], ""]
    for c in box["components"]:
        req = "必須" if c["required"] else "任意"
        deliv = "同梱" if c["delivery"] == "bundled" else "別便（同梱なし）"
        lines.append("・%s [%s／%s／%s] ― %s" % (c["name"], c["id"], req, deliv, c["desc"]))
    emit(box, args.json, "\n".join(lines))
    return 0


def collect_component_files(box, comp):
    """部品の実ファイル一覧を (src絶対パス, box内相対パス) で返す。"""
    out = []
    for item in comp["items"]:
        src = os.path.join(WORKSPACE, item["src"])
        dest = item["dest"]
        if os.path.isdir(src):
            for root, dirs, files in os.walk(src):
                dirs.sort()
                for name in sorted(files):
                    p = os.path.join(root, name)
                    rel = os.path.relpath(p, src)
                    out.append((p, os.path.join(dest, rel)))
        elif os.path.isfile(src):
            out.append((src, dest))
        else:
            raise FileNotFoundError("部品 %s の元が見つかりません: %s" % (comp["id"], item["src"]))
    return out


def cmd_build(args):
    box = load_boxdef()
    out_path = args.out or DEFAULT_OUT
    manifest = {"box_id": box["box_id"], "name": box["name"],
                "version": box["version"], "tool_version": VERSION,
                "components": [], "files": []}
    tmp_zip = out_path + ".tmp"
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    total_bytes = 0
    with zipfile.ZipFile(tmp_zip, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(BOXDEF, "box.json")
        for name in DEVICE_FILES:
            z.write(os.path.join(HERE, "device", name), os.path.join("device", name))
        for comp in box["components"]:
            entry = {"id": comp["id"], "name": comp["name"],
                     "required": comp["required"], "delivery": comp["delivery"],
                     "check_files": comp["check_files"], "files": 0, "bytes": 0}
            if comp["delivery"] == "bundled":
                for src, rel in collect_component_files(box, comp):
                    digest = sha256_of(src)
                    size = os.path.getsize(src)
                    z.write(src, rel)
                    manifest["files"].append({"path": rel, "sha256": digest,
                                              "size": size, "component": comp["id"]})
                    entry["files"] += 1
                    entry["bytes"] += size
                    total_bytes += size
            manifest["components"].append(entry)
        z.writestr("box-manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    os.replace(tmp_zip, out_path)
    result = {"ok": True, "zip": out_path, "zip_bytes": os.path.getsize(out_path),
              "payload_bytes": total_bytes,
              "components": manifest["components"],
              "files": len(manifest["files"])}
    human = ["Boxを組み立てました: %s（%d バイト）" % (out_path, result["zip_bytes"]),
             "部品 %d 件／ファイル %d 件" % (len(manifest["components"]), len(manifest["files"]))]
    for e in manifest["components"]:
        human.append("・%s: %s" % (e["name"],
                     ("%d ファイル" % e["files"]) if e["delivery"] == "bundled" else "別便（同梱なし）"))
    emit(result, args.json, "\n".join(human))
    return 0


def verify_tree(root, manifest):
    """導入済みの木を manifest と突き合わせる。結果の dict を返す。"""
    problems = []
    checked = 0
    for entry in manifest["files"]:
        p = os.path.join(root, entry["path"])
        if not os.path.isfile(p):
            problems.append({"path": entry["path"], "kind": "missing"})
            continue
        if os.path.getsize(p) != entry["size"] or sha256_of(p) != entry["sha256"]:
            problems.append({"path": entry["path"], "kind": "mismatch"})
            continue
        checked += 1
    comp_status = []
    problem_paths = {pr["path"] for pr in problems}
    for comp in manifest["components"]:
        missing_checks = [cf for cf in comp["check_files"]
                          if not os.path.exists(os.path.join(root, cf))]
        own_files = [f["path"] for f in manifest["files"] if f["component"] == comp["id"]]
        own_problems = [p for p in own_files if p in problem_paths]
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


def read_manifest_from_dir(root):
    with open(os.path.join(root, "box-manifest.json"), encoding="utf-8") as f:
        return json.load(f)


def cmd_install(args):
    to = os.path.abspath(args.to)
    os.makedirs(to, exist_ok=True)
    # 冪等: 同じ版が入っていて照合が通れば置き直しを省く
    state_path = os.path.join(to, "box-state.json")
    skipped = False
    if os.path.isfile(state_path) and os.path.isfile(os.path.join(to, "box-manifest.json")):
        try:
            state = json.load(open(state_path, encoding="utf-8"))
            manifest = read_manifest_from_dir(to)
            v = verify_tree(to, manifest)
            if state.get("version") and v["ok"]:
                skipped = True
        except Exception:
            pass
    if not skipped:
        with zipfile.ZipFile(args.zip) as z:
            z.extractall(to)
    manifest = read_manifest_from_dir(to)
    v = verify_tree(to, manifest)
    state = {"box_id": manifest["box_id"], "version": manifest["version"],
             "installed_at": __import__("datetime").datetime.now().astimezone().isoformat(),
             "skipped_reinstall": skipped}
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    report = {"box_id": manifest["box_id"], "version": manifest["version"],
              "install_dir": to, "verify": v, "skipped_reinstall": skipped}
    with open(os.path.join(to, "box-report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    human = ["導入先: %s" % to,
             "照合: %s（確認 %d ファイル／問題 %d 件）%s" % (
                 "OK" if v["ok"] else "NG", v["checked_files"],
                 len(v["problems"]), "／置き直しは省略（冪等）" if skipped else "")]
    for c in v["components"]:
        human.append("・%s: %s" % (c["name"], c["state"]))
    emit({"ok": v["ok"], **report}, args.json, "\n".join(human))
    return 0 if v["ok"] else 1


def cmd_verify(args):
    root = os.path.abspath(args.dir)
    manifest = read_manifest_from_dir(root)
    v = verify_tree(root, manifest)
    human = ["照合: %s（確認 %d ファイル／問題 %d 件）" % (
        "OK" if v["ok"] else "NG", v["checked_files"], len(v["problems"]))]
    for c in v["components"]:
        human.append("・%s: %s" % (c["name"], c["state"]))
    emit({"ok": v["ok"], **v}, args.json, "\n".join(human))
    return 0 if v["ok"] else 1


def main():
    ap = argparse.ArgumentParser(description="Box係 ― AISおすすめBoxの組み立て・導入・確認")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("catalog", "build"):
        p = sub.add_parser(name)
        p.add_argument("--json", action="store_true")
        if name == "build":
            p.add_argument("--out", default=None)
    p = sub.add_parser("install")
    p.add_argument("--zip", required=True)
    p.add_argument("--to", required=True)
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("verify")
    p.add_argument("--dir", required=True)
    p.add_argument("--json", action="store_true")
    args = ap.parse_args()
    return {"catalog": cmd_catalog, "build": cmd_build,
            "install": cmd_install, "verify": cmd_verify}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
