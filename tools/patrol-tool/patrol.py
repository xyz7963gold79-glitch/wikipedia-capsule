#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""patrol.py — 見回り係（AIS全体を見回る係）

広くなったAISの仕組み（ソフトウェアLAN、ソフトウェアパソコン、各係の台帳、
アバター達、鍵と期限）を一巡して点検し、「全体の見取り図」と「異常の一覧」
「近い期限の一覧」を出す道具です。代表が迷子にならないための地図が主目的です。

【絶対の決め：読み取り専門】
対象の台帳やファイルは、読み取るだけで、絶対に書き換えません。
この道具が書き出すのは、自分の reports/ フォルダの報告書だけです。

【正直な線引き】
- 見回り係は「見る」係で、「直す」係ではありません。異常を見つけても、
  直すのは人や担当の係の仕事です。
- 判断はしません。事実（ある／ない／期限が近い）を集めて出すだけです。
- 見回れるのは、この道具の設定（patrol.json）に登録された対象だけです。
  登録の無い物は見えません。
- ネットワークの外（公開ページの状態など）は見回りません。
  公開ページの確認は別の段取りです。
- 台帳が無い分野は「まだありません」と正直に出します。数字は作りません。
- 知らせる機能（通知）はありません。動かした時に表示し、報告書を残すだけです。

使い方：
  python3 patrol.py patrol   一巡して結果を表示（対象ごとの件数と状態、異常、近い期限）
  python3 patrol.py map      全体の見取り図を表示（何が・どこに・何件・状態）
  python3 patrol.py report   見回り報告書（Markdown）を reports/ に生成し、画面にも出す

