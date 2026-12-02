#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""maint.py — 「整備係」（メンテナンスアプリ第1版）

AISの仕組みの内側を点検し、報告書を出す係。
ソフトウェアパソコン（ai-pc）の部品の状態、台帳と実物のずれ、
cronジョブの有効・無効と指示文の古さ、見張り係（セキュリティ）の
総合判定、ソフトウェアLAN（ai-lan）のノードの状態、版の管理を、
1つの報告書にまとめる。

第1版の方針：点検と報告まで。自動で直すことはしない。
直すのは、報告書を見た上での指示を受けてから。

使い方：
  python3 maint.py [--skip-security] [--skip-lan]

終了コード：異常があれば 1、注意のみ・全て正常なら 0。

仕組みの注記：
- cronの実際の状態は、このプログラム単体では読めない。
  エージェントが cron.list の結果を書き出した cron-snapshot.json を読む。
  スナップショットの古さ自体も点検項目に入っている。
- 見張り係の点検（期限・公開ページ）は security_check.py に任せ、
  ここでは総合判定だけを取り込む。
- ソフトウェアLANの確認（ノードの到達状態）は lan.py に任せ、
  ここでは件数と内訳だけを取り込む。台帳も判定も lan.py 側が正本。
"""

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone, timedelta

# アンドロイド対応：標準出力の文字コードが UTF-8 でない環境でも、
# 日本語の表示で落ちないようにする（UTF-8 の環境では何もしない）。
for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

OK = "正常"
WARN = "注意"
NG = "異常"

HERE = os.path.dirname(os.path.abspath(__file__))
WORKSPACE = os.path.dirname(HERE)
JST = timezone(timedelta(hours=9))

SNAPSHOT_MAX_AGE_DAYS = 2  # これより古いスナップショットは「注意」


def load_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def worst(statuses):
    if NG in statuses:
        return NG
    if WARN in statuses:
        return WARN
    return OK


# ---------- (1) 部品の状態：ai-pc の起動係を呼び出す ----------

def check_components():
    lines = []
    start_py = os.path.join(WORKSPACE, "ai-pc", "start.py")
    if not os.path.exists(start_py):
        return NG, [f"[{NG}] 起動係（ai-pc/start.py）が見当たりません"]
    try:
        proc = subprocess.run(
            [sys.executable, start_py],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
        out = proc.stdout or ""
    except Exception as e:
        return NG, [f"[{NG}] 起動係を実行できませんでした（{type(e).__name__}: {e}）"]
    m = re.search(r"合計：(\d+)部中、(\d+)部", out)
    if m:
        total, ok = int(m.group(1)), int(m.group(2))
    else:
        total, ok = 0, 0
    if proc.returncode == 0:
        lines.append(f"[{OK}] 部品は {total}部中 {ok}部、全部揃っています")
        return OK, lines
    missing_line = ""
    for ln in out.splitlines():
        if ln.startswith("見当たらない部："):
            missing_line = ln
    lines.append(f"[{NG}] 部品が欠けています（{total}部中 {ok}部）")
    if missing_line:
        lines.append(f"      {missing_line}")
    return NG, lines


# ---------- (2) 台帳と実物のずれ／(6) 版の管理 ----------

def check_drift_and_versions():
    manifest = load_json(os.path.join(WORKSPACE, "ai-pc", "manifest.json"))
    drift_lines, version_lines = [], []
    drift_statuses = []
    if manifest is None:
        return NG, [f"[{NG}] 台帳（ai-pc/manifest.json）が読めません"], []
    comps = manifest.get("components", [])
    version_lines.append(f"台帳の版：{manifest.get('version', '?')}（作成：{manifest.get('created', '?')}）")
    for comp in comps:
        name = comp.get("name", comp.get("id", ""))
        version = comp.get("version", "")
        mark = "（曖昧な版表記）" if version == "現行" else ""
        version_lines.append(f"  - {name}：{version}{mark}")
        members = comp.get("members")
        if not members:
            continue
        path = os.path.join(WORKSPACE, comp.get("path", ""))
        if not os.path.isdir(path):
            drift_lines.append(f"[{WARN}] {name}：置き場所のフォルダがありません（{comp.get('path','')}）")
            drift_statuses.append(WARN)
            continue
        actual = sorted(e for e in os.listdir(path) if not e.startswith("."))
        only_in_manifest = sorted(set(members) - set(actual))
        only_in_actual = sorted(set(actual) - set(members))
        if not only_in_manifest and not only_in_actual:
            drift_lines.append(f"[{OK}] {name}：台帳と実物が一致（{len(members)}件）")
            drift_statuses.append(OK)
        else:
            drift_lines.append(f"[{WARN}] {name}：台帳と実物にずれがあります")
            if only_in_manifest:
                drift_lines.append(f"      台帳にあるが実物が無い：{'、'.join(only_in_manifest)}")
            if only_in_actual:
                drift_lines.append(f"      実物にあるが台帳に無い：{'、'.join(only_in_actual)}")
            drift_statuses.append(WARN)
    if not drift_lines:
        drift_lines.append("（顔ぶれが記録された部はありませんでした）")
    return worst(drift_statuses) if drift_statuses else OK, drift_lines, version_lines


# ---------- (3)(4) cronジョブの有効・無効と指示文の古さ ----------

def check_crons(now):
    lines, statuses = [], []
    registry = load_json(os.path.join(HERE, "registry.json"), {"jobs": []})
    reg_jobs = {j["id"]: j for j in registry.get("jobs", [])}
    snap_path = os.path.join(HERE, "cron-snapshot.json")
    snap = load_json(snap_path)
    if snap is None:
        lines.append(f"[{WARN}] cronスナップショットが未取得です（cron-snapshot.json がありません）。ジョブの状態は未確認")
        return WARN, lines
    gen_raw = snap.get("generated_at", "")
    try:
        gen_at = datetime.fromisoformat(gen_raw)
        age_days = (now - gen_at).days
        if age_days >= SNAPSHOT_MAX_AGE_DAYS:
            lines.append(f"[{WARN}] cronスナップショットが古いです（{gen_raw}、{age_days}日経過）。取り直しが必要")
            statuses.append(WARN)
        else:
            lines.append(f"スナップショット：{gen_raw}（新しさは問題なし）")
    except ValueError:
        lines.append(f"[{WARN}] cronスナップショットの日時が読めません（{gen_raw}）")
        statuses.append(WARN)
    snap_jobs = {j["id"]: j for j in snap.get("jobs", [])}
    for jid, reg in reg_jobs.items():
        title = reg.get("title", jid)
        exp = reg.get("expected_enabled")
        sj = snap_jobs.get(jid)
        if sj is None:
            lines.append(f"[{WARN}] {title}（{jid}）：スナップショットにありません（実在未確認）")
            statuses.append(WARN)
            continue
        actual_enabled = sj.get("enabled")
        if actual_enabled == exp:
            state_s = "有効" if exp else "無効（意図どおり）"
            lines.append(f"[{OK}] {title}：{state_s}")
            statuses.append(OK)
        else:
            lines.append(f"[{NG}] {title}：あるべき姿と違います（期待：{'有効' if exp else '無効'}／実際：{'有効' if actual_enabled else '無効'}）")
            statuses.append(NG)
        if reg.get("known_issue"):
            lines.append(f"[{WARN}] {title}：指示文の古さ（既知の問題）… {reg['known_issue']}")
            statuses.append(WARN)
        definition = reg.get("definition")
        if definition and os.path.exists(definition):
            mtime = datetime.fromtimestamp(os.path.getmtime(definition), JST)
            lines.append(f"      指示文の最終更新：{mtime.strftime('%Y-%m-%d')}")
    for jid in sorted(set(snap_jobs) - set(reg_jobs)):
        lines.append(f"[{WARN}] 台帳に無いジョブがあります：{jid}（registry.json への登録を検討）")
        statuses.append(WARN)
    return worst(statuses) if statuses else OK, lines


# ---------- (5) 見張り係の総合判定を取り込む ----------

def check_security(skip=False):
    if skip:
        return OK, ["（--skip-security のため省略）"]
    script = os.path.join(WORKSPACE, "security-tool", "security_check.py")
    if not os.path.exists(script):
        return WARN, [f"[{WARN}] 見張り係（security-tool/security_check.py）が見当たらず、判定を取り込めませんでした"]
    try:
        proc = subprocess.run(
            [sys.executable, script],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180,
        )
        out = proc.stdout or ""
    except Exception as e:
        return WARN, [f"[{WARN}] 見張り係を実行できませんでした（{type(e).__name__}: {e}）。判定は未取得"]
    for ln in out.splitlines():
        if ln.startswith("総合判定："):
            m = re.match(r"総合判定：(正常|注意|異常)", ln)
            status = m.group(1) if m else WARN
            return status, [f"見張り係の{ln.strip()}"]
    return WARN, [f"[{WARN}] 見張り係の総合判定が読み取れませんでした"]

# ---------- (7) ソフトウェアLANの状態：ai-lan の確認係を呼び出す ----------

# lan.py の表示のうち、設計どおりの姿として扱う状態。
# 「確認の範囲外」（端末・将来の機械・認証が要る置き場）と「登録があります」
# （到達までは確認しない前提）は、異常にも注意にもしない。
LAN_OK_STATUSES = ("確認できました", "登録があります", "確認の範囲外")


def check_lan(skip=False):
    if skip:
        return OK, ["（--skip-lan のため省略）"]
    script = os.path.join(WORKSPACE, "ai-lan", "lan.py")
    if not os.path.exists(script):
        return WARN, [f"[{WARN}] ソフトウェアLANの確認係（ai-lan/lan.py）が見当たらず、状態を取り込めませんでした"]
    try:
        proc = subprocess.run(
            [sys.executable, script],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
        )
        out = proc.stdout or ""
    except Exception as e:
        return WARN, [f"[{WARN}] ソフトウェアLANの確認係を実行できませんでした（{type(e).__name__}: {e}）。状態は未取得"]
    m = re.search(
        r"合計：(\d+) 件中、確認できました (\d+) 件／登録があります (\d+) 件／確認の範囲外 (\d+) 件／その他 (\d+) 件",
        out,
    )
    if proc.returncode != 0 or not m:
        return WARN, [f"[{WARN}] ソフトウェアLANの確認結果が読み取れませんでした"]
    total, n_confirmed, n_registered, n_out, n_other = (int(g) for g in m.groups())
    # ノードごとの内訳は、lan.py の表示行をそのまま拾う（判定は lan.py 側が正本。
    # ここで数え直したり、状態を持ち直したりはしない）
    groups = {}
    order = []
    current = None
    for ln in out.splitlines():
        nm = re.match(r"^\[([^\]]+)\] (.+)（[^（）]+）$", ln)
        if nm:
            current = nm.group(1)
            if current not in groups:
                groups[current] = []
                order.append(current)
            groups[current].append([nm.group(2), ""])
            continue
        if current is not None and ln.startswith("        ") and not ln.strip().startswith("役割："):
            groups[current][-1][1] = ln.strip()
    lines = [f"ノード {total} 件中、確認できました {n_confirmed} 件／登録があります {n_registered} 件／確認の範囲外 {n_out} 件／その他 {n_other} 件（確認係 lan.py の結果）"]
    for st in LAN_OK_STATUSES:
        names = [name for name, _detail in groups.get(st, [])]
        if names:
            lines.append(f"[{OK}] {st}：{'、'.join(names)}")
    other_lines = []
    for st in order:
        if st in LAN_OK_STATUSES:
            continue
        for name, detail in groups[st]:
            other_lines.append(f"[{WARN}] {name}：{st}" + (f"（{detail}）" if detail else ""))
    lines.extend(other_lines)
    if n_other > 0 or other_lines:
        lines.append("「その他」は、確認できるはずの相手に届いていない・置き場所が無い印です。範囲外（端末・将来の機械）は設計どおりで、ここには入りません")
        return WARN, lines
    return OK, lines


def main():
    ap = argparse.ArgumentParser(description="AIS 整備係（メンテナンスアプリ第1版）")
    ap.add_argument("--skip-security", action="store_true", help="見張り係の呼び出しを省略する")
    ap.add_argument("--skip-lan", action="store_true", help="ソフトウェアLANの確認係の呼び出しを省略する")
    args = ap.parse_args()

    now = datetime.now(JST)
    sections = []  # (見出し, 状態, 行リスト)
    s, lines = check_components()
    sections.append(("部品の状態（ソフトウェアパソコン）", s, lines))
    s, lines, version_lines = check_drift_and_versions()
    sections.append(("台帳と実物のずれ", s, lines))
    s, lines = check_crons(now)
    sections.append(("cronジョブ（有効・無効／指示文の古さ）", s, lines))
    s, lines = check_security(skip=args.skip_security)
    sections.append(("見張り係の総合判定", s, lines))
    s, lines = check_lan(skip=args.skip_lan)
    sections.append(("ソフトウェアLANの状態", s, lines))
    sections.append(("版の管理", OK, version_lines))

    overall = worst([s for title, s, _lines in sections if title != "版の管理"])
    n_ok = sum(1 for _, s, _ in sections if s == OK)
    n_warn = sum(1 for _, s, _ in sections if s == WARN)
    n_ng = sum(1 for _, s, _ in sections if s == NG)

    report = []
    report.append(f"# AIS 整備係 報告書（{now.strftime('%Y-%m-%d %H:%M')} JST）")
    report.append("")
    report.append(f"総合判定：{overall}（節ごと：正常 {n_ok}／注意 {n_warn}／異常 {n_ng}）")
    report.append("※この係は点検と報告までです。直す作業は、指示を受けてから別に行います。")
    for title, status, lines in sections:
        report.append("")
        report.append(f"## {title} ― {status}")
        report.extend(lines)
    report.append("")
    text = "\n".join(report)

    print(text)
    reports_dir = os.path.join(HERE, "reports")
    os.makedirs(reports_dir, exist_ok=True)
    fname = f"report-{now.strftime('%Y-%m-%d-%H%M%S')}.md"
    with open(os.path.join(reports_dir, fname), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    with open(os.path.join(reports_dir, "latest-report.md"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    print(f"報告書を保存しました：reports/{fname}（latest-report.md にも写し）")
    return 1 if overall == NG else 0


if __name__ == "__main__":
    sys.exit(main())
