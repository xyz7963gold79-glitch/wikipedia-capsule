#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""組織一致点検係（tabane-tool）。

組織管理部のたばねが担ってきた手順――組織図と名簿・ソフトウェアパソコン
台帳（ai-pc/manifest.json）・小さいAI達の記録（children/specs）の一致点検――
を、そのまま部品にした道具です。

線引き:
- 組織の変更（新設・廃止・配属の決定）その物はしません。記録と点検と、
  ずれの申告までです（たばねの役割の線引きそのまま）
- 読み取り専用です。どのファイルも変更しません
- 担当の表記ゆれ（例：「事務員ボット」はAIではない等）は、点検の対象外として
  config.json の allowlist に明示した物だけを除外します。黙って見逃しません

点検する事:
  1. 台帳の部品（components）の path が全て実在するか
  2. 部署（departments）の uses が全て実在の部品idを指しているか
  3. 台帳の children 名簿（ai-creator-children の members）と specs の
     ファイル一覧が一致するか
  4. children の実フォルダ一覧と台帳の名簿が一致するか
  5. 組織図と名簿（Markdown）に書かれた部品id（tool-... 等）が、
     台帳にもあるか／台帳にある部品idが名簿にも書かれているか

使い方:
  python3 tabane.py check
  python3 tabane.py check --out report.md
  python3 tabane.py check --json
  （探す場所は config.json。path は作業場起点の相対パス）
