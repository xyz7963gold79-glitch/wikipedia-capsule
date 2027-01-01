#!/usr/bin/env python3
"""動画生成エンジン（中核部品）

場面（絵・時間・動き・字幕・音声）を受け取り、映像の流れに変換する土台。
promo-short の実績ある作り方（ffmpeg + zoompan + loudnorm）を部品化したもの。

入口（API）:
    from video_engine import Scene, Music, build_video, measure_loudness, SIZES

    scenes = [
        Scene(image="img/scene1.png", duration=3.5, motion="zoom_in",
              subtitle="見本の字幕", audio="audio/voice1.wav",
              transition="fade", transition_duration=0.5),
        Scene(image="img/scene2.png", duration=4.0, motion="pan_right"),
    ]
    build_video(scenes, "out.mp4", size="vertical",
                music=Music(file="music/bgm.mp3", volume=0.05))

動き (motion):
    zoom_in   ゆっくり寄る
    zoom_out  ゆっくり引く
    pan_right 横へ流す（左から右へ）
    pan_left  横へ流す（右から左へ）
    none      動きなし

人物の動き (rig) ― v0.3.0 の追加:
    Scene に rig（フルアニメーションのリグJSONのパス、または dict）を
    渡すと、その場面は full_anim 部品が描く。場面絵から人物を切り抜き、
    頭・腕などの部品を関節で動かし、呼吸・光・粒子・雨を重ねる。
    カメラワークは rig 内の camera 指定が優先され、無ければ motion が
    そのまま使われる。字幕の焼き込みは従来どおり drawtext で行う。
    full_anim には OpenCV が必要（無い場合は明確なエラーを出す）。
    形式と線引きは full_anim.py の冒頭を参照。

つなぎ (transition): 次の場面への切り替え方
    fade       クロスフェード
    fadeblack  黒を経由するフェード
    none       つなぎなし（連結）

音量: 最終ミックスを loudnorm で -14 LUFS / TP -1 dB へ統一し、実測値を返す。
寸法: SIZES = {"vertical": (1080, 1920), "horizontal": (1920, 1080)}
      size には名前か (幅, 高さ) の組を渡せる。
"""
import json
import math
import os
import subprocess
import sys
import tempfile

FPS = 30
SIZES = {"vertical": (1080, 1920), "horizontal": (1920, 1080)}
TARGET_I = -14.0
TARGET_TP = -1.0
TARGET_LRA = 11.0
FONT_FILE = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
ZOOM_AMOUNT = 0.10   # ズームの最大倍率の増分（1.0 -> 1.10）
PAN_ZOOM = 1.15      # パン時の固定ズーム倍率


class Scene:
    """1場面分の材料。"""

    def __init__(self, image, duration, motion="zoom_in", subtitle="",
                 audio="", transition="fade", transition_duration=0.5,
                 rig=None):
        self.image = image
        self.duration = float(duration)
        self.motion = motion
        self.subtitle = subtitle
        self.audio = audio
        self.transition = transition
        self.transition_duration = float(transition_duration)
        # rig: フルアニメーションのリグ（JSONのパスまたは dict）。
        # 指定がある場面は full_anim 部品が描く（人物が動く）。
        self.rig = rig

    def to_dict(self):
        return dict(image=self.image, duration=self.duration, motion=self.motion,
                    subtitle=self.subtitle, audio=self.audio,
                    transition=self.transition,
                    transition_duration=self.transition_duration,
                    rig=self.rig if isinstance(self.rig, str) else None)


class Music:
    """BGM。file が空なら音楽なし。volume は倍率（1.0 = そのまま）。"""

    def __init__(self, file="", volume=0.05):
        self.file = file
        self.volume = float(volume)


def _run(cmd, **kw):
    subprocess.run(cmd, check=True, **kw)


def _capture(cmd):
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stderr


def resolve_size(size):
    if isinstance(size, str):
        return SIZES[size]
    w, h = size
    return int(w), int(h)


def motion_filter(motion, frames, width, height):
    """動きを表す zoompan フィルタ文字列を作る（単体テスト対象）。"""
    n = max(frames - 1, 1)
    base = (f"scale={width * 2}:{height * 2}:flags=lanczos,"
            f"zoompan=")
    center_x = "x='iw/2-(iw/zoom/2)'"
    center_y = "y='ih/2-(ih/zoom/2)'"
    if motion == "zoom_in":
        z = f"z='1+{ZOOM_AMOUNT}*on/{n}'"
        xy = f"{center_x}:{center_y}"
    elif motion == "zoom_out":
        z = f"z='1+{ZOOM_AMOUNT}-{ZOOM_AMOUNT}*on/{n}'"
        xy = f"{center_x}:{center_y}"
    elif motion == "pan_right":
        z = f"z='{PAN_ZOOM}'"
        xy = f"x='(iw-iw/zoom)*on/{n}':y='ih/2-(ih/zoom/2)'"
    elif motion == "pan_left":
        z = f"z='{PAN_ZOOM}'"
        xy = f"x='(iw-iw/zoom)*(1-on/{n})':y='ih/2-(ih/zoom/2)'"
    elif motion == "none":
        z = "z='1'"
        xy = f"{center_x}:{center_y}"
    else:
        raise ValueError(f"unknown motion: {motion}")
    return f"{base}{z}:{xy}:d={frames}:s={width}x{height}:fps={FPS}"


