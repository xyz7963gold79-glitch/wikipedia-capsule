#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""avatar.py — アバター係（AIアバターが画面に映るための素材係）

AIキャラクター自身が「画面に出る」場面のための素材一式を作る道具です。
会議（Google Meet など）や動画、チャットで、AIのアバター画像から、
アバター画面・アバター動画・プロフィール用画像・複数人の並び画面を
作ります。ミート映像係（会議の素材係）とは独立した道具です。

【正直な線引き】
- アバターは静止画が基本です。口が動いたり、声に合わせて動いたりは
  しません（実況の動きはありません）。
- 会議サービス（Google Meet 等）の参加者映像を、直接差し替える公式の
  仕組みではありません。画面共有・プロフィール写真・映像素材として
  使う形です。
- 画像処理に Pillow、動画の作成に ffmpeg が必要です。無い環境では
  その機能は動きません。
- 実在の人物の写真を使う場合は、本人の許しがある物だけを使って
  ください。本来の対象は、AIキャラクターの画像です。

【文字入れのフォント】
日本語の文字入れには「Noto Sans CJK JP」
（/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc と
NotoSansCJK-Bold.ttc の JP 面）を使います。無い環境では、見つかる
日本語フォントに切り替えます（切り替え先も含め、状態表示で分かります）。

【個人データの扱い】
名前や肩書きは、画面に表示するための物だけを扱います。
メールアドレスや電話番号らしい文字列が入っていたら、警告して止めます。

