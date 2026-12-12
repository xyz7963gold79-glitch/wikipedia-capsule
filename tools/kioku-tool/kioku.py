#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
記憶係（kioku-tool）v0.1.0

エージェントAIの「継続記憶」を担う道具です。APIのモデルは往復の合間に
知識や記憶を持ち続けられないため、対話や作業のたびに「何が決まり、
何を学び、相手が何と言ったか」をこちらから渡し直す必要があります。
記憶係は、その記憶を出典つきでしまい、要る時に出典つきで引き出し、
対話の開始時に渡す「知識パック」を自動で組む所までを担います。

既存の「記憶の棚」（kioku_tana.py、題名・タグ・本文を棚JSONへしまう
単純な道具）とは別系統の本格版です。棚は「覚えの置き場」、記憶係は
「相手・対象ごとの継続記憶の台帳」という役割の違いがあります。

できること:
1. remember ― 事実・学び・決定・注意・メモを、出典と日時つきで
   記憶にしまう。同じ内容（本文の正規化一致＋同じ相手・対象）が
   既にあれば、重複として申告し、二重にはしまわない。
2. recall ― 話題に合う記憶を、キーワードの一致と新しさで順位付け
   して、出典つきで引き出す。
3. brief ― 対話や作業の開始時に渡す「知識パック」を自動で組む。
   相手・対象ごとに、直近の要点・決定事項・注意点・話題に関連する
   記憶を、出典つきで1枚にまとめる。
4. forget ― 持ち主の指示で記憶を消す。消した事自体（ID・日時・理由・
   元の本文のハッシュ）は墓碑（tombstone）として記録に残す。
5. export ― 記憶の棚卸しを、記録つなぎ係（tsunagi-tool）の
   スナップショット形式（vault JSON）で書き出す。記録つなぎ係の
   台帳として読み込める形にする。

個人情報ガード:
- メールアドレス・電話番号らしい文字列を含む記憶は「guarded」と
  して印を付け、recall の結果や brief（要約側）には本文を出さず、
  件数だけを示す（記録つなぎ係・引き出し係と同じ線引き）。
- export では、guarded な記憶は抜粋を空にし、ハッシュだけを残す
  （記録つなぎ係のスナップショット形式の扱いに合わせる）。

AIその物の知能は入っていません。入っているのは「出典つきでしまう」
「重複を申告する」「出典つきで引く」「消した事を残す」という
役割の手順です。記憶の内容の判断は、外のモデルや人が担います。

使い方:
  python3 kioku.py remember --text 本文 --source 出典 [--subject 相手] [--kind fact] [--tags a,b]
  python3 kioku.py recall --query 話題 [--subject 相手] [--limit 10] [--json]
  python3 kioku.py brief --subject 相手 [--topic 話題] [--out pack.md]
  python3 kioku.py forget --id m-0001 [--reason 理由]
  python3 kioku.py list [--subject 相手] [--kind decision]
  python3 kioku.py export --out vault.json [--label メモ]
  python3 kioku.py stats

記憶置き場（store）は JSON ファイルです。場所は config.json の
store で指定します（このフォルダ起点の相対パス）。--store で
差し替えられます。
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
VERSION = "0.1.0"
TOOL_NAME = "記憶係"

KINDS = ("fact", "learning", "decision", "caution", "note")
KIND_LABELS = {
    "fact": "事実",
    "learning": "学び",
    "decision": "決定",
    "caution": "注意",
    "note": "メモ",
}

# 個人情報らしい内容の判定（引き出し係と同じ線引き：連絡先は扱わない）
GUARD_PATTERNS = [
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    re.compile(r"0\d{1,4}-\d{1,4}-\d{4}"),
    re.compile(r"0\d{9,10}"),
]

EXCERPT_LIMIT = 400


def now_text():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def looks_personal(text):
    return any(p.search(text or "") for p in GUARD_PATTERNS)


def normalize(text):
    """重複判定用の正規化（空白・改行を全て除き、英字は小文字化）。

    日本語の文では改行や空白の有無で意味が変わらないため、空白類は
    全部取り除いて比べる。言い回しの違いまでは同一とみなさない。
    """
    return re.sub(r"\s+", "", (text or "")).lower()