def transition_offsets(scenes):
    """xfade の offset 列と、つなぎを差し引いた合計時間を返す（単体テスト対象）。

    戻り値: (offsets, total_duration)
      offsets[i] は場面 i と i+1 の xfade offset（秒）。
      つなぎが none の場面の offset は None（連結扱い）。
    """
    offsets = []
    total = scenes[0].duration if scenes else 0.0
    elapsed = scenes[0].duration if scenes else 0.0
    for i in range(len(scenes) - 1):
        sc = scenes[i]
        if sc.transition == "none" or sc.transition_duration <= 0:
            offsets.append(None)
            elapsed += scenes[i + 1].duration
        else:
            td = sc.transition_duration
            offsets.append(elapsed - td)
            elapsed += scenes[i + 1].duration - td
        total = elapsed
    return offsets, total


def scene_start_times(scenes):
    """各場面の開始時刻（つなぎ分を差し引いた実時間、単体テスト対象）。"""
    starts = [0.0]
    t = 0.0
    for i in range(len(scenes) - 1):
        sc = scenes[i]
        step = sc.duration
        if sc.transition != "none" and sc.transition_duration > 0:
            step -= sc.transition_duration
        t += step
        starts.append(t)
    return starts


def _burn_subtitle(in_path, out_path, subtitle, width, height, workdir,
                   index):
    """既に描けた映像へ字幕だけを焼き込む（rig場面用）。"""
    text_file = os.path.join(workdir, f"sub{index}.txt")
    with open(text_file, "w", encoding="utf-8") as f:
        f.write(subtitle)
    fontsize = max(int(height / 30), 16)
    vf = (f"drawtext=fontfile={FONT_FILE}:textfile={text_file}"
          f":fontsize={fontsize}:fontcolor=white"
          f":box=1:boxcolor=black@0.55:boxborderw=12"
          f":x=(w-text_w)/2:y=h-text_h-h*0.06,format=yuv420p,settb=AVTB")
    _run(["ffmpeg", "-y", "-v", "error", "-i", in_path, "-vf", vf,
          "-r", str(FPS), "-c:v", "libx264", "-pix_fmt", "yuv420p",
          "-crf", "18", out_path])


def _render_segment(scene, out_path, width, height, workdir, index):
    """1場面を動画セグメントにする（動き＋字幕の描き込み）。"""
    if getattr(scene, "rig", None):
        # フルアニメーション：full_anim 部品が人物の動きまで描く。
        _here = os.path.dirname(os.path.abspath(__file__))
        if _here not in sys.path:
            sys.path.insert(0, _here)
        from full_anim import load_rig, render_rig_segment
        rig = load_rig(scene.rig)
        rig.setdefault("image", scene.image)
        rig["duration"] = scene.duration
        raw = os.path.join(workdir, f"anim{index}.mp4")
        render_rig_segment(rig, raw, width, height, motion=scene.motion)
        if scene.subtitle:
            _burn_subtitle(raw, out_path, scene.subtitle, width, height,
                           workdir, index)
        else:
            _run(["ffmpeg", "-y", "-v", "error", "-i", raw,
                  "-c", "copy", out_path])
        return out_path
    frames = max(int(round(scene.duration * FPS)), 1)
    vf_parts = [motion_filter(scene.motion, frames, width, height)]
    if scene.subtitle:
        text_file = os.path.join(workdir, f"sub{index}.txt")
        with open(text_file, "w", encoding="utf-8") as f:
            f.write(scene.subtitle)
        fontsize = max(int(height / 30), 16)
        vf_parts.append(
            f"drawtext=fontfile={FONT_FILE}:textfile={text_file}"
            f":fontsize={fontsize}:fontcolor=white"
            f":box=1:boxcolor=black@0.55:boxborderw=12"
            f":x=(w-text_w)/2:y=h-text_h-h*0.06")
    vf_parts.append("format=yuv420p,settb=AVTB")
    _run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", scene.image,
          "-vf", ",".join(vf_parts), "-frames:v", str(frames),
          "-r", str(FPS), "-c:v", "libx264", "-pix_fmt", "yuv420p",
          "-crf", "18", out_path])
    return out_path


