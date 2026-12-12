#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
記録つなぎ係（tsunagi-tool）v0.3.0

エージェントAIの作業記録（メモ・台帳・申し送り）について、次の3つの
手順を1つの部品にした道具です。

1. 出典つきの保管台帳（スナップショット）
   登録した置き場の記録を、出典（ファイルの場所＋レコードの位置）と
   本文のハッシュ付きで台帳（vault）に写し取る。後から「その時点では
   どう書いてあったか」を、出典とハッシュで確かめられる。
2. 食い違いの検出（check）
   - 写しの照合：同じ記録の写しであるべきファイル同士を比べ、
     中身が食い違っていれば申告する（組織一致点検係の考え方）。
   - 時点の照合：前回のスナップショットと現在の実物をレコード単位で
     比べ、変更・消失・追加を申告する（版点検係の考え方）。
   どちらも読み取り専用で、食い違いを直す判断はしない（申告まで）。
   v0.3.0 では、check の時点の照合と restore の照合を「流し読み」
   （ストリーミング）方式に改めた。スナップショット側は世代参照の
   まま1件ずつたどり、実物側も1ソースずつ流して、照合に必要な
   軽い索引（キー・ハッシュ・出典）だけを残す。全レコードの dict
   （抜粋つき）を一度に抱えないため、件数が多くても最大メモリを
   抑えられる。申告の内容は従来と変わらない。
3. 引き継ぎシートと復元（handoff / restore）
   作業状態（引き継ぎ帳と同じ形式のJSON）を、根拠になった記録の一覧
   （出典＋ハッシュ）と一緒に1枚のシートに固める。再開時はシートを
   読み、根拠を現在の実物と照合して、変わっていない物は出典つきで
   復元し、変わった物・消えた物は申告する。

再利用している軸の部品：
- 引き出し係（hikidashi.py）をそのまま読み込んで使う。記録の分割
  （JSONレコード／Markdownの節）、出典つき検索、個人情報ガードは
  引き出し係の実装その物。
- 組織一致点検係の「複数箇所の一致点検とずれの申告」の考え方を、
  写しの照合に使っている。
- 版点検係の「宣言を集めて照合する」の考え方を、時点の照合
  （ハッシュによる同一性の照合）に使っている。
- 引き継ぎ帳の状態形式（date / owner / title / done / pending /
  cautions / next）を、引き継ぎシートの入力にそのまま使っている。
- 復旧係との連携：引き継ぎシートには復元の手順を明記し、restore が
  復旧の入口になる。作業状態ファイル自体の復旧は復旧係の領分で、
  この道具は「記録の根拠の照合と復元」を担う。

AIその物の知能は入っていません。入っているのは役割の手順です。
個人情報らしい記録（メールアドレス・電話番号を含む物）は、引き出し係
のガードに従い、抜粋を台帳やシートに出さず、件数だけを数えます
（根拠一覧にも含めません）。

使い方:
  python3 tsunagi.py snapshot [--label メモ]
  python3 tsunagi.py search --query 期限
  python3 tsunagi.py check [--json] [--out report.md]
  python3 tsunagi.py handoff --state state.json --out sheet.md
  python3 tsunagi.py restore --sheet sheet.md [--out restored.md]
