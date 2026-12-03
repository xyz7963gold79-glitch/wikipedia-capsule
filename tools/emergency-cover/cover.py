#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""保険システム（emergency-cover）

軍師（Muse）が応答できなくなる場合全般（トークン不足・システムの不調・
接続の断・長期の停止など、原因を問わない）に備える仕組み。

コマンド:
  read    subscription-status の実数を読み、残量台帳へ記録して判定を出す
  log     設定画面などで見た実数を手で記録する（--event で無応答などの記録も可）
  status  台帳の最新記録と現在の判定を出す
  pack    申し送りパッケージを生成する（止まる前にワンコマンド）

実数の決め: 残量は subscription-status か設定画面の % 表示だけを正とする。
台帳の過去の値や推測を、実数として扱うことはしない。
"""

import argparse
import datetime
import json
import os
import re
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
LEDGER = os.path.join(BASE, "readings.jsonl")
TEMPLATES = os.path.join(BASE, "templates")
PACKAGES = os.path.join(BASE, "packages")
WORKSPACE = os.path.dirname(BASE)

JST = datetime.timezone(datetime.timedelta(hours=9))

# 発動の目安（残量 %）
THRESHOLD_WARN = 20   # これ以下で「注意」: 重作業を控え、パッケージの準備
THRESHOLD_FIRE = 10   # これ以下で「非常時モード発動の合図」: pack を実行


def now_jst():
    return datetime.datetime.now(JST)


def judge(remaining):
    """残量 % から判定を返す。None のときは判定不能。"""
    if remaining is None:
        return "判定不能（実数の記録なし）"
    if remaining <= THRESHOLD_FIRE:
        return "非常時モード発動の合図（残量 %d%%）" % remaining
    if remaining <= THRESHOLD_WARN:
        return "注意（残量 %d%%）: 重作業を控え、申し送りパッケージの準備を始める" % remaining
    return "通常（残量 %d%%）" % remaining


def append_ledger(entry):
    entry = dict(entry)
    entry["recorded_at"] = now_jst().isoformat(timespec="seconds")
    with open(LEDGER, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def read_ledger():
    rows = []
    if os.path.exists(LEDGER):
        with open(LEDGER, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        rows.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
    return rows


def latest_reading():
    for row in reversed(read_ledger()):
        if row.get("remaining_percent") is not None:
            return row
    return None


def cmd_read(args):
    try:
        out = subprocess.run(
            ["subscription-status", "status"],
            capture_output=True, text=True, timeout=60,
        ).stdout
    except Exception as e:
        print("subscription-status を実行できませんでした: %s" % e)
        print("設定画面で見た実数を log コマンドで記録してください。")
        return 1
    m = re.search(r"Usage:\s*(\d+)%\s*of weekly limit", out)
    r = re.search(r"resets\s+(.+)", out)
    if not m:
        print("出力を読み取れませんでした。原文:")
        print(out)
        return 1
    used = int(m.group(1))
    remaining = 100 - used
    entry = append_ledger({
        "kind": "reading",
        "remaining_percent": remaining,
        "used_percent": used,
        "reset_text": r.group(1).strip() if r else "",
        "source": "subscription-status",
        "note": args.note or "",
    })
    print("記録しました: 残量 %d%%（使用 %d%%）／リセット: %s／出典: subscription-status"
          % (remaining, used, entry["reset_text"]))
    print("判定: %s" % judge(remaining))
    return 0


def cmd_log(args):
    entry = append_ledger({
        "kind": "event" if args.event else "reading",
        "remaining_percent": args.remaining,
        "used_percent": (100 - args.remaining) if args.remaining is not None else None,
        "reset_text": args.reset or "",
        "source": args.source or ("手記録" if not args.event else "検知・申告"),
        "event": args.event or "",
        "note": args.note or "",
    })
    if args.event:
        print("事象を記録しました: %s" % args.event)
    else:
        print("記録しました: 残量 %s／出典: %s"
              % (("%d%%" % args.remaining) if args.remaining is not None else "なし",
                 entry["source"]))
        print("判定: %s" % judge(args.remaining))
    return 0


def cmd_status(args):
    rows = read_ledger()
    if not rows:
        print("台帳に記録はまだありません。")
        return 0
    latest = latest_reading()
    if latest:
        print("最新の実数: 残量 %d%%（%s 時点／出典: %s／リセット: %s）"
              % (latest["remaining_percent"], latest["recorded_at"],
                 latest["source"], latest.get("reset_text", "")))
        print("判定: %s" % judge(latest["remaining_percent"]))
    else:
        print("残量の実数の記録はまだありません。")
    events = [r for r in rows if r.get("kind") == "event"]
    if events:
        print("直近の事象:")
        for e in events[-5:]:
            print("  - %s: %s" % (e["recorded_at"], e.get("event", "")))
    return 0


def run_capture(cmd, cwd=None, timeout=60):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=timeout, cwd=cwd)
        return (p.stdout or "") + (p.stderr or "")
    except Exception as e:
        return ""


def condense_sales(text):
    """sales.py の長い出力を、状態一覧用に圧縮する。"""
    keep_prefixes = ("台帳:", "営業台帳:", "チャネル別", "段階別")
    out = []
    for line in text.splitlines():
        s = line.rstrip()
        if s.startswith(keep_prefixes):
            out.append(s)
        elif s.startswith("■"):
            out.append(s)
        elif s.startswith("  段階:"):
            out.append(s)
        elif s.startswith("  状態:"):
            out.append(s[:220])
    return "\n".join(out) if out else "（取得できませんでした。復帰後に手動で確認すること）"


def build_state_doc(return_plan):
    latest = latest_reading()
    if latest:
        remaining_line = ("残量 %d%%（%s 時点の実数／出典: %s／リセット: %s）"
                          % (latest["remaining_percent"], latest["recorded_at"],
                             latest["source"], latest.get("reset_text", "")))
    else:
        remaining_line = "実数の記録なし（復帰後に subscription-status で確認すること）"
    sales = condense_sales(run_capture(
        [sys.executable, os.path.join(WORKSPACE, "sales-hq", "sales.py")],
        timeout=60))
    approval = run_capture(
        [sys.executable, os.path.join(WORKSPACE, "approval-tool", "approval.py"), "morning"],
        timeout=60).strip()
    if not approval:
        approval = "（取得できませんでした。復帰後に手動で確認すること）"
    today = now_jst().strftime("%Y-%m-%d %H:%M")
    return """# 進行中の仕事と状態の一覧

