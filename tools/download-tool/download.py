#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""download.py - ダウンロード係（途中再開と照合つきの取得係）

大きなファイルでも、途中で止まったら続きから再開できる取得係です。
取得には curl を使い（curl -C - による途中再開）、取得の後は
期待サイズと期待 SHA-256 で照合して OK / NG を明示します。
仕事リスト（list）で複数件を順に処理でき、全ての仕事は
台帳 downloads.json に記録されます。

元になった仕組みは、世界カプセル建造で使った parallel_driver.py の
取得部分です（curl -C - で再開する、失敗時は部分ファイルを残して
次回再開する、sha256_file で照合する、という決めを一般化しました）。

【正直な線引き】
- 取得そのものは curl が行います。curl が入っていない環境では動きません。
- 照合は「期待値を指定した場合だけ」行います。期待サイズ／期待 SHA-256 を
  指定しなければ、取得できた事だけを確認し、OK と表示します。
- 照合が NG でも、ファイルは消しませんし、別の名前へも退避しません。
  その場に残して NG と明示します。直すかどうかは人やAIが判断してください。
- Google Drive 対応は、公開／共有リンクで取得できるファイルだけが対象です。
  認証が要る非公開ファイルは対象外です（ログインはしません）。
- 同時取得（並行ダウンロード）はしません。list は1件ずつ順に処理します。
- 取得先のサーバーが Range（途中再開）に対応していない場合、再開ではなく
  最初から取り直しになる事があります（curl の動きに従います）。

【設計の鉄則：個人データは扱いません】
台帳に記録する項目は、次のものだけです。
  url, dest, size, sha256, expected_size, expected_sha256, status, history
個人名・住所・メールアドレス・電話番号などの項目は作りません。

使い方：
  python3 download.py get URL --out 保存先 [--size 期待サイズ] [--sha256 期待SHA-256] [--retries 再試行回数]
  python3 download.py get --drive-id ファイルID --out 保存先 [--size ...] [--sha256 ...] [--retries ...]
  python3 download.py list 仕事リスト.txt [--retries 再試行回数]
  python3 download.py status

仕事リストの形式（1行に1件、タブ区切り）：
  URL [タブ] 保存先 [タブ] 期待サイズ [タブ] 期待SHA-256
台帳ファイルは、このスクリプトと同じ場所の downloads.json です。
--ledger で別のファイルを指定できます（試験用）。
台帳の保存は「仮ファイルへ書いてから差し替え」で行います。
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlparse, unquote

for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE = os.path.dirname(os.path.abspath(__file__))
VERSION = "0.1.0"
DEFAULT_LEDGER = os.path.join(BASE, "downloads.json")
LEDGER_PATH = DEFAULT_LEDGER
UA = "DownloadTool/0.1.0 (AIS download-tool)"


