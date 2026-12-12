#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
中央監査ビューア（kansa-tool）v0.1.0

複数の道具（記録つなぎ係・外部試用キー係・記憶係・要約係など）の
ログ・台帳・メタデータを読み込み、形式の揺れ（項目名・時刻形式・
版の違い）を吸収して、単一の時系列（タイムライン）に統合する
「読み取り専用」の監査ビューアです。

できること:
1. build ― 道具ごとの台帳・ログ（JSON / JSONL）を読み、統合した
   時系列を1つのJSONファイルに書き出す。元の台帳・ログは一切
   変更しない（読み取り専用）。
2. list ― 統合した時系列を、相手・道具・種類で絞って表示する。
   各行に出典（元のファイルと位置）が残る。
3. search ― 時系列の中をキーワードで検索する。
4. stats ― 件数の集計と、異常の兆候（照合の失敗・無効化・
   食い違いの申告・期限切れ）を種類別に出す。

形式の揺れの吸収:
- 時刻の項目名（taken_at / created_at / recorded_at / ts /
  timestamp / date など）と、時刻の書き方（ISO形式・Z・
  タイムゾーン無し・日付だけ・スラッシュ区切り）の違いを吸収し、
  並べ替えのできる形にそろえる。
- 相手の項目名（holder / subject / source_label / partner）の
  違いを吸収する。
- 対応する形式は、記録つなぎ係の保管庫（vault）と照合レポート、
  外部試用キー係の台帳と利用記録、記憶係の記憶置き場、要約係の
  チェックポイントとストリーム、それ以外のJSON / JSONL一般。

個人情報ガード:
- メールアドレス・電話番号・試用キーの平文らしい文字列を含む
  記録は、題名・詳細を表示せず「件数だけ」を示す（記録つなぎ係・
  記憶係と同じ線引き）。台帳に残っている照合用ハッシュは、
  そもそも表示項目に入れない。

AIその物の知能は入っていません。入っているのは「形式の違う
記録を、出典つきで1本の時系列にそろえる」という役割の手順です。
異常かどうか・記録の意味の判断は、外のモデルや人が担います。

使い方:
  python3 kansa.py build <台帳やログ...> [--out timeline.json]
  python3 kansa.py list [--timeline timeline.json] [--partner 相手]
                        [--tool tsunagi] [--kind key_issued]
                        [--anomaly] [--since 2026-12-01]
                        [--until 2026-12-31] [--limit 50] [--json]
  python3 kansa.py search <語...> [--timeline timeline.json]
  python3 kansa.py stats [--timeline timeline.json] [--json]

  list / search / stats は --sources <台帳やログ...> を渡すと、
  その場で統合してから処理する（ファイルに書き出さない）。
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

TOOL_NAME = "中央監査ビューア"
VERSION = "0.1.0"
JST = timezone(timedelta(hours=9))

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "config.json")

# ---------------- 個人情報ガード ----------------

GUARD_PATTERNS = [
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    re.compile(r"0\d{1,4}-\d{1,4}-\d{4}"),
    re.compile(r"0\d{9,10}"),
    re.compile(r"aistk_[A-Za-z0-9_\-]+"),
    re.compile(r"\b\d{3}-\d{4}-\d{4}\b"),
]
HIDDEN = "（個人情報らしい内容のため非表示）"


def looks_personal(text):
    if not text:
        return False
    return any(p.search(str(text)) for p in GUARD_PATTERNS)


# ---------------- 時刻の吸収 ----------------

TIME_FIELDS = ["taken_at", "checked_at", "recorded_at", "created_at",
               "revoked_at", "forgotten_at", "removed_at", "expires_at",
               "ts", "timestamp", "time", "datetime", "at", "date",
               "updated_at"]
PARTNER_FIELDS = ["holder", "subject", "partner", "source_label", "相手"]
TITLE_FIELDS = ["title", "text", "message", "summary", "label", "name",
                "id"]

_TIME_FORMATS = ["%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S",
                 "%Y-%m-%d", "%Y/%m/%d"]


