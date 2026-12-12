#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""版点検係（tonoe-tool）。

商品整備部のとのえが担ってきた手順――販売パッケージの版（バージョン）の
一致点検と、必須ファイルの揃いの点検――を、そのまま部品にした道具です。

線引き:
- 商品その物の変更（値段・説明文の書き換え・版の付け直し）はしません。
  点検と、ずれの申告までです
- 読み取り専用です。どのファイルも変更しません
- 版の宣言が見つからないファイルは「宣言なし」として数え、
  見つからない版を作って埋める事はしません

点検する事（商品フォルダごと）:
  1. 必須ファイルの揃い：フォルダに商品説明文.md があるか、配布ZIPの中に
     使い方マニュアル.md と ライセンス.md が入っているか
     （この家の販売パッケージの約束事。マニュアルとライセンスはZIPの中が正本）
  2. 版の宣言の一致：次の場所に書かれた版が、商品の中で食い違っていないか
     - zenodo-state.json の version
     - box_component.json の version（あれば）
     - README.md の見出し・本文の「vX.Y.Z」「バージョンX.Y.Z」
     - 商品説明文.md／使い方マニュアル.md の「バージョンX.Y.Z」
  3. zenodo-state.json がある場合は、公開の状態（verified_status）も申告する

使い方:
  python3 tonoe.py check
  python3 tonoe.py check --product 引き出し係
  python3 tonoe.py check --out report.md
  python3 tonoe.py check --json
  （対象の置き場は config.json。path は作業場起点の相対パス）
