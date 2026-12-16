#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""summary.py — 要約係（チェックポイント要約の保存と読み戻し）

AIエージェントの会話・作業が長くなると、記憶は圧縮（要約）されて、
細部が落ちていきます。その前に「今どこまで進んで、何が決まって、
何が残っているか」をチェックポイントとして台帳に残し、新しい
セッションのAIがそのまま読み戻して再開できるようにする道具です。

【正直な線引き】
- これは、AIの記憶そのものを増やす仕組みではありません。残るのは、
  この道具に書いて保存した分だけです。
- 要約の質は、書く側に依存します。大事な事を書き漏らせば、その分は
  残りません。道具が会話を読んで、自動で選ぶことはしません。
- 自動で会話を取り込む機能はありません。会話や作業の内容を、この道具が
  勝手に読み取ることはありません（外部通信も行いません）。
- 読み戻し（latest）の表示は、再開の手がかりです。元の会話の完全な
  代わりにはなりません。

【設計の鉄則：個人データは扱いません】
記録する項目は、次のものだけです。
  id        チェックポイントの番号（S-0001 のように自動で付ける）
  date      チェックポイントの日付（YYYY-MM-DD）
  title     題名
  purpose   目的（何のための作業か）
  position  現在地（今どこまで進んでいるか）
  decisions 決まった事の並び
  pending   未完了の並び
  next      次の一手
  caution   注意（引き継ぐ時に気をつける事）
  created   作成日（YYYY-MM-DD）

個人名・住所・メールアドレス・電話番号などの項目は作りません。
各項目に、メールアドレスや電話番号らしい文字列が入っていたら、
登録を止めます。

使い方：
  python3 summary.py save --title 題名 --purpose 目的 --position 現在地 --decisions "決まった事1;決まった事2" --pending "未完了1;未完了2" --next 次の一手 --caution 注意
  python3 summary.py list
  python3 summary.py show S-0001
  python3 summary.py latest
  python3 summary.py search 語

