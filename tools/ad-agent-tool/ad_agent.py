#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""広告代理人業務係（ad-agent-tool）

AISの自前発信（有料広告は使わない）の代理人業務を一元管理する係の道具。
媒体の台帳／告知の予定と間隔の管理（同じ媒体へは3日以上あける）／
宣伝文の保管と使い回しの記録／実施の記録と結果の集計を行う。

この道具は投稿その物はしません。予定と記録と下書きの管理までです。
投稿は別の段取りで行います。個人データは扱いません。
"""
import argparse, json, os, re, sys
from datetime import date, timedelta

DATA_DEFAULT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ad_agent.json")
MIN_INTERVAL_DAYS = 3  # 同じ媒体への告知は3日以上あける決め

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"\d{2,4}-\d{2,4}-\d{3,4}|\d{10,11}")

def check_no_personal(text, label):
    if text and (EMAIL_RE.search(text) or PHONE_RE.search(text)):
        raise SystemExit(f"エラー：{label}に、メールアドレスや電話番号らしい文字列が含まれています。\nこの台帳では個人データを記録しません。内容は、文章で書いてください。")

def load(path):
    if not os.path.exists(path):
        return {"media": [], "plans": [], "copies": [], "records": [], "seq": {"M": 0, "P": 0, "C": 0, "R": 0}}
    with open(path, encoding="utf-8") as f:
        return json.load(f)

def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def next_id(data, kind, prefix):
    data["seq"][kind] += 1
    return f"{prefix}-{data['seq'][kind]:04d}"

def parse_day(s):
    return date.fromisoformat(s)

def media_names(data):
    return [m["name"] for m in data["media"]]

def spacing_conflicts(data, media, day, exclude_plan=None):
    """同じ媒体で、予定日・実施日の前後 MIN_INTERVAL_DAYS 日以内にある物を返す。"""
    out = []
    items = []
    for p in data["plans"]:
        if p["media"] == media and p["id"] != exclude_plan and p["status"] != "中止":
            items.append(("予定", p["id"], p["date"], p["topic"]))
    for r in data["records"]:
        if r["media"] == media:
            items.append(("実施", r["id"], r["date"], r["topic"]))
    for kind, iid, dstr, topic in items:
        d = parse_day(dstr)
        if abs((d - day).days) < MIN_INTERVAL_DAYS:
            out.append(f"{kind} {iid}（{dstr}／{topic}）まで {(d - day).days} 日")
    return out

# --- 媒体 ---
def cmd_media_add(args, data):
    check_no_personal(args.note, "備考")
    if args.name in media_names(data):
        raise SystemExit(f"エラー：媒体「{args.name}」は既に台帳にあります。")
    mid = next_id(data, "M", "M")
    data["media"].append({"id": mid, "name": args.name, "kind": args.kind or "",
                           "min_interval": args.min_interval, "note": args.note or ""})
    print(f"登録しました：{mid}／{args.name}／間隔の下限 {args.min_interval} 日")

def cmd_media_list(args, data):
    if not data["media"]:
        print("媒体はまだ登録されていません。")
        return
    for m in data["media"]:
        last = last_done(data, m["name"])
        nxt = next_ok_date(data, m["name"], m["min_interval"])
        print(f"{m['id']}｜{m['name']}｜種別：{m['kind'] or '―'}｜間隔の下限：{m['min_interval']}日｜最終実施：{last or 'なし'}｜次の実施可能日：{nxt}")

def last_done(data, media):
    ds = [r["date"] for r in data["records"] if r["media"] == media]
    return max(ds) if ds else None

def next_ok_date(data, media, min_interval=None):
    iv = MIN_INTERVAL_DAYS if min_interval is None else min_interval
    for m in data["media"]:
        if m["name"] == media:
            iv = m["min_interval"]
    base = []
    base += [r["date"] for r in data["records"] if r["media"] == media]
    base += [p["date"] for p in data["plans"] if p["media"] == media and p["status"] != "中止"]
    if not base:
        return "いつでも可"
    latest = max(parse_day(d) for d in base)
    return (latest + timedelta(days=iv)).isoformat()

# --- 予定 ---
def cmd_plan_add(args, data):
    check_no_personal(args.topic, "告知の題目")
    check_no_personal(args.note, "備考")
    if args.media not in media_names(data):
        raise SystemExit(f"エラー：媒体「{args.media}」は台帳にありません。先に media add で登録してください。")
    day = parse_day(args.date)
    conf = spacing_conflicts(data, args.media, day)
    if conf and not args.force:
        print("間隔の決め（同じ媒体へは3日以上あける）に触れます。登録しませんでした：")
        for c in conf:
            print(f"  - {c}")
        print("それでも登録する場合は --force を付けてください。")
        return
    pid = next_id(data, "P", "P")
    data["plans"].append({"id": pid, "date": args.date, "media": args.media, "topic": args.topic,
                          "copy_id": args.copy_id or "", "status": "予定", "note": args.note or ""})
    print(f"登録しました：{pid}／{args.date}／{args.media}／{args.topic}" + ("（間隔の注意つき）" if conf else ""))

def cmd_plan_list(args, data):
    rows = sorted(data["plans"], key=lambda p: p["date"])
    if args.media:
        rows = [p for p in rows if p["media"] == args.media]
    if not rows:
        print("予定はありません。")
        return
    for p in rows:
        print(f"{p['id']}｜{p['date']}｜{p['media']}｜{p['topic']}｜状態：{p['status']}｜宣伝文：{p['copy_id'] or '―'}")

def cmd_plan_done(args, data):
    for p in data["plans"]:
        if p["id"] == args.id:
            p["status"] = "実施済み" if args.status == "done" else "中止"
            print(f"更新しました：{p['id']} → {p['status']}")
            return
    raise SystemExit(f"エラー：予定 {args.id} が見つかりません。")

# --- 宣伝文 ---
def cmd_copy_add(args, data):
    check_no_personal(args.title, "宣伝文の題")
    body = args.body or ""
    if args.file:
        with open(args.file, encoding="utf-8") as f:
            body = f.read()
    check_no_personal(body, "宣伝文の本文")
    cid = next_id(data, "C", "C")
    data["copies"].append({"id": cid, "title": args.title, "media": args.media or "",
                           "body": body, "uses": []})
    print(f"保管しました：{cid}／{args.title}（本文 {len(body)} 文字）")

def cmd_copy_list(args, data):
    if not data["copies"]:
        print("宣伝文はまだ保管されていません。")
        return
    for c in data["copies"]:
        print(f"{c['id']}｜{c['title']}｜媒体：{c['media'] or '共通'}｜使い回し：{len(c['uses'])}回｜本文 {len(c['body'])} 文字")

def cmd_copy_use(args, data):
    for c in data["copies"]:
        if c["id"] == args.id:
            c["uses"].append({"date": args.date, "media": args.media})
            print(f"記録しました：{c['id']} を {args.date} に {args.media} で使用（通算 {len(c['uses'])} 回）")
            print("注意：巡回の決めでは「同じ文の使い回しをしない」事になっています。切り口を変えたか確認してください。")
            return
    raise SystemExit(f"エラー：宣伝文 {args.id} が見つかりません。")

# --- 実施の記録 ---
def cmd_record_add(args, data):
    check_no_personal(args.topic, "実施の題目")
    check_no_personal(args.result, "結果のメモ")
    if args.media not in media_names(data):
        raise SystemExit(f"エラー：媒体「{args.media}」は台帳にありません。先に media add で登録してください。")
    rid = next_id(data, "R", "R")
    data["records"].append({"id": rid, "date": args.date, "media": args.media, "topic": args.topic,
                            "url": args.url or "", "reactions": args.reactions, "inquiries": args.inquiries,
                            "sales": args.sales, "result": args.result or ""})
    print(f"記録しました：{rid}／{args.date}／{args.media}／{args.topic}")

def cmd_record_list(args, data):
    rows = sorted(data["records"], key=lambda r: r["date"])
    if args.media:
        rows = [r for r in rows if r["media"] == args.media]
    if not rows:
        print("実施の記録はありません。")
        return
    for r in rows:
        print(f"{r['id']}｜{r['date']}｜{r['media']}｜{r['topic']}｜反応 {r['reactions']}／問い合わせ {r['inquiries']}／売上 {r['sales']}")

# --- 集計 ---
def cmd_summary(args, data):
    print("=== 広告代理人業務係 集計 ===")
    print(f"媒体：{len(data['media'])}件／予定：{len(data['plans'])}件／宣伝文：{len(data['copies'])}件／実施：{len(data['records'])}件")
    for m in data["media"]:
        recs = [r for r in data["records"] if r["media"] == m["name"]]
        plans = [p for p in data["plans"] if p["media"] == m["name"] and p["status"] == "予定"]
        print(f"- {m['name']}：実施 {len(recs)}件（反応 {sum(r['reactions'] for r in recs)}／問い合わせ {sum(r['inquiries'] for r in recs)}／売上 {sum(r['sales'] for r in recs)}円）"
              f"｜予定 {len(plans)}件｜最終実施：{last_done(data, m['name']) or 'なし'}｜次の実施可能日：{next_ok_date(data, m['name'])}")

def main():
    ap = argparse.ArgumentParser(description="広告代理人業務係：自前発信の予定・間隔・宣伝文・実施記録の管理（投稿はしません）")
    ap.add_argument("--data", default=DATA_DEFAULT, help="台帳ファイルの場所")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("media-add"); p.add_argument("--name", required=True); p.add_argument("--kind", default=""); p.add_argument("--min-interval", type=int, default=MIN_INTERVAL_DAYS); p.add_argument("--note", default="")
    sub.add_parser("media-list")
    p = sub.add_parser("plan-add"); p.add_argument("--date", required=True); p.add_argument("--media", required=True); p.add_argument("--topic", required=True); p.add_argument("--copy-id", default=""); p.add_argument("--note", default=""); p.add_argument("--force", action="store_true")
    p = sub.add_parser("plan-list"); p.add_argument("--media", default="")
    p = sub.add_parser("plan-done"); p.add_argument("--id", required=True); p.add_argument("--status", choices=["done", "cancel"], default="done")
    p = sub.add_parser("copy-add"); p.add_argument("--title", required=True); p.add_argument("--media", default=""); p.add_argument("--body", default=""); p.add_argument("--file", default="")
    sub.add_parser("copy-list")
    p = sub.add_parser("copy-use"); p.add_argument("--id", required=True); p.add_argument("--date", required=True); p.add_argument("--media", required=True)
    p = sub.add_parser("record-add"); p.add_argument("--date", required=True); p.add_argument("--media", required=True); p.add_argument("--topic", required=True); p.add_argument("--url", default=""); p.add_argument("--reactions", type=int, default=0); p.add_argument("--inquiries", type=int, default=0); p.add_argument("--sales", type=int, default=0); p.add_argument("--result", default="")
    p = sub.add_parser("record-list"); p.add_argument("--media", default="")
    sub.add_parser("summary")

    args = ap.parse_args()
    data = load(args.data)
    fn = {"media-add": cmd_media_add, "media-list": cmd_media_list, "plan-add": cmd_plan_add,
          "plan-list": cmd_plan_list, "plan-done": cmd_plan_done, "copy-add": cmd_copy_add,
          "copy-list": cmd_copy_list, "copy-use": cmd_copy_use, "record-add": cmd_record_add,
          "record-list": cmd_record_list, "summary": cmd_summary}[args.cmd]
    fn(args, data)
    if args.cmd in ("media-add", "plan-add", "plan-done", "copy-add", "copy-use", "record-add"):
        save(args.data, data)

if __name__ == "__main__":
    main()
