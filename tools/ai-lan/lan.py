#!/usr/bin/env python3
# ソフトウェアLAN・確認係
# 台帳（nodes.json）を読み、ノード一覧と「確認できる範囲」の到達状態を表示する。
# 端末への実接続や ping は行わない。確認できない物は「確認の範囲外」と正直に表示する。
#
# 0.2.0 で追加した物：
# - 分業体制の担い手一覧：各ノードが分散計算の分業でどの係（取得／再建造／
#   照合／索引／回収）を担えるかを、台帳の申告（roles）から見取り図にする。
#   あくまで台帳上の申告であり、実際にその係が動いている事は確認しない。
# - 受け渡し封筒の照合：ノード間で物を受け渡す時の封筒（JSON）を作り、
#   中身の内容証明（件数・合計バイト数・Merkleルート）で照合する。
#   証明と照合には、同梱の共通基盤 ais_pipeline.py を使う。
import json
import os
import sys
import time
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
if BASE not in sys.path:
    sys.path.insert(0, BASE)

from ais_pipeline import content_proof, verify_proof  # noqa: E402

VERSION = "0.2.0"
# 分業体制の係（台帳の roles に書けるのは、この5つだけ）
ROLES = ["取得", "再建造", "照合", "索引", "回収"]
ENVELOPE_TYPE = "ais-lan-envelope"


