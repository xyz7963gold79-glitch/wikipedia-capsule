#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""タイムラインパトロール係（timeline-patrol-tool）v0.1.1

AISの各種アプリ・公開物を定期的に巡回し、状態（生きているか）と
タイムライン（お知らせの流れ・予定の進み具合）を確認して、
異常や予定とのずれを検出・記録・報告する道具です。

巡回の観点:
- 公開ページ／API: 到達できるか（HTTP状態）、目印の文言があるか、
  ページ内の最新の日付（お知らせの新しさ）が止まっていないか、
  前回の巡回から内容が変わったか。
- 予定（段取り係の台帳）: 期限を過ぎた未完了の仕事（異常）、
  期限が近い仕事（注意）、近い公開確認の予定（情報）。
  YouTubeの予約公開などの確認予定も、段取り係の台帳経由でここに入ります。
- タイムラインゲート係: 登録済みゲートの直近の開門予定、
  窓が過ぎたのに通過記録が無いゲート（注意）。
- 公開物: Zenodoの記録が published のままか（公開APIで確認）、
  DOI登録済みの道具がGitHubの tools/ にも載っているか（突き合わせ）。

役割分担（重ならないための線引き）:
- 公開ページ本文の「改ざんの疑い」の判定はセキュリティブロック係の担当。
  本係は到達・目印・新しさ・変化の事実までを扱います。
- 社内ファイルの実在確認は見回り係、社内ファイルの変化は見張り係の担当。
  本係は外向き（公開物と予定）だけを巡回します。

