#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""catalog.py - 目次係（ファイルの目次を作り、探し、照合する道具）

指定した場所にあるファイルを走査し、名前・サイズ・ハッシュ・場所を
「目次（カタログ）」として記録します。ファイルの棚卸し確認
（何が・どこに・どれだけあるか）に使う道具です。

できること：
  scan        フォルダを再帰走査して、目次JSONを作る
  scan-drive  Google Driveフォルダを目次化する
  search      目次の中を、名前・パスの部分一致で検索する
  verify      目次と実物を照合し、無くなった物・変わった物・増えた物を示す
  export      目次をCSVで書き出す

正直な線引き：
- これは、ファイルの中身を調べる道具ではありません。記録するのは
  ファイルの情報（名前・場所・サイズ・更新時刻・ハッシュ）だけです。
- ハッシュは「中身が同じか」を確かめるための指紋です。ハッシュから
  ファイルの中身を復元することはできません。
- 目次は、作った時点の記録です。その後にファイルが変わっても、
  目次は自動では更新されません。verify で照合するか、scan で
  作り直してください。
- ファイルを直したり、戻したり、消したりする機能はありません。
- scan-drive は、Google Drive の情報を読み取るだけです。
  Drive 側のファイルを変更・削除することはありません。

設計の鉄則：個人データの扱いについて
- 目次に入れるのはファイルの情報のみです。ファイルの中身は読みません
  （ハッシュ計算のための読み取りは除きます）。
- ファイルの中身・本文・画像の内容などを、目次に記録することはありません。

使い方：
  python3 catalog.py scan フォルダ [--out catalog.json] [--no-hash]
  python3 catalog.py scan-drive フォルダID [--out catalog.json]
  python3 catalog.py search catalog.json キーワード
  python3 catalog.py verify catalog.json フォルダ
  python3 catalog.py export catalog.json --format csv [--out catalog.csv]