"""

import argparse
import hashlib
import importlib.util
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
WORKSPACE = os.path.dirname(HERE)
_REAL_WORKSPACE = WORKSPACE  # 引き出し係の探索用（テストで WORKSPACE を差し替えても壊れない）
VERSION = "0.3.0"
TOOL_NAME = "記録つなぎ係"

_HIKIDASHI = None


def load_hikidashi():
    """引き出し係のモジュールを読み込む（軸の部品の再利用）。

    探索順：この道具と同じフォルダ（配布ZIPに同梱した物）→
    作業場の hikidashi-tool フォルダ。
    """
    global _HIKIDASHI
    if _HIKIDASHI is not None:
        return _HIKIDASHI
    candidates = [
        os.path.join(HERE, "hikidashi.py"),
        os.path.join(_REAL_WORKSPACE, "hikidashi-tool", "hikidashi.py"),
        os.path.join(WORKSPACE, "hikidashi-tool", "hikidashi.py"),
    ]
    for cand in candidates:
        if os.path.exists(cand):
            spec = importlib.util.spec_from_file_location("hikidashi", cand)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            mod.WORKSPACE = WORKSPACE
            _HIKIDASHI = mod
            return mod
    raise FileNotFoundError(
        "引き出し係（hikidashi.py）が見当たりません。"
        "hikidashi-tool と同じ作業場に置いてください")


def load_config(path=None):
    path = path or os.path.join(HERE, "config.json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def resolve(rel):
    return os.path.join(WORKSPACE, rel)


def now_text():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ------------------------------------------------------------------
# 1. 出典つきの保管台帳（スナップショット）
# ------------------------------------------------------------------

def source_files(source):
    """ソースを構成する実ファイルの (表示パス, 実パス) 一覧を返す。"""
    rel = source["path"]
    abspath = resolve(rel)
    if source.get("kind", "json") == "dir-md":
        if not os.path.isdir(abspath):
            return []
        return [(f"{rel}/{name}", os.path.join(abspath, name))
                for name in sorted(os.listdir(abspath))
                if name.endswith(".md")]
    return [(rel, abspath)]


def source_fingerprint(source):
    """ソースの実ファイル全体の指紋を作る。

    増分スナップショットでは、この指紋が前回と一致したソースだけを
    再解析せずに再利用する。ファイルが無い・読めない場合は complete=False
    とし、再利用の対象にしない。
    """
    files = []
    digest = hashlib.sha256()
    complete = True
    for display, abspath in source_files(source):
        if not os.path.exists(abspath):
            complete = False
            files.append({"path": display, "exists": False,
                          "size": None, "sha256": ""})
            digest.update(f"{display}|missing\n".encode("utf-8"))
            continue
        try:
            file_hash = sha256_file(abspath)
            size = os.path.getsize(abspath)
        except OSError:
            complete = False
            files.append({"path": display, "exists": True,
                          "size": None, "sha256": ""})
            digest.update(f"{display}|unreadable\n".encode("utf-8"))
            continue
        files.append({"path": display, "exists": True,
                      "size": size, "sha256": file_hash})
        digest.update(f"{display}|{size}|{file_hash}\n".encode("utf-8"))
    if not files:
        complete = False
    return {"complete": complete, "digest": digest.hexdigest(),
            "files": files}


def collect_source_records(source):
    """1ソース分のレコードを、出典とハッシュ付きで集める。"""
    hk = load_hikidashi()
    label = source.get("label", source.get("id", ""))
    loaded = hk.load_source_records(source)
    records = []
    excluded = 0
    for path, locator, title, body in loaded:
        key = f"{source.get('id', '')}|{path}|{locator}"
        if hk.looks_personal(body):
            excluded += 1
            records.append({
                "key": key,
                "source_id": source.get("id", ""),
                "source_label": label,
                "path": path,
                "locator": locator,
                "title": "",
                "sha256": sha256_text(body),
                "excerpt": "",
                "guarded": True,
            })
            continue
        records.append({
            "key": key,
            "source_id": source.get("id", ""),
            "source_label": label,
            "path": path,
            "locator": locator,
            "title": title,
            "sha256": sha256_text(body),
            "excerpt": hk.excerpt_around(body, []),
            "guarded": False,
        })
    return records, excluded


def collect_records(config):
    """登録した置き場の全レコードを、出典とハッシュ付きで集める。

    記録の分割と出典の付け方は引き出し係の実装をそのまま使う。
    個人情報らしいレコードは、抜粋と題を出さず「除外」として数える
    （ハッシュだけは、時点の照合のために保持する）。
    """
    records = []
    excluded = 0
    errors = []
    searched = []
    for source in config.get("sources", []):
        label = source.get("label", source.get("id", ""))
        try:
            source_records, source_excluded = collect_source_records(source)
        except Exception as e:
            errors.append(f"{label}: {e}")
            continue
        searched.append(label)
        records.extend(source_records)
        excluded += source_excluded
    return {
        "records": records,
        "excluded_count": excluded,
        "searched_sources": searched,
        "errors": errors,
    }


def _records_for_source(snapshot, source_id):
    return [r for r in snapshot.get("records", [])
            if r.get("source_id", "") == source_id]


# ------------------------------------------------------------------
# 流し読み（ストリーミング）収集：check / restore のメモリ改良（v0.3.0）
#
# collect_records は全レコードの dict（抜粋つき）を一度に抱えるため、
# 件数が増えると最大メモリが大きくなる。check と restore は、照合に
# 必要な項目（キー・ハッシュ・出典・題）だけを1レコードずつ流して
# 処理すれば足りるので、こちらを使う。レコードの分割の仕方とキーの
# 作り方は collect_source_records と完全に同じにしてあり、自動テスト
# で一致を確認している。
# ------------------------------------------------------------------

def _json_title_of(obj):
    """引き出し係 split_json_records の題の付け方と同じ。"""
    if isinstance(obj, dict):
        for key in ("id", "name", "title", "item"):
            if obj.get(key):
                return str(obj[key])
    return ""


def _iter_split_json_records(data):
    """引き出し係 split_json_records と同じ (locator, title, body) を
    1件ずつ生成する（結果のリストを一度に作らない）。

    渡された data は、この関数が読み終わった要素から順に手放す
    （リストの要素を None に置き換える）。呼び出し側が json.load
    直後の専有データだけを渡す前提で、ピークのメモリを抑えるため
    の措置。
    """
    if isinstance(data, list):
        for i in range(len(data)):
            item = data[i]
            data[i] = None
            yield (f"[{i}]", _json_title_of(item),
                   json.dumps(item, ensure_ascii=False))
    elif isinstance(data, dict):
        for key, value in data.items():
            if isinstance(value, list):
                for i in range(len(value)):
                    item = value[i]
                    value[i] = None
                    yield (f"{key}[{i}]", _json_title_of(item),
                           json.dumps(item, ensure_ascii=False))
            else:
                yield (key, str(key),
                       json.dumps({key: value}, ensure_ascii=False))
    else:
        yield ("(全体)", "", json.dumps(data, ensure_ascii=False))


def _iter_source_tuples(source):
    """1ソース分の (path, locator, title, body) を1件ずつ生成する。

    json 形式はファイルを読み、レコード分割を生成式で行う。それ以外
    の形式は引き出し係の読み込み（ソース単位）を使い、結果を順に
    渡す。どちらの場合も、読み込みの失敗は最初の1件を出す前に起きる
    （collect_records と同じく、失敗したソースは丸ごと対象外になる）。
    """
    hk = load_hikidashi()
    if source.get("kind", "json") != "json":
        yield from hk.load_source_records(source)
        return
    rel = source["path"]
    abspath = resolve(rel)
    if not os.path.exists(abspath):
        raise FileNotFoundError(rel)
    with open(abspath, encoding="utf-8") as f:
        data = json.load(f)
    for locator, title, body in _iter_split_json_records(data):
        yield (rel, locator, title, body)


def iter_source_records(source, light=False, want_keys=None):
    """1ソース分のレコード dict を1件ずつ生成する。

    collect_source_records と同じ形・同じキーを返すが、全件をリスト
    にためない。light=True では抜粋を作らない（check 用）。want_keys
    を渡すと、そのキー以外のレコードは抜粋を作らずに渡す（restore
    用：根拠にあるレコードだけ抜粋が要る）。
    """
    hk = load_hikidashi()
    label = source.get("label", source.get("id", ""))
    source_id = source.get("id", "")
    for path, locator, title, body in _iter_source_tuples(source):
        key = f"{source_id}|{path}|{locator}"
        if hk.looks_personal(body):
            yield {
                "key": key,
                "source_id": source_id,
                "source_label": label,
                "path": path,
                "locator": locator,
                "title": "",
                "sha256": sha256_text(body),
                "excerpt": "",
                "guarded": True,
            }
            continue
        excerpt = ""
        if not light and (want_keys is None or key in want_keys):
            excerpt = hk.excerpt_around(body, [])
        yield {
            "key": key,
            "source_id": source_id,
            "source_label": label,
            "path": path,
            "locator": locator,
            "title": title,
            "sha256": sha256_text(body),
            "excerpt": excerpt,
            "guarded": False,
        }


def iter_snapshot_records(snapshot, vault, _seen=None):
    """スナップショットのレコードを、世代参照をたどりながら1件ずつ
    生成する（materialize_snapshot のように全件のリストは作らない）。
    参照のたどり方と、参照先をソース単位で絞る条件は
    materialize_snapshot と同じ。
    """
    if snapshot is None:
        return
    if isinstance(snapshot.get("records"), list):
        yield from snapshot["records"]
        return
    groups = snapshot.get("record_groups")
    if not isinstance(groups, list):
        return
    _seen = set(_seen or [])
    snapshots = (vault or {}).get("snapshots", [])
    for group in groups:
        if isinstance(group.get("records"), list):
            yield from group["records"]
            continue
        ref = group.get("records_from_snapshot")
        if not isinstance(ref, int) or ref in _seen \
                or not (0 <= ref < len(snapshots)):
            continue
        source_id = group.get("source_id", "")
        for record in iter_snapshot_records(
                snapshots[ref], vault, _seen | {ref}):
            if record.get("source_id", "") == source_id:
                yield record


def build_snapshot(config, label="", previous=None, previous_index=None):
    """スナップショットを作る。戻り値は (保存用, 展開済み) の組。

    前回スナップショットがあり、ソースの実ファイル指紋が一致する場合は
    そのソースのレコードを再解析しない。保存用では再利用したソースの
    レコード実体を持たず、前回スナップショットへの参照だけを置くため、
    台帳も前回分を丸ごと写さない。展開済みは従来どおり records を持つ。
    """
    records = []
    record_groups = []
    fingerprints = {}
    excluded = 0
    errors = []
    searched = []
    reused_sources = []
    reloaded_sources = []
    previous_fingerprints = (previous or {}).get("source_fingerprints", {})
    for source in config.get("sources", []):
        source_id = source.get("id", "")
        label_for_source = source.get("label", source_id)
        fingerprint = source_fingerprint(source)
        fingerprints[source_id] = fingerprint
        previous_fingerprint = previous_fingerprints.get(source_id)
        can_reuse = bool(
            previous is not None and previous_index is not None
            and fingerprint.get("complete")
            and previous_fingerprint
            and previous_fingerprint.get("complete")
            and previous_fingerprint.get("digest") == fingerprint.get("digest"))
        if can_reuse:
            source_records = _records_for_source(previous, source_id)
            records.extend(source_records)
            excluded += sum(1 for r in source_records if r.get("guarded"))
            searched.append(label_for_source)
            reused_sources.append(source_id)
            record_groups.append({
                "source_id": source_id,
                "records_from_snapshot": previous_index,
                "record_count": len(source_records),
            })
            continue
        try:
            source_records, source_excluded = collect_source_records(source)
        except Exception as e:
            errors.append(f"{label_for_source}: {e}")
            record_groups.append({
                "source_id": source_id,
                "records": [],
                "record_count": 0,
                "error": str(e),
            })
            continue
        records.extend(source_records)
        excluded += source_excluded
        searched.append(label_for_source)
        reloaded_sources.append(source_id)
        record_groups.append({
            "source_id": source_id,
            "records": source_records,
            "record_count": len(source_records),
        })
    base = {
        "tool": TOOL_NAME,
        "version": VERSION,
        "label": label,
        "taken_at": now_text(),
        "record_count": len(records),
        "excluded_count": excluded,
        "searched_sources": searched,
        "errors": errors,
        "source_fingerprints": fingerprints,
        "incremental": {
            "reused_sources": reused_sources,
            "reloaded_sources": reloaded_sources,
            "reused_record_count": sum(
                g.get("record_count", 0) for g in record_groups
                if "records_from_snapshot" in g),
        },
    }
    storage = dict(base)
    storage["record_groups"] = record_groups
    materialized = dict(base)
    materialized["record_groups"] = record_groups
    materialized["records"] = records
    return storage, materialized


def take_snapshot(config, label=""):
    _storage, materialized = build_snapshot(config, label=label)
    return materialized


def vault_path(config, override=None):
    if override:
        return override
    rel = config.get("vault", "tsunagi-tool/vault.json")
    return resolve(rel)


def load_vault(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("snapshots"), list):
            return data
    return {"snapshots": []}


def save_vault(path, vault):
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(vault, f, ensure_ascii=False, indent=2)


def materialize_snapshot(snapshot, vault, _seen=None):
    """保存用の参照入りスナップショットを、records 入りの形へ展開する。"""
    if snapshot is None:
        return None
    if isinstance(snapshot.get("records"), list):
        return snapshot
    groups = snapshot.get("record_groups")
    if not isinstance(groups, list):
        return dict(snapshot, records=[])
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
        referenced = materialize_snapshot(
            snapshots[ref], vault, _seen | {ref})
        records.extend(_records_for_source(
            referenced, group.get("source_id", "")))
    materialized = dict(snapshot)
    materialized["records"] = records
    return materialized


def append_snapshot(config, label="", path=None):
    path = path or vault_path(config)
    vault = load_vault(path)
    previous = latest_snapshot(vault)
    previous_index = len(vault.get("snapshots", [])) - 1 \
        if previous is not None else None
    storage, materialized = build_snapshot(
        config, label=label, previous=previous,
        previous_index=previous_index)
    vault["snapshots"].append(storage)
    save_vault(path, vault)
    return materialized, path


def latest_snapshot(vault):
    snaps = vault.get("snapshots", [])
    if not snaps:
        return None
    return materialize_snapshot(snaps[-1], vault)


# ------------------------------------------------------------------
# 検索（引き出し係へそのまま委ねる）
# ------------------------------------------------------------------

def search_records(config, keywords, source_ids=None, mode="and"):
    hk = load_hikidashi()
    return hk.search(config, keywords, source_ids=source_ids, mode=mode)


def render_search_sheet(result):
    hk = load_hikidashi()
    return hk.render_sheet(result)


# ------------------------------------------------------------------
# 2. 食い違いの検出
# ------------------------------------------------------------------

def check_mirrors(config):
    """写しの照合：同じ記録の写しであるべきファイル同士の一致点検。"""
    groups = []
    for group in config.get("mirrors", []):
        name = group.get("name", "")
        paths = group.get("paths", [])
        entries = []
        for rel in paths:
            abspath = resolve(rel)
            if os.path.exists(abspath):
                entries.append({"path": rel, "exists": True,
                                "sha256": sha256_file(abspath)})
            else:
                entries.append({"path": rel, "exists": False,
                                "sha256": ""})
        hashes = {e["sha256"] for e in entries if e["exists"]}
        missing = [e["path"] for e in entries if not e["exists"]]
        if missing:
            status = "不足"
        elif len(hashes) > 1:
            status = "食い違い"
        elif entries:
            status = "一致"
        else:
            status = "対象なし"
        groups.append({
            "name": name,
            "status": status,
            "entries": entries,
            "missing": missing,
        })
    return groups


def check_drift(config, vault):
    """時点の照合：最新のスナップショットと現在の実物のレコード照合。

    v0.3.0 からは流し読み方式。スナップショット側は世代参照のまま
    1件ずつたどって軽い索引（キー→ハッシュと出典）だけを残し、
    実物側も1ソースずつ流し読みして照合する。全レコードの dict
    （抜粋つき）を一度に抱えないため、件数が多くても最大メモリを
    抑えられる。申告の内容（変更・消失・追加の切り分け）は従来と
    同じ。
    """
    snaps = vault.get("snapshots", [])
    if not snaps:
        return None
    snap = snaps[-1]
    old = {}
    for r in iter_snapshot_records(snap, vault):
        old[r["key"]] = (r["sha256"], r["path"], r["locator"],
                         r["title"], r["source_label"])
    new_hash = {}
    new_meta = {}
    for source in config.get("sources", []):
        try:
            for rec in iter_source_records(source, light=True):
                key = rec["key"]
                new_hash[key] = rec["sha256"]
                if key not in old or old[key][0] != rec["sha256"]:
                    new_meta[key] = rec
        except Exception:
            continue
    common = set(old) & set(new_hash)
    changed = []
    for key in sorted(common):
        if old[key][0] != new_hash[key]:
            m = new_meta[key]
            changed.append({
                "key": key,
                "path": m["path"],
                "locator": m["locator"],
                "title": m["title"],
                "source_label": m["source_label"],
                "before_sha256": old[key][0],
                "after_sha256": new_hash[key],
            })
    missing = [{
        "key": key,
        "path": old[key][1],
        "locator": old[key][2],
        "title": old[key][3],
        "source_label": old[key][4],
    } for key in sorted(set(old) - set(new_hash))]
    added = [{
        "key": key,
        "path": new_meta[key]["path"],
        "locator": new_meta[key]["locator"],
        "title": new_meta[key]["title"],
        "source_label": new_meta[key]["source_label"],
    } for key in sorted(set(new_hash) - set(old))]
    return {
        "snapshot_label": snap.get("label", ""),
        "snapshot_taken_at": snap.get("taken_at", ""),
        "changed": changed,
        "missing": missing,
        "added": added,
        "unchanged_count": len(common) - len(changed),
    }


def run_check(config, vault):
    mirrors = check_mirrors(config)
    drift = check_drift(config, vault)
    mirror_bad = sum(1 for g in mirrors if g["status"] in ("食い違い", "不足"))
    drift_bad = 0
    if drift is not None:
        drift_bad = (len(drift["changed"]) + len(drift["missing"])
                     + len(drift["added"]))
    return {
        "tool": TOOL_NAME,
        "version": VERSION,
        "checked_at": now_text(),
        "mirrors": mirrors,
        "drift": drift,
        "unresolved_count": mirror_bad + drift_bad,
    }


def render_check_report(res):
    lines = []
    lines.append("# 食い違い点検レポート（記録つなぎ係）")
    lines.append("")
    lines.append(f"- 点検日時: {res['checked_at']}")
    lines.append(f"- 未解消の申告: {res['unresolved_count']}件")
    lines.append("")
    lines.append("## 写しの照合")
    if not res["mirrors"]:
        lines.append("照合する写しの組は登録されていません。")
    for g in res["mirrors"]:
        lines.append(f"- {g['name']}: {g['status']}")
        for e in g["entries"]:
            mark = e["sha256"][:12] if e["exists"] else "見当たりません"
            lines.append(f"  - {e['path']}（{mark}）")
    lines.append("")
    lines.append("## 時点の照合")
    drift = res["drift"]
    if drift is None:
        lines.append("スナップショットがまだありません。"
                     "先に snapshot を実行してください。")
    else:
        lines.append(f"- 比較元: {drift['snapshot_taken_at']}"
                     f"（{drift['snapshot_label'] or 'ラベルなし'}）")
        lines.append(f"- 変わっていない記録: {drift['unchanged_count']}件")
        lines.append(f"- 変更: {len(drift['changed'])}件")
        for r in drift["changed"]:
            lines.append(f"  - {r['path']}（{r['locator']}）"
                         f"／{r['source_label']}")
        lines.append(f"- 消失: {len(drift['missing'])}件")
        for r in drift["missing"]:
            lines.append(f"  - {r['path']}（{r['locator']}）"
                         f"／{r['source_label']}")
        lines.append(f"- 追加: {len(drift['added'])}件")
        for r in drift["added"]:
            lines.append(f"  - {r['path']}（{r['locator']}）"
                         f"／{r['source_label']}")
    lines.append("")
    lines.append("この道具は申告までです。食い違いをどちらに合わせて"
                 "直すかの判断は、外のモデルや人が担います。")
    return "\n".join(lines)

# ------------------------------------------------------------------
# 3. 引き継ぎシートと復元
# ------------------------------------------------------------------

def load_state(path):
    """引き継ぎ帳と同じ形式の作業状態JSONを読む。"""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    state = {}
    for key in ("date", "owner", "title"):
        state[key] = str(data.get(key, ""))
    for key in ("done", "pending", "cautions", "next"):
        value = data.get(key, [])
        state[key] = value if isinstance(value, list) else []
    return state


def build_handoff(state, snap, check):
    """作業状態＋根拠一覧を1枚の引き継ぎシートに固める。"""
    basis = [{
        "key": r["key"],
        "source_label": r["source_label"],
        "path": r["path"],
        "locator": r["locator"],
        "title": r["title"],
        "sha256": r["sha256"],
    } for r in (snap["records"] if snap else []) if not r["guarded"]]
    excluded = snap["excluded_count"] if snap else 0
    lines = []
    lines.append(f"# 引き継ぎシート — {state.get('title', '')}")
    lines.append(f"- 日付：{state.get('date', '')}")
    lines.append(f"- 担当：{state.get('owner', '')}")
    lines.append(f"- 作成：{TOOL_NAME} v{VERSION}（{now_text()}）")
    lines.append("")
    for heading, key in (("済んだ事", "done"), ("途中な事", "pending"),
                         ("注意", "cautions"), ("次にやる事", "next")):
        lines.append(f"## {heading}")
        items = state.get(key, [])
        if not items:
            lines.append("（なし）")
        for item in items:
            lines.append(f"- {item}")
        lines.append("")
    lines.append("## 記録の状態")
    if snap is None:
        lines.append("スナップショットがありません。"
                     "根拠一覧は空です（推測で埋めません）。")
    else:
        lines.append(f"- スナップショット: {snap['taken_at']}"
                     f"（{snap['label'] or 'ラベルなし'}）")
        lines.append(f"- 保管した記録: {snap['record_count']}件"
                     f"（出典とハッシュ付き）")
        lines.append(f"- 除外した記録: {excluded}件"
                     "（個人情報らしい内容を含むため、根拠に含めません）")
        if snap["errors"]:
            lines.append(f"- 読めなかった場所: "
                         f"{'、'.join(snap['errors'])}")
    lines.append(f"- 未解消の食い違い: "
                 f"{check['unresolved_count'] if check else '未点検'}件")
    lines.append("")
    lines.append("## 根拠一覧")
    lines.append("再開時の復元は、この一覧の出典とハッシュで照合します。")
    lines.append("")
    lines.append("```json")
    lines.append(json.dumps(basis, ensure_ascii=False, indent=2))
    lines.append("```")
    lines.append("")
    lines.append("## 復元の手順")
    lines.append("1. このシートを restore に渡すと、根拠一覧の記録を"
                 "現在の実物と照合し、変わっていない物は出典つきで"
                 "復元し、変わった物・消えた物は申告します。")
    lines.append("2. 申告が出た記録は、現在の実物を正として読み直して"
                 "ください（この道具は直しません）。")
    lines.append("3. 作業状態ファイルその物が壊れた・消えた場合は、"
                 "復旧係の手順で復旧してから、このシートで照合します。")
    return "\n".join(lines), basis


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


def restore(sheet_text, config):
    """根拠一覧を現在の実物と照合し、出典つきで復元する。

    v0.3.0 からは流し読み方式。実物側を1ソースずつ流し読みし、
    根拠にあるキーのレコードだけを残す。全レコードを一度に抱え
    ないため、件数が多くても最大メモリを抑えられる。申告の内容
    （復元・変更・消失の切り分け）は従来と同じ。
    """
    basis = parse_handoff_sheet(sheet_text)
    want = {item["key"] for item in basis}
    current_index = {}
    errors = []
    for source in config.get("sources", []):
        label = source.get("label", source.get("id", ""))
        try:
            for rec in iter_source_records(source, want_keys=want):
                if rec["key"] in want:
                    # 照合に要るのはハッシュと抜粋だけ（レコード dict
                    # 全体は残さない）
                    current_index[rec["key"]] = (rec["sha256"],
                                                 rec["excerpt"])
        except Exception as e:
            errors.append(f"{label}: {e}")
    restored, changed, missing = [], [], []
    for item in basis:
        cur = current_index.get(item["key"])
        if cur is None:
            missing.append(item)
        elif cur[0] != item["sha256"]:
            changed.append({
                "basis": item,
                "current_sha256": cur[0],
                "current_excerpt": cur[1],
            })
        else:
            restored.append({
                "basis": item,
                "excerpt": cur[1],
            })
    return {
        "tool": TOOL_NAME,
        "version": VERSION,
        "restored_at": now_text(),
        "basis_count": len(basis),
        "restored": restored,
        "changed": changed,
        "missing": missing,
        "errors": errors,
    }


def render_restore_report(res):
    lines = []
    lines.append("# 復元レポート（記録つなぎ係）")
    lines.append("")
    lines.append(f"- 復元日時: {res['restored_at']}")
    lines.append(f"- 根拠の記録: {res['basis_count']}件")
    lines.append(f"- 復元できた記録: {len(res['restored'])}件")
    lines.append(f"- 変わっていた記録: {len(res['changed'])}件")
    lines.append(f"- 消えていた記録: {len(res['missing'])}件")
    if res["errors"]:
        lines.append(f"- 読めなかった場所: {'、'.join(res['errors'])}")
    lines.append("")
    lines.append("## 復元できた記録（出典つき）")
    if not res["restored"]:
        lines.append("ありません。")
    for i, item in enumerate(res["restored"], start=1):
        b = item["basis"]
        lines.append(f"### 記録{i}: {b['title'] or '（無題）'}")
        lines.append(f"- 出典: {b['path']}（{b['locator']}）"
                     f"／{b['source_label']}")
        lines.append(f"- 抜粋: {item['excerpt']}")
        lines.append("")
    if res["changed"]:
        lines.append("## 変わっていた記録（現在の実物を正としてください）")
        for item in res["changed"]:
            b = item["basis"]
            lines.append(f"- {b['path']}（{b['locator']}）"
                         f"／{b['source_label']}")
            lines.append(f"  - 現在の抜粋: {item['current_excerpt']}")
        lines.append("")
    if res["missing"]:
        lines.append("## 消えていた記録")
        for b in res["missing"]:
            lines.append(f"- {b['path']}（{b['locator']}）"
                         f"／{b['source_label']}")
        lines.append("")
    return "\n".join(lines)


# ------------------------------------------------------------------
# CLI
# ------------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(description="記録つなぎ係 v" + VERSION)
    parser.add_argument("--config", default=None, help="設定ファイルの場所")
    parser.add_argument("--vault", default=None, help="台帳の場所")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_snap = sub.add_parser("snapshot", help="出典つきの保管台帳に写し取る")
    p_snap.add_argument("--label", default="", help="スナップショットのメモ")

    p_search = sub.add_parser("search", help="記録を出典つきで引く")
    p_search.add_argument("--query", nargs="+", required=True)
    p_search.add_argument("--source", nargs="*", default=None)
    p_search.add_argument("--mode", choices=["and", "or"], default="and")
    p_search.add_argument("--json", action="store_true")
    p_search.add_argument("--out", default=None)

    p_check = sub.add_parser("check", help="写しと時点の食い違いを点検する")
    p_check.add_argument("--json", action="store_true")
    p_check.add_argument("--out", default=None)

    p_hand = sub.add_parser("handoff", help="引き継ぎシートを作る")
    p_hand.add_argument("--state", required=True, help="作業状態JSON")
    p_hand.add_argument("--out", default=None)

    p_res = sub.add_parser("restore", help="引き継ぎシートから復元する")
    p_res.add_argument("--sheet", required=True, help="引き継ぎシート")
    p_res.add_argument("--json", action="store_true")
    p_res.add_argument("--out", default=None)

    args = parser.parse_args(argv)
    config = load_config(args.config)
    vpath = vault_path(config, args.vault)

    if args.cmd == "snapshot":
        snap, path = append_snapshot(config, label=args.label, path=vpath)
        print(f"スナップショットを台帳へ追加しました: {path}")
        print(f"- 時刻: {snap['taken_at']}"
              f"（{snap['label'] or 'ラベルなし'}）")
        print(f"- 保管した記録: {snap['record_count']}件")
        print(f"- 除外した記録: {snap['excluded_count']}件"
              "（個人情報らしい内容を含むため）")
        inc = snap.get("incremental") or {}
        if inc.get("reused_sources"):
            print(f"- 増分再利用: {len(inc['reused_sources'])}ソース"
                  f"／{inc.get('reused_record_count', 0)}件"
                  "（変わっていない記録は写し直していません）")
        for e in snap["errors"]:
            print(f"- 読めなかった場所: {e}")
        return 0

    if args.cmd == "search":
        result = search_records(config, args.query, source_ids=args.source,
                                mode=args.mode)
        text = (json.dumps(result, ensure_ascii=False, indent=2)
                if args.json else render_search_sheet(result))
        print(text)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as f:
                f.write(text + "\n")
        return 0

    if args.cmd == "check":
        vault = load_vault(vpath)
        res = run_check(config, vault)
        text = (json.dumps(res, ensure_ascii=False, indent=2)
                if args.json else render_check_report(res))
        print(text)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as f:
                f.write(text + "\n")
        return 0

    if args.cmd == "handoff":
        state = load_state(args.state)
        vault = load_vault(vpath)
        snap = latest_snapshot(vault)
        check = run_check(config, vault)
        sheet, _basis = build_handoff(state, snap, check)
        print(sheet)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as f:
                f.write(sheet + "\n")
        return 0

    if args.cmd == "restore":
        with open(args.sheet, encoding="utf-8") as f:
            sheet_text = f.read()
        res = restore(sheet_text, config)
        text = (json.dumps(res, ensure_ascii=False, indent=2)
                if args.json else render_restore_report(res))
        print(text)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as f:
                f.write(text + "\n")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
