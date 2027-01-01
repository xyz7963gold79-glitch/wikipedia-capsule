#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
フルアニメCG制作エンジン（長尺対応）v1.0.0

アニメ制作エンジン v0.3.0（~/workspace/anime-engine）を土台に、
2時間級の長尺作品を扱えるようにした上位オーケストレーター。

出来る事:
  - 作品を「章（chapter）→場面（scene）」の2階層で管理し、章単位で
    描画・保存・照合する。途中で落ちても、終わった章は照合して
    そのまま使い、残りの章だけを描き直す（resume）。
  - 章の描画は複数プロセスで並列に行う（VM内並列。極大メガクラウドの
    ブリッジが止まっている間の代替で、台帳にその旨を記録する）。
  - 場面の描画は v0.3.0 の video_engine.build_video に任せる。
    rig のある場面は full_anim（部品レイヤー方式）が人物を動かし、
    rig の無い場面は従来のカメラワークになる。
  - セリフは VOICEVOX（127.0.0.1:50021）で声にする。VOICEVOX が
    起きていない時は、その場面を「声待ち（voice_pending）」として
    記録し、無音で先へ進む（声が出来た事にはしない）。
  - 材料と完成品は kuutaru（アニメ制作エンジンの capsule_store 経由）で
    Vault へ出典つきカプセルとして格納し、受け取り証（SHA-256）を残す。
  - 章を結合して完成品を作り、長さ・寸法・音量（LUFS）を実測する。
    全体の字幕ファイル（SRT）を章・場面の開始時刻から組み立てる。
  - 動きの実測（verify-motion）: rig場面の完成品から複数時刻の
    フレームを取り、人物の範囲と背景の範囲の画素差を数値で比べる。
    「人物の範囲だけが背景より大きく変わっている」事をもって
    人物が動いた証拠とする。目視用の帯画像（strip）も出す。

出来ない事（正直な線引き）:
  - 絵その物は作らない（材料として受け取る）。音楽も作らない。
  - 人物の動きは full_anim の範囲（うなずき・腕の上げ下げ・体の揺れ・
    歩み寄りの近似など）。歩行の脚の交互運動や口パクの細かな同期は
    出来ない。詳細は full_anim.py の冒頭を見る事。
  - 2時間の通し描画その物は、この道具の検証範囲に含めていない。
    扱える構造（章分割・状態保存・再開・結合）と、短い試験作品での
    実走で確かめる範囲が、この版の保証範囲である。

使い方:
  python3 longform_engine.py plan   manifest.json --project 作品フォルダ
  python3 longform_engine.py build  manifest.json --project 作品フォルダ [--workers 2]
  python3 longform_engine.py status --project 作品フォルダ
  python3 longform_engine.py verify-motion 動画.mp4 rig.json --out strip.png
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

