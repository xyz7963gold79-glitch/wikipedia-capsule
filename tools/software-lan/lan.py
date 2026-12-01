#!/usr/bin/env python3
# ソフトウェアLAN・確認係（試作）
# 台帳（nodes.json）を読み、ノード一覧と「確認できる範囲」の到達状態を表示する。
# 端末への実接続や ping は行わない。確認できない物は「確認の範囲外」と正直に表示する。
import json
import os
import sys
import urllib.request
import urllib.error

# アンドロイド対応：標準出力の文字コードが UTF-8 でない環境でも、
# 日本語の表示で落ちないようにする（UTF-8 の環境では何もしない）。
for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE = os.path.dirname(os.path.abspath(__file__))
WORKSPACE = os.path.dirname(BASE)  # ai-lan の1つ上＝作業場（workspace）


def check_vm_manifest(node):
    target = os.path.join(WORKSPACE, node["target"])
    if os.path.exists(target):
        return ("確認できました", "置き場所があります：" + node["target"])
    return ("見当たりません", "置き場所がありません：" + node["target"])


def check_public_url(node):
    url = node["target"]
    req = urllib.request.Request(url, method="GET",
                                 headers={"User-Agent": "ai-lan-check/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=15) as res:
            return ("確認できました", "応答あり（HTTP %d）" % res.status)
    except urllib.error.HTTPError as e:
        # 応答自体は返ってきた（例：404や405）＝サーバーはそこにいる
        return ("確認できました", "応答あり（HTTP %d）" % e.code)
    except Exception as e:
        return ("確認できませんでした", "理由：%s" % type(e).__name__)


def check_registration(node):
    target = os.path.join(WORKSPACE, node["target"])
    if os.path.isdir(target):
        entries = [d for d in os.listdir(target) if d.startswith("custom.")]
        if entries:
            return ("登録があります",
                    "接続の登録 %d 件（到達そのものは確認していません）" % len(entries))
    return ("登録が見当たりません", "置き場所：" + node["target"])


def main():
    path = os.path.join(BASE, "nodes.json")
    if not os.path.exists(path):
        print("台帳（nodes.json）が見当たりません。")
        return 1
    with open(path, encoding="utf-8") as f:
        book = json.load(f)

    print("=" * 60)
    print(book["name"])
    print("版：%s　発案：%s" % (book["version"], book["author_idea"]))
    print("作業場：%s" % WORKSPACE)
    print("=" * 60)
    print("ノード（結ぶ相手）の一覧と、確認できる範囲の状態")
    print("-" * 60)

    counts = {"確認できました": 0, "登録があります": 0, "対象外": 0, "その他": 0}
    for node in book["nodes"]:
        kind = node.get("check", "none")
        if kind == "vm-manifest":
            status, detail = check_vm_manifest(node)
        elif kind == "public-url":
            status, detail = check_public_url(node)
        elif kind == "registration":
            status, detail = check_registration(node)
        else:
            status, detail = ("確認の範囲外", node.get("status_note", "台帳のみ"))
        print("[%s] %s（%s）" % (status, node["name"], node["kind"]))
        print("        役割：%s" % node["role"])
        print("        %s" % detail)
        if status in ("確認できました",):
            counts["確認できました"] += 1
        elif status in ("登録があります",):
            counts["登録があります"] += 1
        elif status == "確認の範囲外":
            counts["対象外"] += 1
        else:
            counts["その他"] += 1

    print("-" * 60)
    print("合計：%d 件中、確認できました %d 件／登録があります %d 件／確認の範囲外 %d 件／その他 %d 件"
          % (len(book["nodes"]), counts["確認できました"], counts["登録があります"],
             counts["対象外"], counts["その他"]))
    print("端末と将来の機械は、今の段階では確認の範囲外です（台帳のみ）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