線引き:
- 読み取りと確認だけを行い、巡回先は一切変更しません。
- 個人データは扱いません（巡回先の本文は保存せず、日付と目印の有無だけを記録します）。
- 日付の判定は日本時間（Asia/Tokyo）で行います。
"""

import argparse
import glob
import importlib.util
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

VERSION = "0.1.1"
TZ = ZoneInfo("Asia/Tokyo")
HERE = os.path.dirname(os.path.abspath(__file__))
DATE_RE = re.compile(r"20\d{2}-\d{2}-\d{2}")
ACTIVE_STATUSES = ("open", "doing")


# ---------------------------------------------------------------- 基本部品

def now_jst():
    return datetime.now(TZ)


def expand(p):
    return os.path.expanduser(p)


def default_fetch(url, timeout=30):
    """URLを取得して {status, body, error} を返す。例外は投げない。"""
    req = urllib.request.Request(url, headers={
        "User-Agent": "AIS-timeline-patrol/" + VERSION,
        "Accept": "*/*",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return {"status": r.status,
                    "body": raw.decode("utf-8", "replace"),
                    "error": None}
    except urllib.error.HTTPError as e:
        try:
            body = e.read().decode("utf-8", "replace")
        except Exception:
            body = ""
        return {"status": e.code, "body": body, "error": "HTTP %d" % e.code}
    except Exception as e:  # 接続断・タイムアウト等
        return {"status": None, "body": "",
                "error": "%s: %s" % (type(e).__name__, e)}


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def entry(target, kind, level, detail):
    return {"target": target, "kind": kind, "level": level, "detail": detail}


# ---------------------------------------------------------------- ページ巡回

def check_page(cfg, snapshot, fetch, today):
    """公開ページ／APIを1件巡回する。戻り値: (entries, new_snapshot)"""
    name = cfg.get("name", cfg.get("id", "?"))
    url = cfg["url"]
    res = fetch(url)
    status = res.get("status")
    err = res.get("error")
    entries = []
    snap = {"url": url, "status": status, "checked_at": now_jst().isoformat()}

    blocked = status in (401, 403) or (
        status is None and err and ("RemoteDisconnected" in err
                                    or "closed connection" in err
                                    or "Connection reset" in err))
    if blocked and cfg.get("blocked_ok"):
        entries.append(entry(name, "page", "warning",
                             "確認できず（相手先のボット対策で遮断されました）: %s"
                             % (err or status)))
        snap["blocked"] = True
        return entries, snap
    if status != 200:
        entries.append(entry(name, "page", "anomaly",
                             "到達できません（%s）: %s" % (status or "応答なし", url)))
        return entries, snap

    body = res.get("body") or ""
    marker = cfg.get("marker")
    marker_ok = True
    if marker:
        marker_ok = marker in body
        if not marker_ok:
            entries.append(entry(name, "page", "anomaly",
                                 "目印の文言「%s」が見つかりません" % marker))
    dates = sorted(set(DATE_RE.findall(body)))
    newest = dates[-1] if dates else None
    snap.update({"length": len(body), "marker_ok": marker_ok,
                 "newest_date": newest})

    if snapshot:
        changes = []
        if snapshot.get("length") is not None and snapshot.get("length") != len(body):
            changes.append("本文の長さ %s → %s" % (snapshot.get("length"), len(body)))
        if snapshot.get("newest_date") != newest:
            changes.append("最新の日付 %s → %s"
                           % (snapshot.get("newest_date") or "なし",
                              newest or "なし"))
        if changes:
            entries.append(entry(name, "page", "changed",
                                 "前回の巡回から変化: " + "／".join(changes)))

    stale_days = cfg.get("stale_days")
    if newest and stale_days:
        try:
            newest_d = datetime.strptime(newest, "%Y-%m-%d").date()
            age = (today - newest_d).days
            if age > stale_days:
                entries.append(entry(
                    name, "page", "warning",
                    "お知らせの流れが止まっている可能性があります"
                    "（最新の日付 %s、%d日前・目安 %d日）" % (newest, age, stale_days)))
        except ValueError:
            pass
    return entries, snap


# ---------------------------------------------------------------- 予定の巡回

def check_schedule(cfg, today):
    """段取り係の台帳から、期限超過・期限間近・近い公開予定を拾う。"""
    entries = []
    path = expand(cfg.get("source", ""))
    data = load_json(path)
    if not data or "tasks" not in data:
        entries.append(entry("段取り係の台帳", "schedule", "warning",
                             "台帳が読めません: %s" % path))
        return entries
    due_soon = int(cfg.get("due_soon_days", 3))
    ahead = int(cfg.get("publish_ahead_days", 7))
    for t in data.get("tasks", []):
        status = t.get("status")
        due_s = t.get("due")
        if not due_s:
            continue
        try:
            due = datetime.strptime(due_s, "%Y-%m-%d").date()
        except ValueError:
            continue
        label = "%s %s" % (t.get("id", "?"), t.get("title", ""))
        delta = (due - today).days
        if status in ACTIVE_STATUSES:
            if delta < 0:
                entries.append(entry("予定", "schedule", "anomaly",
                                     "期限超過（%d日）: %s（期限 %s・状態 %s）"
                                     % (-delta, label, due_s, status)))
            elif delta <= due_soon:
                entries.append(entry("予定", "schedule", "warning",
                                     "期限間近（あと%d日）: %s（期限 %s）"
                                     % (delta, label, due_s)))
            if "公開確認" in (t.get("title") or "") and 0 <= delta <= ahead:
                entries.append(entry("予定", "schedule", "info",
                                     "近い公開確認の予定: %s（%s）" % (label, due_s)))
        elif status == "blocked" and delta < 0:
            entries.append(entry("予定", "schedule", "warning",
                                 "止まったまま期限を過ぎています: %s（期限 %s）"
                                 % (label, due_s)))
    return entries


# ---------------------------------------------------------------- ゲートの巡回

def check_gates(cfg, now):
    """タイムラインゲート係の登録ゲートから、直近の開門と未通過を拾う。"""
    entries = []
    src = expand(cfg.get("source", ""))
    gates_file = os.path.join(src, "gates.json")
    data = load_json(gates_file)
    gates = (data or {}).get("gates", [])
    if not gates:
        entries.append(entry("タイムラインゲート係", "gates", "info",
                             "ゲートはまだ登録されていません"))
        return entries
    ahead = int(cfg.get("ahead_days", 7))
    try:
        spec = importlib.util.spec_from_file_location(
            "tl_gate", os.path.join(src, "gate.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except Exception as e:
        entries.append(entry("タイムラインゲート係", "gates", "warning",
                             "ゲート係の部品が読めません（%s）" % e))
        return entries
    horizon_end = now + timedelta(days=ahead)
    for g in gates:
        if not g.get("enabled", True):
            continue
        name = g.get("name", g.get("id", "?"))
        try:
            nxt = mod.next_opening(g, now, horizon_days=ahead + 1)
        except Exception:
            nxt = None
        if nxt and nxt[0] <= horizon_end:
            entries.append(entry("ゲート", "gates", "info",
                                 "直近の開門: %s（%s〜%s）"
                                 % (name,
                                    nxt[0].astimezone(TZ).strftime("%m-%d %H:%M"),
                                    nxt[1].astimezone(TZ).strftime("%m-%d %H:%M"))))
        # 一回限りの窓が過ぎたのに通過記録が無いゲートは注意
        for w in g.get("windows", []):
            if w.get("type") == "once":
                try:
                    end = mod.parse_moment(w["end"])
                except Exception:
                    continue
                if end < now:
                    try:
                        n = mod.count_passes(src, g.get("id"))
                    except Exception:
                        n = -1
                    if n == 0:
                        entries.append(entry(
                            "ゲート", "gates", "warning",
                            "窓が過ぎましたが通過記録がありません: %s（窓の終了 %s）"
                            % (name, w["end"])))
    return entries


# ---------------------------------------------------------------- 公開物の巡回

def _tool_name_from_state_path(path):
    folder = os.path.basename(os.path.dirname(path))
    if folder.endswith("-publish"):
        folder = folder[:-len("-publish")]
    return folder


def check_zenodo(cfg, fetch):
    """zenodo-state.json を集め、公開APIで published のままかを確認する。
    戻り値: (entries, published_tool_names)"""
    entries = []
    tools = []
    files = []
    for pat in cfg.get("scan", []):
        files.extend(sorted(glob.glob(expand(pat))))
    seen = set()
    for path in files:
        st = load_json(path)
        if not st or not st.get("record_id"):
            continue
        rid = str(st["record_id"])
        if rid in seen:
            continue
        seen.add(rid)
        tool = _tool_name_from_state_path(path)
        tools.append(tool)
        res = fetch("https://zenodo.org/api/records/" + rid)
        if res.get("status") != 200:
            entries.append(entry("Zenodo", "zenodo", "warning",
                                 "公開状態を確認できませんでした: %s（DOI %s）"
                                 % (tool, st.get("doi"))))
            continue
        try:
            rec = json.loads(res.get("body") or "{}")
        except Exception:
            rec = {}
        if rec.get("status") != "published":
            entries.append(entry("Zenodo", "zenodo", "anomaly",
                                 "published になっていません: %s（DOI %s・状態 %s）"
                                 % (tool, st.get("doi"), rec.get("status"))))
    return entries, tools


def check_github(cfg, fetch, published_tools):
    """GitHubの公開先に、DOI登録済みの道具が載っているかを突き合わせる。
    公開先のフォルダは道具ごとに違うため、cfg の paths（複数可・"" は
    リポジトリ直下）と aliases（台帳側の名前→GitHub側の名前）で合わせる。"""
    entries = []
    repo = cfg.get("repo")
    if not repo:
        return entries
    paths = cfg.get("paths") or [cfg.get("path", "tools")]
    aliases = cfg.get("aliases", {})
    names = set()
    failed = False
    for path in paths:
        url = "https://api.github.com/repos/%s/contents/%s" % (repo, path)
        res = fetch(url)
        if res.get("status") != 200:
            entries.append(entry("GitHub", "github", "warning",
                                 "公開物の一覧を確認できませんでした（%s）"
                                 % (res.get("error") or res.get("status"))))
            failed = True
            continue
        try:
            items = json.loads(res.get("body") or "[]")
            names |= {i.get("name") for i in items if isinstance(i, dict)}
        except Exception:
            pass
    if failed and not names:
        return entries
    for tool in sorted(set(published_tools)):
        if aliases.get(tool, tool) not in names:
            entries.append(entry("GitHub", "github", "anomaly",
                                 "DOI登録済みですがGitHubの公開先に見当たりません: %s"
                                 % tool))
    return entries


# ---------------------------------------------------------------- 巡回本体

def run_patrol(config, fetch=None, state_dir=None, now=None, record=True):
    fetch = fetch or default_fetch
    state_dir = state_dir or HERE
    now = now or now_jst()
    today = now.date()
    state_path = os.path.join(state_dir, "state.json")
    state = load_json(state_path, default={}) or {}
    snapshots = state.get("pages", {})

    entries = []
    new_snapshots = dict(snapshots)
    page_results = []
    for cfg in config.get("pages", []):
        pid = cfg.get("id", cfg.get("name", "?"))
        es, snap = check_page(cfg, snapshots.get(pid), fetch, today)
        entries.extend(es)
        new_snapshots[pid] = snap
        page_results.append({"id": pid, "name": cfg.get("name", pid),
                             "status": snap.get("status"),
                             "newest_date": snap.get("newest_date")})

    if config.get("schedule"):
        entries.extend(check_schedule(config["schedule"], today))
    if config.get("gates"):
        entries.extend(check_gates(config["gates"], now))
    published_tools = []
    if config.get("zenodo"):
        es, published_tools = check_zenodo(config["zenodo"], fetch)
        entries.extend(es)
    if config.get("github"):
        entries.extend(check_github(config["github"], fetch, published_tools))

    anomalies = [e for e in entries if e["level"] == "anomaly"]
    warnings = [e for e in entries if e["level"] == "warning"]
    changed = [e for e in entries if e["level"] == "changed"]
    infos = [e for e in entries if e["level"] == "info"]

    result = {
        "version": VERSION,
        "patrolled_at": now.isoformat(),
        "pages": page_results,
        "published_tools": sorted(set(published_tools)),
        "anomalies": anomalies,
        "warnings": warnings,
        "changed": changed,
        "infos": infos,
        "counts": {"pages": len(page_results),
                   "anomalies": len(anomalies),
                   "warnings": len(warnings),
                   "changed": len(changed),
                   "infos": len(infos)},
    }
    if record:
        save_json(state_path, {"pages": new_snapshots,
                               "last_patrol": result})
        log_path = os.path.join(state_dir, "patrol_log.jsonl")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(result, ensure_ascii=False) + "\n")
    return result


def format_summary(result):
    lines = []
    c = result["counts"]
    lines.append("巡回日時: %s" % result["patrolled_at"])
    lines.append("巡回先: %d件（異常 %d件／注意 %d件／変化 %d件／情報 %d件）"
                 % (c["pages"], c["anomalies"], c["warnings"],
                    c["changed"], c["infos"]))
    for p in result["pages"]:
        lines.append("- %s: 状態 %s／最新の日付 %s"
                     % (p["name"], p["status"], p.get("newest_date") or "なし"))
    for label, key in (("異常", "anomalies"), ("注意", "warnings"),
                       ("変化", "changed"), ("情報", "infos")):
        for e in result[key]:
            lines.append("- %s [%s] %s" % (label, e["target"], e["detail"]))
    return "\n".join(lines)


def make_report(result, state_dir):
    reports = os.path.join(state_dir, "reports")
    os.makedirs(reports, exist_ok=True)
    stamp = now_jst().strftime("%Y-%m-%d-%H%M")
    path = os.path.join(reports, "patrol-%s.md" % stamp)
    body = "# タイムラインパトロール報告書（%s）\n\n" % stamp
    body += "```\n" + format_summary(result) + "\n```\n"
    with open(path, "w", encoding="utf-8") as f:
        f.write(body)
    return path


# ---------------------------------------------------------------- CLI

def main(argv=None):
    ap = argparse.ArgumentParser(description="タイムラインパトロール係 v" + VERSION)
    ap.add_argument("--json", action="store_true", help="機械可読なJSONで返す")
    ap.add_argument("--targets", default=os.path.join(HERE, "targets.json"),
                    help="対象リストの場所")
    ap.add_argument("--state-dir", default=HERE, help="状態と記録の置き場所")
    sub = ap.add_subparsers(dest="cmd")
    for name, help_text in (("patrol", "巡回する"),
                            ("report", "巡回して報告書を残す"),
                            ("list", "巡回先の一覧"),
                            ("status", "前回の巡回の要約")):
        sp = sub.add_parser(name, help=help_text)
        sp.add_argument("--json", action="store_true",
                        default=argparse.SUPPRESS,
                        help="機械可読なJSONで返す")
    args = ap.parse_args(argv)
    cmd = args.cmd or "patrol"

    config = load_json(args.targets)
    if config is None:
        msg = {"ok": False, "error": {"code": "targets_unreadable",
                                      "message": "対象リストが読めません: %s" % args.targets,
                                      "next": "targets.json を確認してください"}}
        print(json.dumps(msg, ensure_ascii=False) if args.json else msg["error"]["message"])
        return 2

    if cmd == "list":
        names = [p.get("name", p.get("id")) for p in config.get("pages", [])]
        out = {"pages": names,
               "schedule": bool(config.get("schedule")),
               "gates": bool(config.get("gates")),
               "zenodo": bool(config.get("zenodo")),
               "github": bool(config.get("github"))}
        if args.json:
            print(json.dumps({"ok": True, "result": out}, ensure_ascii=False))
        else:
            print("ページ: " + "／".join(names))
            print("予定・ゲート・Zenodo・GitHub: %s"
                  % "／".join(k for k in ("schedule", "gates", "zenodo", "github") if out[k]))
        return 0

    if cmd == "status":
        state = load_json(os.path.join(args.state_dir, "state.json"), default={}) or {}
        last = state.get("last_patrol")
        if not last:
            print("まだ巡回していません")
            return 0
        if args.json:
            print(json.dumps({"ok": True, "result": last}, ensure_ascii=False))
        else:
            print(format_summary(last))
        return 0

    result = run_patrol(config, state_dir=args.state_dir)
    report_path = None
    if cmd == "report":
        report_path = make_report(result, args.state_dir)
    if args.json:
        out = {"ok": not result["anomalies"], "result": result}
        if report_path:
            out["report"] = report_path
        print(json.dumps(out, ensure_ascii=False))
    else:
        print(format_summary(result))
        if report_path:
            print("報告書: %s" % report_path)
    return 1 if result["anomalies"] else 0


if __name__ == "__main__":
    sys.exit(main())
