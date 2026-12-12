#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""版点検係（tonoe-tool）の自動テスト。

一時フォルダに見本の販売パッケージを作り、そろった商品はOK、
版が食い違う商品・必須ファイルが欠けた商品は申告される事を確かめる。
実物のパッケージには触らない（読み取り確認のみ最後に行う）。
"""

import json
import os
import subprocess
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tonoe  # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f" ― {detail}" if detail and not cond else ""))


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def build_product(root, name, version="0.1.0", conflict=False, missing=None,
                  state_version=None):
    """この家の約束事の形で見本パッケージを作る：
    フォルダに商品説明文.md と zenodo-state.json、配布ZIPの中に
    使い方マニュアル.md と ライセンス.md を入れる。"""
    folder = os.path.join(root, "packages", name)
    os.makedirs(folder, exist_ok=True)
    write(os.path.join(folder, "商品説明文.md"),
          f"# {name}\n\nバージョン{version}の商品です。\n")
    zip_members = {
        "使い方マニュアル.md": f"# {name} 使い方マニュアル\n\nバージョン{version}／制作：AIS\n",
        "ライセンス.md": f"# {name} ライセンス\n\nバージョン{version}\n",
        "README.md": f"# {name} v{version}\n",
    }
    if conflict:
        zip_members["使い方マニュアル.md"] = \
            zip_members["使い方マニュアル.md"].replace(version, "0.9.9")
    with zipfile.ZipFile(os.path.join(folder, name + ".zip"), "w") as z:
        for fname, text in zip_members.items():
            if missing and fname in missing:
                continue
            z.writestr(fname, text)
    sv = state_version if state_version is not None else version
    write(os.path.join(folder, "zenodo-state.json"),
          json.dumps({"version": sv, "verified_status": "published",
                      "doi": "10.5281/zenodo.00000000"}, ensure_ascii=False))
    return folder


def main():
    tmp = tempfile.mkdtemp(prefix="tonoe-test-")
    cfg = {"packages_root": "packages"}

    # 1. そろった商品はOK
    build_product(tmp, "見本係")
    res = tonoe.run_checks(cfg, tmp)
    check("そろった商品はOK", res["consistent"] and res["ok_count"] == 1)
    p = res["products"][0]
    check("版の宣言が3出所から読める", len(p["declared"]) >= 3, str(p["declared"]))
    check("Zenodoの状態が申告される", p["zenodo_status"] == "published")

    # 2. 版が食い違う商品は申告される
    build_product(tmp, "食い違い係", conflict=True)
    res = tonoe.run_checks(cfg, tmp)
    bad = [x for x in res["products"] if x["product"] == "食い違い係"]
    check("版の食い違いが申告される", bad and not bad[0]["ok"] and bad[0]["conflict"])

    # 3. 必須ファイルが欠けた商品は申告される（ZIP内のライセンス欠け）
    build_product(tmp, "欠け係", missing=["ライセンス.md"])
    res = tonoe.run_checks(cfg, tmp)
    bad = [x for x in res["products"] if x["product"] == "欠け係"]
    check("必須ファイルの欠けが申告される",
          bad and bad[0]["missing_files"] == ["ライセンス.md（ZIP内）"],
          str(bad[0]["missing_files"] if bad else None))

    # 4. zenodo-state の版が違う場合も食い違いになる
    build_product(tmp, "記録違い係", state_version="0.2.0")
    res = tonoe.run_checks(cfg, tmp)
    bad = [x for x in res["products"] if x["product"] == "記録違い係"]
    check("zenodo-stateとの食い違いが申告される", bad and bad[0]["conflict"])

    # 5. 1商品だけの点検ができる
    res = tonoe.run_checks(cfg, tmp, only="見本係")
    check("1商品だけの点検ができる", res["product_count"] == 1 and res["consistent"])

    # 6. レポートの形
    rep = tonoe.render_report(tonoe.run_checks(cfg, tmp))
    check("レポートに判定と注記がある", "直し所のある商品" in rep and "読み取り専用" in rep)

    # 7. 実物のパッケージへの読み取り確認（変更しない）
    real_cfg = tonoe.load_config(os.path.join(HERE, "config.json"))
    real = tonoe.run_checks(real_cfg, tonoe.WORKSPACE)
    check("実物のパッケージで点検が最後まで走る", real["product_count"] >= 50,
          str(real["product_count"]))
    print(f"参考：実物の現在のOK率は{real['ok_count']}/{real['product_count']}商品"
          "（既存の申告はこの道具の検出結果として報告に残す）")

    # 8. CLIが動く
    out = subprocess.run([sys.executable, os.path.join(HERE, "tonoe.py"),
                          "check", "--product", "引き出し係", "--json"],
                         capture_output=True, text=True)
    data = json.loads(out.stdout)
    check("CLIで実物の1商品を点検できる",
          out.returncode == 0 and data["product_count"] == 1)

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
