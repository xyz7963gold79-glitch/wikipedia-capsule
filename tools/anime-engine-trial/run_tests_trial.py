#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
アニメ制作エンジン 無料試用版の動作テスト。

実行：python3 run_tests_trial.py
作業は test-run/tests-trial/ の中で行い、正本（既存の道具・台帳）には触りません。
VOICEVOX が無い環境でも検証できる範囲でテストします：
VOICEVOX が無い場合は、見本3場面の経路は「場面数制限に掛からず、
VOICEVOX の段階まで進む事」を確認し、起動している場合は最後まで
組み立てて _trial 付き出力と透かしを確認します。
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.join(HERE, "anime_engine_trial.py")
TESTS_DIR = os.path.join(HERE, "test-run", "tests-trial")
ORIGINALS = [
    os.path.expanduser("~/workspace/anime-production-bot/anime.py"),
    os.path.expanduser("~/workspace/anime-production-bot/works.json"),
    os.path.expanduser("~/workspace/video-engine/video_engine.py"),
    os.path.expanduser("~/workspace/anime-engine/anime_engine.py"),
]

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print("%s：%s%s" % ("PASS" if ok else "FAIL", name,
                         ("（%s）" % detail) if detail else ""))


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


SCRIPT_3 = """試用版テスト用の小さな話

場面1
【絵の説明】
朝の工房。
【セリフ】
ナレーション：テストです。

場面2
【絵の説明】
机の上。
【セリフ】
ねじこ：はじめます。

場面3
【絵の説明】
夕方の窓。
【セリフ】
ナレーション：おわりです。

場面表
場面1: 朝
場面2: 机
場面3: 夕方
"""

SCRIPT_4 = SCRIPT_3.replace(
    "\n場面表\n",
    """
場面4
【絵の説明】
夜の窓。
【セリフ】
ナレーション：四つ目です。

場面表
""").replace("場面3: 夕方\n", "場面3: 夕方\n場面4: 夜\n")

CHARACTERS = {
    "ナレーション": {"声": "九州そら", "説明": "語り"},
    "ねじこ": {"声": "春日部つむぎ", "説明": "整備ロボット"},
}

EN_SUBS = {"1": ["This is a test."], "2": ["Let's start."], "3": ["The end."]}


def run_engine(args):
    return subprocess.run([sys.executable, ENGINE] + args,
                          capture_output=True, text=True)


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json",
                          "-show_format", "-show_streams", path],
                         capture_output=True, text=True)
    info = json.loads(out.stdout)
    st = [s for s in info["streams"] if s["codec_type"] == "video"][0]
    return {"width": st["width"], "height": st["height"],
            "duration": float(info["format"]["duration"])}