def load_config(path=None):
    path = path or os.path.join(HERE, "config.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return {"store": "memory.json"}


def store_path(config, override=None):
    if override:
        return override if os.path.isabs(override) else os.path.join(HERE, override)
    rel = config.get("store", "memory.json")
    return rel if os.path.isabs(rel) else os.path.join(HERE, rel)


def empty_store():
    return {
        "tool": TOOL_NAME,
        "version": VERSION,
        "created_at": now_text(),
        "updated_at": now_text(),
        "next_seq": 1,
        "memories": [],
        "tombstones": [],
    }


def load_store(path, create=False):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or not isinstance(data.get("memories"), list):
            raise ValueError(f"記憶置き場の形式が違います: {path}")
        data.setdefault("tombstones", [])
        data.setdefault("next_seq", len(data["memories"]) + 1)
        return data
    if create:
        return empty_store()
    raise FileNotFoundError(f"記憶置き場がありません: {path}")


def save_store(path, store):
    store["updated_at"] = now_text()
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(store, f, ensure_ascii=False, indent=2)


# ------------------------------------------------------------------
# 1. remember（出典つきでしまう／重複は申告）
# ------------------------------------------------------------------

def dup_key(text, subject):
    return sha256_text(normalize(text) + "|" + normalize(subject))


def remember(store, text, source, subject="", kind="fact", tags=None):
    """記憶をしまう。戻り値は (record, duplicate_of)。

    duplicate_of が None でない場合は重複であり、store には追加
    されていない（申告だけを行う）。
    """
    text = (text or "").strip()
    if not text:
        raise ValueError("本文が空です")
    if kind not in KINDS:
        raise ValueError(f"種別が違います: {kind}（使えるのは {', '.join(KINDS)}）")
    key = dup_key(text, subject)
    for m in store["memories"]:
        if m.get("dup_key") == key:
            return m, m
    seq = int(store.get("next_seq", 1))
    record = {
        "id": f"m-{seq:04d}",
        "kind": kind,
        "text": text,
        "source": (source or "").strip(),
        "subject": (subject or "").strip(),
        "tags": [t.strip() for t in (tags or []) if t and t.strip()],
        "recorded_at": now_text(),
        "seq": seq,
        "sha256": sha256_text(text),
        "dup_key": key,
        "guarded": bool(looks_personal(text) or looks_personal(source)),
    }
    store["memories"].append(record)
    store["next_seq"] = seq + 1
    return record, None


# ------------------------------------------------------------------
# 2. recall（キーワード＋新しさで順位付け、出典つき）
# ------------------------------------------------------------------

def tokenize(query):
    """検索語を語に分ける。長い語は文字バイグラムも弱い語として足す。"""
    raw = re.split(r"[\s、。，・／/／|｜]+", query or "")
    terms = []
    for tok in raw:
        tok = tok.strip()
        if not tok:
            continue
        terms.append((tok, 1.0))
        if len(tok) >= 5:
            for i in range(len(tok) - 1):
                terms.append((tok[i:i + 2], 0.25))
    return terms


def match_score(memory, terms):
    """語ごとの一致点。タグ一致＞相手・対象一致＞本文一致。"""
    text = memory.get("text", "")
    subject = memory.get("subject", "")
    tags = memory.get("tags", [])
    score = 0.0
    matched = []
    for term, weight in terms:
        hit = 0.0
        if any(term in t for t in tags):
            hit = 3.0
        elif term in subject:
            hit = 2.0
        elif term in text:
            hit = 1.0
        if hit:
            score += hit * weight
            if weight == 1.0:
                matched.append(term)
    return score, matched


def recall(store, query, subject=None, limit=10):
    """話題に合う記憶を引く。戻り値は (hits, guarded_count)。

    hits は各要素が {"memory", "score", "matched"} の辞書。
    順位は「キーワードの一致点が高い順、同点なら新しい順」。
    guarded な記憶は本文を出さないため、結果には含めず件数だけ返す。
    """
    terms = tokenize(query)
    hits = []
    guarded_count = 0
    for m in store["memories"]:
        if subject is not None and m.get("subject", "") != subject:
            continue
        score, matched = match_score(m, terms)
        if score <= 0:
            continue
        if m.get("guarded"):
            guarded_count += 1
            continue
        hits.append({"memory": m, "score": score, "matched": matched})
    hits.sort(key=lambda h: (h["score"], h["memory"].get("seq", 0)),
              reverse=True)
    return hits[:limit], guarded_count


def format_memory_line(m, with_source=True):
    head = f"[{KIND_LABELS.get(m.get('kind'), m.get('kind'))}] {m.get('text', '')}"
    if with_source:
        src = m.get("source", "")
        when = (m.get("recorded_at", "") or "")[:10]
        tail = f"（出典：{src}" if src else "（出典：なし"
        if when:
            tail += f"／{when}"
        tail += "）"
        head += tail
    return head


# ------------------------------------------------------------------
# 3. brief（知識パックを自動で組む）
# ------------------------------------------------------------------

def brief(store, subject, topic=None, recent_limit=8, related_limit=8):
    """相手・対象ごとの知識パック（Markdown）を組んで返す。

    構成：直近の要点／決定事項／注意点／（話題があれば）関連する記憶。
    guarded な記憶は本文を出さず、末尾で件数だけを示す。
    """
    mine = [m for m in store["memories"]
            if m.get("subject", "") == subject]
    guarded_count = sum(1 for m in mine if m.get("guarded"))
    visible = [m for m in mine if not m.get("guarded")]
    by_new = sorted(visible, key=lambda m: m.get("seq", 0), reverse=True)

    lines = []
    lines.append(f"# 知識パック ― {subject}")
    lines.append("")
    lines.append(f"生成：{TOOL_NAME} v{VERSION}（brief）／{now_text()}")
    lines.append(f"相手・対象：{subject}")
    lines.append("")

    def section(title, items, empty_note):
        lines.append(f"## {title}")
        lines.append("")
        if items:
            for m in items:
                lines.append(f"- {format_memory_line(m)}")
        else:
            lines.append(f"- {empty_note}")
        lines.append("")

    section("直近の要点", by_new[:recent_limit],
            "（この相手・対象の記憶はまだありません）")
    section("決定事項",
            [m for m in by_new if m.get("kind") == "decision"],
            "（決定事項の記憶はまだありません）")
    section("注意点",
            [m for m in by_new if m.get("kind") == "caution"],
            "（注意点の記憶はまだありません）")

    if topic:
        hits, g_all = recall(store, topic, subject=None,
                              limit=related_limit)
        lines.append(f"## 関連する記憶（話題：{topic}）")
        lines.append("")
        if hits:
            for h in hits:
                m = h["memory"]
                subj = m.get("subject", "")
                prefix = f"（{subj}）" if subj and subj != subject else ""
                lines.append(f"- {prefix}{format_memory_line(m)}")
        else:
            lines.append("- （話題に合う記憶は見つかりませんでした）")
        lines.append("")
        guarded_count += g_all

    if guarded_count:
        lines.append(
            f"（個人情報らしい記憶 {guarded_count} 件は、本文を出さず"
            "件数だけを示しています）")
        lines.append("")
    return "\n".join(lines)


# ------------------------------------------------------------------
# 4. forget（消す。消した事自体は記録に残す）
# ------------------------------------------------------------------

def forget(store, memory_id, reason=""):
    """記憶を消し、墓碑を残す。戻り値は墓碑。無ければ None。"""
    for i, m in enumerate(store["memories"]):
        if m.get("id") == memory_id:
            gone = store["memories"].pop(i)
            tomb = {
                "id": gone.get("id"),
                "subject": gone.get("subject", ""),
                "kind": gone.get("kind", ""),
                "sha256": gone.get("sha256", ""),
                "recorded_at": gone.get("recorded_at", ""),
                "forgotten_at": now_text(),
                "reason": (reason or "").strip(),
            }
            store.setdefault("tombstones", []).append(tomb)
            return tomb
    return None


# ------------------------------------------------------------------
# 5. export（記録つなぎ係のスナップショット形式で書き出す）
# ------------------------------------------------------------------

def export_snapshot(store, store_display_path, label=""):
    """記憶の棚卸しを、記録つなぎ係の vault 形式で返す。

    vault = {"snapshots": [snapshot]}、snapshot は records を直接持つ
    展開済みの形。レコードの項目（key / source_id / source_label /
    path / locator / title / sha256 / excerpt / guarded）は
    記録つなぎ係の形式に合わせる。本文のハッシュは本文その物の
    SHA-256。guarded な記憶と墓碑は抜粋を出さない。
    """
    records = []
    excluded = 0
    for m in store["memories"]:
        guarded = bool(m.get("guarded") or looks_personal(m.get("text", "")))
        if guarded:
            excluded += 1
        flat = re.sub(r"\s+", " ", m.get("text", "")).strip()
        records.append({
            "key": f"kioku|{store_display_path}|#{m.get('id')}",
            "source_id": "kioku",
            "source_label": "記憶係の記憶置き場",
            "path": store_display_path,
            "locator": f"#{m.get('id')}",
            "title": "" if guarded else
                     f"{m.get('subject', '')}／{KIND_LABELS.get(m.get('kind'), '')}",
            "sha256": m.get("sha256") or sha256_text(m.get("text", "")),
            "excerpt": "" if guarded else flat[:EXCERPT_LIMIT],
            "guarded": guarded,
        })
    for t in store.get("tombstones", []):
        excluded += 1
        records.append({
            "key": f"kioku|{store_display_path}|#{t.get('id')}:forgotten",
            "source_id": "kioku",
            "source_label": "記憶係の記憶置き場",
            "path": store_display_path,
            "locator": f"#{t.get('id')}:forgotten",
            "title": "",
            "sha256": t.get("sha256", ""),
            "excerpt": "",
            "guarded": True,
        })
    snapshot = {
        "tool": TOOL_NAME,
        "version": VERSION,
        "format": "記録つなぎ係スナップショット互換（記憶係 export）",
        "label": label,
        "taken_at": now_text(),
        "record_count": len(records),
        "excluded_count": excluded,
        "searched_sources": ["記憶係の記憶置き場"],
        "errors": [],
        "records": records,
    }
    return {"snapshots": [snapshot]}


# ------------------------------------------------------------------
# CLI
# ------------------------------------------------------------------

def _load(args, create=False):
    config = load_config()
    path = store_path(config, args.store)
    return load_store(path, create=create), path


def cmd_remember(args):
    store, path = _load(args, create=True)
    tags = args.tags.split(",") if args.tags else []
    record, dup = remember(store, args.text, args.source,
                           subject=args.subject or "", kind=args.kind,
                           tags=tags)
    if dup is not None:
        print(f"重複の申告：同じ内容の記憶が既にあります"
              f"（{dup['id']}／{dup.get('recorded_at', '')}）。"
              "二重にはしまいませんでした。")
        return 0
    save_store(path, store)
    print(f"しまいました：{record['id']}"
          f"（{KIND_LABELS.get(record['kind'])}／相手・対象："
          f"{record['subject'] or 'なし'}／出典：{record['source'] or 'なし'}）")
    if record["guarded"]:
        print("※個人情報らしい内容を含むため、引き出しと要約では"
              "本文を出さず件数だけを示します。")
    return 0


def cmd_recall(args):
    store, _path = _load(args)
    hits, guarded_count = recall(store, args.query,
                                 subject=args.subject, limit=args.limit)
    if args.json:
        out = {
            "tool": TOOL_NAME,
            "version": VERSION,
            "query": args.query,
            "hits": [{
                "id": h["memory"]["id"],
                "kind": h["memory"]["kind"],
                "subject": h["memory"].get("subject", ""),
                "text": h["memory"].get("text", ""),
                "source": h["memory"].get("source", ""),
                "recorded_at": h["memory"].get("recorded_at", ""),
                "score": h["score"],
                "matched": h["matched"],
            } for h in hits],
            "guarded_count": guarded_count,
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    if not hits:
        print("合う記憶は見つかりませんでした（0件）。")
    for h in hits:
        print(f"- {format_memory_line(h['memory'])}")
    if guarded_count:
        print(f"（個人情報らしい記憶 {guarded_count} 件は本文を出していません）")
    return 0


def cmd_brief(args):
    store, _path = _load(args)
    text = brief(store, args.subject, topic=args.topic,
                 recent_limit=args.recent, related_limit=args.related)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"知識パックを書きました：{args.out}")
    else:
        print(text)
    return 0


def cmd_forget(args):
    store, path = _load(args)
    tomb = forget(store, args.id, reason=args.reason or "")
    if tomb is None:
        print(f"エラー: その ID の記憶はありません: {args.id}",
              file=sys.stderr)
        return 1
    save_store(path, store)
    print(f"消しました：{tomb['id']}（消した事は墓碑として記録に"
          f"残しました／{tomb['forgotten_at']}）")
    return 0


def cmd_list(args):
    store, _path = _load(args)
    items = store["memories"]
    if args.subject is not None:
        items = [m for m in items if m.get("subject", "") == args.subject]
    if args.kind:
        items = [m for m in items if m.get("kind") == args.kind]
    if not items:
        print("記憶はありません（0件）。")
        return 0
    for m in items:
        if m.get("guarded"):
            print(f"- {m['id']} [{KIND_LABELS.get(m.get('kind'))}] "
                  f"（個人情報らしい内容のため本文は出しません）"
                  f"（出典：{m.get('source', '')}／"
                  f"{(m.get('recorded_at', '') or '')[:10]}）")
        else:
            print(f"- {m['id']} {format_memory_line(m)}")
    tombs = store.get("tombstones", [])
    if tombs:
        print(f"（削除済み：{len(tombs)} 件。墓碑は stats で確認できます）")
    return 0


def cmd_export(args):
    store, path = _load(args)
    display = args.store or load_config().get("store", "memory.json")
    vault = export_snapshot(store, display, label=args.label or "")
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(vault, f, ensure_ascii=False, indent=2)
    snap = vault["snapshots"][0]
    print(f"書き出しました：{args.out}"
          f"（レコード {snap['record_count']} 件／"
          f"抜粋を出さない物 {snap['excluded_count']} 件）")
    return 0


def cmd_stats(args):
    store, _path = _load(args)
    mem = store["memories"]
    by_kind = {}
    by_subject = {}
    for m in mem:
        by_kind[m.get("kind")] = by_kind.get(m.get("kind"), 0) + 1
        s = m.get("subject", "") or "（対象なし）"
        by_subject[s] = by_subject.get(s, 0) + 1
    print(f"記憶：{len(mem)} 件／削除済み（墓碑）："
          f"{len(store.get('tombstones', []))} 件")
    print("種別：" + "、".join(
        f"{KIND_LABELS.get(k, k)} {v}" for k, v in sorted(by_kind.items())))
    print("相手・対象：" + "、".join(
        f"{k} {v}" for k, v in sorted(by_subject.items())))
    for t in store.get("tombstones", []):
        print(f"- 墓碑 {t['id']}：記録 {t.get('recorded_at', '')} → "
              f"削除 {t.get('forgotten_at', '')}"
              f"（理由：{t.get('reason') or 'なし'}）")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="kioku.py", description="記憶係 ― エージェントの継続記憶")
    parser.add_argument("--store", default=None,
                        help="記憶置き場のJSON（省略時は config.json の store）")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("remember", help="出典つきで記憶にしまう")
    p.add_argument("--text", required=True)
    p.add_argument("--source", required=True)
    p.add_argument("--subject", default="")
    p.add_argument("--kind", default="fact", choices=list(KINDS))
    p.add_argument("--tags", default="")
    p.set_defaults(func=cmd_remember)

    p = sub.add_parser("recall", help="話題に合う記憶を出典つきで引く")
    p.add_argument("--query", required=True)
    p.add_argument("--subject", default=None)
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_recall)

    p = sub.add_parser("brief", help="知識パックを組む")
    p.add_argument("--subject", required=True)
    p.add_argument("--topic", default=None)
    p.add_argument("--recent", type=int, default=8)
    p.add_argument("--related", type=int, default=8)
    p.add_argument("--out", default=None)
    p.set_defaults(func=cmd_brief)

    p = sub.add_parser("forget", help="記憶を消す（墓碑が残る）")
    p.add_argument("--id", required=True)
    p.add_argument("--reason", default="")
    p.set_defaults(func=cmd_forget)

    p = sub.add_parser("list", help="記憶の一覧")
    p.add_argument("--subject", default=None)
    p.add_argument("--kind", default=None, choices=list(KINDS) + [None])
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("export", help="記録つなぎ係形式で書き出す")
    p.add_argument("--out", required=True)
    p.add_argument("--label", default="")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("stats", help="記憶の集計と墓碑の確認")
    p.set_defaults(func=cmd_stats)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (FileNotFoundError, ValueError) as e:
        print(f"エラー: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
