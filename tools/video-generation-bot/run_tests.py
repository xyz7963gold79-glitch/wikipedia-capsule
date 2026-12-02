#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
動画生成ボット（videogen）v0.1.0 の自動テスト。
テスト用の材料は test-run/ の中にだけ作る（見本の材料とは混ぜない）。
正本の config.json と sample/ のファイルは、テストの前後で
内容が変わっていない事も確かめる。
組み立てテストでは、小さな材料で実際に短い動画を生成し、
長さ・大きさ・音量を実測して確かめる。
生成したテスト動画は output/test_horizontal.mp4 にも残す。

  python3 run_tests.py
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "videogen.py")
CONFIG = os.path.join(HERE, "config.json")
SAMPLE_DIR = os.path.join(HERE, "sample")
TEST_DIR = os.path.join(HERE, "test-run")
OUTPUT_VIDEO = os.path.join(HERE, "output", "test_horizontal.mp4")

results = []


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s ― %s" % ("PASS" if cond else "FAIL", name, evidence))


def run_cli(*args):
    proc = subprocess.run([sys.executable, SCRIPT] + list(args),
                          capture_output=True, text=True)
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def run_ffmpeg(*args):
    proc = subprocess.run(["ffmpeg", "-y", "-v", "error"] + list(args),
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError("ffmpeg failed: %s" % proc.stderr[-300:])


def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def dir_hashes(root):
    out = {}
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            p = os.path.join(dirpath, name)
            out[os.path.relpath(p, root)] = file_hash(p)
    return out


def voicevox_available():
    try:
        with urllib.request.urlopen("http://127.0.0.1:50021/version",
                                    timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def main():
    config_hash_before = file_hash(CONFIG)
    sample_hashes_before = dir_hashes(SAMPLE_DIR)
    if os.path.exists(TEST_DIR):
        shutil.rmtree(TEST_DIR)
    os.makedirs(TEST_DIR, exist_ok=True)

    # 1) 見本の場面表（JSON）の点検
    rc, out, _ = run_cli("check", os.path.join(SAMPLE_DIR, "scenes.json"))
    check("見本JSONの点検", rc == 0 and "問題ありません" in out, out.splitlines()[-1])

    # 2) 見本の場面表（CSV）の点検
    rc, out, _ = run_cli("check", os.path.join(SAMPLE_DIR, "scenes.csv"))
    check("見本CSVの点検", rc == 0 and "問題ありません" in out, out.splitlines()[-1])

    # 3) 絵が無い場面表は、点検で止まる
    broken = os.path.join(TEST_DIR, "broken.json")
    write_json(broken, {"size": "vertical", "scenes": [
        {"image": "no_such.png", "duration": 2.0, "line": "テスト"}]})
    rc, out, _ = run_cli("check", broken)
    check("絵が無い場面表を止める", rc != 0 and "見つかりません" in out,
          out.splitlines()[-1] if out else "出力なし")

    # 4) セリフにメールアドレスらしい文字列があると、点検で止まる
    personal = os.path.join(TEST_DIR, "personal.json")
    img = os.path.join(TEST_DIR, "dummy.png")
    run_ffmpeg("-f", "lavfi", "-i", "color=c=gray:s=320x240",
               "-frames:v", "1", img)
    write_json(personal, {"size": "vertical", "scenes": [
        {"image": "dummy.png", "duration": 2.0,
         "line": "連絡は test@example.com まで"}]})
    rc, out, _ = run_cli("check", personal)
    check("個人データらしい文字列を止める", rc != 0 and "個人データ" in out,
          out.splitlines()[-1] if out else "出力なし")

    # 5) 組み立て（横型・声ファイル＋音楽）→ 実測
    img1 = os.path.join(TEST_DIR, "t1.png")
    img2 = os.path.join(TEST_DIR, "t2.png")
    run_ffmpeg("-f", "lavfi", "-i", "color=c=teal:s=1920x1080",
               "-frames:v", "1", img1)
    run_ffmpeg("-f", "lavfi", "-i", "color=c=maroon:s=1920x1080",
               "-frames:v", "1", img2)
    v1 = os.path.join(TEST_DIR, "v1.wav")
    v2 = os.path.join(TEST_DIR, "v2.wav")
    run_ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:duration=1.2",
               "-ar", "48000", v1)
    run_ffmpeg("-f", "lavfi", "-i", "sine=frequency=660:duration=1.2",
               "-ar", "48000", v2)
    table5 = os.path.join(TEST_DIR, "table5.json")
    write_json(table5, {
        "title": "テスト動画（横型）", "size": "horizontal",
        "music": {"file": os.path.join(SAMPLE_DIR, "music",
                                       "spring_in_my_step.mp3"),
                  "volume": 0.04},
        "scenes": [
            {"image": "t1.png", "duration": 2.0, "line": "一つ目の場面です。",
             "telop": "テスト", "voice_file": "v1.wav"},
            {"image": "t2.png", "duration": 2.0, "line": "二つ目の場面です。",
             "voice_file": "v2.wav"},
        ]})
    out5 = os.path.join(TEST_DIR, "test.mp4")
    rc, out, err = run_cli("build", table5, "--out", out5)
    check("組み立てが完了する", rc == 0 and os.path.exists(out5),
          (out.splitlines()[-1] if out else err[-200:]))
    if rc == 0:
        rc2, pout, _ = run_cli("probe", out5)
        vals = {}
        for line in pout.splitlines():
            if "：" in line:
                k, v = line.split("：", 1)
                vals[k] = v
        dur = float(vals.get("長さ", "0").replace("秒", ""))
        check("長さの実測（4秒）", abs(dur - 4.0) <= 0.5, "%.2f秒" % dur)
        check("大きさの実測（横型）", vals.get("大きさ") == "1920x1080",
              vals.get("大きさ", "不明"))
        lufs = float(vals.get("音量", "0").split()[0])
        check("音量の実測（-14 LUFS）", abs(lufs - (-14.0)) <= 1.0,
              "%.2f LUFS" % lufs)
        srt = os.path.splitext(out5)[0] + ".srt"
        srt_ok = os.path.exists(srt) and "一つ目の場面です" in \
            open(srt, encoding="utf-8").read()
        check("字幕ファイル（SRT）", srt_ok, srt)
        os.makedirs(os.path.dirname(OUTPUT_VIDEO), exist_ok=True)
        shutil.copy(out5, OUTPUT_VIDEO)
        print("テスト動画を残しました：%s" % OUTPUT_VIDEO)

    # 6) VOICEVOXのナレーションで組み立て（エンジンが動いている時だけ）
    if voicevox_available():
        table6 = os.path.join(TEST_DIR, "table6.json")
        write_json(table6, {
            "title": "テスト動画（ナレーション）", "size": "vertical",
            "scenes": [
                {"image": os.path.join(SAMPLE_DIR, "img", "scene1.png"),
                 "duration": 3.0, "line": "これは、声のテストです。"}]})
        out6 = os.path.join(TEST_DIR, "test_voice.mp4")
        rc, out, err = run_cli("build", table6, "--out", out6)
        ok = rc == 0 and os.path.exists(out6)
        detail = out.splitlines()[-1] if out else err[-200:]
        if ok:
            rc2, pout, _ = run_cli("probe", out6)
            vals = dict(line.split("：", 1) for line in pout.splitlines()
                        if "：" in line)
            dur = float(vals.get("長さ", "0").replace("秒", ""))
            ok = abs(dur - 3.0) <= 0.5 and vals.get("大きさ") == "1080x1920"
            detail = "長さ %.2f秒／大きさ %s" % (dur, vals.get("大きさ"))
        check("VOICEVOXナレーションの組み立て", ok, detail)
    else:
        print("SKIP VOICEVOXナレーションの組み立て ― エンジンが起動していません")

    # 7) 正本のファイルが変わっていない事
    check("設定と見本が不変",
          file_hash(CONFIG) == config_hash_before
          and dir_hashes(SAMPLE_DIR) == sample_hashes_before,
          "config.json と sample/ のハッシュ一致")

    failed = [n for n, ok in results if not ok]
    print("―――")
    print("結果：%d件中 %d件 合格%s"
          % (len(results), len(results) - len(failed),
             ("／不合格：" + "、".join(failed)) if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