def now_str():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(8 * 1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def empty_ledger():
    return {"name": "ダウンロード台帳（ダウンロード係）", "version": VERSION, "downloads": []}


def load_ledger():
    if not os.path.exists(LEDGER_PATH):
        return empty_ledger()
    try:
        with open(LEDGER_PATH, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return empty_ledger()
    if isinstance(data, list):
        d = empty_ledger()
        d["downloads"] = data
        return d
    if "downloads" not in data:
        data["downloads"] = []
    return data


def save_ledger(data):
    data["version"] = VERSION
    data["updated"] = now_str()
    directory = os.path.dirname(os.path.abspath(LEDGER_PATH)) or "."
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".downloads-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp, LEDGER_PATH)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def record(data, url, dest, event, detail="", **fields):
    dest_abs = os.path.abspath(dest)
    entry = None
    for e in data.get("downloads", []):
        if e.get("url") == url and e.get("dest") == dest_abs:
            entry = e
            break
    if entry is None:
        entry = {"url": url, "dest": dest_abs, "size": None, "sha256": None,
                 "expected_size": None, "expected_sha256": None,
                 "status": "取得中", "history": []}
        data["downloads"].append(entry)
    for k, v in fields.items():
        entry[k] = v
    entry.setdefault("history", []).append({"time": now_str(), "event": event, "detail": detail})
    save_ledger(data)
    return entry


def verify_file(dest, expected_size, expected_sha256):
    diffs = []
    if not os.path.exists(dest):
        return False, None, None, ["ファイルがありません"]
    actual_size = os.path.getsize(dest)
    actual_sha = None
    if expected_size is not None and actual_size != expected_size:
        diffs.append(f"サイズ不一致（実際 {actual_size} != 期待 {expected_size}）")
    if expected_sha256:
        actual_sha = sha256_file(dest)
        if actual_sha.lower() != expected_sha256.lower():
            diffs.append(f"SHA-256不一致（実際 {actual_sha} != 期待 {expected_sha256.lower()}）")
    if actual_sha is None:
        try:
            actual_sha = sha256_file(dest)
        except Exception:
            actual_sha = None
    return (len(diffs) == 0), actual_size, actual_sha, diffs


def run_curl(url, dest):
    cmd = ["curl", "-L", "-C", "-", "-f", "-sS", "-A", UA, "-o", dest, url]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.stderr and proc.stderr.strip():
        print(f"  curl: {proc.stderr.strip()}")
    return proc.returncode


def looks_like_drive_confirm(path):
    try:
        if os.path.getsize(path) > 1024 * 1024:
            return None
        with open(path, "rb") as f:
            head = f.read(65536).decode("utf-8", errors="ignore")
    except OSError:
        return None
    if "<html" not in head.lower():
        return None
    m_confirm = re.search(r"confirm=([0-9A-Za-z_-]+)", head)
    m_uuid = re.search(r"uuid=([0-9A-Za-z_-]+)", head)
    if m_confirm:
        return (m_confirm.group(1), m_uuid.group(1) if m_uuid else "")
    return None


def download_drive(drive_id, dest, retries):
    base_url = f"https://drive.google.com/uc?export=download&id={drive_id}"
    cookie = dest + ".cookies"
    last_rc = 1
    for attempt in range(retries + 1):
        if attempt:
            print(f"  再試行 {attempt}/{retries}")
        cmd = ["curl", "-L", "-sS", "-A", UA, "-c", cookie, "-b", cookie, "-o", dest, base_url]
        proc = subprocess.run(cmd, capture_output=True, text=True)
        last_rc = proc.returncode
        if proc.stderr and proc.stderr.strip():
            print(f"  curl: {proc.stderr.strip()}")
        if last_rc != 0 or not os.path.exists(dest):
            continue
        found = looks_like_drive_confirm(dest)
        if not found:
            break
        confirm, uuid = found
        print("  Drive の確認フローを処理します")
        url2 = f"https://drive.usercontent.google.com/download?id={drive_id}&export=download&confirm={confirm}"
        if uuid:
            url2 += f"&uuid={uuid}"
        os.remove(dest)
        cmd2 = ["curl", "-L", "-C", "-", "-f", "-sS", "-A", UA, "-b", cookie, "-o", dest, url2]
        proc2 = subprocess.run(cmd2, capture_output=True, text=True)
        last_rc = proc2.returncode
        if proc2.stderr and proc2.stderr.strip():
            print(f"  curl: {proc2.stderr.strip()}")
        if last_rc == 0 and os.path.exists(dest):
            break
    try:
        if os.path.exists(cookie):
            os.remove(cookie)
    except OSError:
        pass
    return last_rc


def do_download(url, dest, expected_size=None, expected_sha256=None, retries=2, drive_id=None):
    data = load_ledger()
    shown_url = url if url else f"drive:{drive_id}"
    record(data, shown_url, dest, "開始", f"retries={retries}",
           expected_size=expected_size,
           expected_sha256=(expected_sha256.lower() if expected_sha256 else None),
           status="取得中")
    parent = os.path.dirname(os.path.abspath(dest))
    os.makedirs(parent, exist_ok=True)
    rc = 1
    attempts = max(0, retries) + 1
    for attempt in range(attempts):
        if attempt:
            print(f"再試行 {attempt}/{retries}：{shown_url}")
            data = load_ledger()
            record(data, shown_url, dest, "再試行", f"attempt={attempt}")
        if drive_id:
            rc = download_drive(drive_id, dest, retries=0)
        else:
            rc = run_curl(url, dest)
        if rc == 0 and os.path.exists(dest):
            break
        partial = os.path.getsize(dest) if os.path.exists(dest) else 0
        print(f"ダウンロード失敗 rc={rc}（試行 {attempt + 1}/{attempts}） 部分ファイル {partial:,} バイトを残し、次回は続きから再開します")
        data = load_ledger()
        record(data, shown_url, dest, "失敗", f"rc={rc}, partial={partial}", status="失敗")
        if rc == 33 and os.path.exists(dest):
            ok, _, _, _ = verify_file(dest, expected_size, expected_sha256)
            if ok:
                print("  既存ファイルが期待値と一致しました（取得済みと判断します）")
                rc = 0
                break
    if rc != 0 or not os.path.exists(dest):
        print(f"NG：取得できませんでした（終了コード {rc}）：{shown_url}")
        print(f"  部分ファイルは {dest} に残してあります。再実行で再開できます。")
        return 1
    ok, actual_size, actual_sha, diffs = verify_file(dest, expected_size, expected_sha256)
    data = load_ledger()
    if ok:
        record(data, shown_url, dest, "照合OK", f"size={actual_size}, sha256={actual_sha}",
               size=actual_size, sha256=actual_sha, status="完了")
        print(f"OK：{dest}（{actual_size:,} バイト）")
        if expected_sha256:
            print(f"  SHA-256 照合 OK：{actual_sha}")
        if expected_size is not None:
            print(f"  サイズ照合 OK：{actual_size}")
        return 0
    record(data, shown_url, dest, "照合NG", "; ".join(diffs), size=actual_size, sha256=actual_sha, status="NG")
    print(f"NG：照合が一致しませんでした：{dest}")
    for d in diffs:
        print(f"  - {d}")
    print("  ファイルは消さずに、その場に残してあります。")
    return 1


def parse_size(value):
    if value is None or value == "":
        return None
    return int(value)


def cmd_get(args):
    if args.drive_id:
        if args.url:
            print("エラー：URL と --drive-id は同時に指定できません。")
            return 1
        return do_download(None, args.out, parse_size(args.size), args.sha256, retries=args.retries, drive_id=args.drive_id)
    if not args.url:
        print("エラー：URL（または --drive-id）を指定してください。")
        return 1
    out = args.out
    if not out:
        name = unquote(os.path.basename(urlparse(args.url).path)) or "download.bin"
        out = name
    return do_download(args.url, out, parse_size(args.size), args.sha256, retries=args.retries)


def cmd_list(args):
    if not os.path.exists(args.listfile):
        print(f"エラー：仕事リストが見つかりません：{args.listfile}")
        return 1
    jobs = []
    with open(args.listfile, encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.rstrip("\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            parts = line.split("\t")
            url = parts[0].strip()
            dest = parts[1].strip() if len(parts) > 1 and parts[1].strip() else ""
            if not dest:
                dest = unquote(os.path.basename(urlparse(url).path)) or "download.bin"
            size = None
            sha = None
            if len(parts) > 2 and parts[2].strip():
                try:
                    size = int(parts[2].strip())
                except ValueError:
                    print(f"エラー：{lineno} 行目の期待サイズが数値ではありません：{parts[2]}")
                    return 1
            if len(parts) > 3 and parts[3].strip():
                sha = parts[3].strip()
            jobs.append((url, dest, size, sha))
    if not jobs:
        print("仕事リストに処理する行がありません。")
        return 0
    print(f"仕事リスト：{len(jobs)} 件を順に処理します")
    failed = 0
    for i, (url, dest, size, sha) in enumerate(jobs, 1):
        print(f"[{i}/{len(jobs)}] {url} -> {dest}")
        rc = do_download(url, dest, size, sha, retries=args.retries)
        if rc != 0:
            failed += 1
    print(f"list 完了：{len(jobs) - failed}/{len(jobs)} 件 OK" + (f"、{failed} 件 NG／失敗" if failed else ""))
    return 0 if failed == 0 else 1


def cmd_status(args):
    data = load_ledger()
    items = data.get("downloads", [])
    if not items:
        print("台帳に記録は、まだありません。")
        return 0
    for e in items:
        size = f"{e['size']:,} バイト" if e.get("size") is not None else "サイズ未記録"
        print(f"{e.get('status', '')}｜{e.get('dest', '')}｜{size}｜{e.get('url', '')}")
    print(f"合計：{len(items)}件")
    return 0


def main():
    global LEDGER_PATH
    p = argparse.ArgumentParser(description="ダウンロード係：途中再開と照合つきでファイルを取得する（個人データは扱いません）")
    p.add_argument("--ledger", default=DEFAULT_LEDGER, help="台帳ファイルの場所（既定：downloads.json）")
    p.add_argument("--version", action="version", version=f"ダウンロード係 {VERSION}")
    sub = p.add_subparsers(dest="cmd")
    pg = sub.add_parser("get", help="1件取得する")
    pg.add_argument("url", nargs="?", help="取得元の URL")
    pg.add_argument("--drive-id", default="", help="Google Drive のファイルID（公開／共有ファイルのみ）")
    pg.add_argument("--out", "-o", default="", help="保存先のパス")
    pg.add_argument("--size", default=None, help="期待サイズ（バイト）")
    pg.add_argument("--sha256", default=None, help="期待 SHA-256（16進数）")
    pg.add_argument("--retries", type=int, default=2, help="再試行回数（既定：2）")
    pg.set_defaults(func=cmd_get)
    pl = sub.add_parser("list", help="仕事リストを順に処理する")
    pl.add_argument("listfile", help="仕事リストファイル（タブ区切り）")
    pl.add_argument("--retries", type=int, default=2, help="再試行回数（既定：2）")
    pl.set_defaults(func=cmd_list)
    ps = sub.add_parser("status", help="台帳の一覧を表示する")
    ps.set_defaults(func=cmd_status)
    args = p.parse_args()
    LEDGER_PATH = args.ledger
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    if getattr(args, "retries", 0) is not None and getattr(args, "retries", 0) is not None and getattr(args, "retries", 0) < 0:
        print("エラー：--retries は0以上で指定してください。")
        return 1
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