使い方：
  python3 avatar.py screen <アバター画像> <名前> [肩書き] [--color #RRGGBB] [--out 出力先]
  python3 avatar.py video  <アバター画像> <名前> [肩書き] [--color #RRGGBB] [--out 出力先]
  python3 avatar.py profile <アバター画像> [--out 出力先]
  python3 avatar.py group <画像1> <名前1> <画像2> <名前2> [...] [--out 出力先]
  python3 avatar.py set <アバター画像> <名前> [肩書き] [--color #RRGGBB] [--out 出力先]

出力先の指定が無ければ、このスクリプトと同じ場所の output/ です。
元の画像は読み取りだけで、書き換えません。
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFont, ImageOps

# アンドロイド対応：標準出力の文字コードが UTF-8 でない環境でも、
# 日本語の表示で落ちないようにする（UTF-8 の環境では何もしない）。
for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_OUT = os.path.join(BASE, "output")
W, H = 1920, 1080
PROFILE_SIZE = 1080
VIDEO_SECONDS = 10

# ---------------------------------------------------------------- フォント
FONT_CANDIDATES = [
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 0, True),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 0, False),
    ("/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc", 0, True),
    ("/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc", 0, False),
]


def find_font(bold=False):
    """使える日本語フォントを探す。見つからなければ None。"""
    for path, index, is_bold in FONT_CANDIDATES:
        if is_bold == bold and os.path.exists(path):
            return (path, index)
    # 候補に無ければ、fc-list から日本語フォントを探す
    try:
        out = subprocess.run(
            ["fc-list", ":lang=ja", "file"],
            capture_output=True, text=True, timeout=10,
        )
        for line in out.stdout.splitlines():
            path = line.split(":")[0].strip()
            if path and os.path.exists(path):
                return (path, 0)
    except Exception:
        pass
    return None


def load_font(size, bold=False):
    found = find_font(bold=bold)
    if found is None:
        raise RuntimeError(
            "日本語フォントが見つかりません。文字入れができません。"
        )
    path, index = found
    return ImageFont.truetype(path, size, index=index)


def font_label():
    f = find_font(bold=True) or find_font(bold=False)
    if f is None:
        return "（日本語フォントが見つかりません）"
    return os.path.basename(f[0]) + "（Noto Sans CJK JP）"


def fit_font(draw, text, start_size, max_width, bold=True, min_size=24):
    """max_width に収まるまで文字を小さくする。"""
    size = start_size
    while size > min_size:
        f = load_font(size, bold=bold)
        if draw.textlength(text, font=f) <= max_width:
            return f
        size -= 4
    return load_font(min_size, bold=bold)


# ------------------------------------------------------- 個人データの番人
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_CANDIDATE_RE = re.compile(r"\+?\d[\d\s-]{8,}\d")


def looks_like_phone(text):
    for candidate in PHONE_CANDIDATE_RE.findall(text or ""):
        digits = re.sub(r"\D", "", candidate)
        if len(digits) >= 10:
            return True
    return False


def die(message):
    print("エラー：" + message)
    sys.exit(1)


def check_text(label, text):
    if text and (EMAIL_RE.search(text) or looks_like_phone(text)):
        die(
            "「%s」にメールアドレスや電話番号らしい文字列が入っています。"
            "画面に表示する名前や肩書きだけを入れてください。" % label
        )


# ------------------------------------------------------------------- 色
# AIS応対キャラクターの担当色（デザイン設定より）。背景は淡く敷きます。
CHAR_COLORS = {
    "エリカ": (255, 127, 107),   # コーラルピンク
    "まねき": (240, 200, 90),    # クリームイエロー
    "ひろめ": (255, 150, 60),    # オレンジ
    "つたえ": (90, 200, 160),    # ミントグリーン
    "こよみ": (60, 90, 160),     # ネイビーブルー
    "まもり": (160, 140, 210),   # ラベンダー
    "しらべ": (90, 170, 230),    # スカイブルー
}
DEFAULT_COLOR = (90, 110, 140)


def parse_color(text):
    if not text:
        return None
    t = text.lstrip("#")
    if not re.fullmatch(r"[0-9A-Fa-f]{6}", t or ""):
        die("色の指定は #RRGGBB の形で書いてください（例：#FF7F6B）。")
    return tuple(int(t[i:i + 2], 16) for i in (0, 2, 4))


def base_color_for(name, override=None):
    if override is not None:
        return override
    return CHAR_COLORS.get(name, DEFAULT_COLOR)


def pale_of(base):
    """担当色を白で薄めた、背景用の淡い色。"""
    return tuple(int(c + (255 - c) * 0.86) for c in base)


def dark_of(base):
    """名前の帯用の、少し落とした色。"""
    return tuple(int(c * 0.68) for c in base)


# ------------------------------------------------------------------ 画像
def load_image(path):
    if not os.path.exists(path):
        die("画像が見つかりません：%s" % path)
    try:
        img = Image.open(path)
        img = ImageOps.exif_transpose(img)
        return img.convert("RGB")
    except Exception as e:
        die("画像が開けません：%s（%s）" % (path, e))


def circle_disc(img, size):
    """画像の中央を正方形に切り、円形の盤にして返す（RGBA）。"""
    side = min(img.size)
    left = (img.width - side) // 2
    top = (img.height - side) // 2
    sq = img.crop((left, top, left + side, top + side))
    sq = sq.resize((size, size), Image.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(mask)
    d.ellipse((0, 0, size, size), fill=255)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(sq, (0, 0), mask)
    return out


def draw_name_band(canvas, name, title, base):
    """画面の下部に、名前（と肩書き）の帯を描く。"""
    draw = ImageDraw.Draw(canvas)
    band_top = H - 196
    draw.rectangle((0, band_top, W, H), fill=dark_of(base))
    if title:
        name_font = fit_font(draw, name, 88, W - 160, bold=True)
        tw = draw.textlength(name, font=name_font)
        draw.text(((W - tw) / 2, band_top + 18), name, font=name_font,
                  fill=(255, 255, 255))
        title_font = fit_font(draw, title, 44, W - 160, bold=False)
        tw2 = draw.textlength(title, font=title_font)
        draw.text(((W - tw2) / 2, band_top + 122), title, font=title_font,
                  fill=(255, 255, 255))
    else:
        name_font = fit_font(draw, name, 100, W - 160, bold=True)
        tw = draw.textlength(name, font=name_font)
        draw.text(((W - tw) / 2, band_top + 42), name, font=name_font,
                  fill=(255, 255, 255))
    return canvas


def make_screen(img, name, title, base):
    """アバター画面（1920×1080）を作る。"""
    canvas = Image.new("RGB", (W, H), pale_of(base))
    draw = ImageDraw.Draw(canvas)
    disc_size = 680
    x = (W - disc_size) // 2
    y = 56
    # 担当色の輪
    draw.ellipse((x - 14, y - 14, x + disc_size + 14, y + disc_size + 14),
                 outline=base, width=12)
    disc = circle_disc(img, disc_size)
    canvas.paste(disc, (x, y), disc)
    draw_name_band(canvas, name, title, base)
    return canvas


def make_profile(img):
    """プロフィール用画像（正方形1080×1080、顔が中心）。"""
    w, h = img.size
    side = int(min(w, h) * 0.74)
    cx = w // 2
    cy = int(h * 0.40)
    left = max(0, min(cx - side // 2, w - side))
    top = max(0, min(cy - side // 2, h - side))
    crop = img.crop((left, top, left + side, top + side))
    return crop.resize((PROFILE_SIZE, PROFILE_SIZE), Image.LANCZOS)


def make_group(members):
    """複数アバターの並び画面（1920×1080、2〜4人）。

    members は (画像, 名前, 担当色) の並び。
    """
    n = len(members)
    canvas = Image.new("RGB", (W, H), (245, 246, 248))
    draw = ImageDraw.Draw(canvas)
    col_w = W // n
    disc_size = min(col_w - 90, 620)
    y = 110
    for i, (img, name, base) in enumerate(members):
        cx = col_w * i + col_w // 2
        x = cx - disc_size // 2
        draw.ellipse((x - 12, y - 12, x + disc_size + 12, y + disc_size + 12),
                     outline=base, width=10)
        disc = circle_disc(img, disc_size)
        canvas.paste(disc, (x, y), disc)
        # 名前の帯（その人の担当色）
        band_top, band_bottom = 806, 926
        draw.rectangle((col_w * i + 28, band_top, col_w * (i + 1) - 28,
                        band_bottom), fill=dark_of(base))
        name_font = fit_font(draw, name, 64, col_w - 110, bold=True)
        tw = draw.textlength(name, font=name_font)
        draw.text((cx - tw / 2, band_top + 24), name, font=name_font,
                  fill=(255, 255, 255))
    return canvas


# ------------------------------------------------------------------ 出力
def safe_name(name):
    return re.sub(r'[\\/:*?"<>|]', "", name).strip() or "avatar"


def ensure_out(outdir):
    os.makedirs(outdir, exist_ok=True)
    return outdir


def save_image(img, path):
    img.save(path)
    print("作りました：%s（%d×%d）" % (path, img.width, img.height))
    return path


def make_video_from_image(png_path, mp4_path):
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        die("ffmpeg が見つかりません。動画は作れませんでした"
            "（画像の方は出来ています）。")
    cmd = [
        ffmpeg, "-y", "-loop", "1", "-framerate", "30", "-i", png_path,
        "-c:v", "libx264", "-t", str(VIDEO_SECONDS),
        "-pix_fmt", "yuv420p", "-vf", "scale=%d:%d" % (W, H),
        "-r", "30", mp4_path,
    ]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        die("ffmpeg で動画が作れませんでした：%s" % (r.stderr or "")[-400:])
    print("作りました：%s（%d×%d、%d秒）" % (mp4_path, W, H, VIDEO_SECONDS))
    return mp4_path


# ------------------------------------------------------------------ 命令
def cmd_screen(args):
    check_text("名前", args.name)
    check_text("肩書き", args.title or "")
    img = load_image(args.image)
    base = base_color_for(args.name, parse_color(args.color))
    canvas = make_screen(img, args.name, args.title or "", base)
    outdir = ensure_out(args.out or DEFAULT_OUT)
    path = os.path.join(outdir, "%s-screen.png" % safe_name(args.name))
    save_image(canvas, path)


def cmd_video(args):
    check_text("名前", args.name)
    check_text("肩書き", args.title or "")
    img = load_image(args.image)
    base = base_color_for(args.name, parse_color(args.color))
    canvas = make_screen(img, args.name, args.title or "", base)
    outdir = ensure_out(args.out or DEFAULT_OUT)
    mp4 = os.path.join(outdir, "%s-video.mp4" % safe_name(args.name))
    fd, tmp_png = tempfile.mkstemp(suffix=".png", dir=outdir)
    os.close(fd)
    try:
        canvas.save(tmp_png)
        make_video_from_image(tmp_png, mp4)
    finally:
        if os.path.exists(tmp_png):
            os.remove(tmp_png)


def cmd_profile(args):
    img = load_image(args.image)
    prof = make_profile(img)
    outdir = ensure_out(args.out or DEFAULT_OUT)
    stem = os.path.splitext(os.path.basename(args.image))[0]
    path = os.path.join(outdir, "%s-profile.png" % safe_name(stem))
    save_image(prof, path)


def cmd_group(args):
    items = args.items
    if len(items) % 2 != 0 or not (4 <= len(items) <= 8):
        die("group は「画像 名前」の組を2〜4組、並べて書いてください。")
    members = []
    for i in range(0, len(items), 2):
        path, name = items[i], items[i + 1]
        check_text("名前", name)
        img = load_image(path)
        members.append((img, name, base_color_for(name)))
    canvas = make_group(members)
    outdir = ensure_out(args.out or DEFAULT_OUT)
    joined = "-".join(safe_name(name) for _, name, _ in members)
    path = os.path.join(outdir, "group-%s.png" % joined)
    save_image(canvas, path)


def cmd_set(args):
    cmd_screen(args)
    cmd_video(args)
    # profile は画像ファイル名から名前を取るので、引数を組み替えて使う
    pargs = argparse.Namespace(image=args.image, out=args.out)
    cmd_profile(pargs)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="avatar.py",
        description="アバター係 — AIアバターが画面に映るための素材一式を作る",
    )
    sub = parser.add_subparsers(dest="cmd")

    def add_common(p, need_name=True):
        p.add_argument("image", help="アバター画像のファイル")
        if need_name:
            p.add_argument("name", help="表示する名前")
            p.add_argument("title", nargs="?", default="",
                           help="肩書き（任意）")
            p.add_argument("--color", default=None,
                           help="担当色を #RRGGBB で指定（任意）")
        p.add_argument("--out", default=None, help="出力先フォルダ（任意）")

    p = sub.add_parser("screen", help="アバター画面（1920×1080）を作る")
    add_common(p)
    p.set_defaults(func=cmd_screen)

    p = sub.add_parser("video", help="アバター動画（MP4、10秒）を作る")
    add_common(p)
    p.set_defaults(func=cmd_video)

    p = sub.add_parser("profile", help="プロフィール用画像（1080×1080）を作る")
    add_common(p, need_name=False)
    p.set_defaults(func=cmd_profile)

    p = sub.add_parser("group", help="複数アバターの並び画面を作る（2〜4人）")
    p.add_argument("items", nargs="+", help="画像 名前 画像 名前 …")
    p.add_argument("--out", default=None, help="出力先フォルダ（任意）")
    p.set_defaults(func=cmd_group)

    p = sub.add_parser("set", help="一式（画面・動画・プロフィール）を作る")
    add_common(p)
    p.set_defaults(func=cmd_set)

    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        print()
        print("文字入れのフォント：%s" % font_label())
        return 0
    args.func(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
