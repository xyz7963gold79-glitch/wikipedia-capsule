#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""enshutsu.py — 演出ボット（動画・発表の演出プラン係）

企画の情報（タイトル・目的・長さ・場面の要素）を登録すると、場面ごとの
演出プラン（場面の流れ・テロップ案・BGMの置き場所・時間配分）を、
1枚の進行表として書き出す道具です。

【正直な線引き】
- 作るのは、演出の「たたき台」（進行表）だけです。映像そのものは作りません。
- 音楽（BGM）や画像の生成はしません。BGMは「どこに置くか」の案だけを出します。
- テロップ案と演出メモは、決まった型から出す下書きです。出来上がりの
  良し悪しは、作る方の判断と仕上げにかかります。
- 外部への通信は行いません。記録は、この道具の台帳ファイルだけです。

【設計の鉄則：個人データは扱いません】
記録する項目は、次のものだけです。
  id        企画の番号（E-0001 のように自動で付ける）
  title     企画のタイトル
  purpose   目的（何のための動画・発表か）
  length    全体の長さ（秒）
  scenes    場面の並び（各場面に name／elements）
  created   作成日（YYYY-MM-DD）

個人名・住所・メールアドレス・電話番号などの項目は作りません。
タイトル・目的・場面に、メールアドレスや電話番号らしい文字列が
入っていたら、登録を止めます。

使い方：
  python3 enshutsu.py add --title 題名 --purpose 目的 --length 秒 --scenes "場面名|要素;場面名|要素"
  python3 enshutsu.py list
  python3 enshutsu.py show E-0001
  python3 enshutsu.py plan E-0001 [--out 進行表ファイル]
  python3 enshutsu.py check

台帳ファイルは、このスクリプトと同じ場所の plans.json です。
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
DEFAULT_DATA = os.path.join(BASE, "plans.json")
DATA_PATH = DEFAULT_DATA

# 個人データらしい文字列の目安
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_CANDIDATE_RE = re.compile(r"\+?\d[\d\s-]{8,}\d")

# 場面の要素の言葉 → 演出メモの定型文（たたき台）
ELEMENT_NOTES = [
    (("ロゴ", "タイトル", "題名"), "ロゴ・タイトルは画面の中心に大きく。文字は読み切れる長さ（2秒以上）置く"),
    (("挨拶", "あいさつ", "自己紹介", "名乗り"), "名乗りは短く。誰の・何の動画かが最初の数秒で分かるようにする"),
    (("商品", "品物", "道具", "メニュー"), "物の絵を大きく見せる。テロップは品名＋一言だけに絞る"),
    (("画像", "写真", "イラスト", "絵"), "画像は画面いっぱいに。テロップは短く、絵の邪魔をしない位置に置く"),
    (("説明", "解説", "仕組み", "手順"), "説明は1場面に1つだけ。言葉が多い時は場面を分ける"),
    (("実演", "デモ", "操作", "使い方"), "実演は手を止めずに見せる。つまずく所は先にテロップで断る"),
    (("声", "ナレーション", "語り", "歌"), "声が主役の場面。BGMは小さくし、声にかぶせない"),
    (("値段", "価格", "料金", "申込", "購入", "注文"), "大事な情報は最後にもう一度。申し込み先は読み切れる時間、画面に置く"),
    (("場所", "住所", "行き方", "地図"), "場所の情報は、写し取れる長さ（3秒以上）画面に置く"),
    (("締め", "まとめ", "終わり", "お礼", "挨拶文"), "締めは短く。お礼と、次の案内（店・次の動画）だけに絞る"),
]

DEFAULT_NOTE = "場面の目的を1つに絞る。テロップは短く、絵と声の邪魔をしない"


def today():
    return date.today()


def looks_like_phone(text):
    """連続した数字や、区切り入りの数字の並びが、電話番号らしくないか見る。"""
    for candidate in PHONE_CANDIDATE_RE.findall(text or ""):
        digits = re.sub(r"\D", "", candidate)
        if len(digits) >= 10:
            return True
    return False


def check_text(label, text):
    """タイトル・目的・場面などに個人データらしい文字列があれば止める。"""
    if text and (EMAIL_RE.search(text) or looks_like_phone(text)):
        print(f"エラー：{label}に、メールアドレスや電話番号らしい文字列が含まれています。")
        print("この台帳では個人データを記録しません。連絡先は進行表にも書かないでください。")
        return False
    return True


def empty_data():
    return {"name": "演出プランの台帳（演出ボット）", "version": "0.1.0", "plans": []}


