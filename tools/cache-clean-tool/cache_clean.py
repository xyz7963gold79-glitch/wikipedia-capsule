# -*- coding: utf-8 -*-
"""キャッシュ消去係 (cache-clean-tool) v0.1.0

キャッシュ（一時ファイル・作業の残り・各道具のキャッシュ）だけを、
対象リストで限定して、安全に、全自動で消去する道具です。

安全の考え方:
- 消すのは「対象リスト（targets.json）に載った、キャッシュと明確に言える物」だけです。
- 利用者の文書・成果物・台帳・鍵・記憶ファイルのある場所は「保護対象」として
  コード側にも固定で持ち、設定でどう書いても触りません。
- 対象がシンボリックリンクの場合はたどらず、その対象を丸ごと飛ばして異常として記録します。
- 対象の容量が上限（max_bytes）を超えていたら、設定の誤りを疑って消さずに異常として記録します。
- 消す前に容量を測り、消した後にどれだけ空いたかを記録（cleanup_log.jsonl）に残します。

使い方:
  python3 cache_clean.py scan [--json]        対象の容量を測るだけ（消さない）
  python3 cache_clean.py clean [--json]       実際に消去する（記録を残す）
  python3 cache_clean.py clean --dry-run      消す物の一覧を出すだけ（消さない）
  python3 cache_clean.py report [--json]      直近の消去記録を見る
  python3 cache_clean.py check [--json]       設定と保護対象の健全性を確認する

終了コード: 0=正常 / 2=異常あり（異常は日次点検で報告の対象になります）
"""
import argparse
import json
import os
import shutil
import sys
import time
from datetime import datetime, timezone

VERSION = "0.1.0"
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.join(HERE, "targets.json")
DEFAULT_LOG = os.path.join(HERE, "cleanup_log.jsonl")

# コード側に固定した保護対象（設定では解除できません）
HARD_PROTECTED = [
    "~/workspace/your_files",  # 利用者の文書・成果物
    "~/workspace/user",       # 利用者から預かった物
    "~/memory",               # 記憶ファイル
    "~/MEMORY.md",
    "~/.ssh",
    "~/.aws",
    "~/.gnupg",
    "~/.netrc",
    "~/.booster-queue",       # ブースターの鍵
    "~/workspace/custom-connectors",  # 接続ヘルパーと資格情報まわり
]
# パスの一部にこの名前を含むディレクトリは、走査の対象から外します
HARD_DENY_DIR_NAMES = ["route-keys", ".ssh", ".aws", ".gnupg"]


def now_iso():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def expand(p):
    return os.path.abspath(os.path.expanduser(os.path.expandvars(p)))


def is_under(path, prefix):
    path = os.path.realpath(path)
    prefix = os.path.realpath(prefix)
    return path == prefix or path.startswith(prefix + os.sep)


def protected_prefixes(config):
    prefs = [expand(p) for p in HARD_PROTECTED]
    for p in config.get("protected_prefixes", []):
        prefs.append(expand(p))
    return prefs


def deny_names(config):
    names = list(HARD_DENY_DIR_NAMES)
    for n in config.get("deny_dir_names", []):
        if n not in names:
            names.append(n)
    return names


def dir_size(path):
    """シンボリックリンクをたどらずに容量を測ります。"""
    total = 0
    for root, dirs, files in os.walk(path, followlinks=False):
        dirs[:] = [d for d in dirs
                   if not os.path.islink(os.path.join(root, d))]
        for f in files:
            fp = os.path.join(root, f)
            try:
                if not os.path.islink(fp):
                    total += os.path.getsize(fp)
            except OSError:
                pass
    return total


def count_files(path):
    n = 0
    for root, dirs, files in os.walk(path, followlinks=False):
        dirs[:] = [d for d in dirs
                   if not os.path.islink(os.path.join(root, d))]
        n += len(files)
    return n


def remove_tree(path):
    """シンボリックリンクをたどらずに木を消します。戻り値: (消えたファイル数, 消えたバイト数)"""
    files = 0
    freed = 0
    if os.path.islink(path) or os.path.isfile(path):
        try:
            freed = os.path.getsize(path) if os.path.isfile(path) and not os.path.islink(path) else 0
        except OSError:
            freed = 0
        os.unlink(path)
        return (1, freed)
    for root, dirs, filenames in os.walk(path, topdown=False, followlinks=False):
        for f in filenames:
            fp = os.path.join(root, f)
            try:
                if not os.path.islink(fp):
                    freed += os.path.getsize(fp)
            except OSError:
                pass
            try:
                os.unlink(fp)
                files += 1
            except OSError:
                pass
        for d in dirs:
            dp = os.path.join(root, d)
            try:
                if os.path.islink(dp):
                    os.unlink(dp)
                else:
                    os.rmdir(dp)
            except OSError:
                pass
    try:
        os.rmdir(path)
    except OSError:
        pass
    return (files, freed)