生成: %s（保険システム cover.py pack）
軍師の復帰の見込み: %s

## 残量の実数

%s

## 営業の状態（営業本部台帳より）

%s

## 承認待ちと委任（承認係より）

%s

## その他（止まる前に手で追記する欄）

- 進行中の大きな作業と、その置き場所:
- 途中まで進んでいて、再開の手順が要る物:
- 期限が近くて見張りが要る物:
""" % (today, return_plan, remaining_line, sales, approval)


def fill_template(name, values):
    path = os.path.join(TEMPLATES, name)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    for k, v in values.items():
        text = text.replace("__%s__" % k, v)
    return text


def cmd_pack(args):
    stamp = now_jst().strftime("%Y-%m-%d-%H%M")
    pkg = os.path.join(PACKAGES, stamp)
    os.makedirs(pkg, exist_ok=True)
    date_s = now_jst().strftime("%Y年%m月%d日")
    values = {
        "DATE": date_s,
        "RETURN_PLAN": args.return_plan,
        "NOTE": args.note or "なし",
    }
    files = {}
    files["01-仕事の状態.md"] = build_state_doc(args.return_plan)
    files["02-運転指示書.md"] = fill_template("運転指示書.md", values)
    for person in ("ミカエラ", "アリア"):
        v = dict(values)
        v["PERSON"] = person
        files["03-申し送り-%s.md" % person] = fill_template("申し送り-相談先.md", v)
    files["04-復帰確認リスト.md"] = fill_template("復帰確認リスト.md", values)
    for name, text in files.items():
        with open(os.path.join(pkg, name), "w", encoding="utf-8") as f:
            f.write(text)
    append_ledger({
        "kind": "event",
        "remaining_percent": None,
        "event": "申し送りパッケージを生成: %s" % pkg,
        "source": "cover.py pack",
        "note": args.note or "",
    })
    print("パッケージを生成しました: %s" % pkg)
    for name in files:
        print("  - %s" % name)
    print("次にやる事: 03-申し送り は、代表のスマホへドライブ便で届ける（下請けが行ってよい）。")
    return 0


def main():
    ap = argparse.ArgumentParser(description="保険システム（軍師が止まる場合全般の備え）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("read", help="subscription-status の実数を記録する")
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_read)

    p = sub.add_parser("log", help="実数や事象を手で記録する")
    p.add_argument("--remaining", type=int, default=None, help="残量 %（実数のみ）")
    p.add_argument("--reset", default="", help="リセット日時の原文")
    p.add_argument("--source", default="", help="出典（設定画面 など）")
    p.add_argument("--event", default="", help="無応答の検知など、事象の記録")
    p.add_argument("--note", default="")
    p.set_defaults(func=cmd_log)

    p = sub.add_parser("status", help="最新の実数と判定を出す")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("pack", help="申し送りパッケージを生成する")
    p.add_argument("--return", dest="return_plan", default="未定",
                   help="復帰の見込み（例: 明日の朝／未定）")
    p.add_argument("--note", default="", help="申し送りに添える一言")
    p.set_defaults(func=cmd_pack)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