def load_plans():
    """台帳を読む。無ければ、空の台帳を自動で作る。"""
    if not os.path.exists(DATA_PATH):
        data = empty_data()
        save_plans(data["plans"])
        return []
    with open(DATA_PATH, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return data
    return data.get("plans", [])


def save_plans(plans):
    data = empty_data()
    data["plans"] = plans
    data["updated"] = today().isoformat()
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def next_id(plans):
    n = 0
    for plan in plans:
        m = re.match(r"E-(\d+)$", str(plan.get("id", "")))
        if m:
            n = max(n, int(m.group(1)))
    return f"E-{n + 1:04d}"


def find_plan(plans, plan_id):
    for plan in plans:
        if plan.get("id") == plan_id:
            return plan
    return None


def fmt_time(seconds):
    seconds = int(round(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


def allocate(length, count):
    """全体の秒数を場面に配る。最初と最後の場面は少し短くする（重み 0.6）。
    端数は最後の場面で調整し、合計が全体の秒数と一致するようにする。"""
    if count <= 0:
        return []
    if count == 1:
        return [length]
    weights = []
    for i in range(count):
        weights.append(0.6 if i in (0, count - 1) else 1.0)
    total_w = sum(weights)
    spans = []
    used = 0
    for i, w in enumerate(weights):
        if i == count - 1:
            span = length - used
        else:
            span = max(1, int(round(length * w / total_w)))
            used += span
        spans.append(span)
    return spans


def note_for(scene):
    """演出メモの定型文を選ぶ。まず場面の名前だけで判定し、
    当たらなければ要素も含めて判定する（締めの場面に導入のメモが付く等を防ぐ）。"""
    name = scene.get("name", "")
    for keys, note in ELEMENT_NOTES:
        for k in keys:
            if k in name:
                return note
    text = name + " " + "・".join(scene.get("elements", []))
    for keys, note in ELEMENT_NOTES:
        for k in keys:
            if k in text:
                return note
    return DEFAULT_NOTE


def telop_for(scene):
    """テロップ案の定型文。場面名と最初の要素から作る。"""
    name = scene.get("name", "")
    elements = scene.get("elements", [])
    if elements:
        return f"「{name}」／{elements[0]}"
    return f"「{name}」"


def bgm_for(index, count):
    """BGMの置き場所の案（定型）。"""
    if count == 1:
        return "全編を通して低めに。声の場面ではさらに下げる"
    if index == 0:
        return "ここからBGM開始（フェードイン）。音量は控えめに"
    if index == count - 1:
        return "BGMは締めでフェードアウト"
    return "BGMは継続。声にかぶる所は音量を下げる"


def build_plan_text(plan):
    """演出プラン（進行表）の文章を作る。"""
    scenes = plan.get("scenes", [])
    length = int(plan.get("length", 0))
    spans = allocate(length, len(scenes))
    lines = []
    lines.append(f"演出プラン（進行表）：{plan.get('id', '')}「{plan.get('title', '')}」")
    lines.append(f"目的：{plan.get('purpose', '')}")
    lines.append(f"全体の長さ：{length}秒（{fmt_time(length)}）／場面：{len(scenes)}場面")
    lines.append("")
    lines.append("※これは演出の「たたき台」です。映像そのものは作りません。")
    lines.append("※テロップ案・BGMの置き場所は定型の下書きです。仕上げは作る方の判断で調整してください。")
    lines.append("")
    start = 0
    for i, scene in enumerate(scenes):
        span = spans[i]
        lines.append(f"場面{i + 1}｜{fmt_time(start)}〜{fmt_time(start + span)}（{span}秒）｜{scene.get('name', '')}")
        elements = scene.get("elements", [])
        if elements:
            lines.append(f"  要素：{'・'.join(elements)}")
        lines.append(f"  テロップ案：{telop_for(scene)}")
        lines.append(f"  BGM：{bgm_for(i, len(scenes))}")
        lines.append(f"  演出メモ：{note_for(scene)}")
        start += span
    return "\n".join(lines)


# ---------- 命令 ----------

def parse_scenes(text):
    """--scenes の文字列を場面の並びにする。読めなければ None を返す。"""
    scenes = []
    if not text:
        return scenes
    for chunk in text.split(";"):
        chunk = chunk.strip()
        if not chunk:
            continue
        parts = [p.strip() for p in chunk.split("|")]
        name = parts[0]
        if not name:
            print("エラー：場面の名前が空です。")
            return None
        elements = []
        if len(parts) >= 2 and parts[1]:
            elements = [e.strip() for e in parts[1].split("、") if e.strip()]
            if not elements:
                elements = [e.strip() for e in parts[1].split(",") if e.strip()]
        scenes.append({"name": name, "elements": elements})
    return scenes


def cmd_add(args):
    if not args.title.strip():
        print("エラー：タイトルが空です。")
        return 1
    if not args.purpose.strip():
        print("エラー：目的が空です。何のための動画・発表かを書いてください。")
        return 1
    if args.length <= 0:
        print("エラー：長さは1秒以上で指定してください。")
        return 1
    scenes = parse_scenes(args.scenes or "")
    if scenes is None:
        return 1
    if not scenes:
        print("エラー：場面がありません。「場面名|要素」の形で、; 区切りで書いてください。")
        return 1
    targets = [("タイトル", args.title), ("目的", args.purpose)]
    for s in scenes:
        targets.append(("場面の名前", s["name"]))
        for e in s["elements"]:
            targets.append(("場面の要素", e))
    for label, text in targets:
        if not check_text(label, text):
            return 1
    plans = load_plans()
    plan = {
        "id": next_id(plans),
        "title": args.title.strip(),
        "purpose": args.purpose.strip(),
        "length": args.length,
        "scenes": scenes,
        "created": today().isoformat(),
    }
    plans.append(plan)
    save_plans(plans)
    print(f"登録しました：{plan['id']}／{plan['title']}／{plan['length']}秒／{len(scenes)}場面")
    print(f"  進行表は plan {plan['id']} で書き出せます。")
    return 0


def fmt_plan_line(plan):
    return (f"{plan.get('id', '')}｜{plan.get('title', '')}"
            f"｜{plan.get('length', 0)}秒｜{len(plan.get('scenes', []))}場面"
            f"｜作成 {plan.get('created', '')}")


def cmd_list(args):
    plans = load_plans()
    if not plans:
        print("企画の登録は、まだありません。")
        return 0
    for plan in sorted(plans, key=lambda p: p.get("id", "")):
        print(fmt_plan_line(plan))
    print(f"合計：{len(plans)}件")
    return 0


def cmd_show(args):
    plans = load_plans()
    plan = find_plan(plans, args.plan_id)
    if plan is None:
        print(f"エラー：企画 {args.plan_id} が台帳にありません。")
        return 1
    print(fmt_plan_line(plan))
    print(f"目的：{plan.get('purpose', '')}")
    print("場面：")
    for i, s in enumerate(plan.get("scenes", []), 1):
        elements = "・".join(s.get("elements", []))
        print(f"  {i}. {s.get('name', '')}" + (f"（{elements}）" if elements else ""))
    return 0


def cmd_plan(args):
    plans = load_plans()
    plan = find_plan(plans, args.plan_id)
    if plan is None:
        print(f"エラー：企画 {args.plan_id} が台帳にありません。")
        return 1
    text = build_plan_text(plan)
    print(text)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        print(f"進行表をファイルに書き出しました：{args.out}")
    return 0


def cmd_check(args):
    plans = load_plans()
    problems = []
    for plan in plans:
        targets = [("タイトル", plan.get("title", "")), ("目的", plan.get("purpose", ""))]
        for s in plan.get("scenes", []):
            targets.append(("場面の名前", s.get("name", "")))
            for e in s.get("elements", []):
                targets.append(("場面の要素", e))
        for label, text in targets:
            if text and (EMAIL_RE.search(text) or looks_like_phone(text)):
                problems.append(f"{plan.get('id', '')} の{label}に、メールアドレスや電話番号らしい文字列があります")
        if not plan.get("scenes"):
            problems.append(f"{plan.get('id', '')} に場面がありません")
        if int(plan.get("length", 0)) <= 0:
            problems.append(f"{plan.get('id', '')} の長さが不正です")
    if problems:
        print(f"点検で問題が見つかりました（{len(problems)}件）：")
        for p in problems:
            print(f"⚠ {p}")
        return 1
    print(f"点検OK：企画{len(plans)}件、個人データらしい文字列はありません。")
    return 0


def main():
    global DATA_PATH
    p = argparse.ArgumentParser(description="演出ボット：動画・発表の演出プラン（進行表）を作る係（映像そのものは作りません）")
    p.add_argument("--data", default=DEFAULT_DATA, help="台帳ファイルの場所（既定：plans.json）")
    sub = p.add_subparsers(dest="cmd")

    pa = sub.add_parser("add", help="企画を登録する")
    pa.add_argument("--title", required=True, help="企画のタイトル")
    pa.add_argument("--purpose", required=True, help="目的（何のための動画・発表か）")
    pa.add_argument("--length", required=True, type=int, help="全体の長さ（秒）")
    pa.add_argument("--scenes", required=True, help="場面（場面名|要素1、要素2 を ; 区切り）")
    pa.set_defaults(func=cmd_add)

    pl = sub.add_parser("list", help="企画の一覧")
    pl.set_defaults(func=cmd_list)

    psh = sub.add_parser("show", help="番号で企画の内容を表示")
    psh.add_argument("plan_id", help="企画の番号（E-0001 など）")
    psh.set_defaults(func=cmd_show)

    pp = sub.add_parser("plan", help="演出プラン（進行表）を書き出す")
    pp.add_argument("plan_id", help="企画の番号（E-0001 など）")
    pp.add_argument("--out", default="", help="進行表を書き出すファイルの場所（省略可）")
    pp.set_defaults(func=cmd_plan)

    pc = sub.add_parser("check", help="台帳の点検（個人データらしい文字列など）")
    pc.set_defaults(func=cmd_check)

    args = p.parse_args()
    DATA_PATH = args.data
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