def mtime_old_enough(path, min_age_hours, now):
    if not min_age_hours:
        return True
    try:
        return (now - os.path.getmtime(path)) >= min_age_hours * 3600
    except OSError:
        return False


def collect_candidates(target, config, now):
    """対象ごとに、消去候補の (パス, 種別) 一覧を作ります。"""
    kind = target.get("kind")
    protected = protected_prefixes(config)
    deny = deny_names(config)
    min_age = float(target.get("min_age_hours", 0))
    cands = []
    notes = []
    if kind == "tree":
        p = expand(target["path"])
        cands.append((p, "tree"))
    elif kind == "named_dirs":
        root = expand(target["root"])
        names = set(target.get("names", []))
        if os.path.isdir(root) and not os.path.islink(root):
            for cur, dirs, _files in os.walk(root, followlinks=False):
                keep = []
                for d in dirs:
                    dp = os.path.join(cur, d)
                    if d in deny or os.path.islink(dp):
                        continue
                    if any(is_under(dp, pref) for pref in protected):
                        continue
                    if d in names:
                        if mtime_old_enough(dp, min_age, now):
                            cands.append((dp, "named_dir"))
                        continue
                    keep.append(d)
                dirs[:] = keep
    elif kind == "old_files":
        root = expand(target["root"])
        if os.path.isdir(root) and not os.path.islink(root):
            for cur, dirs, files in os.walk(root, followlinks=False):
                dirs[:] = [d for d in dirs
                           if d not in deny
                           and not os.path.islink(os.path.join(cur, d))
                           and not any(is_under(os.path.join(cur, d), pref)
                                       for pref in protected)]
                for f in files:
                    fp = os.path.join(cur, f)
                    if os.path.islink(fp):
                        continue
                    if mtime_old_enough(fp, min_age, now):
                        cands.append((fp, "old_file"))
    else:
        notes.append("未知の種別です: %s" % kind)
    return cands, notes


def evaluate_target(target, config, now):
    """対象を点検し、消去候補と異常・注意を返します（消しません）。"""
    protected = protected_prefixes(config)
    anomalies = []
    warnings = []
    tid = target.get("id", "(名前なし)")
    kind = target.get("kind")
    root_path = expand(target.get("path") or target.get("root") or "")
    # 対象の根が広すぎる場合は丸ごと異常。
    # tree（根を丸ごと消す種別）ではホーム直下やルートは対象にしません。
    # named_dirs（名前の決まったキャッシュ置き場だけを探す種別）は、
    # ホーム直下を走査の根にする事だけは認めます（消えるのは名前の一致した
    # キャッシュ置き場だけで、保護対象の中は走査しません）。
    if root_path == "" or root_path == "/" or (kind == "tree" and root_path == expand("~")):
        anomalies.append({
            "type": "target_too_broad",
            "detail": "対象 %s の根 %s が広すぎます" % (tid, root_path),
        })
        return {"id": tid, "candidates": [], "bytes": 0, "files": 0,
                "anomalies": anomalies, "warnings": warnings}
    # 対象の根そのものが保護対象の中なら、丸ごと異常
    for pref in protected:
        if is_under(root_path, pref):
            anomalies.append({
                "type": "target_in_protected",
                "detail": "対象 %s の根 %s が保護対象 %s の中です" % (tid, root_path, pref),
            })
            return {"id": tid, "candidates": [], "bytes": 0, "files": 0,
                    "anomalies": anomalies, "warnings": warnings}
    if kind == "tree" and os.path.islink(root_path):
        anomalies.append({
            "type": "target_is_symlink",
            "detail": "対象 %s の根 %s がシンボリックリンクです" % (tid, root_path),
        })
        return {"id": tid, "candidates": [], "bytes": 0, "files": 0,
                "anomalies": anomalies, "warnings": warnings}
    if not os.path.exists(root_path):
        warnings.append({
            "type": "target_missing",
            "detail": "対象 %s の場所 %s がありません（まだ作られていないだけの可能性）" % (tid, root_path),
        })
        return {"id": tid, "candidates": [], "bytes": 0, "files": 0,
                "anomalies": anomalies, "warnings": warnings}
    cands, notes = collect_candidates(target, config, now)
    for n in notes:
        anomalies.append({"type": "bad_target", "detail": "対象 %s: %s" % (tid, n)})
    total_bytes = 0
    total_files = 0
    kept = []
    for path, ctype in cands:
        # 候補の最終確認: 保護対象の中なら消さない
        if any(is_under(path, pref) for pref in protected):
            warnings.append({
                "type": "candidate_in_protected",
                "detail": "候補 %s が保護対象の中のため除外しました" % path,
            })
            continue
        if os.path.islink(path) and ctype == "tree":
            anomalies.append({
                "type": "candidate_is_symlink",
                "detail": "候補 %s がシンボリックリンクです" % path,
            })
            continue
        if os.path.isdir(path) and not os.path.islink(path):
            total_bytes += dir_size(path)
            total_files += count_files(path)
        elif os.path.isfile(path):
            try:
                total_bytes += os.path.getsize(path)
                total_files += 1
            except OSError:
                pass
        kept.append((path, ctype))
    max_bytes = target.get("max_bytes")
    if max_bytes and total_bytes > int(max_bytes):
        anomalies.append({
            "type": "target_too_big",
            "detail": "対象 %s の容量 %d バイトが上限 %d バイトを超えています。設定の誤りを疑い消しません"
                      % (tid, total_bytes, int(max_bytes)),
        })
        kept = []
    return {"id": tid, "candidates": kept, "bytes": total_bytes,
            "files": total_files, "anomalies": anomalies, "warnings": warnings}


