#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
動画生成ボット（videogen）v0.1.0

場面表（場面ごとの絵・セリフ・時間）と材料（絵のファイル・音楽）を
受け取り、動画ファイル（MP4）を組み立てる道具です。

作り方（AISの実績ある方式）：
  静止画を全体にゆっくりズームさせて場面の動画にし、連結します。
  セリフは VOICEVOX（起動している時）で音声にし、場面の頭に置きます。
  音楽は動画ファイルへ直接ミックスし（Studioエディタは使いません）、
  最後に音量を -14 LUFS へ実測して整えます。
  字幕は、焼き込み（ASS）と字幕ファイル（SRT）の両方に対応します。

命令：
  python3 videogen.py check 場面表.json
  python3 videogen.py build 場面表.json --out 出力.mp4
  python3 videogen.py probe 動画.mp4

場面表は JSON と CSV の両形式に対応します。見本は sample/ フォルダにあります。
この道具自体は Python の標準機能だけで動き、外部への通信は
VOICEVOX（自分のパソコンの中で動く音声合成）への接続だけです。
動画の組み立てには ffmpeg / ffprobe（無料）を使います。
"""

import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request

VERSION = "0.1.0"
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.join(HERE, "config.json")

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PHONE_RE = re.compile(r"0\d{1,4}-\d{1,4}-\d{4}|0\d{9,10}")


# ---------------------------------------------------------------- 基本部品

def fail(msg):
    print("エラー：%s" % msg)
    sys.exit(1)


def run(cmd, **kw):
    proc = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if proc.returncode != 0:
        tail = (proc.stderr or "").strip().splitlines()[-5:]
        raise RuntimeError("コマンドが失敗しました：%s\n%s"
                           % (" ".join(cmd[:4]), "\n".join(tail)))
    return proc


def load_config(path):
    if not os.path.exists(path):
        fail("設定ファイルが見つかりません：%s" % path)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def probe_media(path):
    """ffprobe で長さと解像度を取る。取れなければ None。"""
    try:
        proc = subprocess.run(
            ["ffprobe", "-v", "error", "-print_format", "json",
             "-show_format", "-show_streams", path],
            capture_output=True, text=True)
        if proc.returncode != 0:
            return None
        info = json.loads(proc.stdout)
    except Exception:
        return None
    out = {"duration": None, "width": None, "height": None, "size": None}
    fmt = info.get("format") or {}
    if fmt.get("duration"):
        out["duration"] = float(fmt["duration"])
    if fmt.get("size"):
        out["size"] = int(fmt["size"])
    for st in info.get("streams") or []:
        if st.get("codec_type") == "video":
            out["width"] = st.get("width")
            out["height"] = st.get("height")
            break
    return out


def measure_loudnorm(path, cfg):
    """loudnorm の測定値（辞書）を返す。"""
    ln = cfg.get("loudnorm") or {}
    target = "loudnorm=I=%s:TP=%s:LRA=%s:print_format=json" % (
        ln.get("I", -14), ln.get("TP", -1.0), ln.get("LRA", 11))
    proc = subprocess.run(
        ["ffmpeg", "-i", path, "-vn", "-af", target, "-f", "null", "-"],
        capture_output=True, text=True)
    text = proc.stderr or ""
    start, end = text.rfind("{"), text.rfind("}")
    if start < 0 or end < start:
        raise RuntimeError("音量の測定ができませんでした：%s" % path)
    return json.loads(text[start:end + 1])


# ---------------------------------------------------------------- 場面表

def _resolve(base_dir, p):
    if not p:
        return None
    return p if os.path.isabs(p) else os.path.join(base_dir, p)


def load_table(path, cfg):
    """場面表（JSON/CSV）を読み、正規化した辞書を返す。"""
    if not os.path.exists(path):
        fail("場面表が見つかりません：%s" % path)
    base_dir = os.path.dirname(os.path.abspath(path))
    ext = os.path.splitext(path)[1].lower()
    scenes = []
    title = ""
    size_name = cfg.get("default_size", "vertical")
    music = None

    if ext == ".json":
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        title = raw.get("title", "")
        size_name = raw.get("size", size_name)
        m = raw.get("music")
        if isinstance(m, str):
            music = {"file": _resolve(base_dir, m),
                     "volume": cfg.get("music_volume", 0.05)}
        elif isinstance(m, dict) and m.get("file"):
            music = {"file": _resolve(base_dir, m["file"]),
                     "volume": float(m.get("volume",
                                           cfg.get("music_volume", 0.05)))}
        raw_scenes = raw.get("scenes") or []
    elif ext == ".csv":
        with open(path, encoding="utf-8-sig", newline="") as f:
            raw_scenes = list(csv.DictReader(f))
    else:
        fail("場面表は .json か .csv のファイルにしてください：%s" % path)

    for i, rs in enumerate(raw_scenes):
        try:
            duration = float(rs.get("duration"))
        except (TypeError, ValueError):
            duration = None
        speaker = rs.get("speaker")
        try:
            speaker = int(speaker) if speaker not in (None, "") else None
        except (TypeError, ValueError):
            speaker = None
        scenes.append({
            "index": i + 1,
            "image": _resolve(base_dir, (rs.get("image") or "").strip()),
            "duration": duration,
            "line": (rs.get("line") or "").strip(),
            "telop": (rs.get("telop") or "").strip(),
            "voice_file": _resolve(base_dir,
                                   (rs.get("voice_file") or "").strip()),
            "speaker": speaker,
        })
    return {"title": title, "size": size_name, "music": music,
            "scenes": scenes, "path": path}


def validate(table, cfg):
    """点検。戻り値：(エラーの一覧, 警告の一覧)。"""
    errors, warnings = [], []
    sizes = cfg.get("sizes") or {}
    if table["size"] not in sizes:
        errors.append("大きさの名前が設定にありません：%s（使える名前：%s）"
                      % (table["size"], "・".join(sorted(sizes))))
    if not table["scenes"]:
        errors.append("場面が1つもありません")
    texts = [("タイトル", table["title"])]
    for sc in table["scenes"]:
        n = sc["index"]
        if not sc["image"] or not os.path.exists(sc["image"]):
            errors.append("場面%d：絵のファイルが見つかりません：%s"
                          % (n, sc["image"]))
        if sc["duration"] is None or sc["duration"] <= 0:
            errors.append("場面%d：時間（duration）は0より大きい数にしてください"
                          % n)
        if sc["voice_file"] and not os.path.exists(sc["voice_file"]):
            errors.append("場面%d：声のファイルが見つかりません：%s"
                          % (n, sc["voice_file"]))
        texts.append(("場面%dのセリフ" % n, sc["line"]))
        texts.append(("場面%dのテロップ" % n, sc["telop"]))
    if table["music"] and not os.path.exists(table["music"]["file"]):
        errors.append("音楽ファイルが見つかりません：%s"
                      % table["music"]["file"])
    for label, text in texts:
        if text and (EMAIL_RE.search(text) or PHONE_RE.search(text)):
            errors.append("%sに、メールアドレス・電話番号らしい文字列が"
                          "入っています（個人データは扱いません）：%s"
                          % (label, text))
    # 絵の大きさの警告（目標と違う絵は、引き伸ばし・切り取りで合わせます）
    if table["size"] in sizes:
        tw, th = sizes[table["size"]]
        for sc in table["scenes"]:
            if sc["image"] and os.path.exists(sc["image"]):
                info = probe_media(sc["image"])
                if info and info["width"] and \
                        (info["width"], info["height"]) != (tw, th):
                    warnings.append(
                        "場面%d：絵の大きさは %sx%s で、目標 %sx%s と違います"
                        "（自動で合わせます）"
                        % (sc["index"], info["width"], info["height"], tw, th))
    return errors, warnings


def total_duration(table):
    return sum(sc["duration"] or 0 for sc in table["scenes"])


def print_summary(table, cfg):
    sizes = cfg.get("sizes") or {}
    w, h = sizes.get(table["size"], ("?", "?"))
    lines = sum(1 for sc in table["scenes"] if sc["line"])
    print("タイトル：%s" % (table["title"] or "（なし）"))
    print("大きさ：%s（%sx%s）" % (table["size"], w, h))
    print("場面：%d件／合計 %.1f秒／セリフ %d件"
          % (len(table["scenes"]), total_duration(table), lines))
    if table["music"]:
        print("音楽：%s（音量 %.3f）"
              % (table["music"]["file"], table["music"]["volume"]))
    else:
        print("音楽：なし")


# ---------------------------------------------------------------- VOICEVOX

def voicevox_available(cfg):
    base = (cfg.get("voicevox_url") or "").rstrip("/")
    if not base:
        return False
    try:
        with urllib.request.urlopen(base + "/version", timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


def voicevox_synth(text, speaker, cfg, out_path):
    base = cfg["voicevox_url"].rstrip("/")
    q = urllib.parse.urlencode({"text": text, "speaker": speaker})
    req = urllib.request.Request(base + "/audio_query?" + q,
                                 data=b"", method="POST")
    with urllib.request.urlopen(req, timeout=120) as r:
        query = json.loads(r.read().decode("utf-8"))
    query["speedScale"] = cfg.get("speed_scale", 1.0)
    body = json.dumps(query).encode("utf-8")
    q2 = urllib.parse.urlencode({"speaker": speaker})
    req2 = urllib.request.Request(
        base + "/synthesis?" + q2, data=body, method="POST",
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req2, timeout=300) as r:
        wav = r.read()
    with open(out_path, "wb") as f:
        f.write(wav)


# ---------------------------------------------------------------- 字幕

def srt_time(sec):
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def ass_time(sec):
    cs = int(round(sec * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return "%d:%02d:%02d.%02d" % (h, m, s, cs)


def ass_escape(text):
    return (text.replace("\\", "\\\\").replace("{", "\\{")
            .replace("}", "\\}").replace("\n", "\\N"))


def scene_spans(table):
    spans, t = [], 0.0
    for sc in table["scenes"]:
        spans.append((t, t + sc["duration"]))
        t += sc["duration"]
    return spans


def write_srt(table, path):
    cues = []
    for sc, (start, end) in zip(table["scenes"], scene_spans(table)):
        if sc["line"]:
            cues.append("%d\n%s --> %s\n%s\n"
                        % (len(cues) + 1, srt_time(start), srt_time(end),
                           sc["line"]))
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(cues))
    return len(cues)


def wrap_line(text, max_chars):
    """字幕用に、長いセリフを句読点の近くで折り返し、部品のリストで返す。"""
    if len(text) <= max_chars:
        return [text]
    parts, rest = [], text
    while len(rest) > max_chars:
        cut = max_chars
        for i in range(max_chars, max(0, max_chars - 7), -1):
            if rest[i - 1] in "、。，．！？":
                cut = i
                break
        parts.append(rest[:cut])
        rest = rest[cut:]
    parts.append(rest)
    return parts


def write_ass(table, cfg, path):
    w, h = cfg["sizes"][table["size"]]
    font = cfg.get("font_name", "Noto Sans CJK JP")
    sub_size = max(24, round(h * 0.028))
    max_chars = max(8, int((w - 80) / sub_size))
    telop_size = max(28, round(h * 0.036))
    header = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: %d\nPlayResY: %d\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
        "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
        "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Sub,%s,%d,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,"
        "-1,0,0,0,100,100,0,0,1,3,0,2,40,40,%d,1\n"
        "Style: Telop,%s,%d,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,"
        "-1,0,0,0,100,100,0,0,1,3,0,8,40,40,%d,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, "
        "MarginV, Effect, Text\n"
        % (w, h, font, sub_size, round(h * 0.055),
           font, telop_size, round(h * 0.035)))
    events = []
    for sc, (start, end) in zip(table["scenes"], scene_spans(table)):
        if sc["telop"]:
            events.append("Dialogue: 0,%s,%s,Telop,,0,0,0,,%s"
                          % (ass_time(start), ass_time(end),
                             ass_escape(sc["telop"])))
        if sc["line"]:
            wrapped = "\\N".join(
                ass_escape(p) for p in wrap_line(sc["line"], max_chars))
            events.append("Dialogue: 0,%s,%s,Sub,,0,0,0,,%s"
                          % (ass_time(start), ass_time(end), wrapped))
    with open(path, "w", encoding="utf-8") as f:
        f.write(header + "\n".join(events) + "\n")


# ---------------------------------------------------------------- 組み立て

def build(table, cfg, out_path, keep_work=False):
    errors, warnings = validate(table, cfg)
    for wtext in warnings:
        print("注意：%s" % wtext)
    if errors:
        for e in errors:
            print("エラー：%s" % e)
        fail("場面表に直すべき点があります。check で確認してください")

    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            fail("%s が見つかりません。ffmpeg（無料）を入れてください" % tool)

    fps = int(cfg.get("fps", 30))
    zoom = float(cfg.get("zoom", 0.07))
    width, height = cfg["sizes"][table["size"]]
    total = total_duration(table)
    out_path = os.path.abspath(out_path)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    work = tempfile.mkdtemp(prefix="videogen-")
    print("作業フォルダ：%s" % work)
    try:
        # 1) 場面ごとの動画（静止画を全体にゆっくりズーム）
        seg_files = []
        for sc in table["scenes"]:
            frames = max(1, int(round(sc["duration"] * fps)))
            seg = os.path.join(work, "seg%02d.mp4" % sc["index"])
            vf = ("scale=%d:%d:flags=lanczos,"
                  "zoompan=z='1+%s*on/%d':x='iw/2-(iw/zoom/2)'"
                  ":y='ih/2-(ih/zoom/2)':d=%d:s=%dx%d:fps=%d"
                  % (width * 2, height * 2, zoom, frames,
                     frames, width, height, fps))
            run(["ffmpeg", "-y", "-v", "error", "-loop", "1",
                 "-i", sc["image"], "-vf", vf, "-t", str(sc["duration"]),
                 "-c:v", "libx264", "-pix_fmt", "yuv420p",
                 "-crf", "18", seg])
            seg_files.append(seg)
        listfile = os.path.join(work, "concat.txt")
        with open(listfile, "w", encoding="utf-8") as f:
            for s in seg_files:
                f.write("file '%s'\n" % s)
        silent = os.path.join(work, "video_silent.mp4")
        run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
             "-i", listfile, "-c", "copy", silent])

        # 2) 声（場面の頭＋少し遅らせて置く）
        vv_ok = voicevox_available(cfg)
        voices = []  # (ファイル, 開始秒)
        t = 0.0
        for sc in table["scenes"]:
            if sc["line"]:
                wav = sc["voice_file"]
                if not wav:
                    if vv_ok:
                        wav = os.path.join(work, "voice%02d.wav" % sc["index"])
                        voicevox_synth(sc["line"],
                                       sc["speaker"] or cfg.get("speaker", 16),
                                       cfg, wav)
                        print("場面%d：VOICEVOXで声を作りました" % sc["index"])
                    else:
                        print("注意：場面%dのセリフは、VOICEVOXが起動して"
                              "いないため声なしにします：%s"
                              % (sc["index"], sc["line"]))
                if wav:
                    voices.append((wav, t + float(cfg.get("voice_delay", 0.2))))
            t += sc["duration"]

        # 3) 音の組み立て（声＋音楽を直接ミックス）
        inputs = ["-i", silent]
        for wav, _ in voices:
            inputs += ["-i", wav]
        music_idx = None
        if table["music"]:
            inputs += ["-stream_loop", "-1", "-i", table["music"]["file"]]
            music_idx = 1 + len(voices)
        fc = []
        labels = []
        for j, (wav, start) in enumerate(voices):
            fc.append("[%d:a]aformat=sample_rates=48000:channel_layouts="
                      "stereo,adelay=%d:all=1,volume=%s[v%d]"
                      % (j + 1, int(round(start * 1000)),
                         cfg.get("voice_volume", 1.4), j))
            labels.append("[v%d]" % j)
        if labels:
            if len(labels) == 1:
                fc.append("%sapad,atrim=0:%.3f[voice]" % (labels[0], total))
            else:
                fc.append("%samix=inputs=%d:normalize=0,apad,atrim=0:%.3f"
                          "[voice]" % ("".join(labels), len(labels), total))
        if music_idx is not None:
            fade_out_d = min(1.6, total / 3)
            fc.append("[%d:a]atrim=0:%.3f,asetpts=PTS-STARTPTS,aformat="
                      "sample_rates=48000:channel_layouts=stereo,volume=%s,"
                      "afade=t=in:st=0:d=0.6,afade=t=out:st=%.3f:d=%.3f[music]"
                      % (music_idx, total, table["music"]["volume"],
                         total - fade_out_d, fade_out_d))
        if labels and music_idx is not None:
            fc.append("[voice][music]amix=inputs=2:normalize=0[aout0]")
            src = "[aout0]"
        elif labels:
            src = "[voice]"
        elif music_idx is not None:
            src = "[music]"
        else:
            inputs += ["-f", "lavfi", "-i",
                       "anullsrc=r=48000:cl=stereo"]
            fc.append("[1:a]atrim=0:%.3f[aout0]" % total)
            src = "[aout0]"
        fade_d = min(0.8, total / 4)
        fc.append("%salimiter=limit=0.95,afade=t=out:st=%.3f:d=%.3f[aout]"
                  % (src, total - fade_d, fade_d))

        # 4) 字幕の焼き込み（ASS）と、映像のフェード
        vf_parts = ["fade=t=in:st=0:d=0.4",
                    "fade=t=out:st=%.3f:d=%.3f" % (total - fade_d, fade_d)]
        mode = cfg.get("subtitle_mode", "both")
        if mode in ("burn", "both") and \
                any(sc["line"] or sc["telop"] for sc in table["scenes"]):
            ass_path = os.path.join(work, "subs.ass")
            write_ass(table, cfg, ass_path)
            esc = (ass_path.replace("\\", "\\\\").replace(":", "\\:")
                   .replace("'", "\\'").replace(",", "\\,"))
            vf_parts.append("ass='%s'" % esc)
        raw = os.path.join(work, "mix_raw.mp4")
        run(["ffmpeg", "-y", "-v", "error"] + inputs +
            ["-filter_complex", ";".join(fc),
             "-map", "0:v", "-map", "[aout]",
             "-vf", ",".join(vf_parts),
             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
             "-r", str(fps), "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
             "-t", str(total), raw])

        # 5) 音量を -14 LUFS へ（測定→調整の2段）
        m = measure_loudnorm(raw, cfg)
        print("音量の測定：%s LUFS（目標 %s）"
              % (m["input_i"], (cfg.get("loudnorm") or {}).get("I", -14)))
        ln = cfg.get("loudnorm") or {}
        ln_filter = (
            "loudnorm=I=%s:TP=%s:LRA=%s:measured_I=%s:measured_TP=%s"
            ":measured_LRA=%s:measured_thresh=%s:offset=%s:linear=true"
            % (ln.get("I", -14), ln.get("TP", -1.0), ln.get("LRA", 11),
               m["input_i"], m["input_tp"], m["input_lra"],
               m["input_thresh"], m["target_offset"]))
        run(["ffmpeg", "-y", "-v", "error", "-i", raw, "-c:v", "copy",
             "-af", ln_filter, "-c:a", "aac", "-b:a", "192k",
             "-ar", "48000", out_path])

        # 6) 字幕ファイル（SRT）
        if mode in ("file", "both"):
            srt_path = os.path.splitext(out_path)[0] + ".srt"
            n = write_srt(table, srt_path)
            print("字幕ファイル：%s（%d件）" % (srt_path, n))
    finally:
        if keep_work:
            print("作業フォルダを残しました：%s" % work)
        else:
            shutil.rmtree(work, ignore_errors=True)

    info = probe_media(out_path)
    m2 = measure_loudnorm(out_path, cfg)
    print("完成：%s" % out_path)
    print("実測：長さ %.2f秒／大きさ %sx%s／音量 %s LUFS／%s バイト"
          % (info["duration"], info["width"], info["height"],
             m2["input_i"], info["size"]))
    return info


# ---------------------------------------------------------------- 命令

def cmd_check(args):
    cfg = load_config(args.config)
    table = load_table(args.table, cfg)
    errors, warnings = validate(table, cfg)
    print_summary(table, cfg)
    for wtext in warnings:
        print("注意：%s" % wtext)
    if errors:
        for e in errors:
            print("エラー：%s" % e)
        print("点検の結果：直すべき点が %d 件あります" % len(errors))
        return 1
    print("点検の結果：問題ありません")
    return 0


def cmd_build(args):
    cfg = load_config(args.config)
    table = load_table(args.table, cfg)
    print_summary(table, cfg)
    build(table, cfg, args.out, keep_work=args.keep_work)
    return 0


def cmd_probe(args):
    cfg = load_config(args.config)
    info = probe_media(args.video)
    if not info:
        fail("動画を読み取れませんでした：%s" % args.video)
    m = measure_loudnorm(args.video, cfg)
    print("長さ：%.2f秒" % info["duration"])
    print("大きさ：%sx%s" % (info["width"], info["height"]))
    print("音量：%s LUFS／トゥルーピーク %s dB" % (m["input_i"], m["input_tp"]))
    print("ファイルの大きさ：%s バイト" % info["size"])
    return 0


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(
        description="動画生成ボット v%s" % VERSION)
    parser.add_argument("--config", default=DEFAULT_CONFIG,
                        help="設定ファイル（既定：道具と同じフォルダの config.json）")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("check", help="場面表を点検する")
    p.add_argument("table")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("build", help="動画を組み立てる")
    p.add_argument("table")
    p.add_argument("--out", required=True)
    p.add_argument("--keep-work", action="store_true",
                   help="作業フォルダを残す（失敗した時の調べ用）")
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("probe", help="動画の長さ・大きさ・音量を実測する")
    p.add_argument("video")
    p.set_defaults(func=cmd_probe)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
