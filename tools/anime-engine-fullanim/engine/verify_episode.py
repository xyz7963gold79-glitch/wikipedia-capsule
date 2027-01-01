# verify_episode.py
import sys, os, shutil, subprocess, tempfile, wave, json
import numpy as np

SR = 48000
SEG = 2.0
THR_DB = -50.0

def check_tools():
    for t in ("ffmpeg", "ffprobe"):
        if shutil.which(t) is None:
            print(f"{t} が見つかりません。インストールしてください。")
            sys.exit(1)

def run(cmd):
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    return r

def get_duration(path):
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", path])
    if r.returncode != 0:
        return None
    try:
        return float(r.stdout.strip())
    except:
        return None

def get_resolution(path):
    r = run(["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height",
             "-of", "csv=s=x:p=0", path])
    if r.returncode != 0:
        return None
    s = r.stdout.strip().splitlines()
    if not s:
        return None
    try:
        # 例 "1920x1080"
        wh = s[0].strip()
        w, h = wh.lower().split("x")
        return int(w), int(h)
    except:
        return None

def has_audio_stream(path):
    r = run(["ffprobe", "-v", "error", "-select_streams", "a",
             "-show_entries", "stream=codec_type",
             "-of", "default=nw=1:nk=1", path])
    return "audio" in r.stdout

def to_wav(src, dst):
    r = run(["ffmpeg", "-y", "-i", src, "-ar", str(SR), "-ac", "2", "-vn", "-c:a", "pcm_s16le", dst])
    return r.returncode == 0 and os.path.exists(dst)

def read_wav_float(path):
    with wave.open(path, "rb") as wf:
        nch = wf.getnchannels()
        sw = wf.getsampwidth()
        sr = wf.getframerate()
        n = wf.getnframes()
        buf = wf.readframes(n)
    if sw != 2 or n == 0:
        return None, None
    data = np.frombuffer(buf, dtype=np.int16).reshape(-1, nch)
    f = data.astype(np.float32) / 32768.0
    return sr, f

def rms_db_from_samples(samples):
    if samples.size == 0:
        return -100.0
    rms = np.sqrt(np.mean(samples.astype(np.float64)**2))
    if rms <= 1e-10:
        return -100.0
    return 20.0 * np.log10(rms)

def max_rms_for_scene(data, sr, start_s, end_s):
    # data (N,2) フレーム単位
    if data is None:
        return -100.0
    total_frames = data.shape[0]
    s_f = int(max(0, start_s * sr))
    e_f = int(min(total_frames, end_s * sr))
    if s_f >= e_f:
        return -100.0
    seg = data[s_f:e_f]
    chunk = int(sr * SEG)
    max_db = -100.0
    # 2秒区切り
    for i in range(0, seg.shape[0], chunk):
        c = seg[i:i+chunk]
        db = rms_db_from_samples(c)
        if db > max_db:
            max_db = db
    return max_db

def main():
    if len(sys.argv) < 3:
        print("使い方: python3 verify_episode.py 仕様書.json 完成動画.mp4")
        sys.exit(1)
    spec_path = sys.argv[1]
    video_path = sys.argv[2]

    check_tools()

    with open(spec_path, encoding="utf-8") as f:
        spec = json.load(f)
    scenes = spec.get("scenes", [])
    spec_total = sum(float(s.get("duration", 0)) for s in scenes)

    results = []
    ok_all = True

    # 1. 存在
    exists = os.path.exists(video_path)
    results.append(("1. ファイル存在", exists, video_path if exists else f"{video_path} が無い"))
    if not exists:
        ok_all = False

    video_dur = None
    res = None
    data = None
    sr = SR

    if exists:
        video_dur = get_duration(video_path)
        res = get_resolution(video_path)

    # 2. 長さ
    if video_dur is None:
        results.append(("2. 長さ", False, f"取得失敗 spec合計 {spec_total:.2f}s"))
        ok_all = False
    else:
        diff = abs(video_dur - spec_total)
        ok = diff <= 1.0
        results.append(("2. 長さ", ok, f"spec {spec_total:.2f}s / video {video_dur:.2f}s 差 {diff:.2f}s"))
        if not ok:
            ok_all = False

    # 3. 解像度
    if res is None:
        results.append(("3. 解像度", False, "取得失敗"))
        ok_all = False
    else:
        w, h = res
        ok = (w == 1920 and h == 1080)
        results.append(("3. 解像度", ok, f"{w}x{h}"))
        if not ok:
            ok_all = False

    # 4,5 音声解析
    tmpdir = tempfile.mkdtemp()
    wav_path = os.path.join(tmpdir, "audio.wav")
    scene_max_list = []
    peak_ok = False
    peak_db = -100.0
    peak_lin = 0.0

    if exists and has_audio_stream(video_path):
        if to_wav(video_path, wav_path):
            sr_read, data = read_wav_float(wav_path)
            if data is not None:
                sr = sr_read
                # ピーク
                peak_lin = float(np.max(np.abs(data))) if data.size else 0.0
                peak_db = 20*np.log10(peak_lin) if peak_lin > 0 else -100.0
                peak_ok = peak_lin <= 1.0001  # 0dBFS以下
            else:
                data = None
        else:
            data = None
    else:
        data = None

    # 場面ごとのRMS
    cur = 0.0
    audio_scene_ok = True
    if data is None:
        audio_scene_ok = False
        for sc in scenes:
            scene_max_list.append((sc.get("name",""), -100.0, False))
    else:
        for sc in scenes:
            dur = float(sc.get("duration", 0))
            start = cur
            end = cur + dur
            max_db = max_rms_for_scene(data, sr, start, end)
            ok = max_db > THR_DB
            scene_max_list.append((sc.get("name",""), max_db, ok))
            if not ok:
                audio_scene_ok = False
            cur += dur

    # 4の判定
    ok4 = (data is not None) and audio_scene_ok
    msg4 = f"音声 {'あり' if data is not None else 'なし'} / 閾値 {THR_DB}dB"
    results.append(("4. 音声(全場面>-50dB)", ok4, msg4))
    if not ok4:
        ok_all = False

    # 5 ピーク
    if data is None:
        results.append(("5. ピーク<=0dBFS", False, "音声なし"))
        ok_all = False
    else:
        results.append(("5. ピーク<=0dBFS", peak_ok, f"{peak_db:.2f}dBFS (lin {peak_lin:.4f})"))
        if not peak_ok:
            ok_all = False

    # 報告
    print("=== 検査報告 ===")
    for name, ok, detail in results:
        mark = "○" if ok else "×"
        print(f"{mark} {name}: {detail}")

    print("-- 場面別 音声最大RMS --")
    for nm, db, ok in scene_max_list:
        mark = "○" if ok else "×"
        print(f"  {mark} {nm}: {db:.2f}dB")

    print(f"総合判定: {'合格' if ok_all else '不合格'}")

    # 後片付け
    try:
        if os.path.exists(wav_path):
            os.remove(wav_path)
        os.rmdir(tmpdir)
    except:
        pass

if __name__ == "__main__":
    main()
