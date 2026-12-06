#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
照合係（shogo-tool）v0.1.0

ファイル台帳と実物を突き合わせて、確認ミスを防ぐための係です。
台帳に記録したファイル一覧（相対パス・サイズ・更新時刻・任意で
SHA-256、中身チェック結果）と、実際のフォルダの中身を照合し、
「台帳にあるのに実物が無い」「実物があるのに台帳に無い」
「サイズが違う」「中身が壊れている」などを種別ごとに知らせます。

開発の動機：索引の台帳ファイルが壊れて実物と食い違い、
「未完成」という誤報告になった事故（2026-12-07未明）。
そのため、台帳が読めない時は必ず壊れた物を退避してから
空の台帳で始める決めにしています。

決め：
- 台帳（shogo.json）に記録するのは、ファイル情報（パス・サイズ・
  時刻・ハッシュ・中身チェック結果・履歴）だけです。個人名・
  連絡先などの個人データの項目は、道具の中に最初から存在しません。
- 実物のファイルは一切変更・削除しません（読み取りのみ）。
  唯一の例外は、台帳ファイル自身の退避（.broken-）と書き換えです。
- ハッシュ（SHA-256）は、--hash / --content / --deep を指定した
  時だけ計算します。大きなフォルダでも、普段の照合は軽く済みます。
- 台帳の読み込みに失敗したら、壊れた物を
  shogo.json.broken-YYYYMMDD-HHMMSS へ自動で退避し、警告を出して
  空の台帳から始めます（どの命令でも同じです）。

使い方：
  python3 shogo.py [--ledger 台帳.json] add --root フォルダ [--name 名前] [--hash]
  python3 shogo.py [--ledger 台帳.json] scan [--name 名前] [--hash]
  python3 shogo.py [--ledger 台帳.json] check [--name 名前] [--content] [--deep]
  python3 shogo.py [--ledger 台帳.json] rebuild [--name 名前] [--root フォルダ]
  python3 shogo.py [--ledger 台帳.json] report [--name 名前] [--out 報告書.md]
  python3 shogo.py [--ledger 台帳.json] status