def main():
    before = {p: sha(p) for p in ORIGINALS}
    if os.path.isdir(TESTS_DIR):
        shutil.rmtree(TESTS_DIR)
    os.makedirs(TESTS_DIR)

    img_dir = os.path.join(TESTS_DIR, "img")
    shutil.copytree(os.path.join(HERE, "sample", "img"), img_dir)
    music = os.path.join(TESTS_DIR, "bgm.mp3")
    shutil.copy(os.path.join(HERE, "sample", "music", "spring_in_my_step.mp3"),
                music)
    script3 = os.path.join(TESTS_DIR, "脚本3.md")
    write(script3, SCRIPT_3)
    script4 = os.path.join(TESTS_DIR, "脚本4.md")
    write(script4, SCRIPT_4)
    chars = os.path.join(TESTS_DIR, "登場人物.json")
    write(chars, json.dumps(CHARACTERS, ensure_ascii=False))
    en = os.path.join(TESTS_DIR, "en.json")
    write(en, json.dumps(EN_SUBS, ensure_ascii=False))

    sys.path.insert(0, HERE)
    import anime_engine_trial as at

    # --- 単体テスト（本製品から引き継いだ基本機能） ---
    lines = at.parse_dialogue("ホシカ：行くよ。\nリラ：うん。")
    check("セリフの切り分け", lines == [("ホシカ", "行くよ。"), ("リラ", "うん。")])
    check("SRTの時刻表記", at.srt_time(65.25) == "00:01:05,250")
    check("絵の材料の名前対応（scene2.png）",
          at.find_image(img_dir, 2) is not None)

    # --- 試用版：_trial 付与 ---
    check("_trial が付く",
          at.trial_out_path("/tmp/out.mp4") == "/tmp/out_trial.mp4")
    check("_trial は二重に付かない",
          at.trial_out_path("/tmp/out_trial.mp4") == "/tmp/out_trial.mp4")
    check("_trial は拡張子の前に付く（.ja.srt ではない通常名）",
          at.trial_out_path("a/b/c.mp4") == "a/b/c_trial.mp4")

    # --- 試用版：場面数制限（単体） ---
    try:
        at.enforce_trial_scene_limit(3)
        ok3 = True
    except SystemExit:
        ok3 = False
    check("3場面は制限に掛からない", ok3)
    try:
        at.enforce_trial_scene_limit(4)
        ok4 = False
    except SystemExit:
        ok4 = True
    check("4場面は制限で止まる", ok4)
    check("試用版の案内文に本製品の価格と無制限が入る",
          "30,000円" in at.TRIAL_NOTICE and "無制限" in at.TRIAL_NOTICE)

    # --- 試用版：透かし（小さな動画で後処理だけ確認） ---
    tiny = os.path.join(TESTS_DIR, "tiny.mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
                    "-i", "color=c=blue:s=320x240:d=1",
                    "-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono",
                    "-t", "1", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", tiny],
                   capture_output=True, text=True)
    wm_ok = at.apply_trial_watermark(tiny)
    tiny_ok = os.path.exists(tiny) and os.path.getsize(tiny) > 0
    if tiny_ok:
        try:
            info = probe(tiny)
            tiny_ok = (info["width"], info["height"]) == (320, 240)
        except Exception:
            tiny_ok = False
    check("透かし後処理が動き、動画が壊れない（成功可否は環境依存で表示）",
          tiny_ok, "透かし成功" if wm_ok else "透かし失敗→無しで継続")

    # --- 試用版：4場面脚本は理由を表示して止まる（VOICEVOX不要の経路） ---
    r = run_engine(["build", script4, "--characters", chars,
                    "--images", img_dir,
                    "--out", os.path.join(TESTS_DIR, "out4.mp4"),
                    "--work", os.path.join(TESTS_DIR, "work_4")])
    out4 = r.stdout + r.stderr
    check("4場面脚本は止まる", r.returncode != 0)
    check("4場面で止まる理由（最大3場面）が表示される",
          "最大3場面" in out4 and "4場面" in out4)
    check("起動時に試用版の案内が表示される",
          "無料試用版です" in out4 and "30,000円" in out4)

    # --- 試用版：見本3場面が通る経路 ---
    out_mp4 = os.path.join(TESTS_DIR, "out3.mp4")
    r = run_engine(["build", script3, "--characters", chars,
                    "--images", img_dir, "--music", music, "--en", en,
                    "--out", out_mp4,
                    "--work", os.path.join(TESTS_DIR, "work_3")])
    out3 = r.stdout + r.stderr
    check("3場面の経路で _trial 付きの出力名が案内される",
          "out3_trial.mp4" in out3)
    check("3場面は場面数制限に掛からない",
          "最大3場面までです（この脚本は" not in out3)
    trial_mp4 = os.path.join(TESTS_DIR, "out3_trial.mp4")
    if r.returncode == 0:
        check("VOICEVOXあり：3場面の組み立てが成功する", os.path.exists(trial_mp4))
        if os.path.exists(trial_mp4):
            info = probe(trial_mp4)
            check("VOICEVOXあり：横型の寸法 1920x1080",
                  (info["width"], info["height"]) == (1920, 1080))
        rec_path = os.path.join(TESTS_DIR, "work_3", "制作記録.json")
        rec = {}
        if os.path.exists(rec_path):
            with open(rec_path, encoding="utf-8") as f:
                rec = json.load(f)
        check("VOICEVOXあり：制作記録に試用版の記録が残る",
              rec.get("trial") is True and rec.get("trial_max_scenes") == 3)
        check("VOICEVOXあり：完了時にも試用版の案内が表示される",
              "完了時" in out3)
    else:
        # VOICEVOX が無い環境では、声の段階で止まるのが正しい経路
        check("VOICEVOXなし：声の段階まで進んで止まる（制限ではない）",
              "VOICEVOX" in out3, "VOICEVOX未起動のため組み立て完了は未確認")

    # --- 完成見本の同梱確認 ---
    sample_done = os.path.join(HERE, "完成見本.mp4")
    check("完成見本.mp4 が同梱されている",
          os.path.exists(sample_done) and os.path.getsize(sample_done) > 0)

    # --- 正本が無変更 ---
    after = {p: sha(p) for p in ORIGINALS}
    check("既存の道具と正本・本製品版が無変更", before == after)

    passed = sum(1 for _, ok in RESULTS if ok)
    print("== %d/%d 合格 ==" % (passed, len(RESULTS)))
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
