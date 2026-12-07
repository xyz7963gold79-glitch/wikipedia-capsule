#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
アニメ制作エンジン 無料試用版（anime-engine trial）v0.1.0-trial

これはアニメ制作エンジン（本製品 30,000円）の無料試用版です。
試用版の制限は次の4点だけです：場面数は最大3場面まで／出力動画へ
「TRIAL 試用版」の透かしを入れる／起動時と完了時に試用版の案内を
表示する／出力ファイル名の末尾に _trial を自動で付ける。
本製品（30,000円）は場面数無制限で、透かしも付きません。

脚本（Markdown）からアニメ1本分の組み立てまでを、一続きで回す中核の仕組みです。

工程：
  1. アニメ制作ボット（anime-production-bot）を呼び出し、脚本から場面表を起こす
  2. 場面ごとの絵の材料を、外から受け取る（このエンジンは絵を作りません）
  3. セリフを VOICEVOX で声にする（話者は登場人物ファイルの「声」の対応で決める）
  4. 動画生成エンジン（video-engine）で組み立てる
     （動き付け・場面のつなぎ・字幕の焼き込み・音楽の直接ミックス）
  5. 音量（−14 LUFS 目標）・長さ・寸法を実測して報告する
  あわせて、日本語字幕ファイル（SRT）を出し、英語字幕ファイルがあれば英語版も出します。

命令：
  python3 anime_engine.py build 脚本.md --characters 登場人物.json \
      --images 材料フォルダ --music 曲.mp3 --out 出力.mp4
  python3 anime_engine.py probe 動画.mp4

