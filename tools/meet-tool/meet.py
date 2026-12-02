#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""meet.py — ミート映像係（Google Meet 用の映像・画像素材を整える係）

Google Meet（グーグルミート）で使う映像・画像の素材を、Meet に合う
大きさと形に整える道具です。背景画像、名札（名前と肩書きの表示）、
開始画面（タイトル画面）、画面共有用の資料画像、待機用の短い動画
などを用意します。AI が作った画像など、そのままでは大きさが
合わない物も、Meet 用に整える所が仕事です。

【正直な線引き】
- Google Meet の中で直接動く拡張機能ではありません。
  Meet で使う素材を、事前に整える道具です。
- Google の公式の製品ではありません。Meet の画面や仕様は
  変わる事があります。
- リアルタイムの映像加工（顔の補正や背景の自動切り抜き）は
  しません。それは Meet 自身の機能を使ってください。
- 画像処理に Pillow、動画の処理に ffmpeg が必要です。
  無い環境では、その機能は動きません。
- 人物の写真を加工する場合は、本人の許しがある物だけを
  使ってください。

【使うフォント】
日本語の文字入れには、システムの日本語フォントを使います。
この環境では「Noto Sans CJK JP」
（/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc と
NotoSansCJK-Bold.ttc の JP 面）を使います。
日本語フォントが見当たらない場合、文字入れの命令（card／title）は
正直に知らせて止まります。

【個人データの扱い】
名札や開始画面の文字に、メールアドレスや電話番号らしい文字列が
入っていたら、警告して止めます。表示用の名前や肩書きそのものは、
本人が選ぶ物として扱います。

使い方：
  python3 meet.py bg <画像ファイル> [--out 出力先]
  python3 meet.py card <名前> <肩書き> [--out 出力先]
  python3 meet.py title <タイトル> [サブタイトル] [--out 出力先]
  python3 meet.py check <画像ファイル>
  python3 meet.py still <動画ファイル> <秒> [--out 出力先]
  python3 meet.py loop <画像ファイル> <秒数> [--out 出力先]
  python3 meet.py set <フォルダ> [--out 出力先]

出力先の指定が無ければ、このスクリプトと同じ場所の output/ です。
元の画像ファイルは、どの命令でも上書きしません。
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date

# アンドロイド対応：標準出力の文字コードが UTF-8 でない環境でも、
# 日本語の表示で落ちないようにする（UTF-8 の環境では何もしない）。
for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE = os.path.dirname(os.path.abspath(__file__))
W, H = 1920, 1080

try:
    from PIL import Image, ImageDraw, ImageFont
    HAS_PIL = True
except Exception:
    HAS_PIL = False

# 日本語フォントの候補（太字, 通常）。TTC の場合は JP 面の番号も持つ。
FONT_CANDIDATES = [
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 0, True),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 0, False),
    ("/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc", 0, True),
    ("/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc", 0, False),
]

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"0\d{1,4}-\d{1,4}-\d{4}|0\d{9,10}|\+\d{1,3}[-\s]\d{6,}")


def die(msg):
    print("止めました：" + msg, file=sys.stderr)
    sys.exit(1)


def need_pil():
    if not HAS_PIL:
        die("画像処理の部品（Pillow）が入っていません。この機能は動かせません。")


def find_font(bold=False):
    """日本語フォントを探す。見つからなければ None。"""
    for path, index, is_bold in FONT_CANDIDATES:
        if is_bold != bold:
            continue
        if os.path.exists(path):
            return (path, index)
    # fc-match で探す予備の手
    try:
        name = "Noto Sans CJK JP:style=Bold" if bold else "Noto Sans CJK JP"
        out = subprocess.run(["fc-match", "-f", "%{file}", name],
                             capture_output=True, text=True, timeout=10)
        p = (out.stdout or "").strip()
        if p and os.path.exists(p):
            return (p, 0)
    except Exception:
        pass
    return None


def load_font(size, bold=False):
    found = find_font(bold=bold)
    if not found:
        die("日本語フォントが見当たりません。文字入れは出来ません。"
            "（フォントのある環境で動かしてください）")
    path, index = found
    try:
        return ImageFont.truetype(path, size, index=index)
    except Exception:
        return ImageFont.truetype(path, size)


def font_label():
    f = find_font(bold=True) or find_font(bold=False)
    if not f:
        return "（日本語フォントなし）"
    return os.path.basename(f[0]) + "（Noto Sans CJK JP）"


def guard_text(text, what):
    """メールアドレス・電話番号らしい文字列が入っていたら止める。"""
    if EMAIL_RE.search(text) or PHONE_RE.search(text):
        die("「%s」にメールアドレスや電話番号らしい文字列が入っています。"
            "画面に映す文字には入れないでください。" % what)


