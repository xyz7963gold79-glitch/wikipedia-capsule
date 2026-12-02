# -*- coding: utf-8 -*-
"""アバター係（avatar-tool）の動作テスト。

本体（avatar.py）のコピーを作業フォルダへ置いて実行し、正本のフォルダや
見本（output-sample）を汚さない形で確かめます。
入力画像はテストの中で Pillow で作ります。
動画の確認には ffprobe（ffmpeg 一式）を使います。
"""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
RESULTS = []


def record(name, ok, detail=""):
    RESULTS.append((name, ok, detail))
    print(("PASS " if ok else "FAIL ") + name + ((" ― " + detail) if detail else ""))


def run(script, args, cwd):
    return subprocess.run(
        [sys.executable, str(script)] + args,
        cwd=str(cwd), capture_output=True, text=True, timeout=300,
    )


def probe(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,duration",
         "-of", "json", str(path)],
        capture_output=True, text=True, timeout=60,
    )
    data = json.loads(out.stdout)
    return data["streams"][0]


def size_of(path):
    with Image.open(path) as im:
        return im.size


def make_avatar(path, color):
    im = Image.new("RGB", (800, 800), (245, 245, 245))
    d = ImageDraw.Draw(im)
    d.ellipse([200, 120, 600, 520], fill=color)
    d.rectangle([250, 520, 550, 780], fill=color)
    im.save(path)


def main():
    work = Path(tempfile.mkdtemp(prefix="avatar-test-"))
    try:
        script = work / "avatar.py"
        shutil.copy2(HERE / "avatar.py", script)
        out = work / "out"
        out.mkdir()

        a1 = work / "hana.png"
        a2 = work / "jiro.png"
        make_avatar(a1, (230, 120, 110))
        make_avatar(a2, (90, 130, 190))
        h1 = hashlib.sha256(a1.read_bytes()).hexdigest()

        # 1. screen
        r = run(script, ["screen", str(a1), "テスト花子", "応対部", "--out", str(out)], work)
        f = out / "テスト花子-screen.png"
        record("screen で 1920x1080 の画面ができる", r.returncode == 0 and f.exists() and size_of(f) == (1920, 1080),
               (r.stdout + r.stderr).strip()[-200:])

        # 2. video
        r = run(script, ["video", str(a1), "テスト花子", "応対部", "--out", str(out)], work)
        f = out / "テスト花子-video.mp4"
        ok = r.returncode == 0 and f.exists()
        if ok:
            st = probe(f)
            ok = (st["width"], st["height"]) == (1920, 1080) and abs(float(st["duration"]) - 10.0) < 0.6
        record("video で 1920x1080・約10秒の MP4 ができる", ok, (r.stdout + r.stderr).strip()[-200:])

        # 3. profile
        r = run(script, ["profile", str(a1), "--out", str(out)], work)
        f = out / "hana-profile.png"
        record("profile で 1080x1080 の画像ができる", r.returncode == 0 and f.exists() and size_of(f) == (1080, 1080))

        # 4. group（2人）
        r = run(script, ["group", str(a1), "テスト花子", str(a2), "テスト次郎", "--out", str(out)], work)
        f = out / "group-テスト花子-テスト次郎.png"
        record("group で 1920x1080 の並び画面ができる", r.returncode == 0 and f.exists() and size_of(f) == (1920, 1080),
               (r.stdout + r.stderr).strip()[-200:])

        # 5. set（一式3点）
        out2 = work / "out2"
        out2.mkdir()
        r = run(script, ["set", str(a1), "テスト花子", "応対部", "--out", str(out2)], work)
        ok = (r.returncode == 0
              and (out2 / "テスト花子-screen.png").exists()
              and (out2 / "テスト花子-video.mp4").exists()
              and (out2 / "hana-profile.png").exists())
        record("set で一式3点ができる", ok, (r.stdout + r.stderr).strip()[-200:])

        # 6. 番人（メールアドレスらしい名前は止まる）
        r = run(script, ["screen", str(a1), "test@example.com", "--out", str(out)], work)
        record("screen の個人データ番人が止める", r.returncode != 0)

        # 7. 元の画像は書き換わらない
        record("元の画像は不変", hashlib.sha256(a1.read_bytes()).hexdigest() == h1)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    passed = sum(1 for _, ok, _ in RESULTS if ok)
    print()
    print("合計 %d 件中 %d 件 PASS" % (len(RESULTS), passed))
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