版：0.1.0
"""
import argparse
import csv
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

# アンドロイド対応：標準出力の文字コードが UTF-8 でない環境でも、
# 日本語の表示で落ちないようにする（UTF-8 の環境では何もしない）。
for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

VERSION = "0.1.0"
DEFAULT_GWS_CLI = "/opt/hatch/bin/hatch_gws_cli"
DRIVE_FOLDER_MIME = "application/vnd.google-apps.folder"


def now_iso():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def save_catalog(catalog, out_path):
    """目次を保存する。仮ファイルへ書いてから差し替える（原子的な保存）。"""
    out_dir = os.path.dirname(os.path.abspath(out_path))
    os.makedirs(out_dir, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".catalog-", suffix=".tmp", dir=out_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(catalog, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(tmp_path, out_path)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def load_catalog(path):
    if not os.path.exists(path):
        return None, f"エラー：目次ファイルが見つかりません：{path}"
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (ValueError, OSError) as e:
        return None, f"エラー：目次ファイルを読めませんでした：{path}（{e}）"
    if not isinstance(data, dict) or "files" not in data:
        return None, f"エラー：目次ファイルの形式が違います（files がありません）：{path}"
    return data, None


def make_catalog(source, source_type, entries):
    entries = sorted(entries, key=lambda e: e.get("path", ""))
    return {
        "name": "ファイル目次（目次係）",
        "version": VERSION,
        "created": now_iso(),
        "source": source,
        "source_type": source_type,
        "count": len(entries),
        "total_size": sum(int(e.get("size") or 0) for e in entries),
        "files": entries,
    }


def scan_local_entries(folder, with_hash=True):
    """フォルダを再帰走査し、目次項目の並びを作る。(項目, エラー文) を返す。"""
    if not os.path.isdir(folder):
        return None, f"エラー：フォルダが見つかりません：{folder}"
    base = os.path.abspath(folder)
    entries = []
    for root, dirs, names in os.walk(base):
        dirs.sort()
        for name in sorted(names):
            full = os.path.join(root, name)
            rel = os.path.relpath(full, base).replace(os.sep, "/")
            try:
                st = os.stat(full)
            except OSError:
                continue
            entry = {
                "path": rel,
                "name": name,
                "size": st.st_size,
                "modified": datetime.fromtimestamp(
                    st.st_mtime, tz=timezone.utc).astimezone().isoformat(timespec="seconds"),
                "hash": file_sha256(full) if with_hash else None,
                "hash_type": "sha256" if with_hash else None,
                "location": os.path.dirname(full),
            }
            entries.append(entry)
    return entries, None


# ---------- Google Drive の走査 ----------

def gws_cli_path():
    return os.environ.get("CATALOG_GWS_CLI", DEFAULT_GWS_CLI)


def drive_list_children(folder_id, cli):
    """1つの Drive フォルダの直下を全件取得する。(項目リスト, エラー文)。

    hatch_gws_cli drive files list を、pageSize と pageToken で
    ページ送りしながら呼び、全件を集める。
    """
    items = []
    page_token = None
    while True:
        params = {
            "q": f"'{folder_id}' in parents and trashed = false",
            "fields": "nextPageToken,files(id,name,size,mimeType,modifiedTime,md5Checksum)",
            "pageSize": 100,
        }
        if page_token:
            params["pageToken"] = page_token
        cmd = [cli, "drive", "files", "list", "--params", json.dumps(params)]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True)
        except OSError as e:
            return None, (f"エラー：Google Drive 取得用のコマンドを実行できませんでした：{cli}（{e}）。"
                          "接続の設定を確認してください。")
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()
            return None, (f"エラー：Google Drive の取得に失敗しました"
                          f"（終了コード {proc.returncode}）。{detail}")
        try:
            data = json.loads(proc.stdout) if proc.stdout.strip() else {}
        except ValueError:
            return None, ("エラー：Google Drive 取得用のコマンドの出力を、"
                          "JSONとして読めませんでした。")
        if isinstance(data, list):
            page_files = data
            page_token = None
        else:
            page_files = data.get("files", [])
            page_token = data.get("nextPageToken")
        items.extend(page_files)
        if not page_token:
            break
    return items, None


def scan_drive_entries(folder_id, cli):
    """Drive フォルダを再帰走査する。(項目, エラー文) を返す。"""
    entries = []
    queue = [(folder_id, "")]
    while queue:
        current_id, prefix = queue.pop(0)
        children, err = drive_list_children(current_id, cli)
        if err:
            return None, err
        for item in children:
            name = item.get("name", "")
            rel = f"{prefix}{name}" if not prefix else f"{prefix}/{name}"
            if item.get("mimeType") == DRIVE_FOLDER_MIME:
                queue.append((item.get("id", ""), rel))
                continue
            size = item.get("size")
            try:
                size = int(size) if size is not None else 0
            except (TypeError, ValueError):
                size = 0
            md5 = item.get("md5Checksum")
            entries.append({
                "path": rel,
                "name": name,
                "size": size,
                "modified": item.get("modifiedTime", ""),
                "hash": md5,
                "hash_type": "md5" if md5 else None,
                "location": f"drive:{current_id}",
                "drive_id": item.get("id", ""),
                "mime_type": item.get("mimeType", ""),
            })
    return entries, None


# ---------- 命令 ----------

def cmd_scan(args):
    entries, err = scan_local_entries(args.folder, with_hash=not args.no_hash)
    if err:
        print(err)
        return 1
    catalog = make_catalog(os.path.abspath(args.folder), "local", entries)
    out = args.out or "catalog.json"
    save_catalog(catalog, out)
    print(f"目次を作りました：{out}")
    print(f"  走査元：{catalog['source']}")
    print(f"  件数：{catalog['count']}件／合計サイズ：{catalog['total_size']} バイト")
    if args.no_hash:
        print("  ハッシュ：省略しました（--no-hash）")
    return 0


def cmd_scan_drive(args):
    cli = gws_cli_path()
    if not os.path.isfile(cli) or not os.access(cli, os.X_OK):
        print(f"エラー：Google Drive 取得用のコマンドが見つかりません：{cli}")
        print("scan-drive は、このコマンドが使える環境でのみ動きます。"
              "接続の設定を確認してください。")
        return 1
    entries, err = scan_drive_entries(args.folder_id, cli)
    if err:
        print(err)
        return 1
    catalog = make_catalog(f"drive:{args.folder_id}", "drive", entries)
    out = args.out or "catalog.json"
    save_catalog(catalog, out)
    print(f"目次を作りました：{out}")
    print(f"  走査元：Google Drive フォルダ {args.folder_id}")
    print(f"  件数：{catalog['count']}件／合計サイズ：{catalog['total_size']} バイト")
    print("  ハッシュ：Drive側の md5Checksum（MD5）です。項目ごとに hash_type で明示しています。")
    return 0


def cmd_search(args):
    catalog, err = load_catalog(args.catalog)
    if err:
        print(err)
        return 1
    keyword = args.keyword
    needle = keyword.lower()
    hits = [e for e in catalog.get("files", [])
            if needle in str(e.get("name", "")).lower()
            or needle in str(e.get("path", "")).lower()]
    if not hits:
        print(f"「{keyword}」に当たるファイルは、目次にありませんでした。")
        return 0
    print(f"「{keyword}」の検索結果：{len(hits)}件")
    for e in hits:
        print(f"  {e.get('path', '')}｜{e.get('size', 0)} バイト｜場所：{e.get('location', '')}")
    return 0


def cmd_verify(args):
    catalog, err = load_catalog(args.catalog)
    if err:
        print(err)
        return 1
    # 目次にハッシュがある項目が1つでもあれば、照合でもハッシュを使う。
    # ただし Drive 由来（MD5）の目次は、ローカル照合ではサイズのみで比べる。
    has_sha = any(e.get("hash") and e.get("hash_type") == "sha256"
                  for e in catalog.get("files", []))
    current, err = scan_local_entries(args.folder, with_hash=has_sha)
    if err:
        print(err)
        return 1
    old_map = {e.get("path", ""): e for e in catalog.get("files", [])}
    new_map = {e.get("path", ""): e for e in current}
    missing = sorted(set(old_map) - set(new_map))
    added = sorted(set(new_map) - set(old_map))
    changed = []
    for path in sorted(set(old_map) & set(new_map)):
        old, new = old_map[path], new_map[path]
        reasons = []
        if int(old.get("size") or 0) != int(new.get("size") or 0):
            reasons.append(f"サイズ {old.get('size')} → {new.get('size')}")
        if has_sha and old.get("hash") and new.get("hash") and old["hash"] != new["hash"]:
            reasons.append("ハッシュが違います")
        if reasons:
            changed.append((path, "、".join(reasons)))
    if not missing and not added and not changed:
        print("照合の結果：目次と実物は一致しました。")
        print(f"  件数：{len(new_map)}件")
        return 0
    print("照合の結果：目次と実物に違いがありました。")
    if missing:
        print(f"■ 無くなった物（{len(missing)}件）")
        for p in missing:
            print(f"  - {p}")
    if changed:
        print(f"■ 変わった物（{len(changed)}件）")
        for p, why in changed:
            print(f"  - {p}（{why}）")
    if added:
        print(f"■ 増えた物（{len(added)}件）")
        for p in added:
            print(f"  - {p}")
    return 1


def cmd_export(args):
    if args.format != "csv":
        print(f"エラー：対応している形式は csv だけです（受け取った値：{args.format}）。")
        return 1
    catalog, err = load_catalog(args.catalog)
    if err:
        print(err)
        return 1
    out = args.out
    if not out:
        base = os.path.splitext(os.path.basename(args.catalog))[0]
        out = base + ".csv"
    out_dir = os.path.dirname(os.path.abspath(out))
    os.makedirs(out_dir, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".catalog-", suffix=".tmp", dir=out_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["path", "name", "size", "modified", "hash", "hash_type", "location"])
            for e in sorted(catalog.get("files", []), key=lambda x: x.get("path", "")):
                w.writerow([e.get("path", ""), e.get("name", ""), e.get("size", ""),
                            e.get("modified", ""), e.get("hash") or "",
                            e.get("hash_type") or "", e.get("location", "")])
        os.replace(tmp_path, out)
    except BaseException:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise
    print(f"CSVを書き出しました：{out}")
    print(f"  件数：{len(catalog.get('files', []))}件")
    return 0


def main():
    p = argparse.ArgumentParser(
        description="目次係：ファイルの目次を作り、検索し、実物と照合する（ファイルの中身は記録しません）")
    sub = p.add_subparsers(dest="cmd")

    ps = sub.add_parser("scan", help="フォルダを再帰走査して目次JSONを作る")
    ps.add_argument("folder", help="走査するフォルダ")
    ps.add_argument("--out", default="", help="目次JSONの保存先（既定：catalog.json）")
    ps.add_argument("--no-hash", action="store_true", help="ハッシュ（SHA-256）を計算しない")
    ps.set_defaults(func=cmd_scan)

    pd = sub.add_parser("scan-drive", help="Google Driveフォルダを目次化する")
    pd.add_argument("folder_id", help="Google Drive のフォルダID")
    pd.add_argument("--out", default="", help="目次JSONの保存先（既定：catalog.json）")
    pd.set_defaults(func=cmd_scan_drive)

    pse = sub.add_parser("search", help="目次を名前・パスの部分一致で検索する")
    pse.add_argument("catalog", help="目次JSONのファイル")
    pse.add_argument("keyword", help="検索するキーワード（名前・パスの一部）")
    pse.set_defaults(func=cmd_search)

    pv = sub.add_parser("verify", help="目次と実物を照合する")
    pv.add_argument("catalog", help="目次JSONのファイル")
    pv.add_argument("folder", help="照合するフォルダ")
    pv.set_defaults(func=cmd_verify)

    pe = sub.add_parser("export", help="目次をCSVで書き出す")
    pe.add_argument("catalog", help="目次JSONのファイル")
    pe.add_argument("--format", default="csv", help="形式（csv のみ対応）")
    pe.add_argument("--out", default="", help="CSVの保存先（既定：目次と同じ名前の .csv）")
    pe.set_defaults(func=cmd_export)

    args = p.parse_args()
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