def parse_time(value):
    """時刻らしい値を (aware datetime, 正規化した文字列) にする。

    解釈できなければ (None, 元の文字列) を返す。タイムゾーンの
    無い値は、この道具を実行した機械の現地時刻として扱う
    （台帳を作った機械と、見る機械が同じである前提）。
    """
    if value is None or value == "":
        return None, ""
    if isinstance(value, (int, float)):
        try:
            dt = datetime.fromtimestamp(float(value), tz=timezone.utc)
            return dt, dt.isoformat()
        except (OverflowError, OSError, ValueError):
            return None, str(value)
    s = str(value).strip()
    dt = None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        dt = None
    if dt is None:
        for f in _TIME_FORMATS:
            try:
                dt = datetime.strptime(s, f)
                break
            except ValueError:
                continue
    if dt is None:
        return None, s
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.now().astimezone().tzinfo)
    return dt, dt.isoformat()


def first_field(d, fields):
    for f in fields:
        v = d.get(f)
        if v is not None and v != "":
            return v
    return None


# ---------------- イベント（統合時系列の1行） ----------------

KIND_LABELS = {
    "snapshot": "スナップショット",
    "check": "照合の実施",
    "record_changed": "記録の変更（申告）",
    "record_missing": "記録の消失（申告）",
    "record_added": "記録の追加",
    "mirror_mismatch": "写しの食い違い（申告）",
    "key_issued": "試用キー発行",
    "key_verified": "試用キー照合",
    "key_failed": "試用キー照合の失敗",
    "key_revoked": "試用キーの無効化",
    "key_expired": "試用キーの期限切れ",
    "memory": "記憶",
    "memory_forgotten": "記憶の削除",
    "summary_checkpoint": "要約のチェックポイント",
    "summary_stream": "要約ストリーム",
    "generic": "記録",
}

MEMORY_KIND_LABELS = {
    "fact": "事実", "learning": "学び", "decision": "決定",
    "caution": "注意", "note": "メモ",
}


def make_event(tool_id, tool_name, kind, ts_value, partner, title,
               detail, source_file, source_locator, anomaly=False,
               anomaly_kind="", guarded=False, kind_label=None):
    dt, ts_norm = parse_time(ts_value)
    ev = {
        "ts": ts_norm,
        "ts_raw": "" if ts_value is None else str(ts_value),
        "_sort": dt.timestamp() if dt else None,
        "tool_id": tool_id,
        "tool": tool_name,
        "kind": kind,
        "kind_label": kind_label or KIND_LABELS.get(kind, kind),
        "partner": "" if partner is None else str(partner),
        "title": "" if title is None else str(title),
        "detail": "" if detail is None else str(detail),
        "anomaly": bool(anomaly),
        "anomaly_kind": anomaly_kind or "",
        "guarded": bool(guarded),
        "source_file": source_file,
        "source_locator": source_locator,
    }
    if (ev["guarded"] or looks_personal(ev["title"])
            or looks_personal(ev["detail"])
            or looks_personal(ev["partner"])):
        ev["guarded"] = True
        ev["title"] = HIDDEN
        ev["detail"] = HIDDEN
        if looks_personal(ev["partner"]):
            ev["partner"] = "（非表示）"
    return ev


def sort_events(events):
    return sorted(events,
                  key=lambda e: (e["_sort"] is None,
                                 e["_sort"] if e["_sort"] is not None else 0))


def public_event(ev):
    return {k: v for k, v in ev.items() if not k.startswith("_")}


# ---------------- 読み込み（形式の判定） ----------------

