#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""watch.py — 見張り係（変わった所だけを拾う係）

決めた相手（ファイルやフォルダ）を、動かすたびに前回の記録（スナップショット）
と比べて、「変わった所だけ」を拾う道具です。社内のセキュリティ係
（security-tool）の「前回と比べて変わっていないかを見る」という考え方を、
ファイルとフォルダ全般に広げた物です。台帳や設定ファイルが、知らない間に
変わっていないかを見張るために作りました。

【正直な線引き】
- 常駐して見張り続ける仕組みではありません。この道具を動かした時点での
  比較だけをします。動かしていない間の変化は、次に動かした時にまとめて出ます。
- 知らせる機能（通知）はありません。動かした時に表示し、報告書を残すだけです。
- 変わった「事実」（中身の変化・消失・新しく現れた物）だけを出します。
  変更が良いか悪いかの判断はしません。対応は人や担当の係の仕事です。
- 相手の中身（文章の意味）までは読みません。比べるのは、チェックサム・
  大きさ・更新日時だけです。
- 見張れるのは、台帳（watch.json）に登録した相手だけです。登録の無い物は
  見えません。
- 相手のファイルやフォルダは、読み取るだけで書き換えません。この道具が
  書き出すのは、自分の台帳・スナップショット・報告書だけです。
- 個人データは扱いません。名前・分類にメールアドレスや電話番号らしい
  文字列が入っていたら、登録を止めます。項目として、個人名・住所・
  メールアドレス・電話番号などの欄は作りません。

使い方：
  python3 watch.py add --name 名前 --path パス [--category 分類]
  python3 watch.py watch       前回の記録と比べて、変わった所だけを表示
  python3 watch.py list        登録した相手の一覧
  python3 watch.py show W-0001 1件の詳しい表示
  python3 watch.py report      見張り報告書（Markdown）を reports/ に生成

