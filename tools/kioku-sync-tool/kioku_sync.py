#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
記憶同期ブローカー（kioku-sync）v0.1.0

記憶係（kioku-tool）の棚卸し（export）を、複数のセッション・端末・
相手先の間で同期する仲介の道具です。

記憶係は相手・対象ごとの継続記憶を1つの置き場に持ちますが、端末が
分かれたり、セッションごとに別の置き場で覚えたりすると、棚卸し
ファイルが複数に分かれます。本品は、その複数の棚卸しを読み比べ、

1. 同じ記憶（本文のハッシュ＋題＝相手・対象／種別が一致）は1つに
   まとめる。
2. 同じ置き場・同じIDの記憶なのに内容（ハッシュ）が食い違う物は、
   上書きせず、両方を残して「食い違い」として申告する
   （記録つなぎ係の考え方に合わせる）。
3. 消された記憶（墓碑）は同期で復活させない。どこかの棚卸しに
   墓碑がある記憶は、他の棚卸しに生きて残っていても、統合結果
   には入れず、墓碑の方を残す。
4. 同期の結果は、新しい棚卸しファイル（記憶係 export と同じ
   vault 形式）として書き出す。記憶係・記録つなぎ係が再び
   読み込める形にする。
5. 同期の履歴（いつ・どれと・何件まとまり・何件食い違ったか）を
   履歴ファイルに記録する。

個人情報ガード（記憶係・記録つなぎ係と同じ線引き）:
- guarded な記憶（抜粋が空でハッシュだけの物）は、申告や履歴に
  抜粋を出さず、件数と題の範囲だけを示す。
- 統合で重なった記憶のどれかが guarded なら、統合結果も
  guarded（抜粋なし）にする。

AIその物の知能は入っていません。入っているのは「同じ記憶を1つに
まとめる」「食い違いを上書きせず申告する」「消した記憶を復活
させない」という仲介の手順です。食い違う記憶のどちらが正しいかの
判断は、外のモデルや人が担います。

使い方:
  python3 kioku_sync.py sync --inputs a.json b.json --out merged.json [--label メモ] [--dry-run] [--json]
  python3 kioku_sync.py history [--limit 10]

