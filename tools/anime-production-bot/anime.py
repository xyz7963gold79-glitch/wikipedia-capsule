#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""anime.py — アニメ制作ボット（アニメ制作の進行管理係）

アニメ制作の進行を管理する道具です。作品（話）を登録し、脚本ファイルから
場面表（場面・絵の内容・セリフ・声・音楽）を起こし、制作の進み具合
（絵／声／編集／公開）を記録・表示します。

【土台にしている既存の仕組み】
- 脚本の形式と場面の切り分けは、seihai-tool の prompt_sheet.py
  （脚本→画像プロンプト下書き）と同じ約束です。「場面N」の見出し、
  【絵の説明】【セリフ】の区切り、「場面表」の見出しの位置で分けます。
- 制作の進め方は、家族アニメ『星海鉄道カプセル便』のやり方に合わせています。
  音楽は動画ファイルへ直接ミックスし、音量は −14 LUFS を目安に実測する。
  字幕は日本語／英語の2言語を用意する。——この道具は、その段取りを
  場面表と進み具合の記録として支えます。

【正直な線引き】
- この道具が作るのは、場面表と進み具合の記録（文章）だけです。
  映像・絵・音声そのものは作りません。
- 脚本からの場面表起こしは、決まった形式に沿った機械的な切り分けです。
  形式から外れた脚本は、正しく切れない事があります。
- 声の担当は、登場人物ファイルに書かれた対応の通りに出ます。
  実際の収録や配役の判断は、作る方が行います。
- 外部への通信は行いません。記録は、この道具の台帳ファイルだけです。

【設計の鉄則：個人データは扱いません】
記録する項目は、次のものだけです。
  id        作品の番号（A-0001 のように自動で付ける）
  title     作品（話）のタイトル
  series    シリーズ名
  script    脚本ファイルの名前
  music     音楽（曲名・方針）
  length    全体の長さ（秒）
  scenes    場面の並び（番号・見出し・絵の内容・セリフ・声・音楽・進み具合）
  release   公開の進み具合（未着手／制作中／完了）と公開日
  created   作成日（YYYY-MM-DD）

個人名・住所・メールアドレス・電話番号などの項目は作りません。
タイトル・シリーズ名・音楽に、メールアドレスや電話番号らしい文字列が
入っていたら、登録を止めます（セリフ等の創作の文章は対象外です）。

使い方：
  python3 anime.py add --title 題名 [--series シリーズ名] [--script 脚本.md] [--music 曲名] [--length 秒]
  python3 anime.py import A-0001 --script 脚本.md [--characters 登場人物.json]
  python3 anime.py list
  python3 anime.py show A-0001
  python3 anime.py sheet A-0001 [--out 場面表ファイル]
  python3 anime.py status A-0001 --stage 絵 --value 完了 [--scene 3 | --all]
  python3 anime.py status A-0001 --stage 公開 --value 完了 [--date 2026-12-03]
  python3 anime.py progress A-0001
  python3 anime.py check

台帳ファイルは、このスクリプトと同じ場所の works.json です。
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
DEFAULT_DATA = os.path.join(BASE, "works.json")
DATA_PATH = DEFAULT_DATA

# 個人データらしい文字列の目安
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_CANDIDATE_RE = re.compile(r"\+?\d[\d\s-]{8,}\d")

# 進み具合の段階と値
SCENE_STAGES = ["絵", "声", "編集"]
WORK_STAGES = ["公開"]
STAGE_VALUES = ["未着手", "制作中", "完了"]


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
    """タイトル等に個人データらしい文字列があれば止める。"""
    if text and (EMAIL_RE.search(text) or looks_like_phone(text)):
        print(f"エラー：{label}に、メールアドレスや電話番号らしい文字列が含まれています。")
        print("この台帳では個人データを記録しません。連絡先は場面表にも書かないでください。")
        return False
    return True


def empty_data():
    return {"name": "アニメ制作の台帳（アニメ制作ボット）", "version": "0.1.0", "works": []}


