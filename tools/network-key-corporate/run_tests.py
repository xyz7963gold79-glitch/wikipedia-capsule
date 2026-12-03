#!/usr/bin/env python3
"""システムネットワークAPI連携キー・法人向けの動作テスト（ネットワークを使わない確認）

実行: python3 run_tests.py
全件合格で終了コード0、1件でも不合格なら1を返します。
"""
import os
import py_compile
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FORBIDDEN = ["福祉", "生活保護", "受給", "小遣い", "貯金"]
KEY_VALUE_LIKE = re.compile(r"aisnk_[0-9a-f]{40}")

RESULTS = []


def check(name, cond, extra=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS" if cond else "FAIL"), name, extra)


def read(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()


def main():
    readme = read("README.md")
    spec = read("SPEC.md")
    manual = read("使い方マニュアル.md")
    license_text = read("ライセンス.md")
    client_src = read(os.path.join("client", "key_client.py"))
    ask_src = read(os.path.join("client", "ask_key.py"))
    fleet_src = read(os.path.join("client", "fleet_status.py"))

    check("READMEに商品名がある", "システムネットワークAPI連携キー・法人向け" in readme)
    check("READMEに商品と配布品の区別がある",
          "商品（販売版）" in readme and "配布品" in readme)
    check("READMEに複数キーの発行がある", "複数キーの発行" in readme)
    check("READMEに請求書払いがある", "請求書払い" in readme)
    check("READMEに優先サポートがある", "優先サポート" in readme)
    check("仕様書に無料の範囲がある", "無料の範囲" in spec)
    check("仕様書にキーで開く範囲がある", "キーで開く範囲" in spec)
    for ep in ("/key/meetings/", "/key/sales", "/key/catalog", "GET /key"):
        check(f"仕様書に窓口 {ep} がある", ep in spec)
    check("仕様書にグループの説明がある", "group_keys" in spec and "CG-" in spec)
    check("仕様書にキーの渡し方（X-AIS-Key）がある", "X-AIS-Key" in spec)
    check("仕様書に線引き（withheld）がある", "withheld" in spec)
    check("マニュアルに複数キーの管理がある", "複数キーの管理の仕方" in manual)
    check("マニュアルに棚卸し（fleet_status）がある", "fleet_status" in manual)
    check("マニュアルに再表示できない旨がある", "再表示ができません" in manual or "再表示はできません" in manual)
    check("ライセンスにキーの譲渡禁止がある", "譲ったり" in license_text)
    check("ライセンスに請求書払いの決めがある", "請求書払い" in license_text)
    check("クライアントが環境変数からキーを読む", "AIS_NETWORK_KEY" in client_src)
    check("道具の定義が3つある", ask_src.count('"name": "key_') == 3)
    check("一括確認が一覧ファイルからキーを読む", "AIS_NETWORK_KEYS_FILE" in fleet_src)
    check("一括確認はファイルへ書き込まない", ".write(" not in fleet_src and '"w"' not in fleet_src)

    # コードの文法確認
    for rel in (os.path.join("client", "key_client.py"),
                os.path.join("client", "ask_key.py"),
                os.path.join("client", "fleet_status.py")):
        try:
            py_compile.compile(os.path.join(HERE, rel), doraise=True)
            check(f"{rel} の文法が正しい", True)
        except py_compile.PyCompileError as e:
            check(f"{rel} の文法が正しい", False, str(e))

    # クライアントのヘルプが動く（キーが無くてもヘルプは出る）
    proc = subprocess.run(
        [sys.executable, os.path.join(HERE, "client", "key_client.py"), "--help"],
        capture_output=True, text=True)
    check("クライアントの --help が動く", proc.returncode == 0)

    # キーが無い時は、接続せずにエラーで止まる
    env = dict(os.environ)
    env.pop("AIS_NETWORK_KEY", None)
    proc = subprocess.run(
        [sys.executable, os.path.join(HERE, "client", "key_client.py"), "status"],
        capture_output=True, text=True, env=env)
    check("キーが無い時はエラーで止まる", proc.returncode == 2)

    # 一括確認は、一覧ファイルが無い時にエラーで止まる
    env = dict(os.environ)
    env.pop("AIS_NETWORK_KEYS_FILE", None)
    proc = subprocess.run(
        [sys.executable, os.path.join(HERE, "client", "fleet_status.py")],
        capture_output=True, text=True, env=env)
    check("一括確認は一覧ファイル無しでエラーで止まる", proc.returncode == 2)

    # 禁止語とキーの値らしい文字列が、キットのどこにも無いこと
    all_text = readme + spec + manual + license_text + client_src + ask_src + fleet_src
    for word in FORBIDDEN:
        check(f"禁止語「{word}」が無い", word not in all_text)
    check("キーの値らしい文字列が無い", not KEY_VALUE_LIKE.search(all_text))

    ok = sum(1 for _, c in RESULTS if c)
    print(f"TOTAL: {ok} / {len(RESULTS)}")
    return 0 if ok == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
