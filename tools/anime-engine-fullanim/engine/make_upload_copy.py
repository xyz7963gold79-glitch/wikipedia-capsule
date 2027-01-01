# make_upload_copy.py
import sys, os, shutil, subprocess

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

def compress(inp, out, crf):
    # 映像 libx264 CRF, maxrate 4800k, bufsize 9600k, 音声 copy
    cmd = ["ffmpeg", "-y", "-i", inp,
           "-c:v", "libx264", "-crf", str(crf),
           "-maxrate", "4800k", "-bufsize", "9600k",
           "-c:a", "copy", out]
    r = run(cmd)
    return r.returncode == 0

def size_mb(path):
    if not os.path.exists(path):
        return 0.0
    return os.path.getsize(path) / (1024*1024)

def main():
    if len(sys.argv) < 3:
        print("使い方: python3 make_upload_copy.py 本編.mp4 出力.mp4 [上限MB]")
        sys.exit(1)
    inp = sys.argv[1]
    out = sys.argv[2]
    limit_mb = 125.0 if len(sys.argv) < 4 else float(sys.argv[3])

    check_tools()

    if not os.path.exists(inp):
        print(f"入力が見つかりません: {inp}")
        sys.exit(1)

    limit_bytes = limit_mb * 1024 * 1024
    crf_list = [24, 26, 28, 30, 32]

    used_crf = None
    tries = 0
    final_size_b = 0

    for crf in crf_list:
        tries += 1
        ok = compress(inp, out, crf)
        if not ok:
            print(f"CRF {crf} での圧縮に失敗しました")
            continue
        final_size_b = os.path.getsize(out)
        used_crf = crf
        # 上限チェック
        if final_size_b <= limit_bytes:
            break
        # 超えていれば次へ
        if crf == crf_list[-1]:
            print(f"CRF {crf} でも上限 {limit_mb}MB を超えています。一番小さい結果を残します。")

    orig_mb = size_mb(inp)
    copy_mb = size_mb(out)

    orig_dur = get_duration(inp)
    copy_dur = get_duration(out)
    diff = None
    dur_ok = False
    if orig_dur is not None and copy_dur is not None:
        diff = copy_dur - orig_dur
        dur_ok = abs(diff) <= 0.5

    within = final_size_b <= limit_bytes

    print("=== アップロード用コピー報告 ===")
    print(f"試行回数: {tries} / 使ったCRF: {used_crf}")
    print(f"元の大きさ: {orig_mb:.2f} MB")
    print(f"コピーの大きさ: {copy_mb:.2f} MB / 上限: {limit_mb:.2f} MB -> {'収まった' if within else '超過'}")
    if diff is not None:
        print(f"長さ差: {diff:.3f}秒 (元 {orig_dur:.3f}s / コピー {copy_dur:.3f}s) -> {'OK ±0.5s以内' if dur_ok else 'NG'}")
    else:
        print("長さ差: 取得失敗")

if __name__ == "__main__":
    main()