def load_works():
    """台帳を読む。無ければ、空の台帳を自動で作る。"""
    if not os.path.exists(DATA_PATH):
        data = empty_data()
        save_works(data["works"])
        return []
    with open(DATA_PATH, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return data
    return data.get("works", [])


def save_works(works):
    data = empty_data()
    data["works"] = works
    data["updated"] = today().isoformat()
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def next_id(works):
    n = 0
    for work in works:
        m = re.match(r"A-(\d+)$", str(work.get("id", "")))
        if m:
            n = max(n, int(m.group(1)))
    return f"A-{n + 1:04d}"


def find_work(works, work_id):
    for work in works:
        if work.get("id") == work_id:
            return work
    return None


def new_scene_stages():
    return {stage: "未着手" for stage in SCENE_STAGES}


# ---------- 脚本の切り分け（prompt_sheet.py と同じ約束） ----------

SCENE_HEAD_RE = re.compile(r"^場面\s*(\d+)")
HYODAI_RE = re.compile(r"場面\s*(\d+)\s*[:：]\s*(.*)")
SPEAKER_RE = re.compile(r"^([^：:]{1,12})[：:](.*)$")


def parse_script(script_text, characters):
    """脚本の文章を場面の並びに切り分ける。

    characters は {名前: {"説明": ..., "声": ...}} の辞書（無くてもよい）。
    返り値は scenes（番号・見出し・絵の内容・セリフ・声・音楽・進み具合）の並び。
    """
    lines = script_text.splitlines()

    # 「場面表」の見出しの位置で前後に分ける（prompt_sheet.py と同じ）
    hyodai_index = -1
    for i, line in enumerate(lines):
        if "場面表" in line:
            hyodai_index = i
            break
    if hyodai_index >= 0:
        body_lines = lines[:hyodai_index]
        hyodai_lines = lines[hyodai_index:]
    else:
        body_lines = lines
        hyodai_lines = []

    scene_titles = {}
    for line in hyodai_lines:
        m = HYODAI_RE.search(line)
        if m:
            scene_titles[int(m.group(1))] = m.group(2).strip()

    blocks = []
    current_num = None
    current_lines = []
    for line in body_lines:
        m = SCENE_HEAD_RE.search(line.strip())
        if m:
            if current_num is not None:
                blocks.append((current_num, current_lines))
            current_num = int(m.group(1))
            current_lines = []
        elif current_num is not None:
            current_lines.append(line)
    if current_num is not None:
        blocks.append((current_num, current_lines))

    scenes = []
    for num, block_lines in blocks:
        desc_parts = []
        seif_lines = []
        current = None
        for l in block_lines:
            if "【絵の説明】" in l:
                current = "e"
                after = l.split("【絵の説明】", 1)[1].strip()
                if after:
                    desc_parts.append(after)
                continue
            if "【セリフ】" in l:
                current = "s"
                after = l.split("【セリフ】", 1)[1].strip()
                if after:
                    seif_lines.append(after)
                continue
            if l.strip().startswith("【") and "】" in l:
                current = "other"
                continue
            if current == "e":
                if l.strip() != "":
                    desc_parts.append(l.strip())
            elif current == "s":
                if l.strip() != "":
                    seif_lines.append(l.strip())

        # 話者と声の対応
        speakers = []
        for line in seif_lines:
            m = SPEAKER_RE.match(line.strip())
            if m:
                name = m.group(1).strip()
                if name and name not in speakers:
                    speakers.append(name)
        voice_parts = []
        for name in speakers:
            info = (characters or {}).get(name, {})
            voice = info.get("声", "") if isinstance(info, dict) else ""
            voice_parts.append(f"{name}（声：{voice}）" if voice else f"{name}（声：未定）")

        scenes.append({
            "num": num,
            "title": scene_titles.get(num, ""),
            "picture": " ".join(desc_parts).strip(),
            "dialogue": "\n".join(seif_lines),
            "voice": "、".join(voice_parts),
            "music": "",
            "stages": new_scene_stages(),
        })
    scenes.sort(key=lambda s: s["num"])
    return scenes


# ---------- 表示 ----------

def progress_counts(work):
    """段階ごとの完了数と場面数を返す。"""
    scenes = work.get("scenes", [])
    counts = {}
    for stage in SCENE_STAGES:
        done = sum(1 for s in scenes if s.get("stages", {}).get(stage) == "完了")
        counts[stage] = (done, len(scenes))
    return counts


def progress_line(work):
    counts = progress_counts(work)
    parts = []
    for stage in SCENE_STAGES:
        done, total = counts[stage]
        parts.append(f"{stage} {done}/{total} 完了")
    release = work.get("release", {})
    parts.append(f"公開：{release.get('stage', '未着手')}")
    return "｜".join(parts)


def fmt_work_line(work):
    series = work.get("series", "")
    head = f"{work.get('id', '')}｜"
    if series:
        head += f"{series} "
    head += f"{work.get('title', '')}｜{len(work.get('scenes', []))}場面"
    return head


def build_sheet_text(work):
    """場面表の文章を作る。"""
    lines = []
    lines.append(f"場面表：{work.get('id', '')}「{work.get('title', '')}」")
    if work.get("series"):
        lines.append(f"シリーズ：{work.get('series', '')}")
    if work.get("script"):
        lines.append(f"脚本：{work.get('script', '')}")
    music = work.get("music", "")
    lines.append(f"音楽：{music}" if music else "音楽：（未定）")
    if int(work.get("length", 0) or 0) > 0:
        lines.append(f"全体の長さ：{int(work.get('length', 0))}秒")
    lines.append(f"進み具合：{progress_line(work)}")
    release = work.get("release", {})
    if release.get("date"):
        lines.append(f"公開日：{release.get('date', '')}")
    lines.append("")
    lines.append("※これは制作の進行と材料を管理する場面表です。映像・絵・音声そのものは作りません。")
    lines.append("※音楽は動画ファイルへ直接ミックスし、音量は −14 LUFS を目安に実測する事。字幕は日本語／英語の2言語を用意する事。")
    lines.append("")
    for scene in work.get("scenes", []):
        title = scene.get("title", "")
        lines.append(f"場面{scene.get('num', '')}" + (f"｜{title}" if title else ""))
        lines.append(f"  絵の内容：{scene.get('picture', '')}")
        dialogue = scene.get("dialogue", "")
        if dialogue:
            lines.append("  セリフ：")
            for dl in dialogue.split("\n"):
                lines.append(f"    {dl}")
        else:
            lines.append("  セリフ：（なし）")
        lines.append(f"  声：{scene.get('voice', '') or '（未定）'}")
        scene_music = scene.get("music", "")
        lines.append(f"  音楽：{scene_music or music or '（未定）'}")
        stages = scene.get("stages", {})
        lines.append("  進み具合：" + " ".join(
            f"{stage}={stages.get(stage, '未着手')}" for stage in SCENE_STAGES))
    return "\n".join(lines)


# ---------- 命令 ----------

def cmd_add(args):
    if not args.title.strip():
        print("エラー：タイトルが空です。")
        return 1
    if args.length < 0:
        print("エラー：長さは0秒以上で指定してください。")
        return 1
    for label, text in (("タイトル", args.title), ("シリーズ名", args.series or ""),
                        ("音楽", args.music or "")):
        if not check_text(label, text):
            return 1
    works = load_works()
    work = {
        "id": next_id(works),
        "title": args.title.strip(),
        "series": (args.series or "").strip(),
        "script": (args.script or "").strip(),
        "music": (args.music or "").strip(),
        "length": args.length,
        "scenes": [],
        "release": {"stage": "未着手", "date": ""},
        "created": today().isoformat(),
    }
    works.append(work)
    save_works(works)
    print(f"登録しました：{work['id']}／{work['title']}")
    print(f"  脚本から場面表を起こす時は import {work['id']} --script 脚本.md を使ってください。")
    return 0


def cmd_import(args):
    works = load_works()
    work = find_work(works, args.work_id)
    if work is None:
        print(f"エラー：作品 {args.work_id} が台帳にありません。")
        return 1
    if not os.path.exists(args.script):
        print(f"エラー：脚本ファイルが見つかりません: {args.script}")
        return 1
    try:
        with open(args.script, encoding="utf-8") as f:
            script_text = f.read()
    except OSError as e:
        print(f"エラー：脚本ファイルを読めません: {args.script} ({e})")
        return 1
    characters = {}
    if args.characters:
        if not os.path.exists(args.characters):
            print(f"エラー：登場人物ファイルが見つかりません: {args.characters}")
            return 1
        try:
            with open(args.characters, encoding="utf-8") as f:
                characters = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            print(f"エラー：登場人物ファイルを読めません: {args.characters} ({e})")
            return 1
        if not isinstance(characters, dict):
            print("エラー：登場人物ファイルは、名前をキーにした辞書である必要があります。")
            return 1
    scenes = parse_script(script_text, characters)
    if not scenes:
        print("エラー：脚本から場面が読み取れませんでした。「場面N」の見出しがあるか確かめてください。")
        return 1
    # 既にある場面の進み具合は、場面番号が同じ物を引き継ぐ
    old = {s.get("num"): s for s in work.get("scenes", [])}
    for scene in scenes:
        if scene["num"] in old:
            scene["stages"] = old[scene["num"]].get("stages", new_scene_stages())
            if not scene["music"]:
                scene["music"] = old[scene["num"]].get("music", "")
    work["scenes"] = scenes
    work["script"] = os.path.basename(args.script)
    save_works(works)
    print(f"場面表を起こしました：{work['id']}／{len(scenes)}場面（脚本：{work['script']}）")
    return 0


def cmd_list(args):
    works = load_works()
    if not works:
        print("作品の登録は、まだありません。")
        return 0
    for work in sorted(works, key=lambda w: w.get("id", "")):
        print(fmt_work_line(work))
        print(f"  進み具合：{progress_line(work)}")
    print(f"合計：{len(works)}件")
    return 0


def cmd_show(args):
    works = load_works()
    work = find_work(works, args.work_id)
    if work is None:
        print(f"エラー：作品 {args.work_id} が台帳にありません。")
        return 1
    print(fmt_work_line(work))
    if work.get("script"):
        print(f"脚本：{work.get('script', '')}")
    print(f"音楽：{work.get('music', '') or '（未定）'}")
    print(f"進み具合：{progress_line(work)}")
    print("場面：")
    for s in work.get("scenes", []):
        stages = s.get("stages", {})
        stage_text = " ".join(f"{stage}={stages.get(stage, '未着手')}" for stage in SCENE_STAGES)
        print(f"  場面{s.get('num', '')}. {s.get('title', '')}（{stage_text}）")
    return 0


def cmd_sheet(args):
    works = load_works()
    work = find_work(works, args.work_id)
    if work is None:
        print(f"エラー：作品 {args.work_id} が台帳にありません。")
        return 1
    text = build_sheet_text(work)
    print(text)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        print(f"場面表をファイルに書き出しました：{args.out}")
    return 0


def cmd_status(args):
    if args.stage not in SCENE_STAGES + WORK_STAGES:
        print(f"エラー：段階は {'／'.join(SCENE_STAGES + WORK_STAGES)} のどれかで指定してください。")
        return 1
    if args.value not in STAGE_VALUES:
        print(f"エラー：進み具合は {'／'.join(STAGE_VALUES)} のどれかで指定してください。")
        return 1
    works = load_works()
    work = find_work(works, args.work_id)
    if work is None:
        print(f"エラー：作品 {args.work_id} が台帳にありません。")
        return 1
    if args.stage in WORK_STAGES:
        release = work.setdefault("release", {"stage": "未着手", "date": ""})
        release["stage"] = args.value
        if args.date:
            release["date"] = args.date
        elif args.value == "完了" and not release.get("date"):
            release["date"] = today().isoformat()
        save_works(works)
        print(f"更新しました：{work['id']}／公開={args.value}"
              + (f"／公開日 {release['date']}" if release.get("date") else ""))
        return 0
    scenes = work.get("scenes", [])
    if not scenes:
        print("エラー：場面がまだありません。先に import で場面表を起こしてください。")
        return 1
    if args.all:
        targets = scenes
    elif args.scene is not None:
        targets = [s for s in scenes if s.get("num") == args.scene]
        if not targets:
            print(f"エラー：場面{args.scene} がありません。")
            return 1
    else:
        print("エラー：場面ごとの更新には --scene 番号 か --all を指定してください。")
        return 1
    for scene in targets:
        scene.setdefault("stages", new_scene_stages())
        scene["stages"][args.stage] = args.value
    save_works(works)
    where = "全場面" if args.all else f"場面{args.scene}"
    print(f"更新しました：{work['id']}／{where}／{args.stage}={args.value}")
    return 0


def cmd_progress(args):
    works = load_works()
    work = find_work(works, args.work_id)
    if work is None:
        print(f"エラー：作品 {args.work_id} が台帳にありません。")
        return 1
    print(fmt_work_line(work))
    counts = progress_counts(work)
    for stage in SCENE_STAGES:
        done, total = counts[stage]
        doing = sum(1 for s in work.get("scenes", [])
                    if s.get("stages", {}).get(stage) == "制作中")
        print(f"{stage}：完了 {done}／制作中 {doing}／全 {total} 場面")
    release = work.get("release", {})
    print(f"公開：{release.get('stage', '未着手')}"
          + (f"（公開日 {release.get('date', '')}）" if release.get("date") else ""))
    return 0


def cmd_check(args):
    works = load_works()
    problems = []
    for work in works:
        wid = work.get("id", "")
        for label, text in (("タイトル", work.get("title", "")),
                            ("シリーズ名", work.get("series", "")),
                            ("音楽", work.get("music", ""))):
            if text and (EMAIL_RE.search(text) or looks_like_phone(text)):
                problems.append(f"{wid} の{label}に、メールアドレスや電話番号らしい文字列があります")
        for s in work.get("scenes", []):
            stages = s.get("stages", {})
            for stage in SCENE_STAGES:
                if stages.get(stage) not in STAGE_VALUES:
                    problems.append(f"{wid} の場面{s.get('num', '')}の段階「{stage}」の値が不正です")
        release_stage = work.get("release", {}).get("stage", "未着手")
        if release_stage not in STAGE_VALUES:
            problems.append(f"{wid} の公開の値が不正です")
    if problems:
        print(f"点検で問題が見つかりました（{len(problems)}件）：")
        for p in problems:
            print(f"⚠ {p}")
        return 1
    print(f"点検OK：作品{len(works)}件、個人データらしい文字列はありません。")
    return 0


def main():
    global DATA_PATH
    p = argparse.ArgumentParser(description="アニメ制作ボット：アニメ制作の進行（場面表と進み具合）を管理する係（映像そのものは作りません）")
    p.add_argument("--data", default=DEFAULT_DATA, help="台帳ファイルの場所（既定：works.json）")
    sub = p.add_subparsers(dest="cmd")

    pa = sub.add_parser("add", help="作品を登録する")
    pa.add_argument("--title", required=True, help="作品（話）のタイトル")
    pa.add_argument("--series", default="", help="シリーズ名（省略可）")
    pa.add_argument("--script", default="", help="脚本ファイルの名前（省略可）")
    pa.add_argument("--music", default="", help="音楽（曲名・方針）（省略可）")
    pa.add_argument("--length", type=int, default=0, help="全体の長さ（秒）（省略可）")
    pa.set_defaults(func=cmd_add)

    pi = sub.add_parser("import", help="脚本ファイルから場面表を起こす")
    pi.add_argument("work_id", help="作品の番号（A-0001 など）")
    pi.add_argument("--script", required=True, help="脚本ファイルの場所")
    pi.add_argument("--characters", default="", help="登場人物ファイルの場所（名前→説明・声の対応）（省略可）")
    pi.set_defaults(func=cmd_import)

    pl = sub.add_parser("list", help="作品の一覧")
    pl.set_defaults(func=cmd_list)

    psh = sub.add_parser("show", help="番号で作品の内容と進み具合を表示")
    psh.add_argument("work_id", help="作品の番号（A-0001 など）")
    psh.set_defaults(func=cmd_show)

    pst = sub.add_parser("sheet", help="場面表を書き出す")
    pst.add_argument("work_id", help="作品の番号（A-0001 など）")
    pst.add_argument("--out", default="", help="場面表を書き出すファイルの場所（省略可）")
    pst.set_defaults(func=cmd_sheet)

    psu = sub.add_parser("status", help="進み具合を更新する")
    psu.add_argument("work_id", help="作品の番号（A-0001 など）")
    psu.add_argument("--stage", required=True, help="段階（絵／声／編集／公開）")
    psu.add_argument("--value", required=True, help="進み具合（未着手／制作中／完了）")
    psu.add_argument("--scene", type=int, default=None, help="場面番号（場面ごとの更新の時）")
    psu.add_argument("--all", action="store_true", help="全場面をまとめて更新する")
    psu.add_argument("--date", default="", help="公開日（公開の更新の時）（省略可）")
    psu.set_defaults(func=cmd_status)

    pp = sub.add_parser("progress", help="進み具合の集計を表示")
    pp.add_argument("work_id", help="作品の番号（A-0001 など）")
    pp.set_defaults(func=cmd_progress)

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