def load_json_file(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_jsonl_file(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out


def detect_format(data, path):
    """読み込んだデータの形式を判定する。"""
    if path.endswith(".jsonl"):
        if data and isinstance(data[0], dict) and "key_id" in data[0]:
            return "trialkey_usage"
        return "generic_jsonl"
    if isinstance(data, dict):
        if isinstance(data.get("snapshots"), list):
            return "tsunagi_vault"
        if "checked_at" in data and ("drift" in data or "mirrors" in data):
            return "tsunagi_check"
        if isinstance(data.get("keys"), dict) and data["keys"]:
            sample = next(iter(data["keys"].values()))
            if isinstance(sample, dict) and "holder" in sample:
                return "trialkey_ledger"
        if isinstance(data.get("memories"), list):
            return "kioku_memory"
        if isinstance(data.get("checkpoints"), list):
            return "summary_checkpoints"
        if isinstance(data.get("streams"), list):
            return "summary_streams"
        return "generic_json"
    if isinstance(data, list):
        return "generic_list"
    return "unknown"


# ---------------- 形式ごとの変換 ----------------

def from_tsunagi_vault(data, path):
    events = []
    for i, snap in enumerate(data.get("snapshots", [])):
        loc = f"snapshots[{i}]"
        sources = snap.get("searched_sources") or []
        errors = snap.get("errors") or []
        detail = (f"記録 {snap.get('record_count', 0)}件"
                  f"／対象: {', '.join(str(s) for s in sources)}"
                  f"／除外 {snap.get('excluded_count', 0)}件")
        if errors:
            detail += f"／エラー {len(errors)}件"
        events.append(make_event(
            "tsunagi", "記録つなぎ係", "snapshot", snap.get("taken_at"),
            "", f"スナップショット「{snap.get('label', '')}」"
            f"（版 {snap.get('version', '')}）",
            detail, path, loc,
            anomaly=bool(errors),
            anomaly_kind="failure" if errors else ""))
    return events


def from_tsunagi_check(data, path):
    events = []
    at = data.get("checked_at")
    drift = data.get("drift") or {}
    mirrors = data.get("mirrors") or []
    n_bad = (len(drift.get("changed", [])) + len(drift.get("missing", []))
             + len(drift.get("added", [])))
    events.append(make_event(
        "tsunagi", "記録つなぎ係", "check", at, "",
        "記録の照合", f"食い違いの申告 {n_bad}件"
        f"（変更 {len(drift.get('changed', []))}件"
        f"／消失 {len(drift.get('missing', []))}件"
        f"／追加 {len(drift.get('added', []))}件）",
        path, "checked_at"))
    for j, r in enumerate(drift.get("changed", [])):
        events.append(make_event(
            "tsunagi", "記録つなぎ係", "record_changed", at,
            r.get("source_label"), r.get("title"),
            f"変更の申告。場所: {r.get('path', '')} の {r.get('locator', '')}",
            path, f"drift.changed[{j}]",
            anomaly=True, anomaly_kind="mismatch"))
    for j, r in enumerate(drift.get("missing", [])):
        events.append(make_event(
            "tsunagi", "記録つなぎ係", "record_missing", at,
            r.get("source_label"), r.get("title"),
            f"消失の申告。場所: {r.get('path', '')} の {r.get('locator', '')}",
            path, f"drift.missing[{j}]",
            anomaly=True, anomaly_kind="mismatch"))
    for j, r in enumerate(drift.get("added", [])):
        events.append(make_event(
            "tsunagi", "記録つなぎ係", "record_added", at,
            r.get("source_label"), r.get("title"),
            f"追加の申告。場所: {r.get('path', '')} の {r.get('locator', '')}",
            path, f"drift.added[{j}]"))
    for j, g in enumerate(mirrors):
        status = g.get("status", "")
        if status in ("食い違い", "不足"):
            label = (g.get("label") or g.get("name") or g.get("source")
                     or "写し")
            events.append(make_event(
                "tsunagi", "記録つなぎ係", "mirror_mismatch", at,
                "", f"写し「{label}」の状態: {status}",
                f"不足 {len(g.get('missing', []))}件",
                path, f"mirrors[{j}]",
                anomaly=True, anomaly_kind="mismatch"))
    return events


def trialkey_keymap(data):
    out = {}
    for key_id, rec in (data.get("keys") or {}).items():
        if isinstance(rec, dict):
            out[rec.get("id", key_id)] = rec.get("holder", "")
    return out


def from_trialkey_ledger(data, path):
    events = []
    now = datetime.now(timezone.utc)
    for key_id, rec in (data.get("keys") or {}).items():
        if not isinstance(rec, dict):
            continue
        rid = rec.get("id", key_id)
        loc = f"keys.{rid}"
        holder = rec.get("holder", "")
        product = rec.get("product") or rec.get("profile") or ""
        events.append(make_event(
            "trialkey", "外部試用キー係", "key_issued",
            rec.get("created_at"), holder, f"試用キー発行 {rid}",
            f"対象 {product}／回数上限 {rec.get('max_calls', '')}回"
            f"／期限 {rec.get('expires_at', '')}"
            f"／利用 {rec.get('calls', 0)}回",
            path, loc))
        if rec.get("revoked_at"):
            events.append(make_event(
                "trialkey", "外部試用キー係", "key_revoked",
                rec.get("revoked_at"), holder, f"試用キーの無効化 {rid}",
                "即時無効化の記録", path, loc,
                anomaly=True, anomaly_kind="revoked"))
        exp_dt, _ = parse_time(rec.get("expires_at"))
        if rec.get("status") == "expired" or (
                rec.get("status") == "active" and exp_dt is not None
                and exp_dt < now and not rec.get("revoked_at")):
            events.append(make_event(
                "trialkey", "外部試用キー係", "key_expired",
                rec.get("expires_at"), holder,
                f"試用キーの期限切れ {rid}", "期限による自動停止",
                path, loc, anomaly=True, anomaly_kind="expired"))
    return events


def from_trialkey_usage(lines, path, keymap):
    events = []
    for i, entry in enumerate(lines):
        if not isinstance(entry, dict):
            continue
        key_id = entry.get("key_id")
        result = entry.get("result", "")
        ok = (result == "ok")
        events.append(make_event(
            "trialkey", "外部試用キー係",
            "key_verified" if ok else "key_failed",
            entry.get("ts"), keymap.get(key_id, ""),
            f"試用キー照合 {key_id or '不明'}",
            f"対象 {entry.get('endpoint') or ''}／結果 {result}",
            path, f"利用記録[{i}]",
            anomaly=not ok,
            anomaly_kind="" if ok else "failure"))
    return events


def from_kioku(data, path):
    events = []
    for i, m in enumerate(data.get("memories", [])):
        if not isinstance(m, dict):
            continue
        sub = MEMORY_KIND_LABELS.get(m.get("kind"), m.get("kind", ""))
        events.append(make_event(
            "kioku", "記憶係", "memory", m.get("recorded_at"),
            m.get("subject"), m.get("text"),
            f"出典: {m.get('source', '')}",
            path, f"memories[{i}]（{m.get('id', '')}）",
            guarded=bool(m.get("guarded")),
            kind_label=f"記憶（{sub}）" if sub else "記憶"))
    for i, t in enumerate(data.get("tombstones", [])):
        if not isinstance(t, dict):
            continue
        ts = first_field(t, TIME_FIELDS)
        events.append(make_event(
            "kioku", "記憶係", "memory_forgotten", ts,
            t.get("subject", ""), f"記憶の削除 {t.get('id', '')}",
            f"理由: {t.get('reason', '')}",
            path, f"tombstones[{i}]"))
    return events


def from_summary_checkpoints(data, path):
    events = []
    for i, c in enumerate(data.get("checkpoints", [])):
        if not isinstance(c, dict):
            continue
        decisions = c.get("decisions") or []
        events.append(make_event(
            "summary", "要約係", "summary_checkpoint", c.get("date"),
            "", c.get("title"),
            f"{c.get('purpose', '')}／決定 {len(decisions)}件",
            path, f"checkpoints[{i}]（{c.get('id', '')}）"))
    return events


def from_summary_streams(data, path):
    events = []
    for i, s in enumerate(data.get("streams", [])):
        if not isinstance(s, dict):
            continue
        events.append(make_event(
            "summary", "要約係", "summary_stream", s.get("created"),
            "", s.get("title"), "ストリーム要約の開始",
            path, f"streams[{i}]（{s.get('id', '')}）"))
        if s.get("updated") and s.get("updated") != s.get("created"):
            events.append(make_event(
                "summary", "要約係", "summary_stream", s.get("updated"),
                "", f"{s.get('title', '')}（更新）",
                "ストリーム要約の更新",
                path, f"streams[{i}]（{s.get('id', '')}）"))
    return events


def from_generic_items(items, path, locator_fmt):
    events = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        ts = first_field(item, TIME_FIELDS)
        partner = first_field(item, PARTNER_FIELDS)
        title = first_field(item, TITLE_FIELDS)
        events.append(make_event(
            "generic", "その他", "generic", ts, partner,
            str(title)[:120] if title is not None else "（題名なし）",
            "", path, locator_fmt.format(i=i)))
    return events


CONVERTERS = {
    "tsunagi_vault": from_tsunagi_vault,
    "tsunagi_check": from_tsunagi_check,
    "trialkey_ledger": from_trialkey_ledger,
    "kioku_memory": from_kioku,
    "summary_checkpoints": from_summary_checkpoints,
    "summary_streams": from_summary_streams,
}


# ---------------- 統合（build） ----------------

def collect_files(sources, out_path=None):
    """入力（ファイル／フォルダ）から対象ファイルを集める。"""
    files = []
    for src in sources:
        if os.path.isdir(src):
            for root, _dirs, names in os.walk(src):
                for name in sorted(names):
                    if name.endswith((".json", ".jsonl")):
                        files.append(os.path.join(root, name))
        elif os.path.isfile(src):
            files.append(src)
    if out_path:
        out_abs = os.path.abspath(out_path)
        files = [f for f in files if os.path.abspath(f) != out_abs]
    return sorted(set(files))


def build_timeline(sources, out_path=None):
    """台帳・ログ群を読み、統合時系列を作る。元ファイルは読み取り専用。"""
    files = collect_files(sources, out_path)
    parsed = []   # (path, format, data)
    skipped = []
    keymap = {}
    for path in files:
        try:
            if path.endswith(".jsonl"):
                data = load_jsonl_file(path)
            else:
                data = load_json_file(path)
        except Exception as e:
            skipped.append({"file": path,
                            "reason": f"読み込み失敗: {type(e).__name__}"})
            continue
        fmt = detect_format(data, path)
        if fmt == "unknown":
            skipped.append({"file": path, "reason": "形式を判定できません"})
            continue
        parsed.append((path, fmt, data))
        if fmt == "trialkey_ledger":
            keymap.update(trialkey_keymap(data))
    events = []
    source_notes = []
    for path, fmt, data in parsed:
        if fmt == "trialkey_usage":
            evs = from_trialkey_usage(data, path, keymap)
        elif fmt == "generic_jsonl":
            evs = from_generic_items(data, path, "項目[{i}]")
        elif fmt == "generic_list":
            evs = from_generic_items(data, path, "項目[{i}]")
        elif fmt == "generic_json":
            evs = []
            for key, val in data.items():
                if isinstance(val, list) and val and \
                        isinstance(val[0], dict):
                    evs += from_generic_items(val, path, key + "[{i}]")
        else:
            evs = CONVERTERS[fmt](data, path)
        events += evs
        source_notes.append({"file": path, "format": fmt,
                             "events": len(evs)})
    events = sort_events(events)
    return {
        "tool": TOOL_NAME,
        "version": VERSION,
        "built_at": datetime.now(JST).isoformat(),
        "sources": source_notes,
        "skipped": skipped,
        "events": [public_event(e) for e in events],
    }


def save_timeline(timeline, out_path):
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(timeline, f, ensure_ascii=False, indent=2)


def load_timeline_file(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def get_timeline(args):
    """--sources があればその場で統合し、無ければ保存済みを読む。"""
    if getattr(args, "sources", None):
        sources = [s for chunk in args.sources for s in chunk.split(",")]
        return build_timeline(sources)
    path = getattr(args, "timeline", None) or default_timeline_path()
    if not os.path.exists(path):
        raise SystemExit(
            f"統合時系列が見つかりません: {path}\n"
            "先に build を実行するか、--sources で台帳・ログを指定してください")
    return load_timeline_file(path)


def default_timeline_path():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg = json.load(f)
        name = cfg.get("timeline", "kansa-timeline.json")
    except Exception:
        name = "kansa-timeline.json"
    if os.path.isabs(name):
        return name
    return os.path.join(os.getcwd(), name)


# ---------------- 絞り込み・検索・集計 ----------------

def filter_events(events, partner=None, tool=None, kind=None,
                  anomaly=False, since=None, until=None):
    since_dt = parse_time(since)[0] if since else None
    until_dt = parse_time(until)[0] if until else None
    out = []
    for ev in events:
        if partner and partner not in (ev.get("partner") or ""):
            continue
        if tool and tool not in (ev.get("tool_id") or "") \
                and tool not in (ev.get("tool") or ""):
            continue
        if kind and kind != ev.get("kind") \
                and kind != ev.get("anomaly_kind"):
            continue
        if anomaly and not ev.get("anomaly"):
            continue
        if since_dt or until_dt:
            dt = parse_time(ev.get("ts"))[0]
            if dt is None:
                continue
            if since_dt and dt < since_dt:
                continue
            if until_dt and dt > until_dt:
                continue
        out.append(ev)
    return out


def search_events(events, keywords):
    hits = []
    guarded_count = 0
    for ev in events:
        if ev.get("guarded"):
            guarded_count += 1
            continue
        hay = " ".join([ev.get("title", ""), ev.get("detail", ""),
                        ev.get("partner", ""), ev.get("tool", ""),
                        ev.get("kind_label", "")])
        if all(k in hay for k in keywords):
            hits.append(ev)
    return hits, guarded_count


def compute_stats(timeline):
    events = timeline.get("events", [])
    by_tool, by_kind, by_partner = {}, {}, {}
    anomalies = {}
    guarded = 0
    stamps = []
    for ev in events:
        by_tool[ev.get("tool", "")] = by_tool.get(ev.get("tool", ""), 0) + 1
        by_kind[ev.get("kind_label", "")] = \
            by_kind.get(ev.get("kind_label", ""), 0) + 1
        if ev.get("partner"):
            by_partner[ev["partner"]] = by_partner.get(ev["partner"], 0) + 1
        if ev.get("anomaly"):
            k = ev.get("anomaly_kind") or "other"
            anomalies[k] = anomalies.get(k, 0) + 1
        if ev.get("guarded"):
            guarded += 1
        dt = parse_time(ev.get("ts"))[0]
        if dt:
            stamps.append(dt)
    return {
        "total": len(events),
        "by_tool": by_tool,
        "by_kind": by_kind,
        "by_partner": by_partner,
        "anomalies": anomalies,
        "anomaly_total": sum(anomalies.values()),
        "guarded": guarded,
        "period": (min(stamps).isoformat() + " 〜 " + max(stamps).isoformat())
                  if stamps else "（時刻のある記録なし）",
        "sources": timeline.get("sources", []),
        "skipped": timeline.get("skipped", []),
    }


ANOMALY_LABELS = {
    "failure": "失敗",
    "revoked": "無効化",
    "mismatch": "食い違いの申告",
    "expired": "期限切れ",
    "other": "その他",
}


# ---------------- 表示 ----------------

def render_event(ev):
    ts = (ev.get("ts") or ev.get("ts_raw") or "（時刻なし）")[:19]
    mark = ""
    if ev.get("anomaly"):
        mark = f" ［異常：{ANOMALY_LABELS.get(ev.get('anomaly_kind'), ev.get('anomaly_kind'))}］"
    partner = f" 相手: {ev['partner']}" if ev.get("partner") else ""
    line = (f"{ts} [{ev.get('tool', '')}] {ev.get('kind_label', '')}"
            f"{mark}{partner} ― {ev.get('title', '')}")
    if ev.get("detail"):
        line += f"\n    {ev['detail']}"
    line += (f"\n    出典: {os.path.basename(ev.get('source_file', ''))}"
             f" {ev.get('source_locator', '')}")
    return line


def render_stats(st):
    lines = [f"統合時系列の集計（全{st['total']}件）",
             f"期間: {st['period']}", "", "道具別:"]
    for k, v in sorted(st["by_tool"].items(), key=lambda x: -x[1]):
        lines.append(f"  {k}: {v}件")
    lines.append("種類別:")
    for k, v in sorted(st["by_kind"].items(), key=lambda x: -x[1]):
        lines.append(f"  {k}: {v}件")
    if st["by_partner"]:
        lines.append("相手別:")
        for k, v in sorted(st["by_partner"].items(), key=lambda x: -x[1]):
            lines.append(f"  {k}: {v}件")
    lines.append(f"異常の兆候: 合計{st['anomaly_total']}件")
    for k, v in sorted(st["anomalies"].items(), key=lambda x: -x[1]):
        lines.append(f"  {ANOMALY_LABELS.get(k, k)}: {v}件")
    lines.append(f"個人情報ガードで非表示の記録: {st['guarded']}件")
    if st["skipped"]:
        lines.append("読み込めなかったファイル:")
        for s in st["skipped"]:
            lines.append(f"  {s['file']}: {s['reason']}")
    return "\n".join(lines)


# ---------------- CLI ----------------

def cmd_build(args):
    timeline = build_timeline(args.sources, args.out)
    out = args.out or default_timeline_path()
    save_timeline(timeline, out)
    st = compute_stats(timeline)
    print(f"統合しました: {out}")
    print(render_stats(st))
    return 0


def cmd_list(args):
    timeline = get_timeline(args)
    evs = filter_events(timeline.get("events", []), partner=args.partner,
                        tool=args.tool, kind=args.kind,
                        anomaly=args.anomaly, since=args.since,
                        until=args.until)
    total = len(evs)
    if args.limit:
        evs = evs[-args.limit:] if args.order == "desc" else evs[:args.limit]
    if args.order == "desc":
        evs = list(reversed(evs))
    if args.json:
        print(json.dumps(evs, ensure_ascii=False, indent=2))
    else:
        for ev in evs:
            print(render_event(ev))
        print(f"（{total}件中 {len(evs)}件を表示）")
    return 0


def cmd_search(args):
    timeline = get_timeline(args)
    hits, guarded = search_events(timeline.get("events", []), args.keywords)
    if args.json:
        print(json.dumps(hits, ensure_ascii=False, indent=2))
    else:
        for ev in hits:
            print(render_event(ev))
        print(f"（{len(hits)}件が一致）")
        print(f"※ 個人情報ガードの記録 {guarded}件は検索の対象外です")
    return 0


def cmd_stats(args):
    timeline = get_timeline(args)
    st = compute_stats(timeline)
    if args.json:
        print(json.dumps(st, ensure_ascii=False, indent=2))
    else:
        print(render_stats(st))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(
        prog="kansa.py",
        description="中央監査ビューア ― 複数の道具の台帳・ログを"
                    "単一の時系列に統合する読み取り専用の道具")
    sub = p.add_subparsers(dest="cmd", required=True)

    pb = sub.add_parser("build", help="台帳・ログを統合して書き出す")
    pb.add_argument("sources", nargs="+",
                    help="台帳・ログのファイル、またはフォルダ")
    pb.add_argument("--out", default=None, help="書き出し先のJSON")
    pb.set_defaults(func=cmd_build)

    for name, func, helptext in [
            ("list", cmd_list, "時系列を表示する"),
            ("search", cmd_search, "時系列を検索する"),
            ("stats", cmd_stats, "集計と異常の兆候を出す")]:
        sp = sub.add_parser(name, help=helptext)
        sp.add_argument("--timeline", default=None,
                        help="統合時系列のJSON（省略時は既定の場所）")
        sp.add_argument("--sources", nargs="*", default=None,
                        help="その場で統合する台帳・ログ（カンマ区切り可）")
        sp.add_argument("--json", action="store_true")
        if name == "list":
            sp.add_argument("--partner", default=None)
            sp.add_argument("--tool", default=None)
            sp.add_argument("--kind", default=None)
            sp.add_argument("--anomaly", action="store_true")
            sp.add_argument("--since", default=None)
            sp.add_argument("--until", default=None)
            sp.add_argument("--limit", type=int, default=None)
            sp.add_argument("--order", choices=["asc", "desc"],
                            default="asc")
        if name == "search":
            sp.add_argument("keywords", nargs="+")
        sp.set_defaults(func=func)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