台帳ファイルは、このスクリプトと同じ場所の checkpoints.json です。
初回に自動で作ります。--data で別のファイルを指定できます（試験用）。
"""
import argparse
import json
import os
import re
import sys
from datetime import date

# アンドロイド対応：標準出力の文字コードが UTF-8 でない環境でも、
# 日本語の表示で落ちないようにする（UTF-8 の環境では何もしない）。
for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DATA = os.path.join(BASE, "checkpoints.json")
DATA_PATH = DEFAULT_DATA

# 個人データらしい文字列の目安
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_CANDIDATE_RE = re.compile(r"\+?\d[\d\s-]{8,}\d")


def today():
    return date.today()


def parse_day(value, label):
    """YYYY-MM-DD を date にする。読めなければ None を返す。"""
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        print(f"エラー：{label}は YYYY-MM-DD の形で書いてください（受け取った値：{value}）。")
        return None


def looks_like_phone(text):
    """連続した数字や、区切り入りの数字の並びが、電話番号らしくないか見る。"""
    for candidate in PHONE_CANDIDATE_RE.findall(text or ""):
        digits = re.sub(r"\D", "", candidate)
        if len(digits) >= 10:
            return True
    return False


def check_text(label, text):
    """各項目に個人データらしい文字列があれば止める。"""
    if text and (EMAIL_RE.search(text) or looks_like_phone(text)):
        print(f"エラー：{label}に、メールアドレスや電話番号らしい文字列が含まれています。")
        print("この台帳では個人データを記録しません。作業の内容だけを書いてください。")
        return False
    return True


def empty_data():
    return {"name": "チェックポイントの台帳（要約係）", "version": "0.1.0", "checkpoints": []}


def load_checkpoints():
    """台帳を読む。無ければ、空の台帳を自動で作る。"""
    if not os.path.exists(DATA_PATH):
        data = empty_data()
        save_checkpoints(data["checkpoints"])
        return []
    with open(DATA_PATH, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return data
    return data.get("checkpoints", [])


def save_checkpoints(checkpoints):
    data = empty_data()
    data["checkpoints"] = checkpoints
    data["updated"] = today().isoformat()
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def next_id(checkpoints):
    n = 0
    for cp in checkpoints:
        m = re.match(r"S-(\d+)$", str(cp.get("id", "")))
        if m:
            n = max(n, int(m.group(1)))
    return f"S-{n + 1:04d}"


def find_checkpoint(checkpoints, checkpoint_id):
    for cp in checkpoints:
        if cp.get("id") == checkpoint_id:
            return cp
    return None


def latest_checkpoint(checkpoints):
    """番号が一番大きい物を、最新のチェックポイントとする。"""
    if not checkpoints:
        return None
    def num(cp):
        m = re.match(r"S-(\d+)$", str(cp.get("id", "")))
        return int(m.group(1)) if m else 0
    return max(checkpoints, key=num)


def fmt_line(cp):
    return (f"{cp.get('id', '')}｜{cp.get('date', '')}｜{cp.get('title', '')}"
            f"｜決まった事 {len(cp.get('decisions', []))}件"
            f"｜未完了 {len(cp.get('pending', []))}件"
            f"｜次の一手：{cp.get('next', '')}")


def fmt_full(cp):
    lines = []
    lines.append(f"{cp.get('id', '')}｜{cp.get('date', '')}｜{cp.get('title', '')}")
    lines.append(f"目的：{cp.get('purpose', '') or '（記録なし）'}")
    lines.append(f"現在地：{cp.get('position', '') or '（記録なし）'}")
    lines.append("決まった事：")
    decisions = cp.get("decisions", [])
    if decisions:
        for i, d in enumerate(decisions, 1):
            lines.append(f"  {i}. {d}")
    else:
        lines.append("  （記録なし）")
    lines.append("未完了：")
    pending = cp.get("pending", [])
    if pending:
        for i, d in enumerate(pending, 1):
            lines.append(f"  {i}. {d}")
    else:
        lines.append("  （なし）")
    lines.append(f"次の一手：{cp.get('next', '') or '（記録なし）'}")
    lines.append(f"注意：{cp.get('caution', '') or '（記録なし）'}")
    return "\n".join(lines)


def fmt_resume(cp):
    """読み戻し用：新しいセッションのAIが、そのまま読んで再開できる形。"""
    lines = []
    lines.append("【読み戻し用チェックポイント】")
    lines.append(f"番号：{cp.get('id', '')}／日付：{cp.get('date', '')}")
    lines.append(f"題名：{cp.get('title', '')}")
    lines.append(f"目的：{cp.get('purpose', '') or '（記録なし）'}")
    lines.append(f"現在地：{cp.get('position', '') or '（記録なし）'}")
    lines.append("決まった事：")
    decisions = cp.get("decisions", [])
    if decisions:
        for d in decisions:
            lines.append(f"- {d}")
    else:
        lines.append("- （記録なし）")
    lines.append("未完了：")
    pending = cp.get("pending", [])
    if pending:
        for d in pending:
            lines.append(f"- {d}")
    else:
        lines.append("- （なし）")
    lines.append(f"次の一手：{cp.get('next', '') or '（記録なし）'}")
    lines.append(f"注意：{cp.get('caution', '') or '（記録なし）'}")
    lines.append("（このチェックポイントを読んだら、「次の一手」から再開してください）")
    return "\n".join(lines)


# ---------- 命令 ----------

def cmd_save(args):
    if args.date:
        if parse_day(args.date, "チェックポイントの日付") is None:
            return 1
        day = args.date
    else:
        day = today().isoformat()
    if not args.title.strip():
        print("エラー：題名が空です。")
        return 1
    if not args.purpose.strip():
        print("エラー：目的が空です。何のための作業かを書いてください。")
        return 1
    if not args.position.strip():
        print("エラー：現在地が空です。今どこまで進んでいるかを書いてください。")
        return 1
    decisions = [d.strip() for d in (args.decisions or "").split(";") if d.strip()]
    pending = [d.strip() for d in (args.pending or "").split(";") if d.strip()]
    targets = [("題名", args.title), ("目的", args.purpose), ("現在地", args.position),
               ("次の一手", args.next or ""), ("注意", args.caution or "")]
    targets += [("決まった事", d) for d in decisions]
    targets += [("未完了", d) for d in pending]
    for label, text in targets:
        if not check_text(label, text):
            return 1
    checkpoints = load_checkpoints()
    cp = {
        "id": next_id(checkpoints),
        "date": day,
        "title": args.title.strip(),
        "purpose": args.purpose.strip(),
        "position": args.position.strip(),
        "decisions": decisions,
        "pending": pending,
        "next": (args.next or "").strip(),
        "caution": (args.caution or "").strip(),
        "created": today().isoformat(),
    }
    checkpoints.append(cp)
    save_checkpoints(checkpoints)
    print(f"保存しました：{cp['id']}／{cp['date']}／{cp['title']}")
    print(f"  決まった事：{len(decisions)}件／未完了：{len(pending)}件")
    print(f"  次の一手：{cp['next'] or '（記録なし）'}")
    return 0


def cmd_list(args):
    checkpoints = load_checkpoints()
    if not checkpoints:
        print("チェックポイントは、まだありません。")
        return 0
    ordered = sorted(checkpoints, key=lambda c: (c.get("date", ""), c.get("id", "")))
    for cp in ordered:
        print(fmt_line(cp))
    print(f"合計：{len(checkpoints)}件")
    return 0


def cmd_show(args):
    checkpoints = load_checkpoints()
    cp = find_checkpoint(checkpoints, args.checkpoint_id)
    if cp is None:
        print(f"エラー：チェックポイント {args.checkpoint_id} が台帳にありません。")
        return 1
    print(fmt_full(cp))
    return 0


def cmd_latest(args):
    checkpoints = load_checkpoints()
    cp = latest_checkpoint(checkpoints)
    if cp is None:
        print("チェックポイントは、まだありません。")
        return 0
    print(fmt_resume(cp))
    return 0


def cmd_search(args):
    word = args.word
    checkpoints = load_checkpoints()
    hits = []
    for cp in checkpoints:
        fields = [cp.get("title", ""), cp.get("purpose", ""), cp.get("position", ""),
                  cp.get("next", ""), cp.get("caution", "")]
        fields += cp.get("decisions", [])
        fields += cp.get("pending", [])
        if any(word in (f or "") for f in fields):
            hits.append(cp)
    if not hits:
        print(f"「{word}」を含むチェックポイントはありません。")
        return 0
    for cp in hits:
        print(fmt_line(cp))
    print(f"合計：{len(hits)}件")
    return 0


def main():
    global DATA_PATH
    p = argparse.ArgumentParser(description="要約係：チェックポイント要約の保存と読み戻し（個人データは扱いません）")
    p.add_argument("--data", default=DEFAULT_DATA, help="台帳ファイルの場所（既定：checkpoints.json）")
    sub = p.add_subparsers(dest="cmd")

    ps = sub.add_parser("save", help="チェックポイントを保存する")
    ps.add_argument("--title", required=True, help="題名")
    ps.add_argument("--purpose", required=True, help="目的（何のための作業か）")
    ps.add_argument("--position", required=True, help="現在地（今どこまで進んでいるか）")
    ps.add_argument("--decisions", default="", help="決まった事（; 区切り）")
    ps.add_argument("--pending", default="", help="未完了（; 区切り）")
    ps.add_argument("--next", default="", help="次の一手")
    ps.add_argument("--caution", default="", help="注意（引き継ぐ時に気をつける事）")
    ps.add_argument("--date", default="", help="チェックポイントの日付 YYYY-MM-DD（既定：今日）")
    ps.set_defaults(func=cmd_save)

    pl = sub.add_parser("list", help="チェックポイントの一覧（日付順）")
    pl.set_defaults(func=cmd_list)

    psh = sub.add_parser("show", help="番号でチェックポイントの全文を表示")
    psh.add_argument("checkpoint_id", help="チェックポイントの番号（S-0001 など）")
    psh.set_defaults(func=cmd_show)

    pla = sub.add_parser("latest", help="最新のチェックポイントを、読み戻し用の形で表示")
    pla.set_defaults(func=cmd_latest)

    pse = sub.add_parser("search", help="語でチェックポイントを探す")
    pse.add_argument("word", help="探す語")
    pse.set_defaults(func=cmd_search)

    args = p.parse_args()
    DATA_PATH = args.data
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
