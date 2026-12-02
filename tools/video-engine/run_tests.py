#!/usr/bin/env python3
"""動画生成エンジンの単体テスト＋実生成テスト。

実行: python3 run_tests.py
内容:
  1. 単体: 動きフィルタ生成 / つなぎ offset と合計時間 / 場面開始時刻
  2. 実生成（小寸法 360x640）: 3場面（zoom_in / pan_right / zoom_out、
     fade / fadeblack つなぎ、字幕、場面音声＋音楽）を作り、
     長さ・寸法・音量（-14 LUFS ±1.5）を実測する
  3. 動きの確認: ズーム場面の早い時刻と遅い時刻のフレームが違う事
  4. 字幕の確認: 字幕あり／なしで同じ時刻のフレームが違う事
  5. 実寸スモーク: 縦型1080x1920 と 横型1920x1080 を短く作り寸法を実測する
結果は tests_work/ と output/ に残る。
"""
import hashlib
import os
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
from video_engine import (Music, Scene, build_video, measure_loudness,
                          motion_filter, probe, scene_start_times,
                          transition_offsets)

SAMPLE = os.path.join(BASE, "sample")
WORK = os.path.join(BASE, "tests_work")
OUT = os.path.join(BASE, "output")
FAILURES = []


def check(name, cond, detail=""):
    print(("PASS" if cond else "FAIL"), name, detail)
    if not cond:
        FAILURES.append(name)


def frame_md5(video, t):
    p = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", str(t), "-i", video,
         "-frames:v", "1", "-f", "framemd5", "-"],
        check=True, capture_output=True, text=True)
    for line in p.stdout.splitlines():
        if line and not line.startswith("#"):
            return line.split(",")[-1].strip()
    return ""


def sample_scenes(with_subtitles=True):
    subs = ["見本：ゆっくり寄ります", "見本：横へ流れます", "見本：ゆっくり引きます"]
    motions = ["zoom_in", "pan_right", "zoom_out"]
    trans = ["fade", "fadeblack", "fade"]
    scenes = []
    for i in range(3):
        scenes.append(Scene(
            image=os.path.join(SAMPLE, "img", f"scene{i + 1}.png"),
            duration=2.0, motion=motions[i],
            subtitle=subs[i] if with_subtitles else "",
            audio=os.path.join(SAMPLE, "audio", f"voice{i + 1}.wav"),
            transition=trans[i], transition_duration=0.5))
    return scenes


def unit_tests():
    f = motion_filter("zoom_in", 60, 360, 640)
    check("unit: zoom_in filter has zoompan", "zoompan" in f and "z='1+" in f)
    f = motion_filter("pan_left", 60, 360, 640)
    check("unit: pan_left filter", "z='1.15'" in f and "(1-on/" in f)
    try:
        motion_filter("spin", 60, 360, 640)
        check("unit: unknown motion raises", False)
    except ValueError:
        check("unit: unknown motion raises", True)

    scenes = sample_scenes()
    offsets, total = transition_offsets(scenes)
    check("unit: offsets", offsets == [1.5, 3.0], str(offsets))
    check("unit: total duration", abs(total - 5.0) < 1e-9, str(total))
    starts = scene_start_times(scenes)
    check("unit: scene starts", starts == [0.0, 1.5, 3.0], str(starts))

    plain = [Scene("a.png", 2.0, transition="none"),
             Scene("b.png", 3.0, transition="none")]
    offsets, total = transition_offsets(plain)
    check("unit: no-transition total", offsets == [None] and total == 5.0,
          f"{offsets} {total}")


def integration_tests():
    os.makedirs(WORK, exist_ok=True)
    os.makedirs(OUT, exist_ok=True)
    music = Music(file=os.path.join(SAMPLE, "audio", "music.wav"), volume=0.3)

    out = os.path.join(OUT, "test_small.mp4")
    info = build_video(sample_scenes(True), out, size=(360, 640),
                       music=music, workdir=os.path.join(WORK, "small"))
    check("gen: duration 5.0±0.35", abs(info["duration"] - 5.0) <= 0.35,
          f'{info["duration"]:.2f}s')
    check("gen: size 360x640", (info["width"], info["height"]) == (360, 640),
          f'{info["width"]}x{info["height"]}')
    check("gen: loudness -14±1.5 LUFS",
          abs(info["loudness_lufs"] - (-14.0)) <= 1.5,
          f'{info["loudness_lufs"]:.2f} LUFS')
    check("gen: true peak <= -0.5 dB", info["true_peak_db"] <= -0.5,
          f'{info["true_peak_db"]:.2f} dB')

    # 動き: ズーム場面（0〜2秒）の 0.3秒 と 1.5秒 でフレームが違う
    h1 = frame_md5(out, 0.3)
    h2 = frame_md5(out, 1.5)
    check("gen: zoom frames differ", h1 and h2 and h1 != h2)

    # 字幕: 字幕なし版と同寸法で作り直し、同じ時刻のフレームが違う
    out_nosub = os.path.join(WORK, "test_nosub.mp4")
    build_video(sample_scenes(False), out_nosub, size=(360, 640),
                music=music, workdir=os.path.join(WORK, "nosub"))
    ha = frame_md5(out, 1.0)
    hb = frame_md5(out_nosub, 1.0)
    check("gen: subtitle changes frame", ha and hb and ha != hb)

    # 実寸スモーク（縦・横、短尺）
    for name, size, wh in [("vertical", "vertical", (1080, 1920)),
                           ("horizontal", "horizontal", (1920, 1080))]:
        two = [Scene(image=os.path.join(SAMPLE, "img", "scene1.png"),
                     duration=1.0, motion="zoom_in", subtitle="実寸テスト",
                     transition="fade", transition_duration=0.3),
               Scene(image=os.path.join(SAMPLE, "img", "scene2.png"),
                     duration=1.0, motion="pan_right",
                     transition="fade", transition_duration=0.3)]
        p = os.path.join(OUT, f"test_{name}.mp4")
        info = build_video(two, p, size=size,
                           workdir=os.path.join(WORK, name))
        check(f"gen: {name} size", (info["width"], info["height"]) == wh,
              f'{info["width"]}x{info["height"]}')
        check(f"gen: {name} duration 1.7±0.35",
              abs(info["duration"] - 1.7) <= 0.35, f'{info["duration"]:.2f}s')


def main():
    if not os.path.exists(os.path.join(SAMPLE, "img", "scene1.png")):
        subprocess.run([sys.executable,
                        os.path.join(SAMPLE, "make_sample.py")], check=True)
    unit_tests()
    integration_tests()
    print("----")
    if FAILURES:
        print("FAILED:", ", ".join(FAILURES))
        return 1
    print("ALL TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