def _join_segments(seg_paths, scenes, out_path, workdir):
    """場面セグメントを xfade / 連結で1本にする。"""
    if len(seg_paths) == 1:
        _run(["ffmpeg", "-y", "-v", "error", "-i", seg_paths[0],
              "-c", "copy", out_path])
        return
    offsets, _ = transition_offsets(scenes)
    # つなぎなしが混ざる場合は、連続する区間ごとに処理する代わりに
    # 全場面を xfade でつなぎ、none の場面は duration=0 の fade とみなす。
    inputs = []
    for p in seg_paths:
        inputs += ["-i", p]
    fc = []
    prev = "[0:v]"
    elapsed = scenes[0].duration
    for i in range(len(seg_paths) - 1):
        sc = scenes[i]
        td = 0.0 if sc.transition == "none" else sc.transition_duration
        trans = "fade" if sc.transition != "fadeblack" else "fadeblack"
        label = f"[vx{i}]"
        if td <= 0:
            # つなぎなし: offset はそのまま連結点。極小の fade で代用せず concat 側へ。
            fc.append(f"{prev}[{i + 1}:v]concat=n=2:v=1:a=0{label}")
            elapsed += scenes[i + 1].duration
        else:
            offset = elapsed - td
            fc.append(f"{prev}[{i + 1}:v]xfade=transition={trans}"
                      f":duration={td}:offset={offset:.3f}{label}")
            elapsed += scenes[i + 1].duration - td
        prev = label
    _run(["ffmpeg", "-y", "-v", "error"] + inputs +
         ["-filter_complex", ";".join(fc), "-map", prev,
          "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
          "-r", str(FPS), out_path])


def _build_audio_track(scenes, music, total_duration, out_wav, workdir):
    """場面ごとの音声と音楽を混ぜ、無正規化の WAV を作る。音源が無ければ無音。"""
    starts = scene_start_times(scenes)
    inputs = []
    fc = []
    labels = []
    idx = 0
    for sc, start in zip(scenes, starts):
        if sc.audio:
            inputs += ["-i", sc.audio]
            delay_ms = int(round(start * 1000))
            fc.append(f"[{idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                      f"adelay={delay_ms}:all=1[au{idx}]")
            labels.append(f"[au{idx}]")
            idx += 1
    if music and music.file:
        inputs += ["-stream_loop", "-1", "-i", music.file]
        fc.append(f"[{idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                  f"volume={music.volume},"
                  f"afade=t=in:st=0:d=0.5,"
                  f"afade=t=out:st={max(total_duration - 1.0, 0.5):.2f}:d=1.0[au{idx}]")
        labels.append(f"[au{idx}]")
        idx += 1
    if not labels:
        _run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
              "-i", "anullsrc=r=48000:cl=stereo", "-t", str(total_duration),
              out_wav])
        return
    if len(labels) == 1:
        fc.append(f"{labels[0]}apad,atrim=0:{total_duration:.3f}[aout]")
    else:
        fc.append("".join(labels) +
                  f"amix=inputs={len(labels)}:normalize=0,apad,"
                  f"atrim=0:{total_duration:.3f}[aout]")
    _run(["ffmpeg", "-y", "-v", "error"] + inputs +
         ["-filter_complex", ";".join(fc), "-map", "[aout]",
          "-ar", "48000", out_wav])


def measure_loudness(path):
    """ffmpeg loudnorm の解析パスで統合ラウドネス (LUFS) 等を実測する。"""
    err = _capture(["ffmpeg", "-i", path, "-vn",
                    "-af", f"loudnorm=I={TARGET_I}:TP={TARGET_TP}"
                           f":LRA={TARGET_LRA}:print_format=json",
                    "-f", "null", "-"])
    start = err.rfind("[Parsed_loudnorm")
    if start < 0:
        raise RuntimeError("loudnorm measurement failed")
    js = err[err.index("{", start):err.index("}", start) + 1]
    d = json.loads(js)
    return {"input_i": float(d["input_i"]), "input_tp": float(d["input_tp"]),
            "input_lra": float(d["input_lra"]),
            "input_thresh": float(d["input_thresh"]),
            "offset": float(d["target_offset"])}


def _normalize_audio(in_wav, out_wav):
    """2パス loudnorm で -14 LUFS へ統一する。無音はそのまま通す。"""
    m = measure_loudness(in_wav)
    if not (m["input_i"] > -70.0):
        _run(["ffmpeg", "-y", "-v", "error", "-i", in_wav,
              "-ar", "48000", out_wav])
        return
    filt = (f"loudnorm=I={TARGET_I}:TP={TARGET_TP}:LRA={TARGET_LRA}"
            f":measured_I={m['input_i']}:measured_TP={m['input_tp']}"
            f":measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}"
            f":offset={m['offset']}:linear=true")
    try:
        _run(["ffmpeg", "-y", "-v", "error", "-i", in_wav,
              "-af", filt, "-ar", "48000", out_wav])
    except subprocess.CalledProcessError:
        _run(["ffmpeg", "-y", "-v", "error", "-i", in_wav,
              "-af", f"loudnorm=I={TARGET_I}:TP={TARGET_TP}:LRA={TARGET_LRA}",
              "-ar", "48000", out_wav])


