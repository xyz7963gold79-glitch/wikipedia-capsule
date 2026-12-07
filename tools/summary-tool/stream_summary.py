#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""stream_summary.py — 要約係・ストリーム要約モジュール（自動インクリメンタル要約）

要約係（summary.py）の改良モジュールです。長い作業の記録を、1回で
全部渡すのではなく、進むたびに少しずつ（差分だけ）渡していくと、
前回の統合要約へ新しい分だけを自動で追加していきます。中断しても、
台帳が残っているので、別のセッション・別のプロセスから続きの差分を
そのまま追加できます。

【差分付加の規則（この道具が「自動でする事」の範囲）】
- 決まった事・未完了・経過メモは、項目ごとに照合し、統合要約に
  まだ無い物だけを追加します。既にある物は追加せず、「重複として
  除外した件数」として結果に返します。
- 「完了」として渡された項目は、未完了から取り除いて、決まった事へ
  移します（既に決まった事にある場合は移しません）。完了の処理は、
  同じチャンク内の新規追加より先に行います。
- 現在地・次の一手・注意は状態の項目なので、空でない新しい値が
  渡されたら、最新の値に置き換えます。
- 差分の塊（チャンク）には、呼び出し側が付けた目印（chunk_key）を
  記録できます。同じ目印のチャンクが再送された場合は、二重に追加
  せず、その旨を返します（通信の再試行で要約が壊れないための仕組み）。
- 各チャンクの内容の照合値（SHA-256）と、追加・除外・移動の件数を
  台帳に残します。後から「いつ・何が・どれだけ追加されたか」を
  追えます。

【正直な線引き】
- これは、文章を読み替えて短く言い換える（抽象的な）要約では
  ありません。渡された項目のうち、新しい物だけを選んで前回の要約へ
  足していく「差分の自動付加」です。言い換えや取捨選択はしません。
- 要約の質は、渡す側に依存します。大事な事を差分として渡し漏れれば、
  その分は要約に残りません。
- 会話や作業を勝手に読み取る機能はありません。渡された分だけが
  対象です（外部通信も行いません）。
- 統合要約は、元の記録の完全な代わりにはなりません。再開の手がかり
  です。

【台帳の互換】
- 統合要約は、要約係のチェックポイントと項目名・形が完全一致です
  （title／purpose／position／decisions／pending／next／caution）。
  export で、要約係の台帳（checkpoints.json）へ新しい番号の
  チェックポイントとして書き出せます。書き出した台帳は、そのまま
  要約係（summary.py）で読み戻せ、スナップショット係
  （snapshot.py）の import-summary でも取り込めます。
- 逆に、要約係の既存チェックポイントからストリームを始められます
  （create --from-checkpoint）。

【設計の鉄則：個人データは扱いません】
要約係と同じく、項目にメールアドレス・電話番号らしい文字列が
入っていたら、追加を止めます（台帳は書き換えません）。

使い方：
  python3 stream_summary.py create --title 題名 --purpose 目的
  python3 stream_summary.py create --title 題名 --purpose 目的 --from-checkpoint S-0001
  python3 stream_summary.py append ST-0001 --decisions "決まった事" --pending "未完了" --done "完了した未完了" --position 現在地 --next 次の一手
  python3 stream_summary.py append ST-0001 --text "決：決まった事
未：未完了
完了：終わった事"
  python3 stream_summary.py list
  python3 stream_summary.py show ST-0001
  python3 stream_summary.py resume ST-0001
  python3 stream_summary.py export ST-0001

