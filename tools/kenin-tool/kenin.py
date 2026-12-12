#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
検印係（kenin-tool）v0.1.0

「AIS記録受け渡し形式」（仕様書 spec/仕様書.md）の最初の実装です。
記録つなぎ係・記憶係などが出力した記録・スナップショット・引き継ぎ
シートを受け取り、その記録が本物かどうかを確かめる道具です。

できること（全て読み取り専用。元の記録は変更しません）:
1. verify ― ハッシュの一致と、出典の参照先の実在を確かめる。
   出典の実物を仕様書の分割規則で再分割し、位置（locator）の本文
   ハッシュと、記録に書かれた sha256 を比べる。入力が2つ以上あれば、
   写し同士の整合（mirror）と、引き継ぎシートの列の連なりの欠け
   （chain）もあわせて見る。
2. conform ― 封筒形式（仕様書 第5節）への適合を検査する。必須項目、
   key の形、guarded の空欄、record_count、連なりダイジェストの
   再計算までを、項目ごとに適合／不適合と理由で示す。
3. wrap ― 従来形式（形式0：記録つなぎ係の台帳、引き継ぎシート、
   記憶係の書き出しと置き場）を、仕様書の封筒形式へ包む。連なり
   ダイジェストを計算して付け、--prev で直前の封筒とつなげられる。
   元のファイルは変更せず、新しい封筒ファイルだけを書き出す。

入力として受け付ける形式:
- 封筒（仕様書 第5節のJSON）
- 記録つなぎ係の台帳 vault（{"snapshots": [...]} のJSON。
  記憶係の export も同じ形）
- 引き継ぎシート（「## 根拠一覧」にJSONブロックを持つMarkdown）
- 記録の配列その物のJSON（ファイルが記録オブジェクトのリスト）
- 記憶係の置き場（memories を持つJSON）

個人情報ガード（引き出し係・記録つなぎ係と同じ線引き）:
- メールアドレス・電話番号らしい内容を含む記録は guarded として扱い、
  報告書には抜粋も題も出さず、件数だけを示す。

AIその物の知能は入っていません。入っているのは「仕様書の規則で
再分割して照合する」「適合を項目ごとに示す」という役割の手順です。
不一致が出た時に、どちらを正とするかの判断は、外のモデルや人が
担います。

使い方:
  python3 kenin.py verify 台帳.json [シート.md ...] [--base 基点] [--json] [--out report.md]
  python3 kenin.py conform 封筒.json [--json] [--out report.md]
  python3 kenin.py wrap 台帳.json [--prev ダイジェスト] [--out 封筒.json]
