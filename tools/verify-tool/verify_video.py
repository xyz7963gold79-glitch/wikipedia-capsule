# verify_video.py — 動作確認係 v2（動画の納品前・公開前チェック）
# 使い方: python3 verify_video.py <動画ファイル>
# 検査：ストリーム構成、解像度・尺、全編デコード、音量（全体）、
#       声なし区間の検出とその音量（音楽ベッドの目安）、耳確認の時刻表。合否を機械的に出す。
#
# v2の変更点（2026-12-01）：
# ・声なし区間の検出を silencedetect から「0.5秒窓ごとの音量分析」に替えた。
#   旧方式は「ほぼデジタルの無音」でなければ検出できず、音楽ベッド
#   （声なし区間の平均約-36dB、ピーク-24dB）が入った完成ファイルでは
#   声なし区間を1つも拾えなかったのが、レポートに時刻表が出なかった原因。
# ・音声が完全に無音（平均音量 -inf）の場合も不合格にするよう直した。
#   旧版は -inf を「測定できなかった」として素通りさせており、
#   音声を無音にしたファイルが合格してしまう穴があった。
import array
import json
import math
import re
import subprocess
import sys

QUIET_DB = -31.0      # この音量以下が続く窓を「声なし」とみなす
QUIET_MIN_SEC = 2.0   # 声なし区間として数える最小の長さ（台詞の息継ぎを除外）


def sh(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.stdout + p.stderr


def probe(path):
    out = sh(["ffprobe", "-v", "error", "-show_entries",
              "stream=codec_type,codec_name,width,height,r_frame_rate",
              "-show_entries", "format=duration", "-of", "json", path])
    return json.loads(out)


def volume(path):
    txt = sh(["ffmpeg", "-v", "info", "-i", path, "-af", "volumedetect",
              "-f", "null", "-"])
    mean = re.search(r"mean_volume:\s*(-?[\d.]+|-inf) dB", txt)
    mx = re.search(r"max_volume:\s*(-?[\d.]+|-inf) dB", txt)

    def conv(m):
        return float(m.group(1)) if m and m.group(1) != "-inf" else None
    return conv(mean), conv(mx)


def window_levels(path, win=0.5):
    """音声を0.5秒窓ごとに RMS(dB) 化する。完全な無音の窓は None。"""
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", path,
                        "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                       capture_output=True)
    a = array.array("h")
    a.frombytes(p.stdout[:len(p.stdout) // 2 * 2])
    n = int(16000 * win)
    levels = []
    for i in range(0, len(a) - n + 1, n):
        seg = a[i:i + n]
        s = sum(x * x for x in seg) / len(seg)
        rms = math.sqrt(s)
        levels.append(20 * math.log10(rms / 32768.0) if rms > 0 else None)
    return levels


def quiet_sections(levels, win=0.5):
    """QUIET_DB 以下（または無音）が QUIET_MIN_SEC 以上続く区間を
    (開始秒, 終了秒, 開始窓, 終了窓) の一覧で返す。"""
    need = int(QUIET_MIN_SEC / win)
    sections = []
    run_start = None
    for i, db in enumerate(levels):
        quiet = db is None or db <= QUIET_DB
        if quiet and run_start is None:
            run_start = i
        if not quiet and run_start is not None:
            if i - run_start >= need:
                sections.append((run_start * win, i * win, run_start, i))
            run_start = None
    if run_start is not None and len(levels) - run_start >= need:
        sections.append((run_start * win, len(levels) * win, run_start, len(levels)))
    return sections


def bed_level(levels, section):
    """区間内の窓の音量の中央値（dB）。測れる窓がなければ None（＝デジタルの無音）。"""
    vals = sorted(db for db in levels[section[2]:section[3]] if db is not None)
    if not vals:
        return None
    return vals[len(vals) // 2]


def main():
    path = sys.argv[1]
    fails, warns, notes = [], [], []
    info = probe(path)
    streams = info.get("streams", [])
    kinds = [s["codec_type"] for s in streams]
    dur = float(info["format"]["duration"])
    has_audio = "audio" in kinds
    if "video" not in kinds:
        fails.append("映像ストリームがありません")
    if not has_audio:
        fails.append("音声ストリームがありません（声が入らない事故の型）")
    v = next((s for s in streams if s["codec_type"] == "video"), {})
    notes.append("解像度 %sx%s／尺 %.1f秒" % (v.get("width"), v.get("height"), dur))

    dec = sh(["ffmpeg", "-v", "error", "-i", path, "-f", "null", "-"])
    if dec.strip():
        fails.append("デコードエラーあり: " + dec.strip().split("\n")[0][:80])
    else:
        notes.append("全編デコード：エラーなし")

    if has_audio:
        mean, mx = volume(path)
        if mean is None:
            fails.append("音声が完全に無音です（平均音量 -inf）")
        else:
            notes.append("音量 全体平均 %.1f dB／最大 %.1f dB" % (mean, mx))
            if mean < -45:
                fails.append("音声がほぼ無音です（全体平均 %.1f dB）" % mean)
            if mx is not None and mx > -0.3:
                warns.append("最大音量が 0 dB 近くです（音割れ注意）")

        levels = window_levels(path)
        sections = quiet_sections(levels)
        if sections:
            longest = max(sections, key=lambda s: s[1] - s[0])
            bed = bed_level(levels, longest)
            if bed is None:
                notes.append("無音区間（声なし）の音量：無音（%.0f〜%.0f秒、音楽ベッドなし）"
                             % (longest[0], longest[1]))
            else:
                notes.append("無音区間（声なし）の音量 %.1f dB（%.0f〜%.0f秒）＝音楽ベッドの目安"
                             % (bed, longest[0], longest[1]))
            notes.append("耳確認の時刻表：声なし区間 " +
                         "、".join("%.0f〜%.0f秒" % (a, b) for a, b, _, _ in sections[:5]))
        else:
            notes.append("声なし区間（%.0f秒以上）は検出されませんでした" % QUIET_MIN_SEC)

    print("=== 動作確認係レポート ===")
    print("対象:", path)
    for n in notes:
        print("・", n)
    for w in warns:
        print("△ 警告:", w)
    for f in fails:
        print("× 不合格:", f)
    print("判定:", "不合格" if fails else "合格（耳確認は公開後に時刻表で実施）")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