台帳ファイルは、このスクリプトと同じ場所の streams.json です。
--data で別のファイルを指定できます（試験用）。
チェックポイント台帳の既定は、同じ場所の checkpoints.json です。
"""
import argparse
import hashlib
import json
import os
import re
import sys
from datetime import date, datetime

for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import summary as summary_tool  # 要約係本体（台帳の読み書きと表示形式を再利用する）

DEFAULT_DATA = os.path.join(BASE, "streams.json")
DEFAULT_CHECKPOINTS = os.path.join(BASE, "checkpoints.json")
DATA_PATH = DEFAULT_DATA
LEDGER_VERSION = "0.2.0"
TOOL_VERSION = "0.2.0"

LIST_FIELDS = ("decisions", "pending", "notes")
STATE_FIELDS = ("position", "next", "caution")


def today():
    return date.today().isoformat()


def now_iso():
    return datetime.now().replace(microsecond=0).isoformat()


def normalize(text):
    """照合用の正規化：前後の空白を取り、連続する空白を1つにする。"""
    return re.sub(r"\s+", " ", (text or "").strip())


# ---------- 台帳 ----------

def empty_ledger():
    return {"name": "ストリーム要約の台帳（要約係・ストリーム要約モジュール）",
            "version": LEDGER_VERSION, "streams": []}


def load_streams(path=None):
    path = path or DATA_PATH
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return data
    return data.get("streams", [])


def save_streams(streams, path=None):
    """台帳を書き出す。一時ファイルへ書いてから差し替える（途中で
    止まっても台帳が壊れないようにする）。"""
    path = path or DATA_PATH
    data = empty_ledger()
    data["streams"] = streams
    data["updated"] = today()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def next_stream_id(streams):
    n = 0
    for st in streams:
        m = re.match(r"ST-(\d+)$", str(st.get("id", "")))
        if m:
            n = max(n, int(m.group(1)))
    return f"ST-{n + 1:04d}"


def find_stream(streams, stream_id):
    for st in streams:
        if st.get("id") == stream_id:
            return st
    return None


def empty_summary():
    return {"position": "", "decisions": [], "pending": [],
            "next": "", "caution": "", "notes": []}


# ---------- 差分の解釈 ----------

TEXT_PREFIXES = [
    ("決まった事", "decisions"), ("決", "decisions"),
    ("未完了", "pending"), ("未", "pending"),
    ("完了", "done"),
    ("次の一手", "next"), ("次", "next"),
    ("現在地", "position"),
    ("注意", "caution"),
    ("経過", "notes"), ("メモ", "notes"),
]


def parse_text_block(text):
    """自由文を行ごとに分け、行頭の目印で項目へ振り分ける。
    目印が無い行は経過メモ（notes）に入れる。"""
    out = {"decisions": [], "pending": [], "done": [], "notes": [],
           "position": "", "next": "", "caution": ""}
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        matched = False
        for prefix, field in TEXT_PREFIXES:
            for sep in ("：", ":"):
                head = prefix + sep
                if line.startswith(head):
                    value = line[len(head):].strip()
                    if field in STATE_FIELDS:
                        if value:
                            out[field] = value
                    elif value:
                        out[field].append(value)
                    matched = True
                    break
            if matched:
                break
        if not matched:
            out["notes"].append(line)
    return out


def split_items(value):
    return [v.strip() for v in (value or "").split(";") if v.strip()]


def check_delta(delta):
    """差分の全テキストに個人データらしい文字列が無いか見る。
    問題があれば (False, 項目名) を返す。"""
    targets = []
    for field in ("decisions", "pending", "done", "notes"):
        targets += [(field, v) for v in delta.get(field, [])]
    for field in STATE_FIELDS:
        if delta.get(field):
            targets.append((field, delta[field]))
    for label, text in targets:
        if not summary_tool.check_text(label, text):
            return False
    return True


def apply_delta(stream, delta, chunk_key=""):
    """差分を統合要約へ付加する。戻り値は付加の結果（件数の内訳）。
    個人データの検査は呼び出し側で済ませておく事。"""
    summary = stream["summary"]
    result = {"added": {"decisions": 0, "pending": 0, "notes": 0},
              "skipped_duplicates": 0, "moved_done": 0,
              "state_updated": []}
    # 完了：未完了から取り除き、決まった事へ移す
    for item in delta.get("done", []):
        key = normalize(item)
        pend_keys = {normalize(v): v for v in summary["pending"]}
        if key in pend_keys:
            summary["pending"].remove(pend_keys[key])
            result["moved_done"] += 1
        dec_keys = {normalize(v) for v in summary["decisions"]}
        if key not in dec_keys:
            summary["decisions"].append(item.strip())
            result["added"]["decisions"] += 1
        else:
            result["skipped_duplicates"] += 1
    # 並び項目：まだ無い物だけを追加する
    for field in LIST_FIELDS:
        existing = {normalize(v) for v in summary[field]}
        for item in delta.get(field, []):
            key = normalize(item)
            if key in existing:
                result["skipped_duplicates"] += 1
            else:
                summary[field].append(item.strip())
                existing.add(key)
                result["added"][field] += 1
    # 状態項目：空でない新しい値で置き換える
    for field in STATE_FIELDS:
        value = (delta.get(field) or "").strip()
        if value and value != summary.get(field, ""):
            summary[field] = value
            result["state_updated"].append(field)
    return result


def payload_hash(delta):
    canon = json.dumps(delta, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def append_delta(streams, stream, delta, chunk_key=""):
    """差分を1チャンクとして記録し、統合要約へ反映する。
    同じ chunk_key の再送は二重に追加しない。"""
    keys = stream.setdefault("chunk_keys", [])
    if chunk_key and chunk_key in keys:
        return {"duplicate_chunk": True, "stream_id": stream["id"],
                "chunks": len(stream.get("chunks", []))}
    result = apply_delta(stream, delta)
    seq = len(stream.get("chunks", [])) + 1
    record = {"seq": seq, "at": now_iso(), "key": chunk_key or "",
              "hash": payload_hash(delta),
              "added": result["added"],
              "skipped_duplicates": result["skipped_duplicates"],
              "moved_done": result["moved_done"],
              "state_updated": result["state_updated"]}
    stream.setdefault("chunks", []).append(record)
    if chunk_key:
        keys.append(chunk_key)
    stream["updated"] = today()
    return {"duplicate_chunk": False, "stream_id": stream["id"],
            "seq": seq, **result}


# ---------- 表示 ----------

def summary_as_checkpoint(stream):
    """統合要約を、要約係のチェックポイントと同じ形の辞書にする。"""
    s = stream["summary"]
    return {"id": stream["id"], "date": stream.get("updated", ""),
            "title": stream.get("title", ""),
            "purpose": stream.get("purpose", ""),
            "position": s.get("position", ""),
            "decisions": list(s.get("decisions", [])),
            "pending": list(s.get("pending", [])),
            "next": s.get("next", ""),
            "caution": s.get("caution", ""),
            "created": stream.get("created", "")}


def fmt_stream_line(st):
    s = st["summary"]
    return (f"{st.get('id', '')}｜{st.get('updated', '')}｜{st.get('title', '')}"
            f"｜決まった事 {len(s.get('decisions', []))}件"
            f"｜未完了 {len(s.get('pending', []))}件"
            f"｜チャンク {len(st.get('chunks', []))}件"
            f"｜次の一手：{s.get('next', '')}")


def fmt_stream_full(st):
    lines = [summary_tool.fmt_full(summary_as_checkpoint(st))]
    notes = st["summary"].get("notes", [])
    lines.append("経過メモ：")
    if notes:
        for i, n in enumerate(notes, 1):
            lines.append(f"  {i}. {n}")
    else:
        lines.append("  （なし）")
    lines.append("チャンクの履歴：")
    chunks = st.get("chunks", [])
    if chunks:
        for c in chunks:
            added = c.get("added", {})
            lines.append(
                f"  #{c.get('seq')}｜{c.get('at', '')}"
                f"｜追加 決{added.get('decisions', 0)}・未{added.get('pending', 0)}・経{added.get('notes', 0)}"
                f"｜重複除外 {c.get('skipped_duplicates', 0)}件"
                f"｜完了の移動 {c.get('moved_done', 0)}件"
                f"｜目印：{c.get('key') or '（なし）'}")
    else:
        lines.append("  （まだありません）")
    return "\n".join(lines)


def fmt_stream_resume(st):
    """読み戻し用：summary.py の読み戻し形式に、経過メモを添えた形。"""
    text = summary_tool.fmt_resume(summary_as_checkpoint(st))
    notes = st["summary"].get("notes", [])
    if notes:
        extra = ["経過メモ："] + [f"- {n}" for n in notes]
        marker = "（このチェックポイントを読んだら"
        if marker in text:
            text = text.replace(marker, "\n".join(extra) + "\n" + marker)
        else:
            text = text + "\n" + "\n".join(extra)
    return text


# ---------- 命令（CLI） ----------

def build_delta(args):
    delta = parse_text_block(getattr(args, "text", "") or "")
    for field in ("decisions", "pending", "done", "notes"):
        delta[field] += split_items(getattr(args, field, "") or "")
    for field in STATE_FIELDS:
        value = (getattr(args, field, "") or "").strip()
        if value:
            delta[field] = value
    return delta


def cmd_create(args):
    title = (args.title or "").strip()
    purpose = (args.purpose or "").strip()
    if not title:
        print("エラー：題名が空です。")
        return 1
    if not purpose:
        print("エラー：目的が空です。何のための作業かを書いてください。")
        return 1
    for label, text in (("題名", title), ("目的", purpose)):
        if not summary_tool.check_text(label, text):
            return 1
    streams = load_streams()
    st = {"id": next_stream_id(streams), "title": title, "purpose": purpose,
          "created": today(), "updated": today(),
          "summary": empty_summary(), "chunks": [], "chunk_keys": []}
    if args.from_checkpoint:
        cp = _read_checkpoint(args.from_checkpoint, args.checkpoints)
        if cp is None:
            return 1
        s = st["summary"]
        s["position"] = cp.get("position", "")
        s["decisions"] = list(cp.get("decisions", []))
        s["pending"] = list(cp.get("pending", []))
        s["next"] = cp.get("next", "")
        s["caution"] = cp.get("caution", "")
        st["seeded_from"] = cp.get("id", "")
    streams.append(st)
    save_streams(streams)
    print(f"作成しました：{st['id']}／{st['title']}")
    if args.from_checkpoint:
        print(f"  元のチェックポイント：{args.from_checkpoint}"
              f"（決まった事 {len(st['summary']['decisions'])}件／"
              f"未完了 {len(st['summary']['pending'])}件を取り込みました）")
    return 0


def _read_checkpoint(checkpoint_id, checkpoints_path):
    old_path = summary_tool.DATA_PATH
    try:
        summary_tool.DATA_PATH = checkpoints_path
        checkpoints = summary_tool.load_checkpoints()
    finally:
        summary_tool.DATA_PATH = old_path
    cp = summary_tool.find_checkpoint(checkpoints, checkpoint_id)
    if cp is None:
        print(f"エラー：チェックポイント {checkpoint_id} が台帳にありません。")
    return cp


def cmd_append(args):
    streams = load_streams()
    st = find_stream(streams, args.stream_id)
    if st is None:
        print(f"エラー：ストリーム {args.stream_id} が台帳にありません。")
        return 1
    delta = build_delta(args)
    if not any(delta.get(f) for f in ("decisions", "pending", "done", "notes")) \
            and not any(delta.get(f) for f in STATE_FIELDS):
        print("エラー：追加する差分が空です。")
        return 1
    if not check_delta(delta):
        return 1
    result = append_delta(streams, st, delta, chunk_key=args.key or "")
    if result.get("duplicate_chunk"):
        print(f"同じ目印（{args.key}）のチャンクは追加済みのため、二重に追加しませんでした。")
        return 0
    save_streams(streams)
    added = result["added"]
    print(f"追加しました：{st['id']}／チャンク #{result['seq']}")
    print(f"  追加：決まった事 {added['decisions']}件／未完了 {added['pending']}件／経過メモ {added['notes']}件")
    print(f"  重複として除外：{result['skipped_duplicates']}件／完了の移動：{result['moved_done']}件")
    print(f"  現在の統合要約：決まった事 {len(st['summary']['decisions'])}件／未完了 {len(st['summary']['pending'])}件")
    return 0


def cmd_list(args):
    streams = load_streams()
    if not streams:
        print("ストリームは、まだありません。")
        return 0
    for st in streams:
        print(fmt_stream_line(st))
    print(f"合計：{len(streams)}件")
    return 0


def cmd_show(args):
    streams = load_streams()
    st = find_stream(streams, args.stream_id)
    if st is None:
        print(f"エラー：ストリーム {args.stream_id} が台帳にありません。")
        return 1
    print(fmt_stream_full(st))
    return 0


def cmd_resume(args):
    streams = load_streams()
    st = find_stream(streams, args.stream_id)
    if st is None:
        print(f"エラー：ストリーム {args.stream_id} が台帳にありません。")
        return 1
    print(fmt_stream_resume(st))
    return 0


def cmd_export(args):
    streams = load_streams()
    st = find_stream(streams, args.stream_id)
    if st is None:
        print(f"エラー：ストリーム {args.stream_id} が台帳にありません。")
        return 1
    old_path = summary_tool.DATA_PATH
    try:
        summary_tool.DATA_PATH = args.checkpoints
        checkpoints = summary_tool.load_checkpoints()
        cp = summary_as_checkpoint(st)
        cp["id"] = summary_tool.next_id(checkpoints)
        cp["date"] = today()
        cp["created"] = today()
        checkpoints.append(cp)
        summary_tool.save_checkpoints(checkpoints)
    finally:
        summary_tool.DATA_PATH = old_path
    print(f"書き出しました：{st['id']} → チェックポイント {cp['id']}（{args.checkpoints}）")
    print("要約係（summary.py）とスナップショット係（snapshot.py import-summary）で読み戻せます。")
    return 0


def main():
    global DATA_PATH
    p = argparse.ArgumentParser(description="要約係・ストリーム要約モジュール：前回の要約へ差分だけを自動で追加していく（個人データは扱いません）")
    p.add_argument("--data", default=DEFAULT_DATA, help="ストリーム台帳の場所（既定：streams.json）")
    sub = p.add_subparsers(dest="cmd")

    pc = sub.add_parser("create", help="ストリーム（継続する要約）を新しく作る")
    pc.add_argument("--title", required=True, help="題名")
    pc.add_argument("--purpose", required=True, help="目的（何のための作業か）")
    pc.add_argument("--from-checkpoint", default="", help="元のチェックポイント番号（要約係の台帳から取り込む）")
    pc.add_argument("--checkpoints", default=DEFAULT_CHECKPOINTS, help="チェックポイント台帳の場所")
    pc.set_defaults(func=cmd_create)

    pa = sub.add_parser("append", help="差分（チャンク）を渡して、統合要約へ新しい分だけを追加する")
    pa.add_argument("stream_id", help="ストリームの番号（ST-0001 など）")
    pa.add_argument("--decisions", default="", help="決まった事（; 区切り）")
    pa.add_argument("--pending", default="", help="未完了（; 区切り）")
    pa.add_argument("--done", default="", help="完了した項目（未完了から決まった事へ移す。; 区切り）")
    pa.add_argument("--notes", default="", help="経過メモ（; 区切り）")
    pa.add_argument("--position", default="", help="現在地（最新の値に置き換える）")
    pa.add_argument("--next", default="", help="次の一手（最新の値に置き換える）")
    pa.add_argument("--caution", default="", help="注意（最新の値に置き換える）")
    pa.add_argument("--text", default="", help="自由文（行頭の目印：決：／未：／完了：／次：／現在地：／注意：／経過：、目印なしは経過メモ）")
    pa.add_argument("--key", default="", help="チャンクの目印（同じ目印の再送は二重に追加しない）")
    pa.set_defaults(func=cmd_append)

    pl = sub.add_parser("list", help="ストリームの一覧")
    pl.set_defaults(func=cmd_list)

    psh = sub.add_parser("show", help="ストリームの統合要約とチャンク履歴を表示")
    psh.add_argument("stream_id", help="ストリームの番号")
    psh.set_defaults(func=cmd_show)

    pr = sub.add_parser("resume", help="統合要約を、読み戻し用の形で表示（再開用）")
    pr.add_argument("stream_id", help="ストリームの番号")
    pr.set_defaults(func=cmd_resume)

    pe = sub.add_parser("export", help="統合要約を、要約係の台帳へチェックポイントとして書き出す")
    pe.add_argument("stream_id", help="ストリームの番号")
    pe.add_argument("--checkpoints", default=DEFAULT_CHECKPOINTS, help="書き出し先のチェックポイント台帳")
    pe.set_defaults(func=cmd_export)

    args = p.parse_args()
    DATA_PATH = args.data
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