"""

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime

for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
WORKSPACE = os.path.dirname(HERE)
VERSION = "0.1.0"
TOOL_NAME = "検印係"
FORMAT_NAME = "AIS記録受け渡し形式"
FORMAT_VERSION = "1.0"

# 個人情報らしい内容の判定（引き出し係と同じ線引き：連絡先は扱わない）
GUARD_PATTERNS = [
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    re.compile(r"0\d{1,4}-\d{1,4}-\d{4}"),
    re.compile(r"0\d{9,10}"),
]

HEX64 = re.compile(r"^[0-9a-f]{64}$")


def now_text():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def looks_personal(text):
    return any(p.search(text or "") for p in GUARD_PATTERNS)


# ------------------------------------------------------------------
# ソースの分割（仕様書 第3節。引き出し係の分割と同一の規則）
# ------------------------------------------------------------------

def _json_title_of(obj):
    if isinstance(obj, dict):
        for key in ("id", "name", "title", "item"):
            if obj.get(key):
                return str(obj[key])
    return ""


def split_json_records(data):
    """JSONをレコードの並びにする。各レコードは (locator, title, text)。"""
    records = []

    def text_of(obj):
        return json.dumps(obj, ensure_ascii=False)

    if isinstance(data, list):
        for i, item in enumerate(data):
            records.append((f"[{i}]", _json_title_of(item), text_of(item)))
    elif isinstance(data, dict):
        for key, value in data.items():
            if isinstance(value, list):
                for i, item in enumerate(value):
                    records.append((f"{key}[{i}]", _json_title_of(item),
                                    text_of(item)))
            else:
                records.append((key, str(key), text_of({key: value})))
    else:
        records.append(("(全体)", "", text_of(data)))
    return records


def split_md_records(text):
    """Markdownを見出し単位のセクションに分ける。(locator, title, text)。"""
    lines = text.splitlines()
    sections = []
    cur_title = "(冒頭)"
    cur_start = 1
    cur_lines = []
    for idx, line in enumerate(lines, start=1):
        if re.match(r"^#{1,6}\s", line) and cur_lines:
            sections.append((f"L{cur_start}-L{idx - 1}", cur_title,
                             "\n".join(cur_lines)))
            cur_title = line.lstrip("# ").strip()
            cur_start = idx
            cur_lines = [line]
        else:
            if re.match(r"^#{1,6}\s", line):
                cur_title = line.lstrip("# ").strip()
                cur_start = idx
            cur_lines.append(line)
    if cur_lines:
        sections.append((f"L{cur_start}-L{len(lines)}", cur_title,
                         "\n".join(cur_lines)))
    return sections


def split_text_records(text):
    lines = text.splitlines()
    return [(f"L{i}", "", line)
            for i, line in enumerate(lines, start=1) if line.strip()]


def kind_of_path(path):
    """出典パスから、仕様書の分割の種類を推定する。"""
    lower = path.lower()
    if lower.endswith(".json"):
        return "json"
    if lower.endswith(".md"):
        return "md"
    return "text"


def load_source_map(abspath, kind):
    """実ファイルを分割し、locator → (title, body) の対応を返す。

    読めない・形式が違う場合は例外を上げる（呼び出し側で申告にする）。
    """
    with open(abspath, encoding="utf-8") as f:
        raw = f.read()
    if kind == "json":
        data = json.loads(raw)
        pairs = split_json_records(data)
    elif kind == "md":
        pairs = split_md_records(raw)
    else:
        pairs = split_text_records(raw)
    out = {}
    for locator, title, body in pairs:
        out[locator] = (title, body)
    return out


# ------------------------------------------------------------------
# 入力の読み込み（形式の判別と、記録の取り出し）
# ------------------------------------------------------------------

def is_record(obj):
    return isinstance(obj, dict) and "key" in obj and "sha256" in obj \
        and "path" in obj and "locator" in obj


def materialize_snapshot(snapshot, vault, _seen=None):
    """記録つなぎ係の保存用スナップショットを、records 入りの形へ展開する。

    世代参照（record_groups の records_from_snapshot）をたどる。
    記録つなぎ係の materialize_snapshot と同じたどり方。
    """
    if snapshot is None:
        return None
    if isinstance(snapshot.get("records"), list):
        return snapshot
    groups = snapshot.get("record_groups")
    if not isinstance(groups, list):
        out = dict(snapshot)
        out["records"] = []
        return out
    _seen = set(_seen or [])
    records = []
    snapshots = (vault or {}).get("snapshots", [])
    for group in groups:
        if isinstance(group.get("records"), list):
            records.extend(group["records"])
            continue
        ref = group.get("records_from_snapshot")
        if not isinstance(ref, int) or ref in _seen \
                or not (0 <= ref < len(snapshots)):
            continue
        referenced = materialize_snapshot(snapshots[ref], vault,
                                          _seen | {ref})
        source_id = group.get("source_id", "")
        records.extend(r for r in referenced.get("records", [])
                       if r.get("source_id", "") == source_id)
    out = dict(snapshot)
    out["records"] = records
    return out


def parse_handoff_sheet(text):
    """引き継ぎシートから根拠一覧（JSONブロック）を取り出す。"""
    marker = "## 根拠一覧"
    pos = text.find(marker)
    if pos < 0:
        raise ValueError("引き継ぎシートに「根拠一覧」の節がありません")
    rest = text[pos:]
    start = rest.find("```json")
    if start < 0:
        raise ValueError("根拠一覧のJSONブロックがありません")
    start = rest.find("\n", start) + 1
    end = rest.find("```", start)
    if end < 0:
        raise ValueError("根拠一覧のJSONブロックが閉じていません")
    basis = json.loads(rest[start:end])
    if not isinstance(basis, list):
        raise ValueError("根拠一覧の形式が違います")
    return basis


def kioku_store_records(store, store_path):
    """記憶係の置き場から、仕様書 3.5 の規則で記録を取り出す。"""
    records = []
    for m in store.get("memories", []):
        text = m.get("text", "")
        guarded = bool(m.get("guarded") or looks_personal(text))
        records.append({
            "key": f"kioku|{store_path}|#{m.get('id')}",
            "source_id": "kioku",
            "source_label": "記憶係の記憶置き場",
            "path": store_path,
            "locator": f"#{m.get('id')}",
            "title": "" if guarded else str(m.get("id", "")),
            "sha256": m.get("sha256") or sha256_text(text),
            "excerpt": "",
            "guarded": guarded,
            "_kioku_body": text,
        })
    for t in store.get("tombstones", []):
        records.append({
            "key": f"kioku|{store_path}|#{t.get('id')}:forgotten",
            "source_id": "kioku",
            "source_label": "記憶係の記憶置き場",
            "path": store_path,
            "locator": f"#{t.get('id')}:forgotten",
            "title": "",
            "sha256": t.get("sha256", ""),
            "excerpt": "",
            "guarded": True,
            "_kioku_body": None,
        })
    return records


def load_input(path):
    """入力ファイルを読み、{kind, records, meta} を返す。

    kind は envelope / vault / sheet / records / kioku-store のいずれか。
    records は記録オブジェクトの並び（内部用の隠し項目は _ で始まる）。
    """
    with open(path, encoding="utf-8") as f:
        raw = f.read()
    if path.lower().endswith(".md"):
        basis = parse_handoff_sheet(raw)
        return {"kind": "sheet", "records": basis,
                "meta": {"file": path}}
    data = json.loads(raw)
    if isinstance(data, dict) and data.get("format") == FORMAT_NAME:
        return {"kind": "envelope", "records": data.get("records", []),
                "meta": {"file": path, "envelope": data}}
    if isinstance(data, dict) and isinstance(data.get("snapshots"), list):
        records = []
        snaps = []
        for snap in data["snapshots"]:
            m = materialize_snapshot(snap, data)
            snaps.append(m)
            records.extend(m.get("records", []))
        return {"kind": "vault", "records": records,
                "meta": {"file": path, "snapshots": snaps}}
    if isinstance(data, dict) and isinstance(data.get("memories"), list):
        return {"kind": "kioku-store",
                "records": kioku_store_records(data, path),
                "meta": {"file": path}}
    if isinstance(data, list) and all(is_record(x) for x in data):
        return {"kind": "records", "records": data,
                "meta": {"file": path}}
    raise ValueError(f"入力の形式を判別できません: {path}")


# ------------------------------------------------------------------
# 連なりダイジェスト（仕様書 5.1）
# ------------------------------------------------------------------

def compute_digest(records, prev):
    parts = []
    for rec in sorted(records, key=lambda r: r.get("key", "")):
        parts.append(f"{rec.get('key', '')}\t{rec.get('sha256', '')}\n")
    parts.append(f"prev:{prev or ''}\n")
    return sha256_text("".join(parts))


# ------------------------------------------------------------------
# 1. ハッシュ照合と出典の実在（verify）
# ------------------------------------------------------------------

def verify_records(records, base):
    """記録の並びを、出典の実物と照合する。

    戻り値：記録ごとの結果の並び。各結果は
    {key, path, locator, title, guarded, status, detail} で、
    status は 一致 / 不一致 / 参照先なし / 位置なし / 照合不能 /
    墓碑（ハッシュのみ） のいずれか。
    題は guarded な記録では出さない。
    """
    by_path = {}
    for rec in records:
        by_path.setdefault(rec.get("path", ""), []).append(rec)
    source_maps = {}
    source_errors = {}
    kioku_stores = {}
    results = []
    for path, group in by_path.items():
        for rec in group:
            title = "" if rec.get("guarded") else rec.get("title", "")
            res = {"key": rec.get("key", ""), "path": path,
                   "locator": rec.get("locator", ""), "title": title,
                   "guarded": bool(rec.get("guarded")),
                   "status": "", "detail": ""}
            results.append(res)
            # 記憶係の置き場から取り出した記録は、本文その物で照合する
            if "_kioku_body" in rec:
                body = rec["_kioku_body"]
                if body is None:
                    res["status"] = "墓碑（ハッシュのみ）"
                    res["detail"] = "消えた記憶の墓碑。本文は無く、" \
                                   "ハッシュの形だけを確かめた"
                    if not HEX64.match(rec.get("sha256", "")):
                        res["status"] = "不一致"
                        res["detail"] = "墓碑のハッシュの形が違う"
                    continue
                actual = sha256_text(body)
                if actual == rec.get("sha256"):
                    res["status"] = "一致"
                else:
                    res["status"] = "不一致"
                    res["detail"] = "置き場の本文とハッシュが合わない"
                continue
            abspath = os.path.join(base, path) if path else ""
            if not path or not os.path.exists(abspath):
                # 記憶係の書き出し（locator が #m-0001 の形）は、
                # 置き場ファイルがJSONなら記憶の本文で照合する
                if rec.get("locator", "").startswith("#") and path \
                        and os.path.exists(os.path.join(base, path)):
                    pass  # 下の読み込みで扱う
                else:
                    res["status"] = "参照先なし"
                    res["detail"] = "出典のファイルが見当たらない"
                    continue
            if path not in source_maps and path not in source_errors:
                try:
                    if rec.get("locator", "").startswith("#"):
                        with open(os.path.join(base, path),
                                  encoding="utf-8") as f:
                            store = json.load(f)
                        if isinstance(store, dict) \
                                and isinstance(store.get("memories"), list):
                            kioku_stores[path] = {
                                m.get("id"): m.get("text", "")
                                for m in store["memories"]}
                            source_maps[path] = "kioku"
                        else:
                            source_maps[path] = load_source_map(
                                os.path.join(base, path), "json")
                    else:
                        source_maps[path] = load_source_map(
                            os.path.join(base, path), kind_of_path(path))
                except Exception as e:
                    source_errors[path] = str(e)
            if path in source_errors:
                res["status"] = "照合不能"
                res["detail"] = f"出典を読めなかった: {source_errors[path]}"
                continue
            smap = source_maps[path]
            if smap == "kioku":
                mem_id = rec.get("locator", "")[1:].split(":")[0]
                forgotten = rec.get("locator", "").endswith(":forgotten")
                store = kioku_stores[path]
                if forgotten:
                    res["status"] = "墓碑（ハッシュのみ）"
                    res["detail"] = "墓碑は置き場の tombstones 側の記録。" \
                                   "本文は無い"
                    continue
                if mem_id not in store:
                    res["status"] = "位置なし"
                    res["detail"] = "置き場にそのIDの記憶が無い"
                    continue
                actual = sha256_text(store[mem_id])
                if actual == rec.get("sha256"):
                    res["status"] = "一致"
                else:
                    res["status"] = "不一致"
                    res["detail"] = "記憶の本文とハッシュが合わない"
                continue
            locator = rec.get("locator", "")
            if locator not in smap:
                res["status"] = "位置なし"
                res["detail"] = "出典の中にその位置の記録が無い"
                continue
            _title, body = smap[locator]
            actual = sha256_text(body)
            if actual == rec.get("sha256"):
                res["status"] = "一致"
            else:
                res["status"] = "不一致"
                res["detail"] = "実物の本文とハッシュが合わない"
    return results


def mirror_check(named_records):
    """写し同士の整合。named_records は (名前, 記録の並び) の列。

    最初の入力を基準に、key の欠け・余分・ハッシュの食い違いを比べる。
    """
    findings = []
    if len(named_records) < 2:
        return findings
    base_name, base_records = named_records[0]
    base_map = {r.get("key", ""): r.get("sha256", "") for r in base_records}
    for name, records in named_records[1:]:
        other = {r.get("key", ""): r.get("sha256", "") for r in records}
        for key in sorted(set(base_map) - set(other)):
            findings.append({"kind": "欠け", "from": base_name, "to": name,
                             "key": key})
        for key in sorted(set(other) - set(base_map)):
            findings.append({"kind": "余分", "from": base_name, "to": name,
                             "key": key})
        for key in sorted(set(base_map) & set(other)):
            if base_map[key] != other[key]:
                findings.append({"kind": "食い違い", "from": base_name,
                                 "to": name, "key": key})
    return findings


def chain_check(named_records):
    """引き継ぎシートの列の連なりの欠けを見る。

    前の入力の根拠にあった key が、次の入力の根拠から消えていれば
    「欠けの疑い」として申告する（断定ではない）。
    """
    findings = []
    for (name_a, recs_a), (name_b, recs_b) in zip(named_records,
                                                  named_records[1:]):
        keys_a = {r.get("key", "") for r in recs_a}
        keys_b = {r.get("key", "") for r in recs_b}
        for key in sorted(keys_a - keys_b):
            findings.append({"kind": "欠けの疑い", "from": name_a,
                             "to": name_b, "key": key})
    return findings


def run_verify(paths, base):
    inputs = []
    for p in paths:
        inputs.append(load_input(p))
    per_input = []
    named = []
    for inp, p in zip(inputs, paths):
        results = verify_records(inp["records"], base)
        per_input.append({"file": p, "kind": inp["kind"],
                          "results": results})
        named.append((os.path.basename(p), inp["records"]))
    mirrors = mirror_check(named) if len(named) >= 2 else []
    chains = []
    if len(named) >= 2 and all(i["kind"] == "sheet" for i in inputs):
        chains = chain_check(named)
    bad = sum(1 for pi in per_input for r in pi["results"]
              if r["status"] in ("不一致", "参照先なし", "位置なし",
                                 "照合不能"))
    return {
        "tool": TOOL_NAME,
        "version": VERSION,
        "verified_at": now_text(),
        "base": base,
        "inputs": per_input,
        "mirror_findings": mirrors,
        "chain_findings": chains,
        "problem_count": bad + len(mirrors) + len(chains),
    }


def _status_counts(results):
    counts = {}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    return counts


def render_verify_report(res):
    lines = []
    lines.append("# 検証報告書（検印係）")
    lines.append("")
    lines.append(f"- 検証日時: {res['verified_at']}")
    lines.append(f"- 基点: {res['base']}")
    lines.append(f"- 申告の合計: {res['problem_count']}件")
    lines.append("")
    for pi in res["inputs"]:
        counts = _status_counts(pi["results"])
        lines.append(f"## 入力: {pi['file']}（{pi['kind']}）")
        lines.append(f"- 記録: {len(pi['results'])}件")
        for status, n in sorted(counts.items()):
            lines.append(f"- {status}: {n}件")
        guarded = sum(1 for r in pi["results"] if r["guarded"])
        if guarded:
            lines.append(f"- 個人情報ガード対象: {guarded}件"
                         "（題と抜粋は出しません）")
        problems = [r for r in pi["results"]
                    if r["status"] not in ("一致", "墓碑（ハッシュのみ）")]
        if problems:
            lines.append("")
            lines.append("### 申告")
            for r in problems:
                title = f"／{r['title']}" if r["title"] else ""
                lines.append(f"- {r['status']}: {r['path']}"
                             f"（{r['locator']}）{title}")
                if r["detail"]:
                    lines.append(f"  - {r['detail']}")
        lines.append("")
    if res["mirror_findings"]:
        lines.append("## 写し同士の整合")
        for f in res["mirror_findings"]:
            lines.append(f"- {f['kind']}: {f['key']}"
                         f"（{f['from']} → {f['to']}）")
        lines.append("")
    if res["chain_findings"]:
        lines.append("## 引き継ぎの連なり")
        for f in res["chain_findings"]:
            lines.append(f"- {f['kind']}: {f['key']}"
                         f"（{f['from']} → {f['to']}）")
        lines.append("")
        lines.append("「欠けの疑い」は断定ではありません。作業の範囲が"
                     "変わって根拠が入れ替わる事もあり得ます。"
                     "人が確認するための材料です。")
        lines.append("")
    lines.append("この道具は申告までです。不一致が出た記録について、"
                 "どちらを正とするかの判断は、外のモデルや人が担います。")
    return "\n".join(lines)


# ------------------------------------------------------------------
# 2. 形式への適合（conform）
# ------------------------------------------------------------------

def check_envelope(data):
    """封筒（dict）の適合を項目ごとに検査する。

    戻り値：(項目名, 適合か, 理由) の並び。
    """
    items = []

    def add(name, ok, reason=""):
        items.append({"item": name, "ok": bool(ok), "reason": reason})

    if not isinstance(data, dict):
        add("封筒の形", False, "封筒はJSONオブジェクトでなければならない")
        return items
    add("format の値", data.get("format") == FORMAT_NAME,
        "" if data.get("format") == FORMAT_NAME
        else f"format は「{FORMAT_NAME}」でなければならない")
    add("format_version の値", data.get("format_version") == FORMAT_VERSION,
        "" if data.get("format_version") == FORMAT_VERSION
        else f"format_version は「{FORMAT_VERSION}」でなければならない")
    add("kind の値", data.get("kind") in ("snapshot", "handoff", "export"),
        "" if data.get("kind") in ("snapshot", "handoff", "export")
        else "kind は snapshot / handoff / export のいずれか")
    producer = data.get("producer")
    add("producer の存在",
        isinstance(producer, dict) and bool(producer.get("tool")),
        "" if isinstance(producer, dict) and producer.get("tool")
        else "producer.tool が要る")
    add("created_at の存在", bool(data.get("created_at")),
        "" if data.get("created_at") else "created_at が要る")
    records = data.get("records")
    if not isinstance(records, list):
        add("records の存在", False, "records は記録の配列でなければならない")
        return items
    add("records の存在", True, "")
    add("record_count の一致", data.get("record_count") == len(records),
        "" if data.get("record_count") == len(records)
        else f"record_count は {data.get('record_count')} だが"
             f" records は {len(records)} 件")
    # 記録ごとの検査
    key_bad = []
    hash_bad = []
    guard_bad = []
    dup_bad = []
    seen = set()
    for i, rec in enumerate(records):
        label = rec.get("key", "") if isinstance(rec, dict) else ""
        label = label or f"#{i}"
        if not isinstance(rec, dict):
            key_bad.append(f"#{i}: 記録がオブジェクトでない")
            continue
        for field in ("key", "source_id", "path", "locator", "sha256"):
            if not rec.get(field):
                key_bad.append(f"{label}: {field} が無い")
        expected_key = "|".join([str(rec.get("source_id", "")),
                                 str(rec.get("path", "")),
                                 str(rec.get("locator", ""))])
        if rec.get("key") and rec.get("key") != expected_key:
            key_bad.append(f"{label}: key が source_id|path|locator と合わない")
        if rec.get("key") in seen:
            dup_bad.append(f"{label}: key が重複している")
        seen.add(rec.get("key"))
        if rec.get("sha256") and not HEX64.match(str(rec["sha256"])):
            hash_bad.append(f"{label}: sha256 が16進小文字64桁でない")
        if rec.get("guarded") and (rec.get("title") or rec.get("excerpt")):
            guard_bad.append(f"{label}: guarded な記録に題や抜粋が残っている")
    add("記録の必須項目と key の形", not key_bad, "／".join(key_bad[:5]))
    add("key の重複なし", not dup_bad, "／".join(dup_bad[:5]))
    add("sha256 の形", not hash_bad, "／".join(hash_bad[:5]))
    add("guarded の空欄（題と抜粋）", not guard_bad, "／".join(guard_bad[:5]))
    chain = data.get("chain")
    if not isinstance(chain, dict) or "digest" not in chain:
        add("chain の存在", False, "chain.digest が要る")
    else:
        add("chain の存在", True, "")
        prev = chain.get("prev")
        prev_ok = prev is None or (isinstance(prev, str)
                                   and HEX64.match(prev))
        add("chain.prev の形", prev_ok,
            "" if prev_ok else "prev は null か16進小文字64桁")
        actual = compute_digest(records, prev)
        add("連なりダイジェストの一致", actual == chain.get("digest"),
            "" if actual == chain.get("digest")
            else "再計算した digest と封筒の digest が合わない"
                 "（記録の欠け・追加・改変の疑い）")
    return items


def run_conform(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    items = check_envelope(data)
    return {
        "tool": TOOL_NAME,
        "version": VERSION,
        "checked_at": now_text(),
        "file": path,
        "items": items,
        "ok": all(i["ok"] for i in items),
        "ng_count": sum(1 for i in items if not i["ok"]),
    }


def render_conform_report(res):
    lines = []
    lines.append("# 形式適合の検査結果（検印係）")
    lines.append("")
    lines.append(f"- 検査日時: {res['checked_at']}")
    lines.append(f"- 対象: {res['file']}")
    lines.append(f"- 判定: {'適合' if res['ok'] else '不適合'}"
                 f"（不適合 {res['ng_count']} 項目）")
    lines.append("")
    for i in res["items"]:
        mark = "適合" if i["ok"] else "不適合"
        line = f"- {mark}: {i['item']}"
        if i["reason"]:
            line += f" ― {i['reason']}"
        lines.append(line)
    lines.append("")
    lines.append("検査したのは形式への適合です。記録の内容その物の"
                 "正しさは、出典との照合（verify）で確かめます。")
    return "\n".join(lines)


# ------------------------------------------------------------------
# 3. 従来形式を封筒へ包む（wrap）
# ------------------------------------------------------------------

def public_record(rec):
    """記録から内部用の隠し項目を取り除き、仕様書の項目だけにする。"""
    out = {}
    for field in ("key", "source_id", "source_label", "path", "locator",
                  "title", "sha256", "excerpt", "guarded"):
        if field in rec:
            out[field] = rec[field]
    return out


def wrap_envelope(inp, prev=None, producer_tool=None, producer_version=None):
    kind_map = {"vault": "snapshot", "sheet": "handoff",
                "kioku-store": "export", "records": "export",
                "envelope": "snapshot"}
    records = [public_record(r) for r in inp["records"]]
    meta = inp["meta"]
    env = meta.get("envelope") if inp["kind"] == "envelope" else None
    if env is not None:
        producer = env.get("producer", {})
        created = env.get("created_at", now_text())
        kind = env.get("kind", "snapshot")
        excluded = env.get("excluded_count", 0)
    else:
        snaps = meta.get("snapshots") or []
        producer = {}
        if snaps:
            producer = {"tool": snaps[-1].get("tool", ""),
                        "version": snaps[-1].get("version", "")}
        if producer_tool:
            producer = {"tool": producer_tool,
                        "version": producer_version or ""}
        created = now_text()
        kind = kind_map.get(inp["kind"], "export")
        excluded = 0
        if snaps:
            excluded = snaps[-1].get("excluded_count", 0)
    envelope = {
        "format": FORMAT_NAME,
        "format_version": FORMAT_VERSION,
        "kind": kind,
        "producer": producer or {"tool": TOOL_NAME, "version": VERSION},
        "created_at": created,
        "record_count": len(records),
        "excluded_count": excluded,
        "records": records,
        "chain": {"prev": prev,
                  "digest": compute_digest(records, prev)},
    }
    return envelope


# ------------------------------------------------------------------
# CLI
# ------------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(description="検印係 v" + VERSION)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ver = sub.add_parser("verify", help="ハッシュと出典の実在を確かめる")
    p_ver.add_argument("files", nargs="+", help="入力ファイル（複数可）")
    p_ver.add_argument("--base", default=None,
                       help="出典パスの基点（既定は作業場）")
    p_ver.add_argument("--json", action="store_true")
    p_ver.add_argument("--out", default=None)

    p_con = sub.add_parser("conform", help="封筒形式への適合を検査する")
    p_con.add_argument("file", help="封筒JSON")
    p_con.add_argument("--json", action="store_true")
    p_con.add_argument("--out", default=None)

    p_wrap = sub.add_parser("wrap", help="従来形式を封筒形式へ包む")
    p_wrap.add_argument("file", help="入力ファイル")
    p_wrap.add_argument("--prev", default=None,
                        help="直前の封筒の digest（連なり）")
    p_wrap.add_argument("--out", default=None,
                        help="封筒の書き出し先（省略時は標準出力）")

    args = parser.parse_args(argv)
    try:
        if args.cmd == "verify":
            base = args.base or WORKSPACE
            res = run_verify(args.files, base)
            text = (json.dumps(res, ensure_ascii=False, indent=2)
                    if args.json else render_verify_report(res))
            print(text)
            if args.out:
                with open(args.out, "w", encoding="utf-8") as f:
                    f.write(text + "\n")
            return 1 if res["problem_count"] else 0
        if args.cmd == "conform":
            res = run_conform(args.file)
            text = (json.dumps(res, ensure_ascii=False, indent=2)
                    if args.json else render_conform_report(res))
            print(text)
            if args.out:
                with open(args.out, "w", encoding="utf-8") as f:
                    f.write(text + "\n")
            return 0 if res["ok"] else 1
        if args.cmd == "wrap":
            inp = load_input(args.file)
            envelope = wrap_envelope(inp, prev=args.prev)
            text = json.dumps(envelope, ensure_ascii=False, indent=2)
            if args.out:
                with open(args.out, "w", encoding="utf-8") as f:
                    f.write(text + "\n")
                print(f"封筒を書き出しました: {args.out}")
                print(f"- 記録: {envelope['record_count']}件")
                print(f"- digest: {envelope['chain']['digest']}")
            else:
                print(text)
            return 0
    except (ValueError, FileNotFoundError, json.JSONDecodeError) as e:
        print(f"エラー: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
