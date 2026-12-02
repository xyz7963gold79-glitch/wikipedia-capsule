#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
アニメ制作エンジンの動作テスト。

実行：python3 run_tests.py
作業は test-run/tests/ の中で行い、正本（既存の道具・台帳）には触りません。
VOICEVOX が起動している必要があります（声の工程のテストのため）。
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.join(HERE, "anime_engine.py")
TESTS_DIR = os.path.join(HERE, "test-run", "tests")
ORIGINALS = [
    os.path.expanduser("~/workspace/anime-production-bot/anime.py"),
    os.path.expanduser("~/workspace/anime-production-bot/works.json"),
    os.path.expanduser("~/workspace/video-engine/video_engine.py"),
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


TINY_SCRIPT = """テスト用の小さな話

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

CHARACTERS = {
    "ナレーション": {"声": "九州そら", "説明": "語り"},
    "ねじこ": {"声": "春日部つむぎ", "説明": "整備ロボット"},
}

EN_SUBS = {"1": ["This is a test."], "2": ["Let's start."], "3": ["The end."]}


def run_engine(args, **kw):
    return subprocess.run([sys.executable, ENGINE] + args,
                          capture_output=True, text=True, **kw)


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

    # 材料の用意（見本の絵と音楽は、フォルダ内の sample から複写）
    img_dir = os.path.join(TESTS_DIR, "img")
    shutil.copytree(os.path.join(HERE, "sample", "img"), img_dir)
    music = os.path.join(TESTS_DIR, "bgm.mp3")
    shutil.copy(os.path.join(HERE, "sample", "music", "spring_in_my_step.mp3"),
                music)
    script = os.path.join(TESTS_DIR, "脚本.md")
    write(script, TINY_SCRIPT)
    chars = os.path.join(TESTS_DIR, "登場人物.json")
    write(chars, json.dumps(CHARACTERS, ensure_ascii=False))
    en = os.path.join(TESTS_DIR, "en.json")
    write(en, json.dumps(EN_SUBS, ensure_ascii=False))

    sys.path.insert(0, HERE)
    import anime_engine as ae

    # --- 単体テスト（組み立てなし） ---
    lines = ae.parse_dialogue("ホシカ：行くよ。\nリラ：うん。")
    check("セリフの切り分け", lines == [("ホシカ", "行くよ。"), ("リラ", "うん。")])
    check("SRTの時刻表記", ae.srt_time(65.25) == "00:01:05,250")
    check("絵の材料の名前対応（scene2.png）",
          ae.find_image(img_dir, 2) is not None)
    check("絵の材料が無い場面は None", ae.find_image(img_dir, 9) is None)

    cfg = ae.load_config(ae.DEFAULT_CONFIG)
    vb = ae.VoiceBox(cfg)
    if vb.available():
        check("声の解決（春日部つむぎ＝8）", vb.resolve("春日部つむぎ") == 8)
        n0 = len(vb.notices)
        sid = vb.resolve("そんざいしない声")
        check("無い声は既定の声で代用し、注意が残る",
              sid == vb.resolve("九州そら") and len(vb.notices) == n0 + 1)
        check("別名対応（かなで→春日部つむぎ）",
              vb.resolve("かなで") == 8)
    else:
        check("VOICEVOX が起動している事", False, "起動してから実行してください")

    # --- 本番の組み立て（横型） ---
    out_mp4 = os.path.join(TESTS_DIR, "out_h.mp4")
    work = os.path.join(TESTS_DIR, "work_h")
    r = run_engine(["build", script, "--characters", chars, "--images", img_dir,
                    "--music", music, "--en", en, "--out", out_mp4,
                    "--work", work])
    check("横型の組み立てが成功する", r.returncode == 0,
          (r.stdout + r.stderr).strip().splitlines()[-1] if r.returncode else "")
    if r.returncode == 0:
        info = probe(out_mp4)
        check("横型の寸法 1920x1080",
              (info["width"], info["height"]) == (1920, 1080))
        with open(os.path.join(work, "制作記録.json"), encoding="utf-8") as f:
            rec = json.load(f)
        check("長さの実測が計画と近い",
              abs(info["duration"] - rec["duration_planned"]) < 2.5,
              "実測 %.2f／計画 %.2f" % (info["duration"], rec["duration_planned"]))
        check("音量が −14 LUFS 付近",
              -16.5 <= rec["loudness_lufs"] <= -12.0,
              "%.2f LUFS" % rec["loudness_lufs"])
        ja = os.path.splitext(out_mp4)[0] + ".ja.srt"
        en_srt = os.path.splitext(out_mp4)[0] + ".en.srt"
        ja_text = open(ja, encoding="utf-8").read() if os.path.exists(ja) else ""
        en_text = open(en_srt, encoding="utf-8").read() \
            if os.path.exists(en_srt) else ""
        check("日本語字幕ファイルにセリフが入る", "テストです" in ja_text)
        check("英語字幕ファイルに英語セリフが入る", "This is a test." in en_text)
        with open(os.path.join(work, "works.json"), encoding="utf-8") as f:
            ledger = json.load(f)
        stages = ledger["works"][0]["scenes"][0]["stages"]
        check("台帳へ声と編集の完了が記録される",
              stages.get("声") == "完了" and stages.get("編集") == "完了")

    # --- 本番の組み立て（縦型） ---
    out_v = os.path.join(TESTS_DIR, "out_v.mp4")
    r = run_engine(["build", script, "--characters", chars, "--images", img_dir,
                    "--music", music, "--out", out_v, "--size", "vertical",
                    "--work", os.path.join(TESTS_DIR, "work_v")])
    ok_v = r.returncode == 0
    check("縦型の組み立てが成功する", ok_v)
    if ok_v:
        info = probe(out_v)
        check("縦型の寸法 1080x1920",
              (info["width"], info["height"]) == (1080, 1920))

    # --- 絵が足りない時は止まる ---
    img2 = os.path.join(TESTS_DIR, "img_short")
    if os.path.isdir(img2):
        shutil.rmtree(img2)
    shutil.copytree(img_dir, img2)
    os.remove(os.path.join(img2, "scene2.png"))
    r = run_engine(["build", script, "--characters", chars, "--images", img2,
                    "--out", os.path.join(TESTS_DIR, "out_ng.mp4"),
                    "--work", os.path.join(TESTS_DIR, "work_ng")])
    check("絵が足りない場面があると止まり、場面番号が出る",
          r.returncode != 0 and "場面 2" in (r.stdout + r.stderr))

    # --- 個人データらしいタイトルは止まる ---
    r = run_engine(["build", script, "--characters", chars, "--images", img_dir,
                    "--title", "連絡は test@example.com まで",
                    "--out", os.path.join(TESTS_DIR, "out_ng2.mp4"),
                    "--work", os.path.join(TESTS_DIR, "work_ng2")])
    check("メールアドレスらしいタイトルは止まる", r.returncode != 0)

    # --- 正本が無変更 ---
    after = {p: sha(p) for p in ORIGINALS}
    check("既存の道具と正本の台帳が無変更", before == after)

    passed = sum(1 for _, ok in RESULTS if ok)
    print("== %d/%d 合格 ==" % (passed, len(RESULTS)))
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