見回る対象は patrol.json で設定できます（--config で別の設定も指定可）。
日付の扱いは、実行した日（この機械のローカルの日付）で行います。
"""
import argparse
import json
import os
import sys
from datetime import date, datetime

# アンドロイド対応：標準出力の文字コードが UTF-8 でない環境でも、
# 日本語の表示で落ちないようにする（UTF-8 の環境では何もしない）。
for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.join(BASE, "patrol.json")
REPORTS_DIR = os.path.join(BASE, "reports")


def expand(p):
    return os.path.abspath(os.path.expanduser(p))


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def parse_day(s):
    if not s:
        return None
    try:
        return datetime.strptime(str(s)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def days_until(d, today):
    return (d - today).days


# ---------------------------------------------------------------- 各系統の点検
# 戻り値: dict(label, total, ok, items=[(名前, 状態, 一言)], anomalies=[文], deadlines=[文])

def check_lan(target, ws, today):
    src = expand(target["source"])
    res = {"label": target["label"], "items": [], "anomalies": [], "deadlines": [], "missing": []}
    if not os.path.exists(src):
        res["missing"].append("台帳そのものがまだありません：" + target["source"])
        return res
    data = load_json(src)
    nodes = data.get("nodes", [])
    res["total"] = len(nodes)
    for n in nodes:
        name = n.get("name", n.get("id", "?"))
        kind_check = n.get("check", "none")
        tgt = n.get("target")
        if kind_check == "vm-manifest" and tgt:
            if os.path.exists(os.path.join(ws, tgt)):
                res["items"].append((name, "あります", "置き場所：" + tgt))
            else:
                res["items"].append((name, "見当たりません", "置き場所がありません：" + tgt))
                res["anomalies"].append("ソフトウェアLAN：{} の参照先が見当たりません（{}）".format(name, tgt))
        elif kind_check == "registration" and tgt:
            if os.path.exists(os.path.join(ws, tgt)):
                res["items"].append((name, "あります", "登録の置き場所：" + tgt))
            else:
                res["items"].append((name, "見当たりません", "登録の置き場所がありません：" + tgt))
                res["anomalies"].append("ソフトウェアLAN：{} の登録先が見当たりません（{}）".format(name, tgt))
        elif kind_check == "public-url":
            res["items"].append((name, "見回り対象外", "公開URLは見回りません（別の段取りで確認）"))
        else:
            res["items"].append((name, n.get("status_note", "確認の範囲外"), "置き場所：" + str(n.get("place", ""))))
    return res


def check_ai_pc(target, ws, today):
    src = expand(target["source"])
    res = {"label": target["label"], "items": [], "anomalies": [], "deadlines": [], "missing": []}
    if not os.path.exists(src):
        res["missing"].append("台帳そのものがまだありません：" + target["source"])
        return res
    data = load_json(src)
    comps = data.get("components", [])
    res["total"] = len(comps)
    for c in comps:
        name = c.get("name", c.get("id", "?"))
        path = c.get("path", "")
        entry = c.get("entry")
        full = os.path.join(ws, path)
        if not os.path.exists(full):
            res["items"].append((name, "見当たりません", "置き場所がありません：" + path))
            res["anomalies"].append("ソフトウェアパソコン：部品「{}」の置き場所が見当たりません（{}）".format(name, path))
        elif entry and not os.path.exists(os.path.join(ws, entry)):
            res["items"].append((name, "見当たりません", "本体が見当たりません：" + entry))
            res["anomalies"].append("ソフトウェアパソコン：部品「{}」の本体が見当たりません（{}）".format(name, entry))
        else:
            res["items"].append((name, "あります", "置き場所：" + path))
    return res


def check_avatars(target, ws, today):
    src = expand(target["source"])
    res = {"label": target["label"], "items": [], "anomalies": [], "deadlines": [], "missing": []}
    if not os.path.exists(src):
        res["missing"].append("台帳そのものがまだありません：" + target["source"])
        return res
    data = load_json(src)
    avatars = data.get("avatars", [])
    res["total"] = len(avatars)
    for a in avatars:
        name = a.get("name", a.get("id", "?"))
        bad = []
        img = a.get("image")
        per = a.get("personality")
        if img and not os.path.exists(os.path.join(ws, img)):
            bad.append("顔画像が見当たりません（{}）".format(img))
        if per and not os.path.exists(os.path.join(ws, per)):
            bad.append("性格の正本が見当たりません（{}）".format(per))
        if bad:
            res["items"].append((name, "見当たりません", "／".join(bad)))
            for b in bad:
                res["anomalies"].append("アバター：{} の{}".format(name, b))
        else:
            voice = (a.get("voice") or {}).get("status", "未確認")
            res["items"].append((name, "あります", "顔画像と性格の正本あり。声：{}".format(voice)))
    return res


def check_manager(target, ws, today):
    src = expand(target["source"])
    res = {"label": target["label"], "items": [], "anomalies": [], "deadlines": [], "missing": []}
    if not os.path.exists(src):
        res["missing"].append("マネージャーの設定がまだありません：" + target["source"])
        return res
    data = load_json(src)
    areas = data.get("areas", [])
    total_files = 0
    for a in areas:
        label = a.get("label", a.get("key", "?"))
        note = a.get("missing_note", "")
        for kind_name, path in (a.get("files") or {}).items():
            total_files += 1
            full = expand(path)
            if os.path.exists(full):
                res["items"].append(("{}（{}）".format(label, kind_name), "あります", path))
            elif note:
                res["items"].append(("{}（{}）".format(label, kind_name), "まだありません", note))
                res["missing"].append("{}：{}".format(label, note))
            else:
                res["items"].append(("{}（{}）".format(label, kind_name), "見当たりません", path))
                res["anomalies"].append("各係の台帳：{}（{}）が見当たりません（{}）".format(label, kind_name, path))
    res["total"] = total_files
    return res


def check_keys(target, ws, today):
    src = expand(target["source"])
    near = int(target.get("near_days", 30))
    res = {"label": target["label"], "items": [], "anomalies": [], "deadlines": [], "missing": []}
    if not os.path.exists(src):
        res["missing"].append("台帳そのものがまだありません：" + target["source"])
        return res
    data = load_json(src)
    entries = data.get("entries", [])
    res["total"] = len(entries)
    for e in entries:
        name = e.get("name", "?")
        exp = parse_day(e.get("expires"))
        if exp is None:
            res["items"].append((name, "期限なし／不明", e.get("expires_note", "")))
            continue
        left = days_until(exp, today)
        if left < 0:
            res["items"].append((name, "期限が過ぎています", "{}（{}日過ぎ）".format(exp.isoformat(), -left)))
            res["deadlines"].append("鍵：{} の期限 {} は過ぎています（{}日過ぎ）".format(name, exp.isoformat(), -left))
        elif left <= near:
            res["items"].append((name, "期限が近いです", "{}（あと{}日）".format(exp.isoformat(), left)))
            res["deadlines"].append("鍵：{} の期限 {}（あと{}日）".format(name, exp.isoformat(), left))
        else:
            res["items"].append((name, "期限は先です", "{}（あと{}日）".format(exp.isoformat(), left)))
    return res


def check_somu(target, ws, today):
    src = expand(target["source"])
    near = int(target.get("near_days", 14))
    res = {"label": target["label"], "items": [], "anomalies": [], "deadlines": [], "missing": []}
    if not os.path.exists(src):
        res["missing"].append("台帳そのものがまだありません：" + target["source"])
        return res
    data = load_json(src)
    deadlines = data.get("deadlines", [])
    res["total"] = len(deadlines)
    done_states = {"完了", "対応済み"}
    for d in deadlines:
        name = d.get("name", "?")
        state = d.get("state", "")
        day = parse_day(d.get("date"))
        if state in done_states:
            res["items"].append((name, "済み", "状態：{}".format(state)))
            continue
        if day is None:
            res["items"].append((name, "日付なし", "状態：{}".format(state)))
            continue
        left = days_until(day, today)
        if left < 0:
            res["items"].append((name, "期限が過ぎています", "{}（{}日過ぎ、状態：{}）".format(day.isoformat(), -left, state)))
            res["deadlines"].append("総務：{} の期限 {} は過ぎています（{}日過ぎ、状態：{}）".format(name, day.isoformat(), -left, state))
        elif left <= near:
            res["items"].append((name, "期限が近いです", "{}（あと{}日、状態：{}）".format(day.isoformat(), left, state)))
            res["deadlines"].append("総務：{} の期限 {}（あと{}日、状態：{}）".format(name, day.isoformat(), left, state))
        else:
            res["items"].append((name, "期限は先です", "{}（あと{}日、状態：{}）".format(day.isoformat(), left, state)))
    return res


CHECKERS = {
    "lan": check_lan,
    "ai-pc": check_ai_pc,
    "avatars": check_avatars,
    "manager": check_manager,
    "keys": check_keys,
    "somu": check_somu,
}


def run_patrol(config):
    ws = expand(config.get("workspace", "~/workspace"))
    today = date.today()
    results = []
    for t in config.get("targets", []):
        fn = CHECKERS.get(t.get("kind"))
        if fn is None:
            r = {"label": t.get("label", t.get("key", "?")), "items": [],
                 "anomalies": [], "deadlines": [],
                 "missing": ["種類が分からないため見回れませんでした：" + str(t.get("kind"))]}
        else:
            try:
                r = fn(t, ws, today)
            except Exception as e:  # 読めなかった事も事実として出す
                r = {"label": t.get("label", t.get("key", "?")), "items": [],
                     "anomalies": [], "deadlines": [],
                     "missing": ["台帳が読めませんでした：{}（{}）".format(t.get("source", ""), e)]}
        r.setdefault("total", len(r["items"]))
        results.append(r)
    return today, results


def totals(results):
    total = sum(r.get("total", 0) for r in results)
    anomalies = [a for r in results for a in r["anomalies"]]
    deadlines = [d for r in results for d in r["deadlines"]]
    missing = [m for r in results for m in r["missing"]]
    return total, anomalies, deadlines, missing


# ---------------------------------------------------------------- 表示

def cmd_patrol(config):
    today, results = run_patrol(config)
    total, anomalies, deadlines, missing = totals(results)
    print("見回り結果（{}）".format(today.isoformat()))
    print("見回った件数の合計：{}件".format(total))
    print()
    for r in results:
        ok = sum(1 for _, s, _ in r["items"] if s == "あります")
        if any(s == "あります" for _, s, _ in r["items"]):
            print("■ {}：{}件（あります {}件）".format(r["label"], r.get("total", 0), ok))
        else:
            print("■ {}：{}件".format(r["label"], r.get("total", 0)))
        for name, state, note in r["items"]:
            if state != "あります":
                print("  - {}：{}（{}）".format(name, state, note))
    print()
    print("【異常の一覧】")
    if anomalies:
        for a in anomalies:
            print("  ・" + a)
    else:
        print("  異常はありませんでした。")
    print()
    print("【近い期限の一覧】")
    if deadlines:
        for d in deadlines:
            print("  ・" + d)
    else:
        print("  近い期限はありませんでした。")
    if missing:
        print()
        print("【まだ無いもの】")
        for m in missing:
            print("  ・" + m)
    return 0


MAP_INTRO = {
    "ソフトウェアLAN": "人とAIと場所をつなぐ線の台帳です。誰がどこにいるかの見取り図です。",
    "ソフトウェアパソコン（社内版）": "道具と部品の置き場所の台帳です。AISの道具箱です。",
    "アバター管理台帳": "応対するAI達の顔ぶれの台帳です。誰がどこに出ているかが分かります。",
    "各係の台帳（マネージャーの対象）": "仕事の係ごとに持っている台帳です。進行・顧客・営業などの台帳です。",
    "鍵と接続の台帳": "外部の仕組みとつなぐ鍵の一覧です。値そのものは書いてありません。",
    "総務本部の期限": "AIS全体の締め切りの一覧です。",
}


def map_lines(today, results):
    total, anomalies, deadlines, missing = totals(results)
    lines = []
    lines.append("AISの見取り図（{} 時点）".format(today.isoformat()))
    lines.append("")
    lines.append("全体では、見回れる物が {} 件あります。".format(total))
    lines.append("異常は {} 件、近い期限は {} 件です。".format(len(anomalies), len(deadlines)))
    lines.append("")
    for r in results:
        lines.append("■ " + r["label"])
        intro = MAP_INTRO.get(r["label"])
        if intro:
            lines.append("  " + intro)
        ok = sum(1 for _, s, _ in r["items"] if s == "あります")
        if any(s == "あります" for _, s, _ in r["items"]):
            lines.append("  件数：{}件（あります {}件）".format(r.get("total", 0), ok))
        else:
            lines.append("  件数：{}件".format(r.get("total", 0)))
        for name, state, note in r["items"]:
            lines.append("  - {}：{}（{}）".format(name, state, note))
        lines.append("")
    return lines


def cmd_map(config):
    today, results = run_patrol(config)
    for line in map_lines(today, results):
        print(line)
    return 0


def cmd_report(config):
    today, results = run_patrol(config)
    total, anomalies, deadlines, missing = totals(results)
    lines = []
    lines.append("# 見回り報告書（{}）".format(today.isoformat()))
    lines.append("")
    lines.append("見回り係が、AIS全体を一巡して点検した結果です。読み取り専門で、対象は書き換えていません。")
    lines.append("")
    lines.append("## まとめ")
    lines.append("")
    lines.append("- 見回った件数の合計：{}件".format(total))
    lines.append("- 異常：{}件".format(len(anomalies)))
    lines.append("- 近い期限：{}件".format(len(deadlines)))
    lines.append("")
    lines.append("## 異常の一覧")
    lines.append("")
    if anomalies:
        for a in anomalies:
            lines.append("- " + a)
    else:
        lines.append("異常はありませんでした。")
    lines.append("")
    lines.append("## 近い期限の一覧")
    lines.append("")
    if deadlines:
        for d in deadlines:
            lines.append("- " + d)
    else:
        lines.append("近い期限はありませんでした。")
    lines.append("")
    if missing:
        lines.append("## まだ無いもの")
        lines.append("")
        for m in missing:
            lines.append("- " + m)
        lines.append("")
    lines.append("## 見取り図")
    lines.append("")
    for line in map_lines(today, results)[3:]:
        if line.startswith("■ "):
            lines.append("### " + line[2:])
        elif line.startswith("  - "):
            lines.append("- " + line[4:])
        elif line.startswith("  "):
            lines.append(line[2:])
        else:
            lines.append(line)
    lines.append("")
    lines.append("---")
    lines.append("見回り係（patrol-tool）による自動生成。異常の対応は、人や担当の係の仕事です。")
    text = "\n".join(lines) + "\n"
    os.makedirs(REPORTS_DIR, exist_ok=True)
    path = os.path.join(REPORTS_DIR, "見回り報告書-{}.md".format(today.isoformat()))
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print("報告書を作りました：" + path)
    print()
    print(text)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="見回り係：AIS全体を一巡して点検する（読み取り専門）")
    ap.add_argument("command", choices=["patrol", "map", "report"])
    ap.add_argument("--config", default=DEFAULT_CONFIG)
    args = ap.parse_args(argv)
    with open(args.config, encoding="utf-8") as f:
        config = json.load(f)
    if args.command == "patrol":
        return cmd_patrol(config)
    if args.command == "map":
        return cmd_map(config)
    return cmd_report(config)


if __name__ == "__main__":
    sys.exit(main())
