# -*- coding: utf-8 -*-
"""ミート映像係（meet-tool）の動作テスト。

本体（meet.py）のコピーを作業フォルダへ置いて実行し、正本のフォルダや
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

from PIL import Image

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


def main():
    work = Path(tempfile.mkdtemp(prefix="meet-test-"))
    try:
        script = work / "meet.py"
        shutil.copy2(HERE / "meet.py", script)
        out = work / "out"
        out.mkdir()

        # 入力画像を用意（16:9 でない大きさと、小さい画像）
        src = work / "src.png"
        Image.new("RGB", (800, 600), (70, 110, 160)).save(src)
        src_hash_before = hashlib.sha256(src.read_bytes()).hexdigest()

        # 1. bg
        r = run(script, ["bg", str(src), "--out", str(out)], work)
        bg = out / "src-bg.jpg"
        record("bg で 1920x1080 の JPG ができる", r.returncode == 0 and bg.exists() and size_of(bg) == (1920, 1080),
               (r.stdout + r.stderr).strip()[-200:])

        # 2. card
        r = run(script, ["card", "テスト太郎", "テスト肩書き", "--out", str(out)], work)
        card = out / "名札-テスト太郎.png"
        record("card で 1920x1080 の名札ができる", r.returncode == 0 and card.exists() and size_of(card) == (1920, 1080))

        # 3. card の番人（メールアドレスらしい名前は止まる）
        r = run(script, ["card", "test@example.com", "肩書き", "--out", str(out)], work)
        record("card の個人データ番人が止める", r.returncode != 0)

        # 4. title
        r = run(script, ["title", "テスト開始画面", "サブタイトル", "--out", str(out)], work)
        title = out / "開始画面-テスト開始画面.png"
        record("title で 1920x1080 の開始画面ができる", r.returncode == 0 and title.exists() and size_of(title) == (1920, 1080))

        # 5. check（bg の出来上がりは背景向き）
        r = run(script, ["check", str(bg)], work)
        record("check が背景向きと判定する", r.returncode == 0 and "背景向き" in r.stdout,
               r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-200:])

        # 6. loop（3秒の動画）
        r = run(script, ["loop", str(bg), "3", "--out", str(out)], work)
        movie = out / "src-bg-loop-3s.mp4"
        ok = r.returncode == 0 and movie.exists()
        if ok:
            st = probe(movie)
            ok = (st["width"], st["height"]) == (1920, 1080) and abs(float(st["duration"]) - 3.0) < 0.6
        record("loop で 1920x1080・約3秒の MP4 ができる", ok, (r.stdout + r.stderr).strip()[-200:])

        # 7. still（動画から静止画）
        r = run(script, ["still", str(movie), "1", "--out", str(out)], work)
        still = out / "src-bg-loop-3s-still-1s.png"
        record("still で静止画が取り出せる", r.returncode == 0 and still.exists() and size_of(still) == (1920, 1080))

        # 8. set（一覧作り）
        mats = work / "mats"
        mats.mkdir()
        Image.new("RGB", (1920, 1080), (10, 20, 30)).save(mats / "01.png")
        Image.new("RGB", (1920, 1080), (40, 50, 60)).save(mats / "02.png")
        r = run(script, ["set", str(mats), "--out", str(out)], work)
        mj = out / "materials.json"
        ok = r.returncode == 0 and mj.exists() and (out / "materials.txt").exists()
        if ok:
            data = json.loads(mj.read_text(encoding="utf-8"))
            ok = data.get("count") == 2 and len(data.get("items", [])) == 2
        record("set で materials.json/txt（2件）ができる", ok, (r.stdout + r.stderr).strip()[-200:])

        # 9. 元の画像は書き換わらない
        record("元の画像は不変", hashlib.sha256(src.read_bytes()).hexdigest() == src_hash_before)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    passed = sum(1 for _, ok, _ in RESULTS if ok)
    print()
    print("合計 %d 件中 %d 件 PASS" % (len(RESULTS), passed))
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