VERSION = "1.0.0"
HERE = os.path.dirname(os.path.abspath(__file__))
ANIME_ENGINE = os.path.expanduser("~/workspace/anime-engine")
VIDEO_ENGINE_DIR = os.path.join(ANIME_ENGINE, "tools", "video-engine")
for _p in (ANIME_ENGINE, VIDEO_ENGINE_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

STATE_NAME = "project_state.json"


# ---------- 小物 ----------

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def now_str():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def load_manifest(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_state(project, state):
    tmp = os.path.join(project, STATE_NAME + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(project, STATE_NAME))


def load_state(project):
    p = os.path.join(project, STATE_NAME)
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return None


# ---------- VOICEVOX ----------

def voicevox_available(base="http://127.0.0.1:50021"):
    import urllib.request
    try:
        with urllib.request.urlopen(base + "/version", timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


def voicevox_synth(text, speaker, out_wav, base="http://127.0.0.1:50021"):
    """VOICEVOX で1行分の声を作る。失敗したら例外。"""
    import urllib.parse
    import urllib.request

    def post(path, data=None, ctype="application/json"):
        req = urllib.request.Request(base + path, data=data, method="POST")
        if data is not None:
            req.add_header("Content-Type", ctype)
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.read()

    q = urllib.parse.urlencode({"text": text, "speaker": speaker})
    query = post("/audio_query?" + q, b"")
    wav = post("/synthesis?" + urllib.parse.urlencode({"speaker": speaker}),
               query)
    with open(out_wav, "wb") as f:
        f.write(wav)
    return out_wav


# ---------- 章の描画（子プロセスでも呼べる形） ----------

def render_chapter(manifest_path, project, chapter_index):
    """1章分を描画して章動画を作る。戻り値は state へ書く dict。"""
    import video_engine  # v0.3.0 の動画生成エンジン

    manifest = load_manifest(manifest_path)
    ch = manifest["chapters"][chapter_index]
    size = manifest.get("size", "horizontal")
    base = os.path.dirname(os.path.abspath(manifest_path))
    workdir = os.path.join(project, "work", "ch%02d" % chapter_index)
    os.makedirs(workdir, exist_ok=True)

    vv_ok = voicevox_available()
    scenes = []
    voice_pending = []
    for si, s in enumerate(ch["scenes"]):
        audio = s.get("audio", "")
        if audio:
            audio = os.path.join(base, audio)
        line = s.get("line", "")
        if line and not audio:
            wav = os.path.join(workdir, "voice%02d.wav" % si)
            if vv_ok:
                voicevox_synth(line, int(s.get("speaker", 1)), wav)
                audio = wav
            else:
                voice_pending.append({"scene": si, "line": line})
        rig = s.get("rig")
        if rig and not os.path.isabs(rig):
            rig = os.path.join(base, rig)
        scenes.append(video_engine.Scene(
            image=os.path.join(base, s["image"]),
            duration=float(s["duration"]),
            motion=s.get("motion", "zoom_in"),
            subtitle=s.get("subtitle", s.get("telop", "")),
            audio=audio or "",
            transition=s.get("transition", "none"),
            transition_duration=float(s.get("transition_duration", 0.0)),
            rig=rig,
        ))
    music = None
    if manifest.get("music"):
        m = manifest["music"]
        music = video_engine.Music(
            file=os.path.join(base, m["file"]) if m.get("file") else "",
            volume=m.get("volume", 0.05))
    out = os.path.join(project, "chapters",
                       "ch%02d.mp4" % chapter_index)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    t0 = time.time()
    info = video_engine.build_video(scenes, out, size=size,
                                    music=music, workdir=workdir)
    return {
        "index": chapter_index,
        "name": ch.get("name", "ch%02d" % chapter_index),
        "file": os.path.relpath(out, project),
        "sha256": sha256_file(out),
        "duration": info["duration"],
        "width": info["width"],
        "height": info["height"],
        "loudness_lufs": info.get("loudness_lufs"),
        "voice_pending": voice_pending,
        "render_seconds": round(time.time() - t0, 1),
        "finished_at": now_str(),
        "status": "done",
    }


def _render_chapter_star(args):
    return render_chapter(*args)


# ---------- 字幕（全体SRT） ----------

def _srt_time(sec):
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def build_srt(manifest, state, out_path):
    """章の実測の長さと場面表から、全体のSRTを組み立てる。"""
    import video_engine
    lines = []
    n = 0
    offset = 0.0
    ch_by_index = {c["index"]: c for c in state["chapters"]}
    for ci, ch in enumerate(manifest["chapters"]):
        done = ch_by_index.get(ci)
        if not done or done.get("status") != "done":
            continue
        starts = []
        t = 0.0
        for s in ch["scenes"]:
            starts.append(t)
            t += float(s["duration"])
        for si, s in enumerate(ch["scenes"]):
            text = s.get("subtitle", s.get("telop", "")) or s.get("line", "")
            if not text:
                continue
            n += 1
            lines.append(str(n))
            lines.append("%s --> %s" % (
                _srt_time(offset + starts[si]),
                _srt_time(offset + starts[si] + float(s["duration"]))))
            lines.append(text)
            lines.append("")
        offset += done["duration"]
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return n


# ---------- kuutaru 格納 ----------

def pack_to_vault(project, name, items, cfg=None):
    """材料・完成品を kuutaru Vault へ格納し、受け取り証を残す。"""
    import capsule_store
    vault = os.path.join(project, "vault")
    os.makedirs(vault, exist_ok=True)
    result = capsule_store.pack_work(vault, name, items, cfg=cfg)
    receipt_path = os.path.join(project, "kuutaru_receipts.json")
    receipts = []
    if os.path.isfile(receipt_path):
        with open(receipt_path, encoding="utf-8") as f:
            receipts = json.load(f)
    receipts.append({"name": name, "packed_at": now_str(),
                     "result": str(result)})
    with open(receipt_path, "w", encoding="utf-8") as f:
        json.dump(receipts, f, ensure_ascii=False, indent=1)
    return result


# ---------- plan / build / status ----------

def cmd_plan(args):
    manifest = load_manifest(args.manifest)
    total = 0.0
    n_scenes = 0
    for ch in manifest["chapters"]:
        d = sum(float(s["duration"]) for s in ch["scenes"])
        total += d
        n_scenes += len(ch["scenes"])
        print("章 %s: %d場面 / %.1f秒" % (ch.get("name", ""), len(ch["scenes"]), d))
    print("合計: %d章 / %d場面 / %.1f秒（%.2f時間）"
          % (len(manifest["chapters"]), n_scenes, total, total / 3600.0))
    print("2時間（7200秒）まで扱える構造: 章分割・状態保存・再開・結合で対応"
          if total <= 7200 else
          "注意: 合計が2時間を越えています（構造上は扱えますが保証範囲外）")
    return 0


def cmd_build(args):
    manifest = load_manifest(args.manifest)
    project = os.path.abspath(args.project)
    os.makedirs(os.path.join(project, "chapters"), exist_ok=True)
    os.makedirs(os.path.join(project, "work"), exist_ok=True)
    state = load_state(project) or {
        "title": manifest.get("title", ""),
        "engine_version": VERSION,
        "parallel": "VM内並列（ProcessPool）。極大メガクラウドのブリッジ停止中の代替",
        "chapters": [],
        "started_at": now_str(),
    }
    done_map = {c["index"]: c for c in state["chapters"]
                if c.get("status") == "done"}

    # 再開判定：終わった章は実物の照合を通れば使い回す
    todo = []
    for ci in range(len(manifest["chapters"])):
        prev = done_map.get(ci)
        if prev:
            fpath = os.path.join(project, prev["file"])
            if os.path.isfile(fpath) and sha256_file(fpath) == prev["sha256"]:
                print("章%d は照合OKのため使い回します" % ci)
                continue
            print("章%d は照合不一致のため描き直します" % ci)
        todo.append(ci)

    if todo:
        workers = max(1, int(args.workers))
        print("描画する章: %s（並列 %d）" % (todo, workers))
        with ProcessPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(_render_chapter_star,
                              (os.path.abspath(args.manifest), project, ci)): ci
                    for ci in todo}
            for fut in as_completed(futs):
                ci = futs[fut]
                rec = fut.result()  # 例外はここで正直に上げる
                state["chapters"] = [c for c in state["chapters"]
                                     if c["index"] != ci] + [rec]
                state["chapters"].sort(key=lambda c: c["index"])
                state["updated_at"] = now_str()
                save_state(project, state)  # 章ごとに状態を残す（復旧の要）
                print("章%d 完了: %.1f秒 / 描画 %.1f秒 / 声待ち %d件"
                      % (ci, rec["duration"], rec["render_seconds"],
                         len(rec["voice_pending"])))

    if len(state["chapters"]) != len(manifest["chapters"]):
        print("未完了の章があります。結合はしません。")
        return 2

    # 結合（同じ符号化条件なので連結コピー）
    listfile = os.path.join(project, "work", "concat.txt")
    with open(listfile, "w", encoding="utf-8") as f:
        for c in state["chapters"]:
            f.write("file '%s'\n" % os.path.join(project, c["file"]))
    final = os.path.join(project, manifest.get("output", "final.mp4"))
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat",
                    "-safe", "0", "-i", listfile, "-c", "copy", final],
                   check=True)
    import video_engine
    info = video_engine.probe(final)
    loud = video_engine.measure_loudness(final)
    srt = os.path.join(project, os.path.splitext(
        os.path.basename(final))[0] + ".ja.srt")
    n_sub = build_srt(manifest, state, srt)
    state["final"] = {
        "file": os.path.relpath(final, project),
        "sha256": sha256_file(final),
        "duration": info["duration"], "width": info["width"],
        "height": info["height"], "fps": info["fps"],
        "loudness_lufs": loud["input_i"], "true_peak_db": loud["input_tp"],
        "srt": os.path.relpath(srt, project), "srt_entries": n_sub,
        "finished_at": now_str(),
    }
    save_state(project, state)
    print("完成: %s（%.1f秒 / %dx%d / %.2f LUFS / 字幕%d件）"
          % (final, info["duration"], info["width"], info["height"],
             loud["input_i"], n_sub))

    if not args.no_pack:
        items = [("完成動画", final, "final.mp4"),
                 ("字幕", srt, os.path.basename(srt)),
                 ("状態記録", os.path.join(project, STATE_NAME), STATE_NAME),
                 ("manifest", os.path.abspath(args.manifest), "manifest.json")]
        pack_to_vault(project, manifest.get("title", "work") + "-final", items)
        print("kuutaru Vault へ完成品一式を格納しました（受け取り証: "
              "kuutaru_receipts.json）")
    return 0