台帳は watch.json（--data で別の台帳に切り替え可）。
前回の記録（スナップショット）は、台帳と同じフォルダの snapshots/ に置きます。
日付の扱いは、実行した日（この機械のローカルの日付）で行います。
"""
import argparse
import hashlib
import json
import os
import re
import sys
from datetime import date, datetime

# アンドロイド対応：標準出力の文字コードが UTF-8 でない環境でも、
# 日本語の表示で落ちないようにする（UTF-8 の環境では何もしない）。
for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DATA = os.path.join(BASE, "watch.json")
DATA_PATH = DEFAULT_DATA

# 個人データらしい文字列の目安
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_CANDIDATE_RE = re.compile(r"\+?\d[\d\s-]{8,}\d")


def expand(p):
    return os.path.abspath(os.path.expanduser(p))


def looks_like_phone(text):
    """連続した数字や、区切り入りの数字の並びが、電話番号らしくないか見る。"""
    for candidate in PHONE_CANDIDATE_RE.findall(text or ""):
        digits = re.sub(r"\D", "", candidate)
        if len(digits) >= 10:
            return True
    return False


def check_text(label, text):
    """名前・分類に個人データらしい文字列があれば止める。"""
    if text and (EMAIL_RE.search(text) or looks_like_phone(text)):
        print(f"エラー：{label}に、メールアドレスや電話番号らしい文字列が含まれています。")
        print("この台帳では個人データを記録しません。名前は、文章で書いてください。")
        return False
    return True


# ---------------------------------------------------------------- 台帳

def empty_data():
    return {"name": "見張りの台帳（見張り係）", "version": "0.1.0", "targets": []}


def load_targets():
    """台帳を読む。無ければ、空の台帳を自動で作る。"""
    if not os.path.exists(DATA_PATH):
        save_targets([])
        return []
    with open(DATA_PATH, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return data
    return data.get("targets", [])


def save_targets(targets):
    data = empty_data()
    data["targets"] = targets
    data["updated"] = date.today().isoformat()
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def next_id(targets):
    n = 0
    for item in targets:
        m = re.match(r"W-(\d+)$", str(item.get("id", "")))
        if m:
            n = max(n, int(m.group(1)))
    return f"W-{n + 1:04d}"


def find_target(targets, target_id):
    for item in targets:
        if item.get("id") == target_id:
            return item
    return None


def data_dir():
    return os.path.dirname(os.path.abspath(DATA_PATH))


def snapshot_path(target_id):
    return os.path.join(data_dir(), "snapshots", target_id + ".json")


def load_snapshot(target_id):
    path = snapshot_path(target_id)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_snapshot(target_id, target_path, files):
    os.makedirs(os.path.join(data_dir(), "snapshots"), exist_ok=True)
    snap = {
        "id": target_id,
        "taken": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "path": target_path,
        "files": files,
    }
    with open(snapshot_path(target_id), "w", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return snap


# ---------------------------------------------------------------- 走査と比較

def file_state(full):
    h = hashlib.sha256()
    with open(full, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    st = os.stat(full)
    return {
        "sha256": h.hexdigest(),
        "size": st.st_size,
        "mtime": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
    }


def scan(target_path):
    """相手の今の状態を返す。相手そのものが無ければ None。
    ファイルなら {ファイル名: 状態}、フォルダなら {相対パス: 状態}。"""
    if not os.path.exists(target_path):
        return None
    if os.path.isfile(target_path):
        return {os.path.basename(target_path): file_state(target_path)}
    files = {}
    for root, dirs, names in os.walk(target_path):
        dirs.sort()
        for name in sorted(names):
            full = os.path.join(root, name)
            rel = os.path.relpath(full, target_path).replace(os.sep, "/")
            try:
                files[rel] = file_state(full)
            except OSError:
                # 読めないファイルは、読めなかった事自体を状態として残す
                files[rel] = {"sha256": "", "size": -1, "mtime": "", "unreadable": True}
    return files


def compare(old_files, new_files):
    """(変わった所, 消えた物, 新しく現れた物) を返す。
    変わった所は (相対パス, 一言) の並び。"""
    changed, missing, new = [], [], []
    for rel in sorted(new_files):
        if rel not in old_files:
            new.append(rel)
            continue
        o, n = old_files[rel], new_files[rel]
        if o.get("sha256") != n.get("sha256"):
            changed.append((rel, "内容が変わりました（大きさ {} → {} バイト）".format(
                o.get("size"), n.get("size"))))
        elif o.get("mtime") != n.get("mtime"):
            changed.append((rel, "更新日時が変わりました（中身は同じです）"))
    for rel in sorted(old_files):
        if rel not in new_files:
            missing.append(rel)
    return changed, missing, new


def watch_one(target):
    """1件を見張る。結果は dict(status, changed, missing, new, count, note)。"""
    tid = target.get("id", "?")
    tpath = expand(target.get("path", ""))
    cur = scan(tpath)
    snap = load_snapshot(tid)
    if cur is None:
        if snap is None:
            return {"status": "error", "changed": [], "missing": [], "new": [],
                    "count": 0, "note": "相手が見当たらないため、基準を記録できませんでした"}
        # 相手そのものが消えた。基準は残し、消えた事を出し続ける
        return {"status": "gone", "changed": [], "missing": sorted(snap.get("files", {})),
                "new": [], "count": 0,
                "note": "相手そのものが見当たりません（基準は残してあります）"}
    if snap is None:
        save_snapshot(tid, target.get("path", ""), cur)
        return {"status": "baseline", "changed": [], "missing": [], "new": [],
                "count": len(cur), "note": "初回のため、基準として記録しました"}
    changed, missing, new = compare(snap.get("files", {}), cur)
    # 今回の状態を、次の比較の基準として記録する
    save_snapshot(tid, target.get("path", ""), cur)
    status = "diff" if (changed or missing or new) else "same"
    return {"status": status, "changed": changed, "missing": missing, "new": new,
            "count": len(cur), "note": ""}


def diff_count(res):
    return len(res["changed"]) + len(res["missing"]) + len(res["new"])


# ---------------------------------------------------------------- 命令

def cmd_add(args):
    if not check_text("名前", args.name):
        return 1
    if args.category and not check_text("分類", args.category):
        return 1
    full = expand(args.path)
    if not os.path.exists(full):
        print(f"エラー：見張る相手が見当たりません（{args.path}）。")
        print("実在するファイルかフォルダのパスを書いてください。")
        return 1
    targets = load_targets()
    for t in targets:
        if expand(t.get("path", "")) == full:
            print(f"エラー：その相手は、すでに {t.get('id')} として登録されています。")
            return 1
    kind = "フォルダ" if os.path.isdir(full) else "ファイル"
    item = {
        "id": next_id(targets),
        "name": args.name,
        "category": args.category or "",
        "path": args.path,
        "kind": kind,
        "added": date.today().isoformat(),
    }
    targets.append(item)
    save_targets(targets)
    print(f"登録しました：{item['id']} {item['name']}（{kind}：{args.path}）")
    print("次に watch を動かした時に、基準（スナップショット）を記録します。")
    return 0


def result_lines(target, res):
    lines = []
    head = f"■ {target.get('id')} {target.get('name')}（{target.get('kind')}：{target.get('path')}）"
    lines.append(head)
    if res["status"] == "baseline":
        lines.append(f"  基準として記録しました（{res['count']}件）。次回から、変わった所を出します。")
    elif res["status"] == "error":
        lines.append("  " + res["note"])
    elif res["status"] == "gone":
        lines.append("  " + res["note"])
        for rel in res["missing"]:
            lines.append(f"  【消えた】{rel}")
    elif res["status"] == "same":
        lines.append("  変わった所はありませんでした。")
    else:
        for rel, note in res["changed"]:
            lines.append(f"  【変わった】{rel}：{note}")
        for rel in res["missing"]:
            lines.append(f"  【消えた】{rel}")
        for rel in res["new"]:
            lines.append(f"  【新しい】{rel}")
    return lines


def run_watch(targets):
    return [(t, watch_one(t)) for t in targets]


def cmd_watch(args):
    targets = load_targets()
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    print(f"見張り結果（{now}）")
    if not targets:
        print("登録されている相手は、まだありません。add で登録してください。")
        return 0
    total_diff = 0
    baselines = 0
    for target, res in run_watch(targets):
        for line in result_lines(target, res):
            print(line)
        total_diff += diff_count(res)
        if res["status"] == "baseline":
            baselines += 1
    print()
    print(f"対象：{len(targets)}件／変わった所：{total_diff}件／基準を記録：{baselines}件")
    print("変わった所は、今回の状態を新しい基準として記録しました。")
    return 0


def cmd_list(args):
    targets = load_targets()
    if not targets:
        print("登録されている相手は、まだありません。add で登録してください。")
        return 0
    print(f"見張る相手の一覧（{len(targets)}件）")
    for t in targets:
        snap = load_snapshot(t.get("id"))
        state = f"基準あり（{snap.get('taken', '?')}、{len(snap.get('files', {}))}件）" if snap else "基準はまだ"
        cat = f"［{t['category']}］" if t.get("category") else ""
        print(f"  {t.get('id')} {t.get('name')}{cat}（{t.get('kind')}：{t.get('path')}）― {state}")
    return 0


def cmd_show(args):
    targets = load_targets()
    t = find_target(targets, args.target_id)
    if t is None:
        print(f"エラー：{args.target_id} という番号の相手は、登録されていません。")
        return 1
    print(f"{t.get('id')} {t.get('name')}")
    print(f"  分類：{t.get('category') or '（なし）'}")
    print(f"  種類：{t.get('kind')}")
    print(f"  パス：{t.get('path')}")
    print(f"  登録日：{t.get('added')}")
    snap = load_snapshot(t.get("id"))
    if snap is None:
        print("  基準（スナップショット）：まだ記録していません。watch を動かすと記録します")
    else:
        print(f"  基準（スナップショット）：{snap.get('taken')} 時点、{len(snap.get('files', {}))}件")
        for rel in sorted(snap.get("files", {})):
            st = snap["files"][rel]
            print(f"    - {rel}（{st.get('size')} バイト、更新 {st.get('mtime')}）")
    return 0


def cmd_report(args):
    targets = load_targets()
    today = date.today()
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    results = run_watch(targets) if targets else []
    total_diff = sum(diff_count(r) for _, r in results)
    lines = []
    lines.append(f"# 見張り報告書（{today.isoformat()}）")
    lines.append("")
    lines.append("見張り係が、登録した相手を前回の記録（スナップショット）と比べて点検した結果です。")
    lines.append("変わった「事実」だけを書きます。変更が良いか悪いかの判断はしません。")
    lines.append("")
    lines.append("## まとめ")
    lines.append("")
    lines.append(f"- 対象：{len(targets)}件")
    lines.append(f"- 変わった所：{total_diff}件")
    lines.append(f"- 点検した時刻：{now}")
    lines.append("")
    lines.append("## 対象ごとの結果")
    lines.append("")
    if not results:
        lines.append("登録されている相手は、まだありません。")
        lines.append("")
    for target, res in results:
        lines.append(f"### {target.get('id')} {target.get('name')}（{target.get('kind')}：{target.get('path')}）")
        lines.append("")
        if res["status"] == "baseline":
            lines.append(f"基準として記録しました（{res['count']}件）。次回から、変わった所を出します。")
        elif res["status"] in ("error", "gone"):
            lines.append(res["note"])
            for rel in res["missing"]:
                lines.append(f"- 【消えた】{rel}")
        elif res["status"] == "same":
            lines.append("変わった所はありませんでした。")
        else:
            for rel, note in res["changed"]:
                lines.append(f"- 【変わった】{rel}：{note}")
            for rel in res["missing"]:
                lines.append(f"- 【消えた】{rel}")
            for rel in res["new"]:
                lines.append(f"- 【新しい】{rel}")
        lines.append("")
    lines.append("---")
    lines.append("見張り係（watch-tool）による自動生成。今回の状態は、次の比較の基準として記録しました。変更への対応は、人や担当の係の仕事です。")
    text = "\n".join(lines) + "\n"
    reports_dir = os.path.join(data_dir(), "reports")
    os.makedirs(reports_dir, exist_ok=True)
    path = os.path.join(reports_dir, f"見張り報告書-{today.isoformat()}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print("報告書を作りました：" + path)
    print()
    print(text)
    return 0


def main(argv=None):
    global DATA_PATH
    p = argparse.ArgumentParser(description="見張り係：決めた相手を前回の記録と比べ、変わった所だけを出す（個人データは扱いません）")
    p.add_argument("--data", default=DEFAULT_DATA, help="台帳ファイルの場所（既定：watch.json）")
    sub = p.add_subparsers(dest="cmd")

    pa = sub.add_parser("add", help="見張る相手を登録する")
    pa.add_argument("--name", required=True, help="名前")
    pa.add_argument("--path", required=True, help="見張る相手（ファイルかフォルダ）のパス")
    pa.add_argument("--category", default="", help="分類（任意）")
    pa.set_defaults(func=cmd_add)

    pw = sub.add_parser("watch", help="前回の記録と比べて、変わった所だけを表示する")
    pw.set_defaults(func=cmd_watch)

    pl = sub.add_parser("list", help="登録した相手の一覧")
    pl.set_defaults(func=cmd_list)

    psh = sub.add_parser("show", help="1件の詳しい表示")
    psh.add_argument("target_id", help="相手の番号（W-0001 など）")
    psh.set_defaults(func=cmd_show)

    pr = sub.add_parser("report", help="見張り報告書を reports/ へ書き出す")
    pr.set_defaults(func=cmd_report)

    args = p.parse_args(argv)
    DATA_PATH = args.data
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