"""

import argparse
import json
import os
import re
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

VERSION = "0.1.0"
HERE = os.path.dirname(os.path.abspath(__file__))
WORKSPACE = os.path.dirname(HERE)

DEFAULT_CONFIG = {
    "manifest": "ai-pc/manifest.json",
    "org_chart": "your_files/AIS・組織図と名簿.md",
    "children_dir": "ai-creator/children",
    "specs_dir": "ai-creator/specs",
    "staff_allowlist": ["Muse", "下請けAI網", "事務員ボット", "エリカ", "F-Bot"],
}


def error_exit(msg):
    print(f"エラー: {msg}", file=sys.stderr)
    sys.exit(1)


def load_config(path):
    cfg = dict(DEFAULT_CONFIG)
    if path and os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                cfg.update(json.load(f))
        except json.JSONDecodeError as e:
            error_exit(f"設定ファイルの形式が壊れています: {path} ({e})")
    return cfg


def run_checks(cfg, workspace):
    """点検を実行し、結果 dict を返す。"""
    def wpath(rel):
        return os.path.join(workspace, rel)

    result = {
        "checks": [],
        "mismatches": [],
        "missing_files": [],
    }

    def mismatch(kind, detail):
        result["mismatches"].append({"kind": kind, "detail": detail})

    # --- 台帳の読み込み ---
    manifest_path = wpath(cfg["manifest"])
    if not os.path.exists(manifest_path):
        error_exit(f"台帳が見つかりません: {cfg['manifest']}")
    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    components = manifest.get("components", [])
    departments = manifest.get("departments", [])
    comp_ids = [c.get("id") for c in components]
    comp_id_set = set(comp_ids)

    # 1. 部品の path の実在
    missing_paths = []
    for c in components:
        rel = c.get("path", "")
        if not rel or not os.path.exists(wpath(rel)):
            missing_paths.append(f"{c.get('id')}（{rel or 'パスなし'}）")
    result["checks"].append({
        "name": "台帳の部品の置き場所の実在",
        "total": len(components), "bad": len(missing_paths),
        "details": missing_paths})
    for d in missing_paths:
        mismatch("部品の置き場所が無い", d)

    # 2. 部署の uses の参照先
    bad_uses = []
    uses_total = 0
    for d in departments:
        for u in d.get("uses", []):
            uses_total += 1
            if u not in comp_id_set:
                bad_uses.append(f"{d.get('id')} → {u}")
    result["checks"].append({
        "name": "部署の使う道具の参照先",
        "total": uses_total, "bad": len(bad_uses), "details": bad_uses})
    for d in bad_uses:
        mismatch("部署の参照先が台帳に無い", d)

    # 3・4. children / specs の一致
    children_comp = next((c for c in components if c.get("id") == "ai-creator-children"), None)
    specs_comp = next((c for c in components if c.get("id") == "ai-creator-specs"), None)
    members = list(children_comp.get("members", [])) if children_comp else []
    spec_members = []
    if specs_comp:
        spec_members = [m[:-5] if m.endswith(".json") else m
                        for m in specs_comp.get("members", [])]

    if children_comp and specs_comp:
        only_children = sorted(set(members) - set(spec_members))
        only_specs = sorted(set(spec_members) - set(members))
        details = ([f"specsに無い: {x}" for x in only_children] +
                   [f"children名簿に無い: {x}" for x in only_specs])
        result["checks"].append({
            "name": "children名簿とspecs一覧の一致",
            "total": max(len(members), len(spec_members)),
            "bad": len(details), "details": details})
        for d in details:
            mismatch("children/specsの不一致", d)

    children_dir = wpath(cfg["children_dir"])
    if os.path.isdir(children_dir) and members:
        actual = sorted(d for d in os.listdir(children_dir)
                        if os.path.isdir(os.path.join(children_dir, d)))
        only_ledger = sorted(set(members) - set(actual))
        only_disk = sorted(set(actual) - set(members))
        details = ([f"実フォルダが無い: {x}" for x in only_ledger] +
                   [f"台帳の名簿に無い: {x}" for x in only_disk])
        result["checks"].append({
            "name": "children実フォルダと台帳名簿の一致",
            "total": max(len(members), len(actual)),
            "bad": len(details), "details": details})
        for d in details:
            mismatch("children実フォルダとの不一致", d)

        # specs の実ファイルとの一致
        specs_dir = wpath(cfg["specs_dir"])
        if os.path.isdir(specs_dir):
            actual_specs = sorted(fn[:-5] for fn in os.listdir(specs_dir)
                                  if fn.endswith(".json"))
            only_l = sorted(set(members) - set(actual_specs))
            only_d = sorted(set(actual_specs) - set(members))
            details = ([f"specs実ファイルが無い: {x}" for x in only_l] +
                       [f"台帳の名簿に無い: {x}" for x in only_d])
            result["checks"].append({
                "name": "specs実ファイルと台帳名簿の一致",
                "total": max(len(members), len(actual_specs)),
                "bad": len(details), "details": details})
            for d in details:
                mismatch("specs実ファイルとの不一致", d)

    # 5. 組織図と名簿に書かれた部品idとの照合
    org_path = wpath(cfg["org_chart"])
    if os.path.exists(org_path):
        with open(org_path, encoding="utf-8") as f:
            org_text = f.read()
        mentioned = set(re.findall(r"(?:tool|module)-[a-z0-9][a-z0-9\-]*", org_text))
        mentioned |= set(re.findall(r"ai-creator-(?:children|specs|create)", org_text))
        only_org = sorted(mentioned - comp_id_set)
        only_ledger = sorted(comp_id_set - mentioned)
        result["checks"].append({
            "name": "組織図と名簿に書かれた部品id（名簿→台帳）",
            "total": len(mentioned), "bad": len(only_org),
            "details": [f"台帳に無い: {x}" for x in only_org]})
        for x in only_org:
            mismatch("名簿にあるが台帳に無い部品", x)
        result["org_only_note"] = (
            "台帳にあるが名簿の本文にidで書かれていない部品は"
            f"{len(only_ledger)}件あります（名前で書かれている物を含むため、"
            "これは申告のみで、不一致には数えません）")
        result["ledger_only_ids"] = only_ledger
    else:
        result["missing_files"].append(cfg["org_chart"])

    result["component_count"] = len(components)
    result["department_count"] = len(departments)
    result["member_count"] = len(members)
    result["consistent"] = len(result["mismatches"]) == 0
    return result


def render_report(res, cfg):
    lines = []
    lines.append("# 組織一致点検レポート")
    lines.append("")
    lines.append(f"作成：組織一致点検係（tabane-tool）v{VERSION}")
    lines.append(f"台帳：{cfg['manifest']}（部品{res['component_count']}件／部署{res['department_count']}件）")
    lines.append("")
    lines.append("## 判定")
    lines.append("")
    if res["consistent"]:
        lines.append("- **一致しています**（ずれの申告はありません）")
    else:
        lines.append(f"- **ずれが{len(res['mismatches'])}件あります**（下記の申告のとおり）")
    lines.append("")
    lines.append("## 点検の内訳")
    lines.append("")
    lines.append("| 点検 | 対象 | ずれ |")
    lines.append("|---|---|---|")
    for c in res["checks"]:
        lines.append(f"| {c['name']} | {c['total']} | {c['bad']} |")
    lines.append("")
    if res["mismatches"]:
        lines.append("## ずれの申告")
        lines.append("")
        for m in res["mismatches"]:
            lines.append(f"- （{m['kind']}）{m['detail']}")
        lines.append("")
    if res.get("org_only_note"):
        lines.append("## 申告のみ（不一致に数えない物）")
        lines.append("")
        lines.append(f"- {res['org_only_note']}")
        lines.append("")
    lines.append("## 注記")
    lines.append("")
    lines.append("- この点検は記録の一致を見るだけです。組織の変更（新設・廃止・配属の決定）は行いません")
    lines.append("- どのファイルも変更していません（読み取り専用）")
    lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="組織一致点検係：組織図・台帳・記録の一致点検")
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("check", help="一致点検を行う")
    c.add_argument("--config", default=os.path.join(HERE, "config.json"))
    c.add_argument("--workspace", default=WORKSPACE)
    c.add_argument("--out", help="レポート（Markdown）の保存先")
    c.add_argument("--json", action="store_true", help="結果をJSONで出す")
    args = ap.parse_args()

    if args.cmd != "check":
        ap.print_help()
        return 1
    cfg = load_config(args.config)
    res = run_checks(cfg, args.workspace)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        report = render_report(res, cfg)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as f:
                f.write(report)
            print(f"レポートを保存しました: {args.out}")
        else:
            print(report)
        print(f"判定: {'一致' if res['consistent'] else 'ずれあり'}"
              f"（ずれ{len(res['mismatches'])}件）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