"""

import argparse
import json
import os
import re
import sys
import zipfile

for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

VERSION = "0.2.0"
HERE = os.path.dirname(os.path.abspath(__file__))
WORKSPACE = os.path.dirname(HERE)

REQUIRED_FOLDER_FILES = ["商品説明文.md"]
REQUIRED_ZIP_FILES = ["使い方マニュアル.md", "ライセンス.md"]
VERSION_RE = re.compile(r"(?:バージョン|version|v)\s*([0-9]+\.[0-9]+\.[0-9]+)", re.IGNORECASE)

DEFAULT_CONFIG = {
    "packages_root": "your_files/販売パッケージ",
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


def read_text(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return None


def versions_in_text(text, head_lines=None):
    """版の宣言を探す。head_lines を指定すると冒頭の行だけを見る
    （文書の本文には他の製品の版への言及が普通に含まれるため、
    自製品の版の宣言は冒頭の数行に限って読むのがこの家の約束事）。"""
    if not text:
        return set()
    if head_lines:
        text = "\n".join(text.splitlines()[:head_lines])
    return set(VERSION_RE.findall(text))


def find_distribution_zip(folder, product_name):
    """配布ZIPを探す。商品名を含む物を優先し、無ければ最大のZIP。"""
    zips = []
    for fn in os.listdir(folder):
        if fn.lower().endswith(".zip"):
            zips.append(os.path.join(folder, fn))
    if not zips:
        return None
    named = [z for z in zips if product_name in os.path.basename(z)]
    if named:
        return sorted(named)[0]
    return max(zips, key=lambda z: os.path.getsize(z))


def check_product(folder):
    """1商品分の点検。結果 dict を返す。"""
    name = os.path.basename(folder)
    declared = {}   # 出所 -> 版
    missing = []

    for req in REQUIRED_FOLDER_FILES:
        if not os.path.exists(os.path.join(folder, req)):
            missing.append(req)

    # 配布ZIPの中の必須ファイル（マニュアルとライセンスはZIPの中が正本）
    # あわせて、ZIPの中の文書の版の宣言も集める
    zip_path = find_distribution_zip(folder, name)
    zip_name = None
    zip_texts = {}
    if zip_path is None:
        missing.append("配布ZIP")
    else:
        zip_name = os.path.basename(zip_path)
        try:
            with zipfile.ZipFile(zip_path) as z:
                basenames = set()
                for n in z.namelist():
                    basenames.add(n.replace("\\", "/").rstrip("/").split("/")[-1])
                for req in REQUIRED_ZIP_FILES:
                    if req not in basenames:
                        missing.append(f"{req}（ZIP内）")
                for n in z.namelist():
                    base = n.replace("\\", "/").rstrip("/").split("/")[-1]
                    if base in ("README.md", "使い方マニュアル.md") and base not in zip_texts:
                        try:
                            zip_texts[base] = z.read(n).decode("utf-8", errors="replace")
                        except KeyError:
                            pass
        except zipfile.BadZipFile:
            missing.append("配布ZIP（壊れています）")
    for fname, text in zip_texts.items():
        vs = versions_in_text(text, head_lines=6)
        if len(vs) == 1:
            declared[f"ZIP内：{fname}"] = next(iter(vs))
        elif len(vs) > 1:
            declared[f"ZIP内：{fname}"] = "（複数：" + "・".join(sorted(vs)) + "）"

    state_path = os.path.join(folder, "zenodo-state.json")
    zenodo_status = None
    zenodo_doi = None
    if os.path.exists(state_path):
        try:
            with open(state_path, encoding="utf-8") as f:
                st = json.load(f)
            if st.get("version"):
                declared["zenodo-state.json"] = st["version"]
            zenodo_status = st.get("verified_status")
            zenodo_doi = st.get("doi")
        except (json.JSONDecodeError, OSError):
            declared["zenodo-state.json"] = "（読めません）"

    box_path = os.path.join(folder, "box_component.json")
    if os.path.exists(box_path):
        try:
            with open(box_path, encoding="utf-8") as f:
                bx = json.load(f)
            if bx.get("version"):
                declared["box_component.json"] = bx["version"]
        except (json.JSONDecodeError, OSError):
            pass

    for fname in ["README.md", "商品説明文.md", "使い方マニュアル.md"]:
        text = read_text(os.path.join(folder, fname))
        vs = versions_in_text(text, head_lines=6)
        if len(vs) == 1:
            declared[fname] = next(iter(vs))
        elif len(vs) > 1:
            declared[fname] = "（複数：" + "・".join(sorted(vs)) + "）"

    distinct = set(v for v in declared.values() if not v.startswith("（"))
    conflict = len(distinct) > 1 or any(v.startswith("（") for v in declared.values())
    return {
        "product": name,
        "missing_files": missing,
        "zip": zip_name,
        "declared": declared,
        "distinct_versions": sorted(distinct),
        "conflict": conflict,
        "no_declaration": len(declared) == 0,
        "zenodo_status": zenodo_status,
        "zenodo_doi": zenodo_doi,
        "ok": len(missing) == 0 and not conflict,
    }


def run_checks(cfg, workspace, only=None):
    root = os.path.join(workspace, cfg["packages_root"])
    if not os.path.isdir(root):
        error_exit(f"販売パッケージの置き場が見つかりません: {cfg['packages_root']}")
    products = []
    for name in sorted(os.listdir(root)):
        folder = os.path.join(root, name)
        if not os.path.isdir(folder):
            continue
        if only and name != only:
            continue
        products.append(check_product(folder))
    if only and not products:
        error_exit(f"商品フォルダが見つかりません: {only}")
    bad = [p for p in products if not p["ok"]]
    return {
        "root": cfg["packages_root"],
        "product_count": len(products),
        "ok_count": len(products) - len(bad),
        "bad_count": len(bad),
        "products": products,
        "consistent": len(bad) == 0,
    }


def render_report(res):
    lines = []
    lines.append("# 販売パッケージ版点検レポート")
    lines.append("")
    lines.append(f"作成：版点検係（tonoe-tool）v{VERSION}")
    lines.append(f"対象：{res['root']}（{res['product_count']}商品）")
    lines.append("")
    lines.append("## 判定")
    lines.append("")
    if res["consistent"]:
        lines.append("- **全商品そろっています**（版の食い違い・必須ファイルの欠けはありません）")
    else:
        lines.append(f"- **直し所のある商品が{res['bad_count']}件あります**（下記の申告のとおり）")
    lines.append("")
    lines.append("## 商品ごとの結果")
    lines.append("")
    lines.append("| 商品 | 版の宣言 | 必須ファイル | Zenodo | 判定 |")
    lines.append("|---|---|---|---|---|")
    for p in res["products"]:
        decl = "／".join(f"{k}:{v}" for k, v in p["declared"].items()) or "宣言なし"
        miss = "欠け：" + "・".join(p["missing_files"]) if p["missing_files"] else "そろっている"
        zen = p["zenodo_status"] or "記録なし"
        judge = "OK" if p["ok"] else "直し所あり"
        lines.append(f"| {p['product']} | {decl} | {miss} | {zen} | {judge} |")
    lines.append("")
    bad = [p for p in res["products"] if not p["ok"]]
    if bad:
        lines.append("## ずれの申告")
        lines.append("")
        for p in bad:
            lines.append(f"### {p['product']}")
            if p["missing_files"]:
                lines.append(f"- 必須ファイルの欠け：{'・'.join(p['missing_files'])}")
            if p["conflict"]:
                lines.append(f"- 版の宣言が食い違っています：{p['declared']}")
            lines.append("")
    lines.append("## 注記")
    lines.append("")
    lines.append("- この点検は版の一致と必須ファイルの揃いを見るだけです。商品その物の変更（値段・説明文・版の付け直し）は行いません")
    lines.append("- 版の宣言が無いファイルは「宣言なし」と数え、無い版を作って埋める事はしません")
    lines.append("- どのファイルも変更していません（読み取り専用）")
    lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="版点検係：販売パッケージの版の一致点検")
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("check", help="版点検を行う")
    c.add_argument("--config", default=os.path.join(HERE, "config.json"))
    c.add_argument("--workspace", default=WORKSPACE)
    c.add_argument("--product", help="1商品だけ点検する（フォルダ名）")
    c.add_argument("--out", help="レポート（Markdown）の保存先")
    c.add_argument("--json", action="store_true", help="結果をJSONで出す")
    args = ap.parse_args()

    if args.cmd != "check":
        ap.print_help()
        return 1
    cfg = load_config(args.config)
    res = run_checks(cfg, args.workspace, only=args.product)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        report = render_report(res)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as f:
                f.write(report)
            print(f"レポートを保存しました: {args.out}")
        else:
            print(report)
        print(f"判定: {'全商品そろっている' if res['consistent'] else '直し所あり'}"
              f"（{res['ok_count']}/{res['product_count']}商品OK）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
