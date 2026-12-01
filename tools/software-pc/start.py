#!/usr/bin/env python3
"""ソフトウェアパソコンの起動係（試作）。

manifest.json（台帳）を読み、各部の置き場所に実物があるかどうかを
確かめて一覧表示するだけのプログラムです。
各部の状態表示に続けて、部署の一覧（担当と使う道具）も表示します。
各部を実際に起動する機能は、まだ入れていません。
読み取り専用で、ファイルを変更することはありません。

台帳の置き場所は、作業場（workspace）を起点にした相対パスです。
このプログラムは、自分が置かれたフォルダ（ai-pc）の1つ上を作業場とみなして、
相対パスを実際の場所に読み替えます。作業場ごと引っ越しても、そのまま動きます。
"""

import json
import os
import sys

# アンドロイド対応：標準出力の文字コードが UTF-8 でない環境でも、
# 日本語の表示で落ちないようにする（UTF-8 の環境では何もしない）。
for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
WORKSPACE = os.path.dirname(HERE)
MANIFEST = os.path.join(HERE, "manifest.json")


def resolve(rel_path):
    """作業場起点の相対パスを、実際の場所に読み替える。"""
    return os.path.join(WORKSPACE, rel_path)


def main():
    if not os.path.exists(MANIFEST):
        print("台帳（manifest.json）が見当たりません。")
        return 1

    with open(MANIFEST, encoding="utf-8") as f:
        data = json.load(f)

    components = data.get("components", [])
    print("=" * 60)
    print(data.get("name", "ソフトウェアパソコン"))
    print(f"版：{data.get('version', '')}　発案：{data.get('author_idea', '')}")
    print(f"作業場：{WORKSPACE}")
    print("=" * 60)
    print("各部の状態（台帳が指す場所に実物があるか）")
    print("-" * 60)

    ok_count = 0
    missing = []
    for comp in components:
        name = comp.get("name", comp.get("id", ""))
        role = comp.get("role", "")
        version = comp.get("version", "")
        rel = comp.get("path", "")
        exists = os.path.exists(resolve(rel))
        detail = ""
        # 入口ファイルが記録されている部は、それも確かめる
        if "entry" in comp:
            entry_ok = os.path.exists(resolve(comp["entry"]))
            detail = "／入口：" + ("あります" if entry_ok else "見当たりません")
            exists = exists and entry_ok
        # 顔ぶれが記録されている部は、人数だけ添える
        if "members" in comp:
            detail += f"／顔ぶれ：{len(comp['members'])}件"
        mark = "あります" if exists else "見当たりません"
        if exists:
            ok_count += 1
        else:
            missing.append(name)
        print(f"[{mark}] {name}（{version}）")
        print(f"        {role}")
        print(f"        置き場所：{rel}{detail}")

    # 部署の一覧（担当と使う道具）。状態判定は部の結果だけに基づく
    departments = data.get("departments", [])
    if departments:
        comp_names = {c.get("id", ""): c.get("name", c.get("id", "")) for c in components}
        print("-" * 60)
        print("部署の一覧（担当と使う道具）")
        print("-" * 60)
        for dept in departments:
            dname = dept.get("name", dept.get("id", ""))
            side = dept.get("side", "")
            staff = dept.get("staff", "")
            dver = dept.get("version", "")
            ver_part = f"（{dver}）" if dver and dver != "現行" else ""
            print(f"{dname}（{side}）{ver_part}")
            print(f"        担当：{staff}")
            uses = dept.get("uses", [])
            if uses:
                tool_names = "、".join(comp_names.get(u, u) for u in uses)
                print(f"        使う道具：{tool_names}")
            if dept.get("role"):
                print(f"        役割：{dept['role']}")
            if dept.get("note"):
                print(f"        備考：{dept['note']}")

    print("-" * 60)
    print(f"合計：{len(components)}部中、{ok_count}部が揃っています。")
    if missing:
        print("見当たらない部：" + "、".join(missing))
        print("台帳の置き場所がずれていないか確かめてください。")
        return 1
    print("全部の部が揃っています。ソフトウェアパソコンは組み立て済みです。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