def load_book(path=None):
    path = path or os.path.join(BASE, "nodes.json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def check_vm_manifest(node):
    target = os.path.join(WORKSPACE, node["target"])
    if os.path.exists(target):
        return ("確認できました", "置き場所があります：" + node["target"])
    return ("見当たりません", "置き場所がありません：" + node["target"])


def check_public_url(node):
    url = node["target"]
    req = urllib.request.Request(url, method="GET",
                                 headers={"User-Agent": "ai-lan-check/0.2"})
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


def node_status(node):
    kind = node.get("check", "none")
    if kind == "vm-manifest":
        return check_vm_manifest(node)
    if kind == "public-url":
        return check_public_url(node)
    if kind == "registration":
        return check_registration(node)
    return ("確認の範囲外", node.get("status_note", "台帳のみ"))


# ---------------- 分業体制の担い手 ----------------

def roles_overview(book):
    """台帳の申告（roles）から、係ごとの担い手一覧を作る。

    戻り値：{"by_role": {係: [ノード名,...]}, "unknown": [(ノード名, 係), ...],
            "undeclared": [ノード名, ...]}
    これは台帳上の申告の見取り図であり、実際に係が動いている事の確認ではない。
    """
    by_role = {r: [] for r in ROLES}
    unknown = []
    undeclared = []
    for node in book.get("nodes", []):
        declared = node.get("roles") or []
        if not declared:
            undeclared.append(node["name"])
        for r in declared:
            if r in by_role:
                by_role[r].append(node["name"])
            else:
                unknown.append((node["name"], r))
    return {"by_role": by_role, "unknown": unknown, "undeclared": undeclared}


def print_roles(book):
    ov = roles_overview(book)
    print("-" * 60)
    print("分業体制の担い手一覧（台帳上の申告）")
    print("-" * 60)
    descriptions = book.get("worker_roles", {})
    for role in ROLES:
        names = ov["by_role"][role]
        desc = descriptions.get(role, "")
        print("【%s】%s" % (role, ("：" + desc) if desc else ""))
        if names:
            for name in names:
                print("        ・%s" % name)
        else:
            print("        ・（担い手の申告はありません）")
    if ov["unknown"]:
        print("注意：係の名前が決まりと違う申告があります")
        for name, r in ov["unknown"]:
            print("        ・%s：%s（係は %s の中から書いてください）"
                  % (name, r, "／".join(ROLES)))
    print("担い手の申告がないノード：%d 件" % len(ov["undeclared"]))
    print("※これは台帳に書かれた申告の見取り図です。各ノードで実際にその係が")
    print("　動いているかどうかは、この道具では確認していません。")


# ---------------- 受け渡し封筒 ----------------

def collect_files(folder):
    """フォルダの中のファイルを、相対パス（/ 区切り）の昇順で集める。"""
    out = []
    for root, dirs, files in os.walk(folder):
        dirs.sort()
        for name in sorted(files):
            full = os.path.join(root, name)
            rel = os.path.relpath(full, folder).replace(os.sep, "/")
            out.append(rel)
    return sorted(out)


def make_envelope(folder, from_node="", to_node=""):
    """フォルダの中身について、受け渡し封筒（内容証明入り）を作る。"""
    if not os.path.isdir(folder):
        raise FileNotFoundError("フォルダがありません：%s" % folder)
    rels = collect_files(folder)
    paths = [os.path.join(folder, *r.split("/")) for r in rels]
    return {
        "type": ENVELOPE_TYPE,
        "version": VERSION,
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "from_node": from_node,
        "to_node": to_node,
        "folder_name": os.path.basename(os.path.abspath(folder)),
        "files": rels,
        "proof": content_proof(paths),
    }


def check_envelope(envelope, folder):
    """封筒とフォルダの中身を照合する。戻り値は (一致したか, 違いの説明一覧)。

    合否は ais_pipeline.verify_proof の物差し（件数／合計バイト数／
    Merkleルート）で決める。封筒に載っているファイルが無くなっている場合と、
    封筒に無いファイルが増えている場合も、違いとして数える。
    """
    if envelope.get("type") != ENVELOPE_TYPE:
        return False, ["封筒の種類が違います（type：%s）" % envelope.get("type")]
    if not os.path.isdir(folder):
        return False, ["フォルダがありません：%s" % folder]
    diffs = []
    listed = list(envelope.get("files", []))
    current = collect_files(folder)
    missing = [r for r in listed if r not in current]
    extra = [r for r in current if r not in listed]
    for r in missing:
        diffs.append("封筒にあるファイルがありません：%s" % r)
    for r in extra:
        diffs.append("封筒に無いファイルがあります：%s" % r)
    if not missing:
        paths = [os.path.join(folder, *r.split("/")) for r in listed]
        ok, proof_diffs = verify_proof(paths, envelope.get("proof", {}))
        diffs.extend(proof_diffs)
    return (len(diffs) == 0), diffs


def cmd_envelope_make(args):
    # 使い方：lan.py envelope make <フォルダ> [--out 封筒.json] [--from ノードid] [--to ノードid]
    if not args:
        print("使い方：python3 lan.py envelope make <フォルダ> [--out 封筒.json] [--from ノードid] [--to ノードid]")
        return 1
    folder = args[0]
    out = None
    from_node = ""
    to_node = ""
    i = 1
    while i < len(args):
        if args[i] == "--out" and i + 1 < len(args):
            out = args[i + 1]
            i += 2
        elif args[i] == "--from" and i + 1 < len(args):
            from_node = args[i + 1]
            i += 2
        elif args[i] == "--to" and i + 1 < len(args):
            to_node = args[i + 1]
            i += 2
        else:
            print("分からない指定です：%s" % args[i])
            return 1
    try:
        env = make_envelope(folder, from_node=from_node, to_node=to_node)
    except FileNotFoundError as e:
        print(str(e))
        return 1
    out = out or (os.path.basename(os.path.abspath(folder)) + ".envelope.json")
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(env, f, ensure_ascii=False, indent=1)
    os.rename(tmp, out)
    print("受け渡し封筒を作りました：%s" % out)
    print("中身：%d 件／合計 %d バイト" % (env["proof"]["count"], env["proof"]["total_bytes"]))
    print("Merkleルート：%s" % env["proof"]["merkle_root"])
    if from_node or to_node:
        print("受け渡し：%s → %s" % (from_node or "（未記入）", to_node or "（未記入）"))
    print("※封筒は中身の記録です。封筒を作った事と、相手へ実際に届いた事は別です。")
    return 0


def cmd_envelope_check(args):
    # 使い方：lan.py envelope check <封筒.json> <フォルダ>
    if len(args) != 2:
        print("使い方：python3 lan.py envelope check <封筒.json> <フォルダ>")
        return 1
    env_path, folder = args
    if not os.path.exists(env_path):
        print("封筒が見当たりません：%s" % env_path)
        return 1
    with open(env_path, encoding="utf-8") as f:
        env = json.load(f)
    ok, diffs = check_envelope(env, folder)
    if ok:
        print("照合できました：封筒の記録と中身が一致しています")
        print("中身：%d 件／合計 %d バイト" % (env["proof"]["count"], env["proof"]["total_bytes"]))
        print("Merkleルート：%s" % env["proof"]["merkle_root"])
        return 0
    print("照合できませんでした：封筒の記録と中身が違います")
    for d in diffs:
        print("        ・%s" % d)
    return 1


# ---------------- 本体の表示 ----------------

def print_status(book):
    print("=" * 60)
    print(book["name"])
    print("版：%s　発案：%s" % (book["version"], book["author_idea"]))
    print("作業場：%s" % WORKSPACE)
    print("=" * 60)
    print("ノード（結ぶ相手）の一覧と、確認できる範囲の状態")
    print("-" * 60)

    counts = {"確認できました": 0, "登録があります": 0, "対象外": 0, "その他": 0}
    for node in book["nodes"]:
        status, detail = node_status(node)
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


def print_usage():
    print("使い方：")
    print("  python3 lan.py                          台帳の状態表示＋分業体制の担い手一覧")
    print("  python3 lan.py roles                    分業体制の担い手一覧だけを表示")
    print("  python3 lan.py envelope make <フォルダ> [--out 封筒.json] [--from ノードid] [--to ノードid]")
    print("                                          受け渡し封筒（内容証明入り）を作る")
    print("  python3 lan.py envelope check <封筒.json> <フォルダ>")
    print("                                          封筒とフォルダの中身を照合する")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in ("help", "--help", "-h"):
        print_usage()
        return 0
    if argv and argv[0] == "envelope":
        if len(argv) >= 2 and argv[1] == "make":
            return cmd_envelope_make(argv[2:])
        if len(argv) >= 2 and argv[1] == "check":
            return cmd_envelope_check(argv[2:])
        print_usage()
        return 1
    path = os.path.join(BASE, "nodes.json")
    if not os.path.exists(path):
        print("台帳（nodes.json）が見当たりません。")
        return 1
    book = load_book(path)
    if argv and argv[0] == "roles":
        print_roles(book)
        return 0
    if argv:
        print_usage()
        return 1
    print_status(book)
    print_roles(book)
    return 0


if __name__ == "__main__":
    sys.exit(main())