def load_config(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def do_scan(config):
    now = time.time()
    results = []
    for t in config.get("targets", []):
        results.append(evaluate_target(t, config, now))
    return results


def do_clean(config, dry_run=False, log_path=DEFAULT_LOG):
    now = time.time()
    disk_before = shutil.disk_usage(expand("~")).free
    per_target = []
    total_freed = 0
    total_files = 0
    anomalies = []
    warnings = []
    for t in config.get("targets", []):
        ev = evaluate_target(t, config, now)
        anomalies.extend(ev["anomalies"])
        warnings.extend(ev["warnings"])
        freed = 0
        nfiles = 0
        if not dry_run and not ev["anomalies"]:
            for path, _ctype in ev["candidates"]:
                try:
                    nf, fb = remove_tree(path)
                    nfiles += nf
                    freed += fb
                except OSError as e:
                    anomalies.append({
                        "type": "delete_failed",
                        "detail": "%s の消去に失敗しました: %s" % (path, e),
                    })
        else:
            freed = ev["bytes"]
            nfiles = ev["files"]
        per_target.append({
            "id": ev["id"],
            "candidates": len(ev["candidates"]),
            "files": nfiles,
            "bytes_freed": freed,
        })
        if not dry_run:
            total_freed += freed
            total_files += nfiles
    disk_after = shutil.disk_usage(expand("~")).free
    record = {
        "ts": now_iso(),
        "version": VERSION,
        "dry_run": dry_run,
        "targets": per_target,
        "total_files": total_files if not dry_run else sum(x["files"] for x in per_target),
        "total_bytes_freed": total_freed if not dry_run else sum(x["bytes_freed"] for x in per_target),
        "disk_free_before": disk_before,
        "disk_free_after": disk_after,
        "disk_free_delta": (disk_after - disk_before) if not dry_run else 0,
        "anomalies": anomalies,
        "warnings": warnings,
    }
    if not dry_run:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def do_report(log_path, limit=10):
    entries = []
    if os.path.exists(log_path):
        with open(log_path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        entries.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
    total = sum(e.get("total_bytes_freed", 0) for e in entries)
    return {"count": len(entries), "total_bytes_freed": total,
            "entries": entries[-limit:]}


def do_check(config, config_path):
    problems = []
    protected = protected_prefixes(config)
    # 保護対象は「存在を確認する」のではなく「対象に含まれない」事が要点。
    # ここでは設定ファイル側の対象が保護対象と重ならない事だけを確認します。
    for t in config.get("targets", []):
        root_path = expand(t.get("path") or t.get("root") or "")
        for pref in protected:
            if is_under(root_path, pref):
                problems.append("対象 %s が保護対象 %s と重なります" % (t.get("id"), pref))
        if not t.get("max_bytes"):
            problems.append("対象 %s に上限 max_bytes がありません" % t.get("id"))
    return {"config": config_path, "targets": len(config.get("targets", [])),
            "protected": len(protected), "problems": problems}


def emit(obj, as_json):
    if as_json:
        print(json.dumps({"ok": True, "result": obj}, ensure_ascii=False))
    else:
        print(json.dumps(obj, ensure_ascii=False, indent=2))


def main(argv=None):
    ap = argparse.ArgumentParser(description="キャッシュ消去係")
    ap.add_argument("command", choices=["scan", "clean", "report", "check"])
    ap.add_argument("--config", default=DEFAULT_CONFIG)
    ap.add_argument("--log", default=DEFAULT_LOG)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        config = load_config(args.config)
    except Exception as e:
        print(json.dumps({"ok": False, "error": {"code": "config_error",
                              "message": str(e), "next": "targets.json を確認してください"}},
                         ensure_ascii=False))
        return 1
    if args.command == "scan":
        results = do_scan(config)
        anomalies = [a for r in results for a in r["anomalies"]]
        emit({"targets": [{k: v for k, v in r.items() if k != "candidates"} |
                          {"candidates": len(r["candidates"])} for r in results],
              "anomalies": anomalies}, args.json)
        return 2 if anomalies else 0
    if args.command == "clean":
        record = do_clean(config, dry_run=args.dry_run, log_path=args.log)
        emit(record, args.json)
        return 2 if record["anomalies"] else 0
    if args.command == "report":
        emit(do_report(args.log), args.json)
        return 0
    if args.command == "check":
        res = do_check(config, args.config)
        emit(res, args.json)
        return 2 if res["problems"] else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