入力は記憶係の export（vault JSON）です。各ファイルの最後の
スナップショット（records を持つ物）を、その置き場の棚卸しとして
読みます。
"""

import argparse
import json
import os
import sys
from datetime import datetime

for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
VERSION = "0.1.0"
TOOL_NAME = "記憶同期ブローカー"

FORGOTTEN_SUFFIX = ":forgotten"


def now_text():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def load_config(path=None):
    path = path or os.path.join(HERE, "config.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return {"history": "sync-history.json"}


def history_path(config, override=None):
    if override:
        return override if os.path.isabs(override) else os.path.join(HERE, override)
    rel = config.get("history", "sync-history.json")
    return rel if os.path.isabs(rel) else os.path.join(HERE, rel)


# ------------------------------------------------------------------
# 棚卸し（vault）の読み込み
# ------------------------------------------------------------------

def load_inventory(path):
    """記憶係 export の vault を読み、最後のスナップショットを返す。

    戻り値は (snapshot, records)。形式が違う場合は ValueError。
    """
    if not os.path.exists(path):
        raise FileNotFoundError(f"棚卸しファイルがありません: {path}")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or not isinstance(data.get("snapshots"), list):
        raise ValueError(f"棚卸し（vault）の形式が違います: {path}")
    chosen = None
    for snap in data["snapshots"]:
        if isinstance(snap, dict) and isinstance(snap.get("records"), list):
            chosen = snap
    if chosen is None:
        raise ValueError(f"records を持つスナップショットがありません: {path}")
    return chosen, chosen["records"]


def is_tombstone(record):
    return (record.get("locator") or "").endswith(FORGOTTEN_SUFFIX)


def base_key(record):
    """墓碑と元の記憶を結ぶための、接尾辞を除いた key。"""
    key = record.get("key") or ""
    if key.endswith(FORGOTTEN_SUFFIX):
        key = key[: -len(FORGOTTEN_SUFFIX)]
    return key


def short_hash(h):
    return (h or "")[:12]


# ------------------------------------------------------------------
# 同期の本体
# ------------------------------------------------------------------

def sync_inventories(inputs):
    """複数の棚卸しを同期する。

    inputs は [{"name": 表示名, "snapshot": snap, "records": [...]}]。
    戻り値は (merged_records, report)。
    report には件数の内訳と、食い違い・墓碑で除外した記憶の明細
    （抜粋は guarded でない物だけ、短く）が入る。
    """
    report = {
        "synced_at": now_text(),
        "inputs": [],
        "input_records": 0,
        "live_in": 0,
        "tombstones_in": 0,
        "merged_duplicates": 0,
        "conflicts": [],
        "conflict_records_kept": 0,
        "suppressed_by_tombstone": [],
        "output_records": 0,
        "output_live": 0,
        "output_tombstones": 0,
        "guarded_output": 0,
    }

    # --- 墓碑の収集（全入力を通して先に確定させる） ---
    tomb_by_base = {}
    tomb_hashes = set()
    for idx, inv in enumerate(inputs):
        snap = inv["snapshot"]
        report["inputs"].append({
            "name": inv["name"],
            "label": snap.get("label", ""),
            "taken_at": snap.get("taken_at", ""),
            "records": len(inv["records"]),
        })
        report["input_records"] += len(inv["records"])
        for rec in inv["records"]:
            if is_tombstone(rec):
                report["tombstones_in"] += 1
                bk = base_key(rec)
                if bk not in tomb_by_base:
                    tomb_by_base[bk] = dict(rec)
                if rec.get("sha256"):
                    tomb_hashes.add(rec["sha256"])
            else:
                report["live_in"] += 1

    # --- 生きている記憶の収集（出現順を保つ） ---
    live = []  # (input_idx, record)
    for idx, inv in enumerate(inputs):
        for rec in inv["records"]:
            if not is_tombstone(rec):
                live.append((idx, rec))

    # --- 墓碑による抑制（消した記憶は復活させない） ---
    survivors = []
    for idx, rec in live:
        bk = base_key(rec)
        if bk in tomb_by_base or (rec.get("sha256") and rec["sha256"] in tomb_hashes):
            report["suppressed_by_tombstone"].append({
                "key": rec.get("key", ""),
                "title": rec.get("title", ""),
                "sha256": rec.get("sha256", ""),
                "guarded": bool(rec.get("guarded")),
                "from": inputs[idx]["name"],
            })
            continue
        survivors.append((idx, rec))

    # --- 段階1：同じ記憶（ハッシュ＋題）を1つにまとめる ---
    content_groups = {}  # content_id -> {"record": rep, "origins": [...]}
    order = []
    for idx, rec in survivors:
        sha = rec.get("sha256") or ""
        if sha:
            cid = ("hash", sha, rec.get("title", ""))
        else:
            cid = ("key", rec.get("key", ""), "")
        if cid not in content_groups:
            content_groups[cid] = {"record": dict(rec), "origins": []}
            order.append(cid)
        else:
            report["merged_duplicates"] += 1
        content_groups[cid]["origins"].append({
            "from": inputs[idx]["name"], "key": rec.get("key", "")})
        # guarded が1つでもあれば統合結果も guarded にする
        rep = content_groups[cid]["record"]
        if rec.get("guarded") and not rep.get("guarded"):
            rep["guarded"] = True
            rep["excerpt"] = ""
            rep["title"] = ""

    representatives = [content_groups[cid] for cid in order]

    # --- 段階2：同じ置き場・同じIDで内容が食い違う物を申告する ---
    by_key = {}
    for g in representatives:
        by_key.setdefault(g["record"].get("key", ""), []).append(g)
    merged_records = []
    used_keys = set()
    for g in representatives:
        rec = g["record"]
        key = rec.get("key", "")
        slot = by_key.get(key, [])
        if len(slot) > 1 and g is not slot[0]:
            # 食い違い：上書きせず両方残す。key に印を付けて区別する
            n = slot.index(g) + 1
            rec = dict(rec)
            rec["key"] = f"{key}#conflict-{n}"
        if len(slot) > 1 and g is slot[0]:
            pass
        merged_records.append(rec)
        used_keys.add(rec.get("key", ""))
    for key, slot in by_key.items():
        if len(slot) > 1:
            report["conflicts"].append({
                "key": key,
                "variants": [{
                    "sha256": g["record"].get("sha256", ""),
                    "title": g["record"].get("title", ""),
                    "guarded": bool(g["record"].get("guarded")),
                    "excerpt": "" if g["record"].get("guarded")
                               else (g["record"].get("excerpt", "") or "")[:80],
                    "origins": g["origins"],
                } for g in slot],
            })
            report["conflict_records_kept"] += len(slot)

    # --- 墓碑を統合結果に残す ---
    out_records = list(merged_records)
    for bk, tomb in tomb_by_base.items():
        out_records.append(tomb)

    report["output_live"] = len(merged_records)
    report["output_tombstones"] = len(tomb_by_base)
    report["output_records"] = len(out_records)
    report["guarded_output"] = sum(
        1 for r in merged_records if r.get("guarded"))
    return out_records, report


def build_merged_vault(records, report, inputs, label=""):
    """同期結果を、記憶係 export と同じ vault 形式に組む。"""
    excluded = report["guarded_output"] + report["output_tombstones"]
    snapshot = {
        "tool": TOOL_NAME,
        "version": VERSION,
        "format": "記録つなぎ係スナップショット互換（記憶同期ブローカー sync）",
        "label": label,
        "taken_at": report["synced_at"],
        "record_count": len(records),
        "excluded_count": excluded,
        "searched_sources": [inv["name"] for inv in inputs],
        "errors": [],
        "records": records,
        "sync_report": {
            "inputs": report["inputs"],
            "input_records": report["input_records"],
            "merged_duplicates": report["merged_duplicates"],
            "conflicts": len(report["conflicts"]),
            "suppressed_by_tombstone": len(report["suppressed_by_tombstone"]),
        },
    }
    return {"snapshots": [snapshot]}


# ------------------------------------------------------------------
# 履歴
# ------------------------------------------------------------------

def load_history(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("entries"), list):
            return data
    return {"tool": TOOL_NAME, "version": VERSION, "entries": []}


def append_history(path, report, out_name):
    hist = load_history(path)
    hist["entries"].append({
        "synced_at": report["synced_at"],
        "inputs": [i["name"] for i in report["inputs"]],
        "input_records": report["input_records"],
        "merged_duplicates": report["merged_duplicates"],
        "conflicts": len(report["conflicts"]),
        "conflict_records_kept": report["conflict_records_kept"],
        "suppressed_by_tombstone": len(report["suppressed_by_tombstone"]),
        "output": out_name,
        "output_records": report["output_records"],
    })
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(hist, f, ensure_ascii=False, indent=2)
    return hist


# ------------------------------------------------------------------
# 申告の表示
# ------------------------------------------------------------------

def render_report(report, out_name=None, dry_run=False):
    lines = []
    lines.append(f"同期の申告（{report['synced_at']}）")
    names = "、".join(i["name"] for i in report["inputs"])
    lines.append(f"入力：{names}（棚卸し {len(report['inputs'])} 件／"
                 f"レコード {report['input_records']} 件）")
    lines.append(f"同じ記憶を1つにまとめた：{report['merged_duplicates']} 件")
    lines.append(f"食い違い：{len(report['conflicts'])} 組"
                 f"（{report['conflict_records_kept']} 件を両方とも残しました）")
    for c in report["conflicts"]:
        lines.append(f"  - 置き場・ID：{c['key']}")
        for v in c["variants"]:
            if v["guarded"]:
                lines.append(f"    ・ハッシュ {short_hash(v['sha256'])}…"
                             "（個人情報らしい記憶のため抜粋は出しません）")
            else:
                lines.append(f"    ・ハッシュ {short_hash(v['sha256'])}…"
                             f"／{v['title']}／抜粋：{v['excerpt']}")
    lines.append(f"墓碑により復活させなかった："
                 f"{len(report['suppressed_by_tombstone'])} 件")
    for s in report["suppressed_by_tombstone"]:
        if s["guarded"]:
            lines.append(f"  - {s['key']}（個人情報らしい記憶のため"
                         "題は出しません）")
        else:
            lines.append(f"  - {s['key']}／{s['title']}")
    lines.append(f"統合結果：{report['output_records']} 件"
                 f"（記憶 {report['output_live']} 件／墓碑 "
                 f"{report['output_tombstones']} 件／抜粋を出さない記憶 "
                 f"{report['guarded_output']} 件）")
    if dry_run:
        lines.append("（試し実行のため、書き出しと履歴への記録はしていません）")
    elif out_name:
        lines.append(f"書き出し：{out_name}")
    return "\n".join(lines)


# ------------------------------------------------------------------
# CLI
# ------------------------------------------------------------------

def cmd_sync(args):
    inputs = []
    for path in args.inputs:
        snap, records = load_inventory(path)
        inputs.append({"name": os.path.basename(path),
                       "snapshot": snap, "records": records})
    records, report = sync_inventories(inputs)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(render_report(report, out_name=args.out,
                            dry_run=args.dry_run))
    if args.dry_run:
        return 0
    vault = build_merged_vault(records, report, inputs,
                               label=args.label or "")
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(vault, f, ensure_ascii=False, indent=2)
    config = load_config()
    hpath = history_path(config, args.history)
    append_history(hpath, report, os.path.basename(args.out))
    if not args.json:
        print(f"履歴に記録しました：{hpath}")
    return 0


def cmd_history(args):
    config = load_config()
    hpath = history_path(config, args.history)
    hist = load_history(hpath)
    entries = hist["entries"]
    if not entries:
        print("同期の履歴はまだありません（0件）。")
        return 0
    for e in entries[-args.limit:]:
        print(f"- {e['synced_at']}：入力 {'、'.join(e['inputs'])}"
              f"（{e['input_records']} 件）→ {e['output']}"
              f"（{e['output_records']} 件）／まとめた "
              f"{e['merged_duplicates']} 件／食い違い {e['conflicts']} 組／"
              f"墓碑で除外 {e['suppressed_by_tombstone']} 件")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="kioku_sync.py",
        description="記憶同期ブローカー ― 記憶係の棚卸しの同期仲介")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("sync", help="複数の棚卸しを同期し、統合した棚卸しを書き出す")
    p.add_argument("--inputs", nargs="+", required=True,
                   help="記憶係 export の vault JSON（2件以上）")
    p.add_argument("--out", required=True, help="統合結果の書き出し先")
    p.add_argument("--label", default="")
    p.add_argument("--history", default=None, help="同期履歴のJSON")
    p.add_argument("--dry-run", action="store_true",
                   help="申告だけを行い、書き出しと履歴への記録をしない")
    p.add_argument("--json", action="store_true", help="申告をJSONで出す")
    p.set_defaults(func=cmd_sync)

    p = sub.add_parser("history", help="同期の履歴を見る")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--history", default=None, help="同期履歴のJSON")
    p.set_defaults(func=cmd_history)

    args = parser.parse_args(argv)
    if getattr(args, "inputs", None) is not None and len(args.inputs) < 2:
        print("エラー: 同期には棚卸しが2件以上要ります", file=sys.stderr)
        return 1
    try:
        return args.func(args)
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as e:
        print(f"エラー: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