def ensure_out(out):
    path = out if out else os.path.join(BASE, "output")
    os.makedirs(path, exist_ok=True)
    return path


def sanitize(name, limit=40):
    s = re.sub(r'[\\/:*?"<>|\s]+', "-", name).strip("-")
    return s[:limit] if s else "material"


def center_crop_resize(img, w=W, h=H):
    """16:9 を基準に中央切り抜きして、指定の大きさにリサイズする。"""
    img = img.convert("RGB")
    target = w / h
    sw, sh = img.size
    cur = sw / sh
    if cur > target:
        nw = int(sh * target)
        x = (sw - nw) // 2
        img = img.crop((x, 0, x + nw, sh))
    elif cur < target:
        nh = int(sw / target)
        y = (sh - nh) // 2
        img = img.crop((0, y, sw, y + nh))
    return img.resize((w, h), Image.LANCZOS)


def gradient(w, h, top, bottom):
    """縦のグラデーション画像を作る。"""
    base = Image.new("RGB", (1, h))
    for y in range(h):
        t = y / max(h - 1, 1)
        base.putpixel((0, y), tuple(int(top[i] + (bottom[i] - top[i]) * t)
                                    for i in range(3)))
    return base.resize((w, h))


def fit_font(draw, text, start_size, max_width, bold=True, min_size=28):
    """幅に収まるまで文字を小さくする。"""
    size = start_size
    while size > min_size:
        f = load_font(size, bold=bold)
        if draw.textlength(text, font=f) <= max_width:
            return f
        size -= 6
    return load_font(min_size, bold=bold)


def open_image(path):
    if not os.path.exists(path):
        die("ファイルが見当たりません：%s" % path)
    try:
        img = Image.open(path)
        img.load()
        return img
    except Exception as e:
        die("画像として開けませんでした：%s（%s）" % (path, e))


# ---------------- bg ----------------

def cmd_bg(args):
    need_pil()
    img = open_image(args.image)
    ow, oh = img.size
    out = ensure_out(args.out)
    stem = os.path.splitext(os.path.basename(args.image))[0]
    dst = os.path.join(out, sanitize(stem) + "-bg.jpg")
    result = center_crop_resize(img)
    result.save(dst, "JPEG", quality=90)
    print("背景画像を作りました：%s" % dst)
    print("  元の大きさ：%d×%d → 1920×1080（中央切り抜き＋リサイズ）" % (ow, oh))
    if ow < W or oh < H:
        print("  ※ 元の画像が 1920×1080 より小さいため、拡大しています。"
              "少し粗くなる事があります。")
    print("  容量：%s" % human_size(os.path.getsize(dst)))


# ---------------- card ----------------

def cmd_card(args):
    need_pil()
    guard_text(args.name, "名前")
    guard_text(args.title, "肩書き")
    img = gradient(W, H, (24, 48, 84), (46, 100, 150))
    draw = ImageDraw.Draw(img, "RGBA")
    # 薄い斜めの模様
    for x in range(-H, W, 90):
        draw.line([(x, H), (x + H, 0)], fill=(255, 255, 255, 14), width=10)
    # 下部の帯
    band_h = 320
    draw.rectangle([0, H - band_h, W, H], fill=(255, 255, 255))
    draw.rectangle([0, H - band_h, W, H - band_h + 10], fill=(240, 170, 60))
    name_f = fit_font(draw, args.name, 120, W - 240, bold=True)
    title_f = load_font(64, bold=False)
    nw = draw.textlength(args.name, font=name_f)
    draw.text(((W - nw) / 2, H - band_h + 48), args.name,
              font=name_f, fill=(24, 48, 84))
    tw = draw.textlength(args.title, font=title_f)
    draw.text(((W - tw) / 2, H - band_h + 208), args.title,
              font=title_f, fill=(90, 100, 115))
    out = ensure_out(args.out)
    dst = os.path.join(out, "名札-%s.png" % sanitize(args.name))
    img.save(dst, "PNG")
    print("名札を作りました：%s" % dst)
    print("  名前：%s／肩書き：%s（1920×1080、フォント：%s）"
          % (args.name, args.title, font_label()))


# ---------------- title ----------------

