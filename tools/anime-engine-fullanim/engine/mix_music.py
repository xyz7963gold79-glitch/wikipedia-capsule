# mix_music.py
import sys, os, shutil, subprocess, tempfile, wave
import numpy as np

SR = 48000
SEG = 2.0
CF = 3.0
SILENCE_THR = -60.0

def check_tools():
    for t in ("ffmpeg", "ffprobe"):
        if shutil.which(t) is None:
            print(f"{t} が見つかりません。インストールしてください。")
            sys.exit(1)

def run(cmd):
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if r.returncode != 0:
        print(r.stderr)
        sys.exit(1)
    return r.stdout

def get_duration(path):
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
               "-of", "default=noprint_wrappers=1:nokey=1", path])
    return float(out.strip())

def to_wav(src, dst):
    run(["ffmpeg", "-y", "-i", src, "-ar", str(SR), "-ac", "2", "-vn", "-c:a", "pcm_s16le", dst])

def read_wav_float(path):
    with wave.open(path, "rb") as wf:
        nch = wf.getnchannels()
        sw = wf.getsampwidth()
        sr = wf.getframerate()
        n = wf.getnframes()
        buf = wf.readframes(n)
    assert sw == 2
    data = np.frombuffer(buf, dtype=np.int16).reshape(-1, nch)
    f = data.astype(np.float32) / 32768.0
    return sr, f

def write_wav_float(path, data, sr):
    # data: (N,2) float -1..1
    clipped = np.clip(data, -1.0, 0.999969)
    iv = (clipped * 32767).astype(np.int16)
    with wave.open(path, "wb") as wf:
        wf.setnchannels(iv.shape[1])
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(iv.tobytes())

def rms_db_segments(data, sr, seg_sec):
    # data (N,C)
    f_per_seg = int(sr * seg_sec)
    total = data.shape[0]
    n_seg = int(np.ceil(total / f_per_seg))
    dbs = []
    for i in range(n_seg):
        s = i * f_per_seg
        e = min((i+1)*f_per_seg, total)
        seg = data[s:e]
        if seg.size == 0:
            dbs.append(-100.0)
            continue
        rms = np.sqrt(np.mean(seg.astype(np.float64)**2))
        if rms <= 1e-10:
            dbs.append(-100.0)
        else:
            dbs.append(20.0*np.log10(rms))
    return dbs

def loop_music_with_xfade(music, target_len, cf_len):
    # music: (N,2), target_len: frames
    if music.shape[0] >= target_len:
        return music[:target_len].copy()
    result = music.copy()
    while result.shape[0] < target_len:
        overlap = min(cf_len, result.shape[0], music.shape[0])
        if overlap > 1:
            fade_out = np.linspace(1, 0, overlap)[:, None]
            fade_in = np.linspace(0, 1, overlap)[:, None]
            # クロスフェード
            result[-overlap:] = result[-overlap:]*fade_out + music[:overlap]*fade_in
            rest = music[overlap:]
            if rest.shape[0] > 0:
                result = np.concatenate([result, rest], axis=0)
            else:
                # 音楽が短すぎる場合の保険
                break
        else:
            result = np.concatenate([result, music], axis=0)
    return result[:target_len]