"""
import argparse
import hashlib
import json
import os
import sqlite3
import sys
import zipfile
from datetime import date, datetime

VERSION = "0.1.0"
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_LEDGER = os.path.join(HERE, "shogo.json")
ISSUE_KINDS = ("missing", "extra", "size-diff", "mtime-diff", "hash-diff", "content-ng", "content-diff")
ISSUE_LABELS = {
    "missing": "台帳にあるのに実物が無い",
    "extra": "実物があるのに台帳に無い",
    "size-diff": "サイズ違い",
    "mtime-diff": "更新時刻違い",
    "hash-diff": "ハッシュ不一致",
    "content-ng": "中身チェックNG（壊れている・読めない）",
    "content-diff": "中身の記録と違い",
}


def today():
    return date.today().isoformat()


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def empty_ledger():
    return {
        "name": "照合係（ファイルの台帳）",
        "version": VERSION,
        "created": today(),
        "note": "ファイル情報（パス・サイズ・時刻・ハッシュ・中身チェック結果・履歴）だけを記録する。個人データの項目は無い。",
        "targets": [],
    }


def load_ledger(path):
    """台帳を読む。壊れていたら退避して空の台帳を返す。

    戻り値：(台帳データ, 退避先パスまたはNone)
    """
    if not os.path.exists(path):
        return empty_ledger(), None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or not isinstance(data.get("targets", []), list):
            raise ValueError("台帳の形が想定と違います")
        data.setdefault("targets", [])
        return data, None
    except Exception as e:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        broken = "%s.broken-%s" % (path, stamp)
        try:
            os.replace(path, broken)
        except OSError:
            broken = None
        if broken:
            print("警告：台帳が読めませんでした（%s）。壊れた台帳を %s へ退避し、空の台帳から始めます" % (e, broken))
        else:
            print("警告：台帳が読めませんでした（%s）。空の台帳から始めます" % e)
        return empty_ledger(), broken


def save_ledger(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def file_hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def mtime_iso(mtime):
    return datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M:%S")


def touch(target, action):
    target.setdefault("history", []).append({"at": now(), "action": action})


def find_target(data, name):
    if name is None:
        return None
    for t in data.get("targets", []):
        if t.get("name") == name:
            return t
    return None


def select_targets(data, name):
    """--name があればその対象だけ、無ければ全対象を返す。"""
    if name is not None:
        t = find_target(data, name)
        return [t] if t is not None else []
    return list(data.get("targets", []))


def walk_files(root, ledger_path):
    """フォルダを歩いて {相対パス: フルパス} を返す。台帳自身は除く。"""
    found = {}
    ledger_abs = os.path.abspath(ledger_path) if ledger_path else None
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for fn in sorted(filenames):
            full = os.path.join(dirpath, fn)
            if ledger_abs and os.path.abspath(full) == ledger_abs:
                continue
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            found[rel] = full
    return found


def do_scan(target, ledger_path, with_hash):
    """実物を歩いて台帳のファイル一覧を記録し直す。記録件数を返す。"""
    root = target["root"]
    old_files = target.get("files", {})
    found = walk_files(root, ledger_path)
    files = {}
    for rel, full in found.items():
        st = os.stat(full)
        old = old_files.get(rel, {})
        entry = {
            "size": st.st_size,
            "mtime": st.st_mtime,
            "mtime_iso": mtime_iso(st.st_mtime),
            "first_seen": old.get("first_seen") or today(),
        }
        if with_hash:
            entry["sha256"] = file_hash(full)
        elif old.get("sha256") and old.get("size") == st.st_size and old.get("mtime") == st.st_mtime:
            entry["sha256"] = old["sha256"]
        if old.get("content") and old.get("size") == st.st_size and old.get("mtime") == st.st_mtime:
            entry["content"] = old["content"]
        files[rel] = entry
    target["files"] = files
    target["last_scan"] = now()
    touch(target, "スキャン（%d件%s）" % (len(files), "・ハッシュあり" if with_hash else ""))
    return len(files)


def check_sqlite(path):
    result = {"kind": "sqlite", "ok": False, "checked": now()}
    try:
        conn = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
        try:
            row = conn.execute("PRAGMA quick_check").fetchone()
            quick = row[0] if row else ""
            result["quick_check"] = quick
            tables = [r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()]
            total = 0
            for t in tables:
                cnt = conn.execute('SELECT COUNT(*) FROM "%s"' % t.replace('"', '""')).fetchone()[0]
                total += int(cnt)
            result["tables"] = len(tables)
            result["rows"] = total
            result["ok"] = (quick == "ok")
            if quick != "ok":
                result["error"] = "quick_check が ok ではありません（%s）" % quick
        finally:
            conn.close()
    except Exception as e:
        result["error"] = str(e)
    return result


def check_json_file(path):
    result = {"kind": "json", "ok": False, "checked": now()}
    try:
        with open(path, encoding="utf-8") as f:
            json.load(f)
        result["ok"] = True
    except Exception as e:
        result["error"] = str(e)
    return result


def check_zip_file(path, deep):
    result = {"kind": "zip", "ok": False, "checked": now()}
    try:
        with zipfile.ZipFile(path) as z:
            result["entries"] = len(z.namelist())
            if deep:
                bad = z.testzip()
                result["crc_checked"] = True
                if bad is not None:
                    result["error"] = "CRC不一致：%s" % bad
                    return result
            result["ok"] = True
    except Exception as e:
        result["error"] = str(e)
    return result


def content_check_for(full, deep):
    """拡張子に応じた中身チェック。対象外の形式は None を返す。"""
    ext = os.path.splitext(full)[1].lower()
    if ext in (".sqlite", ".db", ".sqlite3"):
        return check_sqlite(full)
    if ext == ".json":
        return check_json_file(full)
    if ext == ".zip":
        return check_zip_file(full, deep)
    return None


def content_differs(old, new):
    """記録済みの中身チェック結果と、今回の結果の要点が違うか。"""
    if not old or not new:
        return False
    for key in ("tables", "rows", "entries"):
        if key in old and key in new and old[key] != new[key]:
            return True
    return False


def do_check(target, ledger_path, with_content, deep):
    """台帳と実物を突き合わせ、結果 dict を返す（台帳への保存は呼び出し側）。

    --content の時は中身チェック結果を台帳の各ファイルへ記録する。
    --deep の時は全件ハッシュ照合し、台帳に無いハッシュは記録する。
    """
    root = target["root"]
    issues = {k: [] for k in ISSUE_KINDS}
    recorded = target.get("files", {})
    found = walk_files(root, ledger_path)
    for rel in sorted(recorded):
        if rel not in found:
            issues["missing"].append(rel)
    for rel in sorted(found):
        if rel not in recorded:
            issues["extra"].append(rel)
    for rel in sorted(set(recorded) & set(found)):
        entry = recorded[rel]
        full = found[rel]
        st = os.stat(full)
        if entry.get("size") != st.st_size:
            issues["size-diff"].append(rel)
        if entry.get("mtime") != st.st_mtime:
            issues["mtime-diff"].append(rel)
        need_hash = deep or (with_content and entry.get("sha256"))
        if need_hash:
            actual = file_hash(full)
            if entry.get("sha256"):
                if entry["sha256"] != actual:
                    issues["hash-diff"].append(rel)
            else:
                entry["sha256"] = actual
        if with_content:
            result = content_check_for(full, deep)
            if result is not None:
                old = entry.get("content")
                if not result.get("ok"):
                    issues["content-ng"].append(rel)
                elif content_differs(old, result):
                    issues["content-diff"].append(rel)
                entry["content"] = result
    total_issues = sum(len(v) for v in issues.values())
    result = {
        "at": now(),
        "ok": total_issues == 0,
        "total": len(recorded),
        "actual": len(found),
        "content": bool(with_content),
        "deep": bool(deep),
        "counts": {k: len(v) for k, v in issues.items() if v},
        "issues": issues,
    }
    target["last_check"] = result
    touch(target, "照合（%s）" % ("不足なし" if result["ok"] else "要確認 %d件" % total_issues))
    return result


def print_check_result(name, result):
    if result["ok"]:
        print("対象「%s」：不足なし（台帳 %d件・実物 %d件）" % (name, result["total"], result["actual"]))
        return
    print("対象「%s」：要確認あり（台帳 %d件・実物 %d件）" % (name, result["total"], result["actual"]))
    for kind in ISSUE_KINDS:
        items = result["issues"].get(kind, [])
        if items:
            print("  [%s] %s：%d件" % (kind, ISSUE_LABELS[kind], len(items)))
            for rel in items:
                print("    - %s" % rel)


def make_target(name, root):
    return {
        "name": name,
        "root": root,
        "first_seen": today(),
        "files": {},
        "last_scan": None,
        "last_check": None,
        "history": [{"at": now(), "action": "対象を登録"}],
    }


def cmd_add(args, path):
    data, _ = load_ledger(path)
    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        print("NG：フォルダが見つかりません（%s）" % root)
        return 2
    name = args.name or os.path.basename(root.rstrip(os.sep)) or root
    if find_target(data, name):
        print("NG：同じ名前の対象が既にあります（%s）" % name)
        return 1
    target = make_target(name, root)
    data["targets"].append(target)
    if args.hash:
        n = do_scan(target, path, with_hash=True)
        save_ledger(path, data)
        print("OK：対象を登録し、スキャンしました（%s：%s、%d件・ハッシュあり）" % (name, root, n))
        return 0
    save_ledger(path, data)
    print("OK：対象を登録しました（%s：%s）。次に scan で実物を記録してください" % (name, root))
    return 0


def cmd_scan(args, path):
    data, _ = load_ledger(path)
    targets = select_targets(data, args.name)
    if not targets:
        print("NG：対象が見つかりません。先に add で対象を登録してください")
        return 2
    for t in targets:
        if not os.path.isdir(t["root"]):
            print("NG：対象フォルダが見つかりません（%s：%s）" % (t["name"], t["root"]))
            return 2
        n = do_scan(t, path, with_hash=args.hash)
        print("OK：スキャンしました（%s：%d件%s）" % (t["name"], n, "・ハッシュあり" if args.hash else ""))
    save_ledger(path, data)
    return 0


def cmd_check(args, path):
    data, _ = load_ledger(path)
    targets = select_targets(data, args.name)
    if not targets:
        print("NG：対象が見つかりません。先に add で対象を登録してください")
        return 2
    worst = 0
    for t in targets:
        if not os.path.isdir(t["root"]):
            print("異常：対象フォルダが見つかりません（%s：%s）" % (t["name"], t["root"]))
            worst = 2
            continue
        result = do_check(t, path, with_content=args.content, deep=args.deep)
        print_check_result(t["name"], result)
        if not result["ok"] and worst == 0:
            worst = 1
    save_ledger(path, data)
    return worst


def cmd_rebuild(args, path):
    data, broken = load_ledger(path)
    targets = select_targets(data, args.name) if args.name else list(data.get("targets", []))
    if args.root:
        root = os.path.abspath(args.root)
        if not os.path.isdir(root):
            print("NG：フォルダが見つかりません（%s）" % root)
            return 2
        name = args.name or os.path.basename(root.rstrip(os.sep)) or root
        existing = find_target(data, name)
        if existing is None:
            existing = make_target(name, root)
            data["targets"].append(existing)
        else:
            existing["root"] = root
        targets = [existing]
    if not targets:
        print("NG：作り直す対象がありません。--root でフォルダを指定してください")
        return 2
    for t in targets:
        if not os.path.isdir(t["root"]):
            print("NG：対象フォルダが見つかりません（%s：%s）" % (t["name"], t["root"]))
            return 2
        first_seen = t.get("first_seen") or today()
        n = do_scan(t, path, with_hash=False)
        t["first_seen"] = first_seen
        t["last_check"] = None
        note = "台帳を作り直し（rebuild、%d件）" % n
        if broken:
            note += "。壊れた台帳の退避先：%s" % os.path.basename(broken)
        touch(t, note)
        print("OK：台帳を作り直しました（%s：%d件、初回記録日 %s は引き継ぎ）" % (t["name"], n, first_seen))
    save_ledger(path, data)
    return 0


def render_report(target, result):
    lines = []
    lines.append("# 照合レポート：%s" % target["name"])
    lines.append("")
    lines.append("- 対象フォルダ：%s" % target["root"])
    lines.append("- 全件数：%d件（台帳）／%d件（実物）" % (result["total"], result["actual"]))
    lines.append("- 照合日時：%s" % result["at"])
    if result["ok"]:
        lines.append("- 結果：不足なし")
    else:
        lines.append("- 結果：要確認あり")
        lines.append("")
        lines.append("## 要確認の内訳")
        lines.append("")
        for kind in ISSUE_KINDS:
            items = result["issues"].get(kind, [])
            if items:
                lines.append("- [%s] %s：%d件" % (kind, ISSUE_LABELS[kind], len(items)))
                for rel in items[:3]:
                    lines.append("  - 例：%s" % rel)
    lines.append("")
    return "\n".join(lines)


def cmd_report(args, path):
    data, _ = load_ledger(path)
    targets = select_targets(data, args.name)
    if not targets:
        print("NG：対象が見つかりません。先に add で対象を登録してください")
        return 2
    texts = []
    worst = 0
    for t in targets:
        result = t.get("last_check")
        if result is None:
            if not os.path.isdir(t["root"]):
                print("異常：対象フォルダが見つかりません（%s：%s）" % (t["name"], t["root"]))
                return 2
            result = do_check(t, path, with_content=False, deep=False)
        texts.append(render_report(t, result))
        if not result["ok"]:
            worst = 1
    save_ledger(path, data)
    text = "\n".join(texts)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print("OK：照合レポートを書きました（%s）" % args.out)
        print(text)
    else:
        print(text)
    return worst


def cmd_status(args, path):
    data, _ = load_ledger(path)
    targets = data.get("targets", [])
    if not targets:
        print("台帳は空です（対象はまだ登録されていません）")
        return 0
    for t in targets:
        lc = t.get("last_check")
        if lc is None:
            check_text = "まだ照合していません"
        elif lc.get("ok"):
            check_text = "不足なし（%s）" % lc.get("at", "")
        else:
            total = sum(lc.get("counts", {}).values())
            check_text = "要確認 %d件（%s）" % (total, lc.get("at", ""))
        print("%s：%s（台帳 %d件／最終スキャン：%s／最終チェック：%s／初回記録日：%s）" % (
            t["name"], t["root"], len(t.get("files", {})),
            t.get("last_scan") or "なし", check_text, t.get("first_seen", "")))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="照合係 v%s" % VERSION)
    parser.add_argument("--ledger", default=DEFAULT_LEDGER, help="台帳ファイルの場所")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("add", help="対象フォルダを台帳に登録する")
    p.add_argument("--root", required=True, help="対象フォルダ")
    p.add_argument("--name", default=None, help="対象の名前（省略時はフォルダ名）")
    p.add_argument("--hash", action="store_true", help="登録と同時にハッシュつきでスキャンする")
    p.set_defaults(func=cmd_add)

    p = sub.add_parser("scan", help="実物のファイル一覧を台帳に記録する")
    p.add_argument("--name", default=None, help="対象の名前（省略時は全対象）")
    p.add_argument("--hash", action="store_true", help="SHA-256も記録する")
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("check", help="台帳と実物を突き合わせる")
    p.add_argument("--name", default=None, help="対象の名前（省略時は全対象）")
    p.add_argument("--content", action="store_true", help="中身チェック（ハッシュ照合・sqlite・json・zip）も行う")
    p.add_argument("--deep", action="store_true", help="サイズ・時刻が同じ物も含め全件ハッシュ照合する")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("rebuild", help="台帳を作り直す（壊れた台帳は退避してから実物で復旧）")
    p.add_argument("--name", default=None, help="対象の名前（省略時は全対象）")
    p.add_argument("--root", default=None, help="対象フォルダ（新規・復旧時に指定）")
    p.set_defaults(func=cmd_rebuild)

    p = sub.add_parser("report", help="直近の照合結果の要約を出す")
    p.add_argument("--name", default=None, help="対象の名前（省略時は全対象）")
    p.add_argument("--out", default="", help="Markdownファイルへも書く")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("status", help="登録済みの対象と台帳の要約を表示する")
    p.set_defaults(func=cmd_status)

    args = parser.parse_args(argv)
    return args.func(args, args.ledger)


if __name__ == "__main__":
    sys.exit(main())