def cmd_title(args):
    need_pil()
    guard_text(args.title, "タイトル")
    sub = args.subtitle or ""
    if sub:
        guard_text(sub, "サブタイトル")
    img = gradient(W, H, (32, 40, 72), (88, 60, 130))
    draw = ImageDraw.Draw(img, "RGBA")
    for x in range(-H, W, 120):
        draw.line([(x, H), (x + H, 0)], fill=(255, 255, 255, 10), width=8)
    title_f = fit_font(draw, args.title, 150, W - 200, bold=True)
    tw = draw.textlength(args.title, font=title_f)
    ty = H // 2 - 130 if sub else H // 2 - 80
    draw.text(((W - tw) / 2, ty), args.title, font=title_f,
              fill=(255, 255, 255))
    # 飾りの線
    lw = min(max(tw * 0.5, 200), 700)
    draw.rectangle([(W - lw) / 2, ty + 205, (W + lw) / 2, ty + 211],
                   fill=(240, 190, 80))
    if sub:
        sub_f = fit_font(draw, sub, 64, W - 240, bold=False)
        sw = draw.textlength(sub, font=sub_f)
        draw.text(((W - sw) / 2, ty + 245), sub, font=sub_f,
                  fill=(220, 222, 235))
    out = ensure_out(args.out)
    dst = os.path.join(out, "開始画面-%s.png" % sanitize(args.title))
    img.save(dst, "PNG")
    print("開始画面を作りました：%s" % dst)
    print("  タイトル：%s%s（1920×1080、フォント：%s）"
          % (args.title, ("／サブタイトル：" + sub) if sub else "",
             font_label()))


# ---------------- check ----------------

def human_size(n):
    if n >= 1024 * 1024:
        return "%.1f MB" % (n / (1024 * 1024))
    if n >= 1024:
        return "%.1f KB" % (n / 1024)
    return "%d B" % n


def judge(w, h):
    """Meet 向きの判定。（見出し, 説明）"""
    ratio = w / h if h else 0
    is169 = abs(ratio - 16 / 9) < 0.05
    if w < 640 or h < 360:
        return ("不向き",
                "小さすぎます。画面では粗く見えます。大きな画像を用意してください。")
    if is169 and w >= 1920:
        return ("背景向き",
                "16:9 で大きさも十分です。背景にも画面共有にも使えます。")
    if is169 and w >= 1280:
        return ("画面共有向き",
                "16:9 ですが、背景に使うと少し粗くなります。")
    if w >= 1280 and h >= 720:
        return ("画面共有向き",
                "縦横比が 16:9 ではないため、背景に使う時は bg で整えてください。")
    return ("不向き", "大きさが足りません。1280×720 以上が目安です。")


def cmd_check(args):
    need_pil()
    img = open_image(args.image)
    w, h = img.size
    fmt = img.format or "不明"
    size = os.path.getsize(args.image)
    ratio = w / h if h else 0
    head, note = judge(w, h)
    print("点検：%s" % args.image)
    print("  大きさ：%d×%d" % (w, h))
    print("  縦横比：%.2f（16:9 は 1.78）" % ratio)
    print("  形式：%s／モード：%s" % (fmt, img.mode))
    print("  容量：%s" % human_size(size))
    print("  判定：%s" % head)
    print("  %s" % note)
    if size > 10 * 1024 * 1024:
        print("  ※ 容量が大きめです。共有の時に時間がかかる事があります。")


# ---------------- still / loop ----------------

def need_ffmpeg():
    if not shutil.which("ffmpeg"):
        die("動画処理の道具（ffmpeg）が入っていません。この機能は動かせません。")


def cmd_still(args):
    need_ffmpeg()
    if not os.path.exists(args.video):
        die("ファイルが見当たりません：%s" % args.video)
    try:
        sec = float(args.seconds)
    except ValueError:
        die("秒は数字で指定してください：%s" % args.seconds)
    out = ensure_out(args.out)
    stem = os.path.splitext(os.path.basename(args.video))[0]
    sec_label = ("%g" % sec).replace(".", "_")
    dst = os.path.join(out, "%s-still-%ss.png" % (sanitize(stem), sec_label))
    r = subprocess.run(
        ["ffmpeg", "-y", "-ss", str(sec), "-i", args.video,
         "-frames:v", "1", "-q:v", "2", dst],
        capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(dst):
        die("静止画を取り出せませんでした。動画の長さより後の秒を"
            "指定していないか、確かめてください。")
    print("静止画を取り出しました：%s（%s 秒の場面）" % (dst, "%g" % sec))


def cmd_loop(args):
    need_pil()
    need_ffmpeg()
    try:
        sec = float(args.seconds)
    except ValueError:
        die("秒数は数字で指定してください：%s" % args.seconds)
    if sec <= 0 or sec > 3600:
        die("秒数は 0 より大きく 3600 以下で指定してください。")
    img = open_image(args.image)
    out = ensure_out(args.out)
    stem = os.path.splitext(os.path.basename(args.image))[0]
    sec_label = ("%g" % sec).replace(".", "_")
    dst = os.path.join(out, "%s-loop-%ss.mp4" % (sanitize(stem), sec_label))
    tmp = os.path.join(out, ".loop-tmp-%s.png" % sanitize(stem))
    center_crop_resize(img).save(tmp, "PNG")
    try:
        r = subprocess.run(
            ["ffmpeg", "-y", "-loop", "1", "-i", tmp,
             "-t", str(sec), "-r", "30", "-pix_fmt", "yuv420p",
             "-c:v", "libx264", dst],
            capture_output=True, text=True)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    if r.returncode != 0 or not os.path.exists(dst):
        die("動画を作れませんでした。")
    print("短い動画を作りました：%s（%s 秒、1920×1080）" % (dst, "%g" % sec))



# ---------------- set ----------------

IMG_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}