def main():
    if len(sys.argv) < 4:
        print("使い方: python3 mix_music.py 本編.mp4 音楽.mp3 出力.mp4 [目標レベル]")
        sys.exit(1)
    main_mp4 = sys.argv[1]
    music_src = sys.argv[2]
    out_mp4 = sys.argv[3]
    target_db = -38.0 if len(sys.argv) < 5 else float(sys.argv[4])

    check_tools()
    duration = get_duration(main_mp4)

    tmpdir = tempfile.mkdtemp()
    wav_main = os.path.join(tmpdir, "main.wav")
    wav_music = os.path.join(tmpdir, "music.wav")
    wav_mix = os.path.join(tmpdir, "mix.wav")
    try:
        to_wav(main_mp4, wav_main)
        to_wav(music_src, wav_music)

        sr1, data_main = read_wav_float(wav_main)
        sr2, data_music = read_wav_float(wav_music)
        assert sr1 == SR and sr2 == SR

        # 本編を2秒区切りでRMS測定
        main_dbs = rms_db_segments(data_main, SR, SEG)
        silence_idx = [i for i, d in enumerate(main_dbs) if d < SILENCE_THR]

        # 音楽を本編長さまでループ
        target_len = data_main.shape[0]
        cf_len = int(SR * CF)
        music_loop = loop_music_with_xfade(data_music, target_len, cf_len)

        # 音楽の区間RMS中央値からゲインを決定
        music_dbs = rms_db_segments(music_loop, SR, SEG)
        if silence_idx:
            vals = [music_dbs[i] for i in silence_idx if music_dbs[i] > -90]
        else:
            vals = [d for d in music_dbs if d > -90]
        median_music = float(np.median(vals)) if vals else -38.0
        gain_db = target_db - median_music
        gain_lin = 10.0 ** (gain_db / 20.0)

        # ゲイン適用 + 最後3秒フェードアウト
        music_gained = music_loop * gain_lin
        fade_len = min(cf_len, target_len)
        if fade_len > 0:
            fade = np.linspace(1.0, 0.0, fade_len)[:, None]
            music_gained[-fade_len:] *= fade

        mixed = data_main[:target_len] + music_gained

        # ピークチェック -1dBFS
        peak_lin = float(np.max(np.abs(mixed))) if mixed.size else 0.0
        peak_db = 20*np.log10(peak_lin) if peak_lin > 0 else -100.0
        limit_lin = 10.0 ** (-1.0/20.0)
        attenuated = False
        if peak_lin > limit_lin:
            scale = limit_lin / peak_lin
            mixed *= scale
            peak_lin = limit_lin
            peak_db = -1.0
            attenuated = True

        # 合成後のRMS再測定（報告用）
        mixed_dbs = rms_db_segments(mixed, SR, SEG)

        write_wav_float(wav_mix, mixed, SR)

        # 映像コピー + AAC 192k
        run(["ffmpeg", "-y", "-i", main_mp4, "-i", wav_mix,
             "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
             "-map", "0:v:0", "-map", "1:a:0", "-shortest", out_mp4])

        out_dur = get_duration(out_mp4)
        out_size = os.path.getsize(out_mp4)

        # 報告
        print(f"=== mix_music 報告 ===")
        print(f"目標レベル: {target_db} dB / 計算ゲイン: {gain_db:.2f} dB (音楽中央値 {median_music:.2f} dB)")
        print(f"本編長さ: {duration:.2f}s / 区間数: {len(main_dbs)} / 無音区間: {len(silence_idx)}")
        print(f"-- 無音区間ごとの合成後RMS --")
        if silence_idx:
            for idx in silence_idx:
                s = idx*SEG
                print(f"  [{s:6.1f}-{(s+SEG):6.1f}s] {mixed_dbs[idx]:.2f} dB")
        else:
            print("  (無音区間なし)")
        print(f"-- セリフ区間 上位5区間 --")
        order = np.argsort(main_dbs)[::-1][:5]
        for i in order:
            s = i*SEG
            print(f"  [{s:6.1f}-{(s+SEG):6.1f}s] 本編 {main_dbs[i]:.2f} dB -> 合成後 {mixed_dbs[i]:.2f} dB")
        print(f"-- ピーク --")
        print(f"  合成後ピーク: {peak_db:.2f} dBFS ({'制限で下げました' if attenuated else 'OK'})")
        print(f"-- 出力 --")
        print(f"  長さ: {out_dur:.2f}s / 大きさ: {out_size} bytes ({out_size/1024/1024:.2f} MB)")
        print(f"  ファイル: {out_mp4}")

    finally:
        # 一時ファイル削除
        for p in (wav_main, wav_music, wav_mix):
            try: os.remove(p)
            except: pass
        try: os.rmdir(tmpdir)
        except: pass

if __name__ == "__main__":
    main()
