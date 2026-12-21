#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""file_guard.py — 重要ファイルの目録・照合・自動復旧の仕組み。

2026-12-20 に大きなファイルの消失が相次いだ（融合第2版・第3版のGGUFと
merged、あかり標準モデル、英語版カプセル）ため、代表の指示で新設した。

使い方:
  python3 file_guard.py build                 目録を作る（inventory.json / .md）
  python3 file_guard.py check                 目録と実物を照合する（異常時 exit 2）
  python3 file_guard.py restore [--only 文字列] [--dry-run]
                                                消失した物を復旧元から自動で戻す
  python3 file_guard.py status                目録の概要を表示する

決め:
- restore は「無い物」だけを戻す。実在するファイルは決して上書きしない
  （変わっている物は報告だけして、手で扱う）。
- 戻した後は必ずサイズと sha256 を目録と照合してから置く。
"""
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

HOME = os.path.expanduser("~")
BASE = os.path.join(HOME, "workspace", "file-guard")
INV_JSON = os.path.join(BASE, "inventory.json")
INV_MD = os.path.join(BASE, "inventory.md")
REPORTS = os.path.join(BASE, "reports")
KAGGLE_HELPER = os.path.join(
    HOME, "workspace", "ais-agent", "training", "fusion-2026-12-19",
    "kaggle", "kaggle_kernel.py")
FUSION = os.path.join(
    HOME, "workspace", "ais-agent", "training", "fusion-2026-12-19", "results")
LANGS = os.path.join(HOME, "workspace", "z-wikipedia", "world-build", "langs")

HF_MODEL_URL = ("https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF"
                "/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf")

MANUAL_DRIVE = {
    "type": "manual",
    "note": "Google Drive へ転送済みの完成版パッケージ側に同内容あり"
            "（world-build の drive_upload 1064/1064 完了）。"
            "または world_build.py で再構築可能。自動復旧の対象外。",
}
MANUAL_LOCAL = {
    "type": "manual",
    "note": "復旧元はこのVM内のみ（外部公開・複製は未実施の版を含む）。"
            "消失した場合は朝の報告で知らせる。",
}

# ---------------------------------------------------------------- targets
# (group, glob pattern or None, recovery, note)
GLOB_TARGETS = [
    ("akari-model",
     os.path.join(HOME, "workspace", "ais-agent", "models", "*.gguf"),
     {"type": "http", "url": HF_MODEL_URL,
      "note": "Hugging Face 配布元 Qwen/Qwen2.5-1.5B-Instruct-GGUF"},
     "あかり標準モデル"),
    ("fusion-v2",
     os.path.join(FUSION, "v2", "*.gguf"),
     {"type": "kaggle", "kernel": "akari-fusion-gguf2-20261220",
      "note": "Kaggleカーネル okazakiyukio/akari-fusion-gguf2-20261220 の出力"},
     "融合第2版 GGUF"),
    ("fusion-v2",
     os.path.join(FUSION, "v2", "merged", "model.safetensors"),
     {"type": "kaggle", "kernel": "akari-fusion-restore-20261219",
      "note": "Kaggleカーネル okazakiyukio/akari-fusion-restore-20261219 の出力"},
     "融合第2版 統合モデル"),
    ("fusion-v2",
     os.path.join(FUSION, "v2", "lora-out", "adapter_model.safetensors"),
     {"type": "kaggle", "kernel": "akari-fusion-restore-20261219",
      "note": "同上"},
     "融合第2版 LoRAアダプタ"),
    ("fusion-v3",
     os.path.join(FUSION, "v3", "akari-core-v3-q4_k_m.gguf"),
     {"type": "kaggle", "kernel": "akari-fusion-v3-20261220",
      "note": "Kaggleカーネル okazakiyukio/akari-fusion-v3-20261220 の出力"},
     "融合第3版 GGUF"),
    ("fusion-v3-parts",
     os.path.join(FUSION, "v3", "akari-core-v3-f16.gguf.parts", "part*"),
     {"type": "kaggle", "kernel": "akari-fusion-v3-20261220",
      "note": "第3版F16の分割パート（連結で完全形になる）"},
     "融合第3版 F16 分割パート"),
    ("fusion-v3",
     os.path.join(FUSION, "v3", "lora-out", "adapter_model.safetensors"),
     {"type": "kaggle", "kernel": "akari-fusion-v3-20261220",
      "note": "同上"},
     "融合第3版 LoRAアダプタ"),
    ("fusion-v4",
     os.path.join(FUSION, "v4", "*.gguf"),
     {"type": "kaggle", "kernel": "akari-fusion-v4-20261220",
      "note": "Kaggleカーネル okazakiyukio/akari-fusion-v4-20261220 の出力"},
     "融合第4版 GGUF"),
    ("fusion-v4",
     os.path.join(FUSION, "v4", "lora-out", "adapter_model.safetensors"),
     {"type": "kaggle", "kernel": "akari-fusion-v4-20261220",
      "note": "同上"},
     "融合第4版 LoRAアダプタ"),
    ("fusion-pairs",
     os.path.join(FUSION, "v*", "pairs_v*.jsonl"),
     {"type": "manual",
      "note": "学習ペアは ~/workspace/ais-agent/training/fusion-2026-12-19/ "
              "直下にも同名の正本あり"},
     "融合 学習ペア"),
    ("capsule-langs",
     os.path.join(LANGS, "*.body.xz"),
     MANUAL_DRIVE,
     "世界カプセル 言語別ボディ"),
    ("capsule-langs",
     os.path.join(LANGS, "*.zdot"),
     MANUAL_DRIVE,
     "世界カプセル 言語別カプセル"),
    ("code-vlm",
     os.path.join(HOME, "workspace", "megacloud-virtual-large",
                  "virtual_large", "*.py"),
     MANUAL_LOCAL, "仮想大規模モデル 正本コード"),
    ("code-vlm",
     os.path.join(HOME, "workspace", "megacloud-virtual-large", "vlm_cli.py"),
     MANUAL_LOCAL, "仮想大規模モデル CLI"),
    ("code-jutai",
     os.path.join(HOME, "workspace", "jutai-large", "*.py"),
     MANUAL_LOCAL, "十諦論エンジン 正本コード"),
    ("code-akari",
     os.path.join(HOME, "workspace", "ais-agent", "*.py"),
     MANUAL_LOCAL, "あかり 本体コード"),
    ("code-akari",
     os.path.join(HOME, "workspace", "ais-agent", "model.json"),
     MANUAL_LOCAL, "あかり モデル枠"),
    ("equip",
     os.path.join(HOME, "workspace", "your_files", "あかり装備-2026-12-20",
                  "パッケージ", "akari-equip-1.0.0.zip"),
     MANUAL_LOCAL, "Pixel 8a 装備パッケージ"),
]

# 実在しない／不完全だが、記録として目録に残す物（期待値つき）
EXPECTED = [
    {"path": os.path.join(FUSION, "v2", "akari-core-v2-f16.gguf"),
     "group": "fusion-v2",
     "size": 3093669024,
     "sha256": "73f0f821806ef0452e69d49730d50ef403f75267bbb00f73cc8346"
               "ceee1ce4b8",
     "recovery": {"type": "kaggle", "kernel": "akari-fusion-gguf2-20261220",
                  "note": "Kaggleカーネル出力に完全形あり"},
     "note": "融合第2版 F16 GGUF（2026-12-20 時点で消失中。カーネル側記録"
             " gguf_summary.json の値）"},
    {"path": os.path.join(FUSION, "v3", "akari-core-v3-f16.gguf"),
     "group": "fusion-v3",
     "size": 3093669024,
     "sha256": "cb436bf065866c2384c8371b27da5db7e88b309d4f6f036ac2f322154d55d15c",
     "recovery": {"type": "parts",
                  "note": "分割パート12点（目録 fusion-v3-parts）が完全形。"
                          "連結して組み立てる。自動復旧の対象外。"},
     "note": "融合第3版 F16 GGUF（連結済み単一ファイルは不完全な途中形。"
             "期待値はカーネル側記録 gguf_summary.json の値）"},
    {"path": os.path.join(LANGS, "enwiki.zdot"),
     "group": "capsule-langs",
     "size": 7008659962,
     "sha256": "14fe223230952db14d32d772b82add1a4ecf872912297c6f982d8db7"
               "ea79e612",
     "recovery": MANUAL_DRIVE,
     "note": "英語版カプセル（2026-12-20 の見張りで消失を確認。"
             "期待値は langs/enwiki.json の記録）"},
    {"path": os.path.join(LANGS, "enwiki.body.xz"),
     "group": "capsule-langs",
     "size": 5576035380,
     "sha256": None,
     "recovery": MANUAL_DRIVE,
     "note": "英語版ボディxz（消失中。サイズは enwiki.body.xz.manifest.json"
             " の xz_bytes。ファイル自体のsha256は未記録のためサイズのみ照合）"},
]


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1 << 23)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def build():
    entries = {}
    for group, pattern, recovery, note in GLOB_TARGETS:
        for path in sorted(glob.glob(pattern)):
            if not os.path.isfile(path):
                continue
            entries[path] = {
                "path": path, "group": group,
                "size": os.path.getsize(path),
                "sha256": sha256_of(path),
                "recovery": recovery, "note": note,
            }
    for exp in EXPECTED:
        path = exp["path"]
        if path in entries:
            # 実在するが期待値と違う物（例：第3版F16の途中形）は期待値を正とする
            actual = entries.pop(path)
            entries[path] = {
                "path": path, "group": exp["group"],
                "size": exp["size"], "sha256": exp["sha256"],
                "recovery": exp["recovery"], "note": exp["note"],
                "actual_at_build": {"size": actual["size"],
                                    "sha256": actual["sha256"]},
            }
        else:
            entries[path] = {
                "path": path, "group": exp["group"],
                "size": exp["size"], "sha256": exp["sha256"],
                "recovery": exp["recovery"], "note": exp["note"],
                "actual_at_build": None,
            }
    inv = {"built_at": now_iso(), "entries": sorted(
        entries.values(), key=lambda e: (e["group"], e["path"]))}
    os.makedirs(REPORTS, exist_ok=True)
    with open(INV_JSON, "w", encoding="utf-8") as f:
        json.dump(inv, f, ensure_ascii=False, indent=1)
    write_md(inv)
    total = sum(e["size"] for e in inv["entries"])
    print(f"目録を作成: {len(inv['entries'])} 件 / 合計 {total} バイト")
    return inv


def write_md(inv):
    lines = ["# 重要ファイル目録（file-guard）", "",
             f"作成: {inv['built_at']}", "",
             "| グループ | ファイル | サイズ | 復旧元 |",
             "|---|---|---:|---|"]
    for e in inv["entries"]:
        rec = e["recovery"]
        src = {"http": "HTTP配布元", "kaggle": "Kaggle出力",
               "manual": "手動", "parts": "分割パート"}.get(
                   rec["type"], rec["type"])
        lines.append(f"| {e['group']} | {e['path']} | {e['size']} | {src} |")
    lines += ["", "詳細（sha256・復旧元の注記）は inventory.json を正とする。"]
    with open(INV_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def load_inv():
    with open(INV_JSON, encoding="utf-8") as f:
        return json.load(f)


def check_one(e):
    """戻り値: (status, detail) status in ok/missing/changed"""
    path = e["path"]
    if not os.path.isfile(path):
        return "missing", "ファイルが無い"
    size = os.path.getsize(path)
    if size != e["size"]:
        return "changed", f"サイズ不一致 実物 {size} / 目録 {e['size']}"
    if e["sha256"]:
        digest = sha256_of(path)
        if digest != e["sha256"]:
            return "changed", "sha256不一致"
    return "ok", ""


def check():
    inv = load_inv()
    results = []
    bad = 0
    for e in inv["entries"]:
        status, detail = check_one(e)
        if status != "ok":
            bad += 1
        results.append({"path": e["path"], "group": e["group"],
                        "status": status, "detail": detail,
                        "recovery_type": e["recovery"]["type"]})
    report = {"checked_at": now_iso(), "total": len(results),
              "ng": bad, "results": [r for r in results if r["status"] != "ok"]}
    os.makedirs(REPORTS, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    with open(os.path.join(REPORTS, f"check-{stamp}.json"), "w",
              encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    with open(os.path.join(REPORTS, "latest_check.json"), "w",
              encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    with open(os.path.join(REPORTS, "check_log.md"), "a",
              encoding="utf-8") as f:
        f.write(f"- {report['checked_at']} 照合 {report['total']} 件 / "
                f"異常 {bad} 件\n")
        for r in report["results"]:
            f.write(f"  - [{r['status']}] {r['path']} ({r['detail']})\n")
    print(f"照合: {report['total']} 件中 異常 {bad} 件")
    for r in report["results"]:
        print(f"  [{r['status']}] {r['path']} ({r['detail']})")
    return 2 if bad else 0


def verify_file(path, e):
    if not os.path.isfile(path):
        return False
    if os.path.getsize(path) != e["size"]:
        return False
    if e["sha256"] and sha256_of(path) != e["sha256"]:
        return False
    return True


def restore_http(e, dry_run):
    dest = e["path"]
    tmp = dest + ".restoring"
    if dry_run:
        return f"dry-run: {e['recovery']['url']} から取得予定"
    cmd = ["curl", "-L", "-C", "-", "-o", tmp, e["recovery"]["url"]]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    if r.returncode != 0:
        return f"取得失敗: curl exit {r.returncode}"
    if not verify_file(tmp, e):
        os.remove(tmp)
        return "照合不一致のため破棄（元の置き場には置いていない）"
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.move(tmp, dest)
    return "復旧完了（サイズ・sha256 照合一致）"


def restore_kaggle(e, dry_run):
    slug = e["recovery"]["kernel"]
    dest = e["path"]
    if dry_run:
        return f"dry-run: Kaggleカーネル {slug} の出力から取得予定"
    staging = os.path.join(BASE, "staging", slug)
    r = subprocess.run(
        [sys.executable, KAGGLE_HELPER, "output", slug, staging],
        capture_output=True, text=True, timeout=3600)
    if r.returncode != 0:
        return f"取得失敗: kaggle_kernel.py exit {r.returncode}"
    base = os.path.basename(dest)
    found = None
    for root, _dirs, files in os.walk(staging):
        if base in files:
            found = os.path.join(root, base)
            break
    if not found:
        return f"カーネル出力に {base} が無い"
    if not verify_file(found, e):
        return "照合不一致のため置いていない"
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.move(found, dest)
    return "復旧完了（サイズ・sha256 照合一致）"


def restore(only=None, dry_run=False):
    inv = load_inv()
    acted = []
    for e in inv["entries"]:
        if only and only not in e["path"]:
            continue
        status, _detail = check_one(e)
        if status == "ok":
            if only:
                acted.append((e["path"], "戻し不要（照合一致）"))
            continue
        if status == "changed":
            acted.append((e["path"],
                          "実在するが目録と違うため自動では触らない（手動扱い）"))
            continue
        rtype = e["recovery"]["type"]
        if rtype == "http":
            acted.append((e["path"], restore_http(e, dry_run)))
        elif rtype == "kaggle":
            acted.append((e["path"], restore_kaggle(e, dry_run)))
        else:
            acted.append((e["path"],
                          f"復旧元が {rtype} のため自動復旧の対象外（手動）"))
    report = {"restored_at": now_iso(), "dry_run": dry_run, "items": acted}
    os.makedirs(REPORTS, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    with open(os.path.join(REPORTS, f"restore-{stamp}.json"), "w",
              encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    for path, msg in acted:
        print(f"- {path}: {msg}")
    if not acted:
        print("対象なし")
    return 0


def status():
    inv = load_inv()
    groups = {}
    for e in inv["entries"]:
        groups.setdefault(e["group"], 0)
        groups[e["group"]] += 1
    print(f"目録作成: {inv['built_at']} / 全 {len(inv['entries'])} 件")
    for g, n in sorted(groups.items()):
        print(f"  {g}: {n} 件")
    return 0


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    cmd = argv[1]
    if cmd == "build":
        build()
        return 0
    if cmd == "check":
        return check()
    if cmd == "restore":
        only = None
        dry = "--dry-run" in argv
        if "--only" in argv:
            only = argv[argv.index("--only") + 1]
        return restore(only=only, dry_run=dry)
    if cmd == "status":
        return status()
    print("unknown command: " + cmd, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