def natural_key(name):
    return [int(t) if t.isdigit() else t.lower()
            for t in re.split(r"(\d+)", name)]


def cmd_set(args):
    need_pil()
    folder = args.folder
    if not os.path.isdir(folder):
        die("フォルダが見当たりません：%s" % folder)
    names = [n for n in os.listdir(folder)
             if os.path.splitext(n)[1].lower() in IMG_EXTS
             and os.path.isfile(os.path.join(folder, n))]
    names.sort(key=natural_key)
    if not names:
        die("フォルダに画像がありません：%s" % folder)
    items = []
    sizes = {}
    for i, name in enumerate(names, 1):
        p = os.path.join(folder, name)
        try:
            with Image.open(p) as im:
                w, h = im.size
                fmt = im.format or "不明"
        except Exception:
            w, h, fmt = 0, 0, "読めません"
        sizes.setdefault((w, h), 0)
        sizes[(w, h)] += 1
        items.append({"no": i, "file": name, "width": w, "height": h,
                      "format": fmt, "bytes": os.path.getsize(p),
                      "flag": ""})
    standard = max(sizes.items(), key=lambda kv: kv[1])[0]
    for it in items:
        if (it["width"], it["height"]) != standard or it["width"] < 720:
            it["flag"] = "要確認（大きさが他と違います）"
    out = ensure_out(args.out)
    data = {"folder": os.path.abspath(folder), "created": date.today().isoformat(),
            "standard_size": "%d×%d" % standard, "count": len(items),
            "items": items}
    jpath = os.path.join(out, "materials.json")
    with open(jpath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    lines = ["画面共有の資料一覧（%s）" % data["created"],
             "フォルダ：%s" % data["folder"],
             "揃いの大きさ：%s（%d件）" % (data["standard_size"], len(items)), ""]
    for it in items:
        lines.append("%02d. %s（%d×%d、%s、%s）%s"
                     % (it["no"], it["file"], it["width"], it["height"],
                        it["format"], human_size(it["bytes"]),
                        (" ⚠ " + it["flag"]) if it["flag"] else ""))
    tpath = os.path.join(out, "materials.txt")
    with open(tpath, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    print("一覧を書きました：%s／%s" % (jpath, tpath))
    flagged = [it for it in items if it["flag"]]
    if flagged:
        print("※ 要確認が %d 件あります（大きさが揃っていません）。" % len(flagged))


def main():
    ap = argparse.ArgumentParser(description="ミート映像係 — Google Meet 用の映像・画像素材を整える係")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("bg", help="背景用に 1920×1080 の JPG に整える")
    p.add_argument("image")
    p.add_argument("--out", default=None)
    p.set_defaults(fn=cmd_bg)

    p = sub.add_parser("card", help="名札画像を作る")
    p.add_argument("name")
    p.add_argument("title")
    p.add_argument("--out", default=None)
    p.set_defaults(fn=cmd_card)

    p = sub.add_parser("title", help="開始画面の画像を作る")
    p.add_argument("title")
    p.add_argument("subtitle", nargs="?", default=None)
    p.add_argument("--out", default=None)
    p.set_defaults(fn=cmd_title)

    p = sub.add_parser("check", help="Meet で使えるか点検する")
    p.add_argument("image")
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser("still", help="動画の指定秒の場面を静止画で取り出す")
    p.add_argument("video")
    p.add_argument("seconds")
    p.add_argument("--out", default=None)
    p.set_defaults(fn=cmd_still)

    p = sub.add_parser("loop", help="静止画から短い動画を作る")
    p.add_argument("image")
    p.add_argument("seconds")
    p.add_argument("--out", default=None)
    p.set_defaults(fn=cmd_loop)

    p = sub.add_parser("set", help="フォルダ内の画像の一覧を作る")
    p.add_argument("folder")
    p.add_argument("--out", default=None)
    p.set_defaults(fn=cmd_set)

    args = ap.parse_args()
    if not getattr(args, "fn", None):
        ap.print_help()
        sys.exit(1)
    args.fn(args)


if __name__ == "__main__":
    main()