この道具自体は Python の標準機能だけで動き、外部への通信は
VOICEVOX（自分のパソコンの中で動く音声合成）への接続だけです。
組み立てには ffmpeg / ffprobe（無料）と、既存の道具
（アニメ制作ボット／動画生成エンジン）を使います。
"""

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request

VERSION = "0.1.0-trial"
TRIAL_MAX_SCENES = 3
TRIAL_NOTICE = ("これはアニメ制作エンジンの無料試用版です。"
                "本製品（30,000円）は場面数無制限です。")
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.join(HERE, "config.json")

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PHONE_RE = re.compile(r"0\d{1,4}-\d{1,4}-\d{4}|0\d{9,10}")
WORK_ID_RE = re.compile(r"(A-\d{4,})")

DEFAULTS = {
    "anime_bot_path": "~/workspace/anime-production-bot/anime.py",
    "video_engine_dir": "~/workspace/video-engine",
    "voicevox_url": "http://127.0.0.1:50021",
    "default_speaker_name": "九州そら",
    "default_speaker_id": 16,
    "voice_aliases": {},
    "speed_scale": 1.0,
    "line_gap_seconds": 0.35,
    "scene_tail_seconds": 1.0,
    "min_scene_seconds": 3.0,
    "default_scene_seconds": 4.0,
    "music_volume": 0.05,
    "motion": "zoom_in",
    "transition": "fade",
    "transition_duration": 0.5,
    "size": "horizontal",
}


def fail(msg):
    print("エラー：%s" % msg)
    sys.exit(1)

def print_trial_notice(when=""):
    print("=" * 60)
    print("【試用版のご案内%s】" % (("（" + when + "）") if when else ""))
    print(TRIAL_NOTICE)
    print("試用版の制限：場面数は最大%d場面まで／出力動画に「TRIAL 試用版」の" % TRIAL_MAX_SCENES)
    print("透かしが入ります／出力ファイル名の末尾に _trial が付きます。")
    print("=" * 60)


def trial_out_path(path):
    """出力ファイル名の末尾（拡張子の前）に _trial を付ける。二重には付けない。"""
    base, ext = os.path.splitext(path)
    if base.endswith("_trial"):
        return path
    return base + "_trial" + ext


def enforce_trial_scene_limit(scene_count):
    """試用版の場面数制限。最大を超えたら理由を表示して止める。"""
    if scene_count > TRIAL_MAX_SCENES:
        fail("試用版では場面数は最大%d場面までです（この脚本は%d場面あります）。"
             "これ以上は試用版では作れません。"
             "本製品（30,000円）は場面数無制限です。"
             % (TRIAL_MAX_SCENES, scene_count))


def find_watermark_font():
    candidates = [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for c in candidates:
        if os.path.exists(c):
            return c
    return None


def apply_trial_watermark(video_path):
    """組み立て完了後の動画へ、右上に半透明の「TRIAL 試用版」を重ねる後処理。

    成功したら True、失敗したら False を返す。失敗しても止まらず、
    透かし無しのまま出力する（呼び出し側でその旨を表示する）。
    """
    font = find_watermark_font()
    if font:
        draw = ("drawtext=fontfile=%s:text='TRIAL 試用版':fontsize=36:"
                "fontcolor=white@0.55:borderw=2:bordercolor=black@0.35:"
                "x=w-tw-24:y=24" % font)
    else:
        draw = ("drawtext=text='TRIAL 試用版':fontsize=36:"
                "fontcolor=white@0.55:borderw=2:bordercolor=black@0.35:"
                "x=w-tw-24:y=24")
    tmp_path = video_path + ".watermark.mp4"
    try:
        proc = subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", video_path,
             "-vf", draw, "-c:v", "libx264", "-pix_fmt", "yuv420p",
             "-c:a", "copy", tmp_path],
            capture_output=True, text=True)
        if proc.returncode != 0 or not os.path.exists(tmp_path) \
                or os.path.getsize(tmp_path) == 0:
            raise RuntimeError((proc.stderr or "").strip()[:200])
        os.replace(tmp_path, video_path)
        return True
    except Exception as e:
        print("注意：透かし入れに失敗しました（%s）。透かし無しで出力します。" % e)
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
        return False


def check_text(label, text):
    """タイトル等に個人データらしい文字列があれば止める。"""
    if text and (EMAIL_RE.search(text) or PHONE_RE.search(text)):
        fail("%sに、メールアドレスや電話番号らしい文字列が含まれています。"
             "この道具では個人データを記録しません。" % label)


def load_config(path):
    cfg = dict(DEFAULTS)
    if path:
        if not os.path.exists(path):
            fail("設定ファイルが見つかりません：%s" % path)
        with open(path, encoding="utf-8") as f:
            user = json.load(f)
        cfg.update(user)
    cfg["anime_bot_path"] = os.path.expanduser(cfg["anime_bot_path"])
    cfg["video_engine_dir"] = os.path.expanduser(cfg["video_engine_dir"])
    return cfg


def run(cmd, **kw):
    proc = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-5:]
        raise RuntimeError("コマンドが失敗しました：%s\n%s"
                           % (" ".join(cmd[:3]), "\n".join(tail)))
    return proc


def media_duration(path):
    """ffprobe で音声・動画の長さ（秒）を取る。"""
    proc = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json",
         "-show_format", path], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError("長さを測れませんでした：%s" % path)
    return float(json.loads(proc.stdout)["format"]["duration"])


# ---------------------------------------------------------------- 制作ボット

def call_anime_bot(cfg, ledger, *bot_args):
    """アニメ制作ボットを、作業フォルダの台帳で呼び出す（正本の台帳は触らない）。"""
    cmd = [sys.executable, cfg["anime_bot_path"], "--data", ledger] + list(bot_args)
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError("アニメ制作ボットが失敗しました：%s\n%s"
                           % (" ".join(bot_args[:2]),
                              (proc.stdout + proc.stderr).strip()))
    return proc.stdout


def make_scene_table(cfg, script, characters, title, series, music_label, ledger):
    """脚本から場面表を起こし、台帳の場面の並びを返す。"""
    out = call_anime_bot(cfg, ledger, "add", "--title", title,
                         "--series", series or "", "--music", music_label or "",
                         "--length", "0", "--script", os.path.basename(script))
    m = WORK_ID_RE.search(out)
    if not m:
        raise RuntimeError("制作ボットへの作品登録で、作品番号が取れませんでした。")
    work_id = m.group(1)
    bot_args = ["import", work_id, "--script", script]
    if characters:
        bot_args += ["--characters", characters]
    call_anime_bot(cfg, ledger, *bot_args)
    with open(ledger, encoding="utf-8") as f:
        data = json.load(f)
    works = data.get("works", []) if isinstance(data, dict) else data
    for w in works:
        if w.get("id") == work_id:
            return work_id, w
    raise RuntimeError("台帳から作品 %s が見つかりません。" % work_id)


def parse_dialogue(dialogue):
    """場面のセリフ文字列を (話者, セリフ) の並びにする。"""
    lines = []
    for raw in (dialogue or "").splitlines():
        raw = raw.strip()
        if not raw:
            continue
        if "：" in raw:
            name, text = raw.split("：", 1)
            lines.append((name.strip(), text.strip()))
        else:
            lines.append(("", raw))
    return lines


# ---------------------------------------------------------------- VOICEVOX

class VoiceBox:
    """VOICEVOX への接続と、声の名前→話者番号の解決。"""

    def __init__(self, cfg):
        self.cfg = cfg
        self.base = (cfg.get("voicevox_url") or "").rstrip("/")
        self._speakers = None
        self.notices = []

    def available(self):
        try:
            req = urllib.request.Request(self.base + "/version")
            with urllib.request.urlopen(req, timeout=3) as r:
                return r.status == 200
        except Exception:
            return False

    def _speaker_map(self):
        if self._speakers is None:
            req = urllib.request.Request(self.base + "/speakers")
            with urllib.request.urlopen(req, timeout=10) as r:
                data = json.loads(r.read().decode("utf-8"))
            m = {}
            for sp in data:
                styles = sp.get("styles") or []
                chosen = None
                for st in styles:
                    if st.get("name") == "ノーマル":
                        chosen = st.get("id")
                        break
                if chosen is None and styles:
                    chosen = styles[0].get("id")
                if chosen is not None:
                    m[sp.get("name")] = chosen
            self._speakers = m
        return self._speakers

    def resolve(self, voice_name):
        """声の名前から話者番号を決める。決まらなければ既定の声で、その旨を記録する。"""
        smap = self._speaker_map()
        aliases = self.cfg.get("voice_aliases") or {}
        candidates = []
        if voice_name:
            candidates.append(voice_name)
            if voice_name in aliases:
                candidates.append(aliases[voice_name])
        for cand in candidates:
            if cand in smap:
                return smap[cand]
        default_name = self.cfg.get("default_speaker_name") or ""
        if voice_name:
            self.notices.append(
                "声「%s」は VOICEVOX で見つからないため、既定の声（%s）で代用します"
                % (voice_name, default_name))
        if default_name in smap:
            return smap[default_name]
        return int(self.cfg.get("default_speaker_id", 16))

    def synth(self, text, speaker_id, out_path):
        q = urllib.parse.urlencode({"text": text, "speaker": speaker_id})
        req = urllib.request.Request(self.base + "/audio_query?" + q,
                                     method="POST")
        with urllib.request.urlopen(req, timeout=30) as r:
            query = json.loads(r.read().decode("utf-8"))
        query["speedScale"] = float(self.cfg.get("speed_scale", 1.0))
        body = json.dumps(query).encode("utf-8")
        q2 = urllib.parse.urlencode({"speaker": speaker_id})
        req2 = urllib.request.Request(
            self.base + "/synthesis?" + q2, data=body, method="POST",
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req2, timeout=60) as r:
            wav = r.read()
        with open(out_path, "wb") as f:
            f.write(wav)


# ---------------------------------------------------------------- 音声の連結

def make_silence(duration, out_path):
    run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
         "-i", "anullsrc=r=48000:cl=mono", "-t", "%.3f" % duration,
         "-c:a", "pcm_s16le", out_path])


def concat_audio(parts, out_path):
    """WAVの並びを、間に無音をはさんで1本にする。parts は (path, gap_before) の並び。"""
    inputs = []
    filters = []
    idx = 0
    labels = []
    tmp_files = []
    for i, (path, gap) in enumerate(parts):
        if i > 0 and gap > 0:
            sil = out_path + ".gap%d.wav" % i
            make_silence(gap, sil)
            tmp_files.append(sil)
            inputs += ["-i", sil]
            labels.append("[%d:a]" % idx)
            idx += 1
        inputs += ["-i", path]
        labels.append("[%d:a]" % idx)
        idx += 1
    fc = "".join(labels) + "concat=n=%d:v=0:a=1[a]" % len(labels)
    run(["ffmpeg", "-y", "-v", "error"] + inputs +
        ["-filter_complex", fc, "-map", "[a]",
         "-ar", "48000", "-c:a", "pcm_s16le", out_path])
    for t in tmp_files:
        try:
            os.remove(t)
        except OSError:
            pass


# ---------------------------------------------------------------- 絵の材料

IMAGE_PATTERNS = ["scene{n}.png", "scene{n}.jpg", "scene{n}.jpeg",
                  "scene{n:02d}.png", "scene{n:02d}.jpg",
                  "{n}.png", "{n}.jpg", "場面{n}.png", "場面{n}.jpg"]


def find_image(images_dir, num):
    for pat in IMAGE_PATTERNS:
        p = os.path.join(images_dir, pat.format(n=num))
        if os.path.exists(p):
            return p
    return None


# ---------------------------------------------------------------- 字幕ファイル

def srt_time(sec):
    if sec < 0:
        sec = 0.0
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    ms = int(round((sec - int(sec)) * 1000))
    if ms == 1000:
        s += 1
        ms = 0
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def write_srt(entries, path):
    """entries: (開始秒, 終了秒, 文) の並び。"""
    lines = []
    for i, (start, end, text) in enumerate(entries, 1):
        lines.append(str(i))
        lines.append("%s --> %s" % (srt_time(start), srt_time(end)))
        lines.append(text)
        lines.append("")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


# ---------------------------------------------------------------- 本工程

def load_en_subtitles(path):
    """英語字幕ファイル（JSON）を読む。{"1": ["line1", ...], ...} 場面番号→セリフの並び。"""
    if not path:
        return {}
    if not os.path.exists(path):
        fail("英語字幕ファイルが見つかりません：%s" % path)
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict) and "scenes" in data:
        data = data["scenes"]
    return {str(k): list(v) for k, v in data.items()}


def cmd_build(args):
    cfg = load_config(args.config or DEFAULT_CONFIG)
    script = os.path.abspath(args.script)
    if not os.path.exists(script):
        fail("脚本ファイルが見つかりません：%s" % args.script)
    characters = None
    char_data = {}
    if args.characters:
        characters = os.path.abspath(args.characters)
        if not os.path.exists(characters):
            fail("登場人物ファイルが見つかりません：%s" % args.characters)
        with open(characters, encoding="utf-8") as f:
            char_data = json.load(f)
    images_dir = os.path.abspath(args.images)
    if not os.path.isdir(images_dir):
        fail("絵の材料フォルダが見つかりません：%s" % args.images)
    music_file = None
    if args.music:
        music_file = os.path.abspath(args.music)
        if not os.path.exists(music_file):
            fail("音楽ファイルが見つかりません：%s" % args.music)
    out_path = trial_out_path(os.path.abspath(args.out))
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    size = args.size or cfg.get("size", "horizontal")
    if size not in ("horizontal", "vertical"):
        fail("大きさは horizontal（横型）か vertical（縦型）で指定してください。")

    with open(script, encoding="utf-8") as f:
        script_text = f.read()
    title = args.title
    if not title:
        for line in script_text.splitlines():
            if line.strip():
                title = line.strip()
                break
    if not title:
        fail("タイトルが決められません。--title で指定してください。")
    check_text("タイトル", title)
    check_text("シリーズ名", args.series or "")
    en_subs = load_en_subtitles(args.en)

    work_dir = os.path.abspath(args.work) if args.work else \
        os.path.splitext(out_path)[0] + "_work"
    voice_dir = os.path.join(work_dir, "voice")
    audio_dir = os.path.join(work_dir, "audio")
    engine_dir = os.path.join(work_dir, "engine")
    for d in (voice_dir, audio_dir, engine_dir):
        os.makedirs(d, exist_ok=True)
    ledger = os.path.join(work_dir, "works.json")
    if os.path.exists(ledger):
        os.remove(ledger)

    print_trial_notice("起動時")
    print("== アニメ制作エンジン 無料試用版 v%s ==" % VERSION)
    print("出力ファイル（試用版）：%s" % out_path)
    print("作品：%s（%s）" % (title, size))

    # 1. 場面表（アニメ制作ボット）
    music_label = ("音楽ファイル「%s」を直接ミックス" % os.path.basename(music_file)
                   if music_file else "")
    work_id, work = make_scene_table(cfg, script, characters, title,
                                     args.series or "", music_label, ledger)
    scenes_data = work.get("scenes", [])
    if not scenes_data:
        fail("場面表に場面がありませんでした。")
    print("場面表：%s／%d場面（アニメ制作ボットで作成）"
          % (work_id, len(scenes_data)))
    enforce_trial_scene_limit(len(scenes_data))

    # 2. 絵の材料の受け取り確認（絵は作らない）
    images = {}
    missing = []
    for sc in scenes_data:
        p = find_image(images_dir, sc["num"])
        if p:
            images[sc["num"]] = p
        else:
            missing.append(sc["num"])
    if missing:
        fail("絵の材料が足りません：場面 %s の絵が材料フォルダにありません。"
             "このエンジンは絵を作りません。scene<番号>.png 等の名前で用意してください。"
             % "、".join(str(n) for n in missing))
    print("絵の材料：%d場面分を受け取りました" % len(images))

    # 3. 声の生成（VOICEVOX）
    vb = VoiceBox(cfg)
    if not vb.available():
        fail("VOICEVOX が起動していません（%s）。声を作る工程のため、"
             "VOICEVOX を起動してから実行してください。" % vb.base)
    gap = float(cfg.get("line_gap_seconds", 0.35))
    tail = float(cfg.get("scene_tail_seconds", 1.0))
    min_sec = float(cfg.get("min_scene_seconds", 3.0))
    default_sec = float(cfg.get("default_scene_seconds", 4.0))

    scene_plans = []   # 場面ごとの計画（音声ファイル・秒数・字幕・SRT材料）
    for sc in scenes_data:
        num = sc["num"]
        lines = parse_dialogue(sc.get("dialogue", ""))
        plan = {"num": num, "title": sc.get("title", ""), "lines": lines,
                "line_timings": [], "audio": "", "duration": default_sec,
                "subtitle": ""}
        if lines:
            parts = []
            offset = 0.0
            for i, (speaker, text) in enumerate(lines):
                info = char_data.get(speaker) or {}
                voice_name = info.get("声", "") if isinstance(info, dict) else ""
                speaker_id = vb.resolve(voice_name)
                wav = os.path.join(voice_dir, "s%d_l%d.wav" % (num, i + 1))
                vb.synth(text, speaker_id, wav)
                dur = media_duration(wav)
                parts.append((wav, gap))
                plan["line_timings"].append((offset, offset + dur, text))
                offset += dur + gap
            voice_total = offset - gap
            scene_wav = os.path.join(audio_dir, "scene%d.wav" % num)
            if len(parts) == 1:
                concat_audio(parts, scene_wav)
            else:
                concat_audio(parts, scene_wav)
            plan["audio"] = scene_wav
            plan["duration"] = max(min_sec, voice_total + tail)
            plan["subtitle"] = "\n".join(t for _, t in lines)
        scene_plans.append(plan)
    for note in vb.notices:
        print("注意：%s" % note)
    print("声：VOICEVOX で生成しました")

    # 4. 組み立て（動画生成エンジン）
    sys.path.insert(0, cfg["video_engine_dir"])
    try:
        from video_engine import Scene, Music, build_video, scene_start_times
    except Exception as e:
        fail("動画生成エンジンを読み込めませんでした：%s（%s）"
             % (cfg["video_engine_dir"], e))
    eng_scenes = []
    for plan in scene_plans:
        eng_scenes.append(Scene(
            image=images[plan["num"]],
            duration=plan["duration"],
            motion=cfg.get("motion", "zoom_in"),
            subtitle=plan["subtitle"],
            audio=plan["audio"],
            transition=cfg.get("transition", "fade"),
            transition_duration=float(cfg.get("transition_duration", 0.5))))
    music = Music(file=music_file,
                  volume=float(cfg.get("music_volume", 0.05))) if music_file else None
    info = build_video(eng_scenes, out_path, size=size, music=music,
                       workdir=engine_dir)
    print("組み立て：動画生成エンジンで作成しました")
    watermark_ok = apply_trial_watermark(out_path)
    if watermark_ok:
        print("透かし：「TRIAL 試用版」を右上に重ねました")
    else:
        print("透かし：入れられなかったため、透かし無しで出力しました")

    # 5. 字幕ファイル（JA／EN）
    starts = scene_start_times(eng_scenes)
    ja_entries = []
    en_entries = []
    for plan, start in zip(scene_plans, starts):
        for j, (s_off, e_off, text) in enumerate(plan["line_timings"]):
            ja_entries.append((start + s_off, start + e_off, text))
            en_lines = en_subs.get(str(plan["num"]), [])
            if j < len(en_lines) and en_lines[j]:
                en_entries.append((start + s_off, start + e_off, en_lines[j]))
    base = os.path.splitext(out_path)[0]
    ja_srt = base + ".ja.srt"
    write_srt(ja_entries, ja_srt)
    en_srt = ""
    if en_entries:
        en_srt = base + ".en.srt"
        write_srt(en_entries, en_srt)

    # 6. 制作ボットの台帳へ、声と編集の完了を記録する
    call_anime_bot(cfg, ledger, "status", work_id,
                   "--stage", "声", "--value", "完了", "--all")
    call_anime_bot(cfg, ledger, "status", work_id,
                   "--stage", "編集", "--value", "完了", "--all")

    record = {
        "title": title, "work_id": work_id, "size": size,
        "scenes": len(scene_plans), "output": out_path,
        "width": info.get("width"), "height": info.get("height"),
        "duration_measured": info.get("duration"),
        "duration_planned": info.get("total_duration_planned"),
        "loudness_lufs": info.get("loudness_lufs"),
        "true_peak_db": info.get("true_peak_db"),
        "ja_srt": ja_srt, "en_srt": en_srt,
        "trial": True, "trial_watermark": watermark_ok,
        "trial_max_scenes": TRIAL_MAX_SCENES,
        "voice_notices": vb.notices,
    }
    with open(os.path.join(work_dir, "制作記録.json"), "w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print("-- 実測 --")
    print("出力：%s" % out_path)
    print("寸法：%s x %s" % (info.get("width"), info.get("height")))
    print("長さ：実測 %.2f 秒（計画 %.2f 秒）"
          % (info.get("duration", 0), info.get("total_duration_planned", 0)))
    print("音量：%.2f LUFS（目標 −14 LUFS）／トゥルーピーク %.2f dB"
          % (info.get("loudness_lufs", 0), info.get("true_peak_db", 0)))
    print("字幕：%s%s" % (ja_srt, ("／" + en_srt) if en_srt else ""))
    print("作業フォルダ：%s（台帳・声・制作記録）" % work_dir)
    print_trial_notice("完了時")
    return 0


def cmd_probe(args):
    cfg = load_config(args.config or DEFAULT_CONFIG)
    path = os.path.abspath(args.file)
    if not os.path.exists(path):
        fail("ファイルが見つかりません：%s" % args.file)
    sys.path.insert(0, cfg["video_engine_dir"])
    try:
        from video_engine import probe, measure_loudness
    except Exception as e:
        fail("動画生成エンジンを読み込めませんでした：%s" % e)
    info = probe(path)
    loud = measure_loudness(path)
    print("寸法：%s x %s／%s fps" % (info["width"], info["height"], info["fps"]))
    print("長さ：%.2f 秒" % info["duration"])
    print("音量：%.2f LUFS／トゥルーピーク %.2f dB"
          % (loud["input_i"], loud["input_tp"]))
    return 0


def main():
    p = argparse.ArgumentParser(description="アニメ制作エンジン 無料試用版：脚本からアニメ1本の組み立てまで（場面数最大3場面）")
    p.add_argument("--config", default="", help="設定ファイルの場所（既定：config.json）")
    sub = p.add_subparsers(dest="cmd")

    pb = sub.add_parser("build", help="脚本から動画を組み立てる")
    pb.add_argument("script", help="脚本ファイル（Markdown）")
    pb.add_argument("--characters", default="", help="登場人物ファイル（名前→声の対応）")
    pb.add_argument("--images", required=True, help="絵の材料フォルダ")
    pb.add_argument("--music", default="", help="音楽ファイル（直接ミックス）")
    pb.add_argument("--out", required=True, help="出力する動画ファイル（.mp4）")
    pb.add_argument("--title", default="", help="作品タイトル（省略時は脚本の1行目）")
    pb.add_argument("--series", default="", help="シリーズ名")
    pb.add_argument("--size", default="", help="horizontal（横型）／vertical（縦型）")
    pb.add_argument("--en", default="", help="英語字幕ファイル（JSON）")
    pb.add_argument("--work", default="", help="作業フォルダ（省略時は出力名＋_work）")

    pp = sub.add_parser("probe", help="動画の寸法・長さ・音量を実測する")
    pp.add_argument("file", help="動画ファイル")

    args = p.parse_args()
    if args.cmd == "build":
        return cmd_build(args)
    if args.cmd == "probe":
        return cmd_probe(args)
    p.print_help()
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as e:
        fail(str(e))