def probe(path):
    """ffprobe で寸法・長さ・フレームレートを返す。"""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,r_frame_rate",
         "-show_entries", "format=duration", "-of", "json", path],
        check=True, capture_output=True, text=True).stdout
    d = json.loads(out)
    st = d["streams"][0]
    num, den = st["r_frame_rate"].split("/")
    return {"width": st["width"], "height": st["height"],
            "fps": float(num) / float(den),
            "duration": float(d["format"]["duration"])}


def build_video(scenes, output, size="vertical", music=None, workdir=None):
    """場面列から動画ファイルを作る。

    戻り値: 実測 dict（duration, width, height, fps, loudness_lufs, true_peak_db）
    """
    if not scenes:
        raise ValueError("scenes is empty")
    width, height = resolve_size(size)
    own_workdir = workdir is None
    if own_workdir:
        workdir = tempfile.mkdtemp(prefix="video_engine_")
    os.makedirs(workdir, exist_ok=True)

    seg_paths = []
    for i, sc in enumerate(scenes):
        seg = os.path.join(workdir, f"seg{i}.mp4")
        # 再開支援（2026-12-29追加、既定は無効）: 環境変数
        # AIS_RESUME_SEGMENTS=1 の時だけ、既存セグメントを寸法・長さで
        # 照合し、合えば描き直さず使い回す。機械入れ替え等で章の途中で
        # 止まった時の途中成果を活かすため。合わなければ通常通り描く。
        if os.environ.get("AIS_RESUME_SEGMENTS") == "1" \
                and os.path.isfile(seg) and os.path.getsize(seg) > 0:
            try:
                _p = probe(seg)
                if _p["width"] == width and _p["height"] == height \
                        and abs(_p["duration"] - sc.duration) <= 0.6:
                    print(f"seg{i} は照合OKのため使い回します"
                          f"（{_p['duration']:.1f}秒）", flush=True)
                    seg_paths.append(seg)
                    continue
            except Exception:
                pass
        _render_segment(sc, seg, width, height, workdir, i)
        seg_paths.append(seg)

    silent = os.path.join(workdir, "video_silent.mp4")
    _join_segments(seg_paths, scenes, silent, workdir)

    _, total = transition_offsets(scenes)
    raw_wav = os.path.join(workdir, "mix_raw.wav")
    _build_audio_track(scenes, music, total, raw_wav, workdir)
    norm_wav = os.path.join(workdir, "mix_norm.wav")
    _normalize_audio(raw_wav, norm_wav)

    _run(["ffmpeg", "-y", "-v", "error", "-i", silent, "-i", norm_wav,
          "-map", "0:v", "-map", "1:a", "-c:v", "copy",
          "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
          "-t", f"{total:.3f}", output])

    info = probe(output)
    loud = measure_loudness(output)
    info["loudness_lufs"] = loud["input_i"]
    info["true_peak_db"] = loud["input_tp"]
    info["total_duration_planned"] = total
    return info


def scenes_from_dict(data, base_dir="."):
    """場面表 dict（動画生成ボットの scenes.json 形式）から Scene 列を作る。

    対応する項目:
      size: "vertical" | "horizontal"
      music: {"file": ..., "volume": ...}
      scenes: [{"image", "duration", "telop"->subtitle, "subtitle",
                "motion", "audio", "transition", "transition_duration"}]
      ※ "line"（セリフ文）は声の生成側（動画生成ボット）の担当で、
        エンジンでは音声ファイル "audio" を受け取って合成する。
    """
    scenes = []
    for s in data.get("scenes", []):
        rig = s.get("rig")
        if isinstance(rig, str) and rig and not os.path.isabs(rig):
            rig = os.path.join(base_dir, rig)
        scenes.append(Scene(
            image=os.path.join(base_dir, s["image"]),
            duration=s["duration"],
            motion=s.get("motion", "zoom_in"),
            subtitle=s.get("subtitle", s.get("telop", "")),
            audio=os.path.join(base_dir, s["audio"]) if s.get("audio") else "",
            transition=s.get("transition", "fade"),
            transition_duration=s.get("transition_duration", 0.5),
            rig=rig,
        ))
    m = data.get("music") or {}
    music = Music(file=os.path.join(base_dir, m["file"]) if m.get("file") else "",
                  volume=m.get("volume", 0.05))
    return scenes, data.get("size", "vertical"), music