def cmd_status(args):
    state = load_state(os.path.abspath(args.project))
    if not state:
        print("状態ファイルがありません（未着手）")
        return 0
    for c in state["chapters"]:
        print("章%d %s: %s / %.1f秒 / 声待ち%d件"
              % (c["index"], c["name"], c["status"], c["duration"],
                 len(c.get("voice_pending", []))))
    if "final" in state:
        f = state["final"]
        print("完成品: %s（%.1f秒 / %.2f LUFS）"
              % (f["file"], f["duration"], f["loudness_lufs"]))
    return 0


# ---------- 動きの実測 ----------

def cmd_verify_motion(args):
    import cv2
    import numpy as np

    with open(args.rig, encoding="utf-8") as f:
        rig = json.load(f)
    subjects = rig.get("subjects") or []
    if not subjects:
        print("rig に subjects が無いため、人物範囲の実測は出来ません")
        return 2
    rect = subjects[0]["rect"]  # [x, y, w, h] 正規化
    cap = cv2.VideoCapture(args.video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    frames = []
    for t in args.times:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
        ok, fr = cap.read()
        if not ok:
            print("時刻 %.1f のフレームが取れませんでした" % t)
            return 2
        frames.append(fr.astype(np.float32))
    cap.release()
    h, w = frames[0].shape[:2]
    x0, y0 = int(rect[0] * w), int(rect[1] * h)
    x1, y1 = int((rect[0] + rect[2]) * w), int((rect[1] + rect[3]) * h)
    bg_mask = np.ones((h, w), dtype=bool)
    bg_mask[y0:y1, x0:x1] = False
    print("時刻ペアごとの平均画素差（0-255）: 人物範囲 / 背景範囲")
    verdict = True
    strip = []
    for a, b in zip(frames, frames[1:]):
        diff = np.abs(a - b).mean(axis=2)
        subj = float(diff[y0:y1, x0:x1].mean())
        bg = float(diff[bg_mask].mean())
        print("  人物 %.3f / 背景 %.3f" % (subj, bg))
        if not (subj > bg * 1.5 and subj > 0.05):
            verdict = False
    for fr in frames:
        strip.append(cv2.resize(fr.astype(np.uint8),
                                (w // 2, h // 2)))
    if args.out:
        cv2.imwrite(args.out, np.hstack(strip))
        print("目視用の帯画像: %s" % args.out)
    print("判定: %s" % ("人物範囲の動きが背景より大きく、人物が動いている"
                        if verdict else "人物の動きを背景と区別できませんでした"))
    return 0 if verdict else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="フルアニメCG制作エンジン（長尺対応）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("plan")
    p.add_argument("manifest")
    p.add_argument("--project", required=True)
    p.set_defaults(fn=cmd_plan)

    p = sub.add_parser("build")
    p.add_argument("manifest")
    p.add_argument("--project", required=True)
    p.add_argument("--workers", default=2)
    p.add_argument("--no-pack", action="store_true")
    p.set_defaults(fn=cmd_build)

    p = sub.add_parser("status")
    p.add_argument("--project", required=True)
    p.set_defaults(fn=cmd_status)

    p = sub.add_parser("verify-motion")
    p.add_argument("video")
    p.add_argument("rig")
    p.add_argument("--times", type=float, nargs="+",
                   default=[0.5, 2.0, 3.5])
    p.add_argument("--out", default="")
    p.set_defaults(fn=cmd_verify_motion)

    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
