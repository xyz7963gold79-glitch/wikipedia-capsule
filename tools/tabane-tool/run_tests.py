#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""組織一致点検係（tabane-tool）の自動テスト。

一時フォルダに見本の作業場（台帳・children・specs・組織図）を作り、
一致する場合は「一致」、ずらした場合はずれが申告される事を確かめる。
実物の台帳には触らない（実物への読み取り確認は最後に読み取り専用で行う）。
"""

import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tabane  # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f" ― {detail}" if detail and not cond else ""))


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def build_workspace(root, break_what=None):
    """見本の作業場を作る。break_what で意図的にずらす。"""
    members = ["alpha", "beta"]
    if break_what == "specs-extra":
        spec_members = ["alpha.json", "beta.json", "gamma.json"]
    else:
        spec_members = ["alpha.json", "beta.json"]
    components = [
        {"id": "ai-creator-children", "name": "記録", "path": "ai-creator/children",
         "type": "directory", "version": "現行", "members": members, "role": "x"},
        {"id": "ai-creator-specs", "name": "仕様", "path": "ai-creator/specs",
         "type": "directory", "version": "現行", "members": spec_members, "role": "x"},
        {"id": "tool-sample", "name": "見本係", "path": "sample-tool",
         "type": "directory", "version": "0.1.0", "role": "x"},
    ]
    if break_what == "missing-path":
        components.append({"id": "tool-ghost", "name": "幽霊係", "path": "ghost-tool",
                           "type": "directory", "version": "0.1.0", "role": "x"})
    uses = ["tool-sample"] if break_what != "bad-use" else ["tool-sample", "tool-nai"]
    manifest = {
        "version": "0.0.0", "components": components,
        "departments": [{"id": "dept-x", "name": "見本部", "uses": uses}],
    }
    write(os.path.join(root, "ai-pc/manifest.json"),
          json.dumps(manifest, ensure_ascii=False))
    os.makedirs(os.path.join(root, "sample-tool"), exist_ok=True)
    disk_members = ["alpha", "beta"] if break_what != "disk-extra" else ["alpha", "beta", "delta"]
    for m in disk_members:
        os.makedirs(os.path.join(root, "ai-creator/children", m), exist_ok=True)
    for m in spec_members:
        write(os.path.join(root, "ai-creator/specs", m), "{}")
    org = "# 組織図\n\n部品 tool-sample を使う。\n"
    if break_what == "org-ghost":
        org += "部品 tool-maboroshi も使う。\n"
    write(os.path.join(root, "org.md"), org)
    return {
        "manifest": "ai-pc/manifest.json", "org_chart": "org.md",
        "children_dir": "ai-creator/children", "specs_dir": "ai-creator/specs",
        "staff_allowlist": [],
    }


def main():
    tmp = tempfile.mkdtemp(prefix="tabane-test-")

    # 1. 一致する見本は「一致」
    root = os.path.join(tmp, "good")
    cfg = build_workspace(root)
    res = tabane.run_checks(cfg, root)
    check("一致する見本は「一致」", res["consistent"], json.dumps(res["mismatches"], ensure_ascii=False))
    check("点検項目が6件ある", len(res["checks"]) == 6, str(len(res["checks"])))

    # 2. 部品の置き場所が無いと申告される
    root = os.path.join(tmp, "missing")
    cfg = build_workspace(root, break_what="missing-path")
    res = tabane.run_checks(cfg, root)
    check("置き場所の無い部品が申告される",
          not res["consistent"] and any("tool-ghost" in m["detail"] for m in res["mismatches"]))

    # 3. 部署の参照先が無いと申告される
    root = os.path.join(tmp, "baduse")
    cfg = build_workspace(root, break_what="bad-use")
    res = tabane.run_checks(cfg, root)
    check("無い参照先（tool-nai）が申告される",
          any("tool-nai" in m["detail"] for m in res["mismatches"]))

    # 4. specsに余分な名前があると申告される
    root = os.path.join(tmp, "specs")
    cfg = build_workspace(root, break_what="specs-extra")
    res = tabane.run_checks(cfg, root)
    check("specsの余分（gamma）が申告される",
          any("gamma" in m["detail"] for m in res["mismatches"]))

    # 5. 実フォルダに余分があると申告される
    root = os.path.join(tmp, "disk")
    cfg = build_workspace(root, break_what="disk-extra")
    res = tabane.run_checks(cfg, root)
    check("実フォルダの余分（delta）が申告される",
          any("delta" in m["detail"] for m in res["mismatches"]))

    # 6. 組織図にだけある部品idは申告される
    root = os.path.join(tmp, "org")
    cfg = build_workspace(root, break_what="org-ghost")
    res = tabane.run_checks(cfg, root)
    check("組織図にだけある部品（tool-maboroshi）が申告される",
          any("tool-maboroshi" in m["detail"] for m in res["mismatches"]))

    # 7. レポートの形
    root = os.path.join(tmp, "good2")
    cfg = build_workspace(root)
    res = tabane.run_checks(cfg, root)
    rep = tabane.render_report(res, cfg)
    check("レポートに判定と注記がある",
          "一致しています" in rep and "組織の変更" in rep)

    # 8. 実物の台帳への読み取り確認（変更しない）
    real_cfg = tabane.load_config(os.path.join(HERE, "config.json"))
    real = tabane.run_checks(real_cfg, tabane.WORKSPACE)
    check("実物の台帳で点検が最後まで走る", isinstance(real["checks"], list) and len(real["checks"]) >= 4)
    check("実物の部品数が70以上", real["component_count"] >= 70, str(real["component_count"]))
    print(f"参考：実物の現在のずれ申告は{len(real['mismatches'])}件"
          "（内容は第2段の台帳整理で解消する想定の物を含む）")

    # 9. CLIが動く
    out = subprocess.run([sys.executable, os.path.join(HERE, "tabane.py"),
                          "check", "--json"],
                         capture_output=True, text=True)
    data = json.loads(out.stdout)
    check("CLIのJSON出力が読める", out.returncode == 0 and "checks" in data)

    failed = [n for n, ok in RESULTS if not ok]
    print("---")
    print(f"合計 {len(RESULTS)} 件中 {len(RESULTS) - len(failed)} 件合格")
    if failed:
        print("失敗:", "／".join(failed))
        return 1
    print("全件合格")
    return 0


if __name__ == "__main__":
    sys.exit(main())
