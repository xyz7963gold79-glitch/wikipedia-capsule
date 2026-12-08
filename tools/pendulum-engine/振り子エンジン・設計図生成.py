# -*- coding: utf-8 -*-
"""
振り子エンジン試作1号 設計図生成
土台: 振り子エンジン・完成設計-2026-12-09.md の主要寸法と、
      振り子エンジン・試作1号モデル (パラメトリック3Dモデル) の寸法。
組立図1枚 (A3縦) と主要6部品の部品図 (A4横) を SVG と PDF で出力する。
実行後に STL の読み戻し寸法と図面の寸法を照合し、結果をテキストに残す。
単位は全て mm。図面は設計段階の物で、実物の製作・実機確認は未実施。
"""
import math
import os

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Polygon as MplPolygon, Rectangle
import trimesh

plt.rcParams["font.family"] = "Noto Sans CJK JP"
plt.rcParams["svg.fonttype"] = "none"

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "振り子エンジン・設計図")
MODEL = os.path.join(BASE, "振り子エンジン・試作1号モデル")
os.makedirs(OUT, exist_ok=True)

INK = "#1a1a1a"
DIMC = "#444444"
PHANTOM = "#999999"
FILL = "#e8e8e8"
FILL2 = "#d4d4d4"


def polar(r, deg):
    a = math.radians(deg)
    return (r * math.cos(a), r * math.sin(a))


# ---------- 3Dモデル生成コードと同じ歯形・形状パラメータ ----------
def escape_pts():
    pts = []
    for i in range(30):
        a0 = i * 12.0
        pts += [polar(26.5, a0), polar(26.5, a0 + 4.0),
                polar(30.0, a0 + 6.5), polar(26.5, a0 + 10.5)]
    return pts


def window_pts(k):
    outer = [polar(23.5, a) for a in np.linspace(k * 90 + 14, k * 90 + 76, 10)]
    inner = [polar(9.0, a) for a in np.linspace(k * 90 + 76, k * 90 + 14, 10)]
    return outer + inner


def wormwheel_pts():
    pts = []
    pd = 9.0
    for i in range(40):
        a0 = i * pd
        pts += [polar(28.125, a0), polar(28.125, a0 + pd * 0.30),
                polar(31.5, a0 + pd * 0.45), polar(31.5, a0 + pd * 0.60),
                polar(28.125, a0 + pd * 0.75)]
    return pts


def anchor_band_pts():
    outer = [polar(33.5, a) for a in np.linspace(48, 132, 26)]
    inner = [polar(27.0, a) for a in np.linspace(132, 48, 26)]
    return outer + inner


class V:
    """モデル座標 (mm) から紙面座標 (mm) への変換"""

    def __init__(self, ox, oy, s):
        self.ox, self.oy, self.s = ox, oy, s

    def X(self, x):
        return self.ox + x * self.s

    def Y(self, y):
        return self.oy + y * self.s

    def P(self, pts):
        return [(self.X(x), self.Y(y)) for x, y in pts]

    def R(self, r):
        return r * self.s


class Sheet:
    def __init__(self, w, h, stem):
        self.W, self.H, self.stem = w, h, stem
        self.fig = plt.figure(figsize=(w / 25.4, h / 25.4))
        self.ax = self.fig.add_axes([0, 0, 1, 1])
        self.ax.set_xlim(0, w)
        self.ax.set_ylim(0, h)
        self.ax.set_aspect("equal")
        self.ax.axis("off")

    # ----- 基本描画 -----
    def line(self, xs, ys, lw=0.9, color=INK, ls="-", z=3):
        self.ax.plot(xs, ys, lw=lw, color=color, ls=ls,
                     solid_capstyle="round", zorder=z)

    def poly(self, pts, fill=None, lw=0.9, color=INK, z=2, ls="-"):
        p = MplPolygon(np.array(pts, dtype=float), closed=True,
                       fill=fill is not None,
                       facecolor=fill if fill else "none",
                       edgecolor=color, lw=lw, zorder=z, linestyle=ls)
        self.ax.add_patch(p)

    def circle(self, cx, cy, r, fill=None, lw=0.9, color=INK, ls="-", z=2):
        self.ax.add_patch(Circle((cx, cy), r, fill=fill is not None,
                                 facecolor=fill if fill else "none",
                                 edgecolor=color, lw=lw, linestyle=ls,
                                 zorder=z))

    def rect(self, x, y, w, h, fill=None, lw=0.9, color=INK, z=2, ls="-"):
        self.ax.add_patch(Rectangle((x, y), w, h, fill=fill is not None,
                                    facecolor=fill if fill else "none",
                                    edgecolor=color, lw=lw, zorder=z,
                                    linestyle=ls))

    def text(self, x, y, s, size=8, ha="center", va="center", rot=0,
             color=INK, weight="normal", z=6):
        self.ax.text(x, y, s, fontsize=size, ha=ha, va=va, rotation=rot,
                     color=color, fontweight=weight, zorder=z)

    def center_mark(self, cx, cy, r):
        e = r + 3.5
        for (x1, y1, x2, y2) in [(cx - e, cy, cx + e, cy),
                                 (cx, cy - e, cx, cy + e)]:
            self.ax.plot([x1, x2], [y1, y2], lw=0.45, color=DIMC,
                         ls=(0, (7, 2, 1.5, 2)), zorder=4)

    def centerline_h(self, x1, x2, y):
        self.ax.plot([x1, x2], [y, y], lw=0.45, color=DIMC,
                     ls=(0, (7, 2, 1.5, 2)), zorder=4)

    def centerline_v(self, x, y1, y2):
        self.ax.plot([x, x], [y1, y2], lw=0.45, color=DIMC,
                     ls=(0, (7, 2, 1.5, 2)), zorder=4)

    # ----- 寸法 -----
    def dim_h(self, x1, x2, y, label, size=8, dy=2.4):
        self.ax.annotate("", xy=(x1, y), xytext=(x2, y),
                         arrowprops=dict(arrowstyle="<->", color=DIMC,
                                         lw=0.7, shrinkA=0, shrinkB=0),
                         zorder=5)
        self.text((x1 + x2) / 2, y + dy, label, size=size, color=DIMC)

    def dim_v(self, y1, y2, x, label, size=8, dx=-2.6):
        self.ax.annotate("", xy=(x, y1), xytext=(x, y2),
                         arrowprops=dict(arrowstyle="<->", color=DIMC,
                                         lw=0.7, shrinkA=0, shrinkB=0),
                         zorder=5)
        self.text(x + dx, (y1 + y2) / 2, label, size=size, rot=90,
                  color=DIMC)

    def ext_h(self, x, y_from, y_to):
        self.line([x, x], [y_from, y_to], lw=0.45, color=DIMC, z=4)

    def ext_v(self, y, x_from, x_to):
        self.line([x_from, x_to], [y, y], lw=0.45, color=DIMC, z=4)

    def leader(self, x0, y0, x1, y1, label, ha="left", size=8):
        self.ax.annotate("", xy=(x0, y0), xytext=(x1, y1),
                         arrowprops=dict(arrowstyle="->", color=DIMC,
                                         lw=0.7, shrinkA=0, shrinkB=0),
                         zorder=5)
        self.text(x1 + (1.8 if ha == "left" else -1.8), y1, label,
                  size=size, ha=ha, color=DIMC)

    # ----- 図面の枠と表題欄 -----
    def border(self):
        self.rect(8, 8, self.W - 16, self.H - 16, lw=1.3, z=1)

    def _cell(self, x, y, w, h, label, value, vsize=8.5):
        self.rect(x, y, w, h, lw=0.6, z=5)
        self.text(x + 1.6, y + h - 2.6, label, size=5.2, ha="left",
                  color="#666666", z=6)
        self.text(x + w / 2, y + h / 2 - 0.9, value, size=vsize, z=6)

    def titleblock(self, title, no, scale, material):
        x0, y0 = self.W - 8 - 124, 8
        self.rect(x0, y0, 124, 34, fill="white", lw=1.0, z=5)
        self._cell(x0, y0 + 21, 84, 13, "図名", title, vsize=10)
        self._cell(x0 + 84, y0 + 21, 40, 13, "図番", no, vsize=9.5)
        self._cell(x0, y0 + 10.5, 38, 10.5, "縮尺", scale)
        self._cell(x0 + 38, y0 + 10.5, 26, 10.5, "単位", "mm")
        self._cell(x0 + 64, y0 + 10.5, 60, 10.5, "材料", material)
        self._cell(x0, y0, 48, 10.5, "日付", "2026-12-09")
        self._cell(x0 + 48, y0, 30, 10.5, "作成", "AIS")
        self._cell(x0 + 78, y0, 46, 10.5, "段階", "設計段階", vsize=8)

    def title_text(self, x, y, s, size=13):
        self.text(x, y, s, size=size, ha="left", weight="bold")

    def notes(self, lines, x=12, y_top=40, size=7.4, lh=4.3):
        self.text(x, y_top, "注記", size=8.5, ha="left", weight="bold")
        for i, ln in enumerate(lines):
            self.text(x, y_top - lh * (i + 1), ln, size=size, ha="left")

    def save(self):
        for ext in ("svg", "pdf"):
            self.fig.savefig(os.path.join(OUT, self.stem + "." + ext))
        plt.close(self.fig)
        print("saved:", self.stem)


PART_NOTES = [
    "1. 一般公差: 寸法 ±0.5、角度 ±0.5度。はめ合い部と中心距離は ±0.1 を目安とし、現物合わせ調整を行う事。",
    "2. 未注記の寸法は 3Dモデル (STL) データによる。",
    "3. 本図は設計段階の図面であり、実物の製作・実機確認は未実施。",
]


def sheet_escape_wheel():
    sh = Sheet(297, 210, "PE-101_部品図-ガンギ車")
    sh.border()
    sh.title_text(14, 198, "部品図 ガンギ車 (30歯)")
    v = V(88, 126, 2.0)
    # 正面図: 歯形
    sh.poly(v.P(escape_pts()), fill=FILL, lw=1.1)
    for k in range(4):
        sh.poly(v.P(window_pts(k)), fill="white", lw=0.8)
    sh.circle(v.X(0), v.Y(0), v.R(2.0), fill="white", lw=0.9)  # 軸穴 φ4
    sh.center_mark(v.X(0), v.Y(0), v.R(30))
    # 側面図: 厚さ3
    sx = 205
    sh.rect(sx, v.Y(-30), 6, v.R(60), fill=FILL, lw=1.0)
    sh.line([sx, sx + 6], [v.Y(0), v.Y(0)], lw=0.45, color=DIMC,
            ls=(0, (7, 2, 1.5, 2)))
    sh.line([sx, sx + 6], [v.Y(2), v.Y(2)], lw=0.5, color=PHANTOM,
            ls="--")
    sh.line([sx, sx + 6], [v.Y(-2), v.Y(-2)], lw=0.5, color=PHANTOM,
            ls="--")
    sh.text(sx + 3, v.Y(0) - 72, "側面図", size=8)
    sh.dim_h(sx, sx + 6, v.Y(-30) - 8, "3", size=8)
    sh.text(88, 52, "正面図", size=8)
    # 寸法
    sh.leader(v.X(21.2), v.Y(21.2), 150, 178, "歯先円 φ60")
    sh.leader(v.X(-24.9), v.Y(-7.9), 30, 66, "歯底円 φ53")
    sh.leader(v.X(1.4), v.Y(-1.4), 128, 92, "軸穴 φ4")
    sh.leader(v.X(16.6), v.Y(16.6), 168, 152,
              "肉抜き窓 4か所 (内側 R9・外側 R23.5 の扇形)")
    sh.leader(v.X(-5.2), v.Y(26.0), 40, 186, "歯数 30・歯ピッチ 12度")
    sh.notes(PART_NOTES + [
        "4. 歯形は時計のガンギ車式の尖り歯。歯先は回転方向へ傾く。",
        "5. 試作の初回は樹脂3Dプリントで形状確認し、その後に真鍮で切り出す2段構えでも可。",
    ], y_top=40)
    sh.titleblock("ガンギ車", "PE-101", "2:1", "真鍮 C2801")
    sh.save()


def sheet_anchor():
    sh = Sheet(297, 210, "PE-102_部品図-アンクル")
    sh.border()
    sh.title_text(14, 198, "部品図 アンクル (抱え7歯)")
    v = V(92, 168, 1.5)
    # ガンギ車を仮想線で表示 (車中心はアンクル軸の45下方)
    sh.circle(v.X(0), v.Y(-45), v.R(30), lw=0.6, color=PHANTOM, ls="--",
              z=1)
    sh.center_mark(v.X(0), v.Y(-45), v.R(30))
    sh.text(v.X(38), v.Y(-45), "ガンギ車 φ60 (仮想線)", size=7.5,
            ha="left", color=PHANTOM)
    # 本体: 帯 (車中心座標の帯を軸原点へ平行移動) + 茎
    band = [(x, y - 45.0) for x, y in anchor_band_pts()]
    sh.poly(v.P(band), fill=FILL, lw=1.1)
    stem = [(-3.0, -15.0), (3.0, -15.0), (3.0, 17.0), (-3.0, 17.0)]
    sh.poly(v.P(stem), fill=FILL, lw=1.1)
    sh.circle(v.X(0), v.Y(0), v.R(2.0), fill="white", lw=0.9)  # 軸穴 φ4
    sh.center_mark(v.X(0), v.Y(0), v.R(6))
    # 側面図
    sx = 215
    sh.rect(sx, 50.25, 4.5, 143.25, fill=FILL, lw=1.0)
    sh.centerline_h(sx - 3, sx + 7.5, v.Y(0))
    sh.text(sx + 2.2, 42, "側面図", size=8)
    sh.dim_h(sx, sx + 4.5, 45, "3", size=8)
    sh.text(92, 44, "正面図 (アンクル軸を原点とする)", size=8)
    # 寸法
    sh.dim_v(v.Y(-45), v.Y(0), 168, "中心距離 45")
    sh.line([v.X(0), 168], [v.Y(-45), v.Y(-45)], lw=0.4, color=DIMC, z=4)
    sh.line([v.X(0), 168], [v.Y(0), v.Y(0)], lw=0.4, color=DIMC, z=4)
    sh.leader(v.X(-33.5 * 0.707), v.Y(-45) + v.R(33.5) * 0.707, 26, 150,
              "帯 外径 φ67")
    sh.leader(v.X(13.5), v.Y(-21.6), 150, 84, "帯 内径 φ54")
    sh.leader(v.X(1.4), v.Y(1.4), 140, 188, "軸穴 φ4")
    sh.leader(v.X(0), v.Y(-45 + 30.2), 44, 120,
              "抱え 84度 (7歯分)")
    sh.dim_h(v.X(-3), v.X(3), v.Y(17) + 3, "6", size=8)
    sh.text(v.X(6), v.Y(17) + 3.5, "茎幅", size=7.5, ha="left",
            color=DIMC)
    sh.notes(PART_NOTES + [
        "4. 爪の掛かり (デプス) は現物合わせの調整が要る。設計値は完成設計 第5節による。",
        "5. 振り子との連結はクラッチ (連結棒) による。本体に振り子は含まない。",
    ], y_top=40)
    sh.titleblock("アンクル", "PE-102", "3:2", "真鍮 C2801")
    sh.save()


def sheet_worm():
    sh = Sheet(297, 210, "PE-103_部品図-ウォーム")
    sh.border()
    sh.title_text(14, 198, "部品図 ウォーム (1条)")
    v = V(48, 118, 2.0)
    px = math.pi * 1.5  # 軸ピッチ 4.712
    # 側面図: ねじ山の輪郭 (模式)
    zs = np.linspace(0, 40, 1601)
    top, bot = [], []
    for z in zs:
        ph = (z / px) % 1.0
        if ph < 0.20:
            f = 0.0
        elif ph < 0.30:
            f = (ph - 0.20) / 0.10
        elif ph < 0.70:
            f = 1.0
        elif ph < 0.80:
            f = 1.0 - (ph - 0.70) / 0.10
        else:
            f = 0.0
        r = 8.125 + (11.5 - 8.125) * f
        top.append((z, r))
        bot.append((z, -r))
    body = top + bot[::-1]
    sh.poly(v.P(body), fill=FILL, lw=1.0)
    sh.centerline_h(v.X(-4), v.X(44), v.Y(0))
    # 軸穴 φ6 (破線)
    sh.line([v.X(0), v.X(40)], [v.Y(3), v.Y(3)], lw=0.5, color=PHANTOM,
            ls="--")
    sh.line([v.X(0), v.X(40)], [v.Y(-3), v.Y(-3)], lw=0.5,
            color=PHANTOM, ls="--")
    sh.text(88, 66, "側面図 (ねじ山は模式図)", size=8)
    # 端面図
    ex, ey = 205, 118
    sh.circle(ex, ey, 23, fill=FILL, lw=1.0)
    sh.circle(ex, ey, 6, fill="white", lw=0.9)
    sh.center_mark(ex, ey, 23)
    sh.text(ex, 66, "端面図", size=8)
    # 寸法
    sh.dim_h(v.X(0), v.X(40), 76, "40 (ねじ部長さ)", size=8)
    sh.line([v.X(0), v.X(0)], [v.Y(-11.5), 80], lw=0.4, color=DIMC, z=4)
    sh.line([v.X(40), v.X(40)], [v.Y(-11.5), 80], lw=0.4, color=DIMC, z=4)
    sh.dim_v(v.Y(-11.5), v.Y(11.5), 142, "φ23 外径")
    sh.line([v.X(40), 144], [v.Y(11.5), v.Y(11.5)], lw=0.4, color=DIMC,
            z=4)
    sh.line([v.X(40), 144], [v.Y(-11.5), v.Y(-11.5)], lw=0.4, color=DIMC,
            z=4)
    sh.leader(v.X(20), v.Y(10.0), 120, 168, "ピッチ円 φ20")
    sh.leader(v.X(30), v.Y(-8.125), 132, 96, "谷径 φ16.25")
    z0 = 3 * px
    sh.dim_h(v.X(z0), v.X(z0 + px), v.Y(11.5) + 10, "軸ピッチ 4.71",
             size=7.5, dy=2.0)
    sh.leader(ex - 4.2, ey + 4.2, 168, 158, "軸穴 φ6")
    sh.notes(PART_NOTES + [
        "4. モジュール 1.5・1条・右ねじ。リード 4.71、リード角 4.29度。",
        "5. リード角が摩擦角の設計値 (5度) より小さいためセルフロックが成立する。",
        "   ただし良潤滑 (摩擦角3度級) では外れる。感度分析の結果による。",
        "6. 材料は鋼を想定する。確定は製作時に行う。",
    ], y_top=40)
    sh.titleblock("ウォーム", "PE-103", "2:1", "鋼 (想定)")
    sh.save()


def sheet_worm_wheel():
    sh = Sheet(297, 210, "PE-104_部品図-ウォームホイール")
    sh.border()
    sh.title_text(14, 198, "部品図 ウォームホイール (40歯)")
    v = V(86, 124, 2.0)
    sh.poly(v.P(wormwheel_pts()), fill=FILL, lw=1.0)
    sh.circle(v.X(0), v.Y(0), v.R(30), lw=0.45, color=DIMC,
              ls=(0, (7, 2, 1.5, 2)), z=3)  # ピッチ円
    sh.circle(v.X(0), v.Y(0), v.R(4.0), fill="white", lw=0.9)  # 軸穴 φ8
    sh.center_mark(v.X(0), v.Y(0), v.R(31.5))
    sh.text(86, 48, "正面図", size=8)
    # 側面図: 幅12
    sx = 200
    sh.rect(sx, v.Y(-31.5), 24, v.R(63), fill=FILL, lw=1.0)
    sh.line([sx + 4, sx + 4], [v.Y(-31.5), v.Y(31.5)], lw=0.5,
            color=PHANTOM, ls="--")
    sh.line([sx + 20, sx + 20], [v.Y(-31.5), v.Y(31.5)], lw=0.5,
            color=PHANTOM, ls="--")
    sh.centerline_h(sx - 4, sx + 28, v.Y(0))
    sh.text(sx + 12, 48, "側面図", size=8)
    sh.dim_h(sx, sx + 24, v.Y(-31.5) - 8, "幅 12", size=8)
    # 寸法
    sh.leader(v.X(22.3), v.Y(22.3), 152, 178, "歯先円 φ63")
    sh.leader(v.X(-21.2), v.Y(21.2), 24, 182, "ピッチ円 φ60")
    sh.leader(v.X(19.9), v.Y(-19.9), 150, 66, "歯底円 φ56.25")
    sh.leader(v.X(2.8), v.Y(2.8), 128, 140, "軸穴 φ8")
    sh.notes(PART_NOTES + [
        "4. モジュール 1.5・40歯。相手部品はウォーム (PE-103)、ギア比 40:1。",
        "5. 歯形は生成モデルの多角形近似をそのまま描いた物。実物の歯切りでは",
        "   ウォームに合わせた歯形 (はすば) とし、噛み合いは現物で確認する事。",
    ], y_top=40)
    sh.titleblock("ウォームホイール", "PE-104", "2:1", "青銅")
    sh.save()


def sheet_flywheel():
    sh = Sheet(297, 210, "PE-105_部品図-はずみ車")
    sh.border()
    sh.title_text(14, 198, "部品図 はずみ車")
    v = V(92, 122, 0.75)
    # 正面図: リム + ハブ + スポーク4本
    sh.circle(v.X(0), v.Y(0), v.R(90), fill=FILL, lw=1.1)
    sh.circle(v.X(0), v.Y(0), v.R(75), fill="white", lw=1.0)
    for k in range(4):
        ang = math.radians(45 + k * 90)
        ca, sa = math.cos(ang), math.sin(ang)
        pts = []
        for (lx, ly) in [(59, 4), (59, -4), (-59, -4), (-59, 4)]:
            pts.append((lx * ca - ly * sa, lx * sa + ly * ca))
        sh.poly(v.P(pts), fill=FILL2, lw=0.8)
    sh.circle(v.X(0), v.Y(0), v.R(15), fill=FILL2, lw=1.0)
    sh.center_mark(v.X(0), v.Y(0), v.R(90))
    sh.text(92, 44, "正面図", size=8)
    # 側面図
    sx = 205
    sh.rect(sx - 3.75, v.Y(-90), 7.5, v.R(180), fill=FILL, lw=1.0)
    sh.rect(sx - 5.25, v.Y(-15), 10.5, v.R(30), fill=FILL2, lw=1.0)
    sh.centerline_h(sx - 12, sx + 12, v.Y(0))
    sh.text(sx, 44, "側面図", size=8)
    sh.dim_h(sx - 5.25, sx + 5.25, v.Y(-90) - 10, "全幅 14", size=8)
    sh.dim_h(sx - 3.75, sx + 3.75, v.Y(90) + 6, "リム幅 10", size=7.5)
    # 寸法
    sh.leader(v.X(63.6), v.Y(63.6), 168, 182, "リム外径 φ180")
    sh.leader(v.X(-53.0), v.Y(-53.0), 20, 58, "リム内径 φ150")
    sh.leader(v.X(10.6), v.Y(10.6), 150, 148, "ハブ φ30")
    sh.leader(v.X(-30), v.Y(38), 26, 176,
              "スポーク 4本 (118 x 8 x 6)")
    sh.notes(PART_NOTES + [
        "4. リム質量 0.61 kg、慣性モーメント 0.00539 kg・m2 (完成設計の値)。",
        "5. 高速軸 (1,793 rpm) に取り付ける。回転バランスの確認と安全カバーが必須。",
        "6. 軸穴は相手軸の径に合わせ、現物加工とする (本図では未指定)。",
    ], y_top=40)
    sh.titleblock("はずみ車", "PE-105", "3:4", "鋼")
    sh.save()


def sheet_pendulum():
    sh = Sheet(297, 210, "PE-106_部品図-振り子")
    sh.border()
    sh.title_text(14, 198, "部品図 振り子")
    # 主図 (正面図・縮尺 1:10): 支点を上端に置く
    v = V(72, 188, 0.10)
    sh.rect(v.X(0) - 7, v.Y(0) - 3, 14, 6, fill=FILL2,
            lw=0.9)  # 支点金具 (概略)
    sh.text(v.X(0) + 10, v.Y(0), "支点 (608ZZ x2)", size=7.5,
            ha="left", color=DIMC)
    sh.rect(v.X(-3), v.Y(-985), v.R(6), v.R(985), fill=FILL,
            lw=0.8)  # ロッド φ6
    sh.circle(v.X(0), v.Y(-1000), v.R(45), fill=FILL, lw=1.1)  # おもり
    sh.center_mark(v.X(0), v.Y(-1000), v.R(45))
    # ナットは主図では点で示し、詳細図で描く
    sh.circle(v.X(0), v.Y(-1052), 1.2, fill=INK, lw=0.6)
    sh.center_mark(v.X(0), v.Y(0), 8)
    sh.text(72, 66, "正面図 (縮尺 1:10)", size=8)
    sh.dim_v(v.Y(-1000), v.Y(0), 44, "支点〜おもり中心 1000")
    sh.dim_v(v.Y(-1057), v.Y(0), 30, "全長 1057 (支点〜ナット下端)")
    sh.line([v.X(0), 44], [v.Y(0), v.Y(0)], lw=0.4, color=DIMC, z=4)
    sh.line([v.X(0), 44], [v.Y(-1000), v.Y(-1000)], lw=0.4, color=DIMC,
            z=4)
    sh.line([v.X(0), 30], [v.Y(-1057), v.Y(-1057)], lw=0.4, color=DIMC,
            z=4)
    # 詳細図 (おもり部・縮尺 1:2)
    d = V(215, 150, 0.5)
    sh.rect(d.X(-3), d.Y(-32), d.R(6), d.R(62), fill=FILL,
            lw=0.9)  # ロッド
    sh.circle(d.X(0), d.Y(0), d.R(45), fill=FILL, lw=1.1)  # おもり
    sh.center_mark(d.X(0), d.Y(0), d.R(45))
    nut = [polar(8, 60 * i + 30) for i in range(6)]
    nut = [(x, -52 + y) for x, y in nut]
    sh.poly(d.P(nut), fill=FILL2, lw=0.9)
    sh.rect(d.X(-3), d.Y(-52), d.R(6), d.R(42), fill=FILL, lw=0.8)
    sh.text(215, 66, "詳細図 おもり部 (縮尺 1:2)", size=8)
    sh.leader(d.X(31.8), d.Y(31.8), 248, 178, "おもり φ90 x 20")
    sh.leader(d.X(3), d.Y(20), 176, 186, "ロッド φ6")
    sh.leader(d.X(4), d.Y(-52), 244, 92, "調整ナット M6")
    # おもりの側面図 (厚さ20)
    sh.rect(261, d.Y(0) - d.R(45), 10, d.R(90), fill=FILL, lw=0.9)
    sh.line([266, 266], [d.Y(0) - d.R(45), d.Y(0) - d.R(52)], lw=0.8)
    sh.line([266, 266], [d.Y(0) + d.R(10), d.Y(0) + d.R(45)], lw=0.8)
    sh.dim_h(261, 271, d.Y(0) - d.R(45) - 8, "厚さ 20", size=7.5)
    sh.text(266, 66, "おもり側面図", size=7.5)
    sh.notes([
        "1. 一般公差: 寸法 ±0.5。おもり中心までの長さ 1000 は ±1 を目安とし、ナットで微調整する事。",
        "2. おもりは鋼円盤 φ90 x 20、質量 1.0 kg。周期は約 2.008 秒 (設計値)。",
        "3. 設計振幅は 5度。振幅の目盛りは組立図 (PE-001) 側に設ける。",
        "4. 本図は設計段階の図面であり、実物の製作・実機確認は未実施。",
    ], y_top=40)
    sh.titleblock("振り子", "PE-106", "1:10", "鋼 SS400")
    sh.save()


def sheet_assembly():
    sh = Sheet(297, 420, "PE-001_組立図-試作1号")
    sh.border()
    sh.title_text(14, 406, "組立図 試作1号 (振り子1組 + 脱進機 + 重り駆動)", size=12)
    v = V(28, 78, 0.2)
    # ---- 正面図 ----
    # 架台
    sh.rect(v.X(0), v.Y(0), 6, 280, fill=FILL2, lw=0.9)
    sh.rect(v.X(370), v.Y(0), 6, 280, fill=FILL2, lw=0.9)
    sh.rect(v.X(0), v.Y(1370), 80, 6, fill=FILL2, lw=0.9)
    sh.rect(v.X(0), v.Y(0), 80, 4.8, fill=FILL2, lw=0.9)
    # 脱進機: ガンギ車 + アンクル
    band = [(200 + x, 1255 + y) for x, y in anchor_band_pts()]
    sh.poly(v.P(band), fill=FILL, lw=0.9)
    sh.rect(v.X(197), v.Y(1285), 1.2, 6.4, fill=FILL, lw=0.8)
    sh.circle(v.X(200), v.Y(1255), v.R(30), lw=1.0)
    sh.center_mark(v.X(200), v.Y(1255), v.R(30))
    sh.center_mark(v.X(200), v.Y(1300), 4)
    # 振り子 (中央位置) と振れ幅 (破線)
    for sgn in (-1, 1):
        ex = 200 + sgn * 1080 * math.sin(math.radians(5))
        ey = 1300 - 1080 * math.cos(math.radians(5))
        sh.line([v.X(200), v.X(ex)], [v.Y(1300), v.Y(ey)], lw=0.5,
                color=PHANTOM, ls="--")
    sh.rect(v.X(197), v.Y(300), 1.2, 200, fill=FILL, lw=0.8)
    sh.circle(v.X(200), v.Y(300), v.R(45), fill=FILL, lw=1.0)
    sh.center_mark(v.X(200), v.Y(300), v.R(45))
    arc = [polar(150, -90 + a) for a in np.linspace(-5, 5, 11)]
    arc = [(200 + x, 1300 + y) for x, y in arc]
    sh.poly(v.P(arc), fill=None, lw=0.6, color=DIMC)
    sh.text(v.X(243), v.Y(1158), "振幅 5度", size=7.5, ha="left",
            color=DIMC)
    # 減速列 (模式図・破線) と巻き胴
    sh.circle(v.X(233), v.Y(1255), v.R(10), lw=0.6, color=PHANTOM,
              ls="--")
    sh.circle(v.X(262), v.Y(1255), v.R(15), lw=0.6, color=PHANTOM,
              ls="--")
    sh.circle(v.X(310), v.Y(1255), v.R(28), lw=1.0)
    sh.center_mark(v.X(310), v.Y(1255), v.R(28))
    sh.leader(v.X(262), v.Y(1270), 128, 322, "減速列 約60:1 (模式図)")
    sh.leader(v.X(310), v.Y(1283), 128, 306, "巻き胴 φ60")
    # 滑車と紐、重り
    sh.circle(v.X(369), v.Y(1352), v.R(15), lw=0.9)
    sh.line([v.X(324), v.X(358)], [v.Y(1278), v.Y(1343)], lw=0.6)
    sh.line([v.X(369), v.X(369)], [v.Y(1337), v.Y(285)], lw=0.6)
    sh.rect(v.X(345), v.Y(180), 9.6, 21, fill=FILL2, lw=0.9)
    sh.text(v.X(369), v.Y(158), "重り 5kg", size=7.5)
    sh.rect(v.X(345), v.Y(1180), 9.6, 21, fill=None, lw=0.6,
            color=PHANTOM, ls="--")
    sh.text(v.X(369), v.Y(1212), "巻き上げ位置", size=7, color=PHANTOM)
    sh.text(68, 366, "正面図", size=9)
    # 寸法 (正面図)
    sh.dim_h(v.X(0), v.X(400), 66, "全幅 400")
    sh.line([v.X(0), v.X(0)], [78, 68], lw=0.4, color=DIMC, z=4)
    sh.line([v.X(400), v.X(400)], [78, 68], lw=0.4, color=DIMC, z=4)
    sh.dim_v(v.Y(0), v.Y(1400), 16, "全高 1400")
    sh.line([28, 18], [78, 78], lw=0.4, color=DIMC, z=4)
    sh.line([28, 18], [358, 358], lw=0.4, color=DIMC, z=4)
    sh.dim_v(v.Y(300), v.Y(1300), 120, "支点〜おもり中心 1000")
    sh.line([v.X(200), 118], [v.Y(300), v.Y(300)], lw=0.4, color=DIMC,
            z=4)
    sh.line([v.X(200), 118], [v.Y(1300), v.Y(1300)], lw=0.4, color=DIMC,
            z=4)
    sh.dim_v(v.Y(1255), v.Y(1300), 58, "45")
    sh.line([v.X(200), 60], [v.Y(1255), v.Y(1255)], lw=0.4, color=DIMC,
            z=4)
    sh.line([v.X(200), 60], [v.Y(1300), v.Y(1300)], lw=0.4, color=DIMC,
            z=4)
    sh.text(52, 322, "中心距離", size=7, rot=90, color=DIMC)
    sh.dim_v(v.Y(285), v.Y(1285), 134, "落下距離 1000")
    sh.line([v.X(393), 132], [v.Y(285), v.Y(285)], lw=0.4, color=DIMC,
            z=4)
    sh.line([v.X(393), 132], [v.Y(1285), v.Y(1285)], lw=0.4, color=DIMC,
            z=4)
    # ---- 側面図 ----
    s = V(155, 78, 0.2)
    sh.rect(s.X(0), s.Y(0), 50, 280, lw=1.0)
    sh.rect(s.X(0), s.Y(0), 6, 280, fill=FILL2, lw=0.8)
    sh.rect(s.X(220), s.Y(0), 6, 280, fill=FILL2, lw=0.8)
    # 振り子・脱進機の面 (奥行80の位置)
    sh.line([s.X(80), s.X(80)], [s.Y(255), s.Y(1310)], lw=1.1)
    sh.rect(s.X(70), s.Y(255), 4, 18, fill=FILL, lw=0.9)   # おもり側面
    sh.rect(s.X(74), s.Y(1225), 3, 12, fill=FILL, lw=0.8)  # ガンギ車側面
    sh.leader(s.X(80), s.Y(700), 214, 250, "振り子・脱進機の面")
    # 巻き胴・重りの面 (奥行170の位置)
    sh.rect(s.X(158), s.Y(1225), 8, 12, fill=FILL, lw=0.8)  # 巻き胴側面
    sh.line([s.X(170), s.X(170)], [s.Y(1337), s.Y(285)], lw=0.6)
    sh.rect(s.X(146), s.Y(180), 9.6, 21, fill=FILL2, lw=0.9)
    sh.leader(s.X(170), s.Y(1000), 214, 214, "巻き胴・重りの面")
    sh.text(180, 366, "側面図", size=9)
    sh.dim_h(s.X(0), s.X(250), 66, "奥行 250")
    sh.line([s.X(0), s.X(0)], [78, 68], lw=0.4, color=DIMC, z=4)
    sh.line([s.X(250), s.X(250)], [78, 68], lw=0.4, color=DIMC, z=4)
    # ---- 部品表 ----
    bx, by = 222, 396
    sh.text(bx, by, "部品表 (試作1号)", size=10, ha="left", weight="bold")
    rows = [
        ("1", "架台 (アルミフレーム30角)", "1式"),
        ("2", "振り子 (PE-106)", "1組"),
        ("3", "ガンギ車 (PE-101)", "1"),
        ("4", "アンクル (PE-102)", "1"),
        ("5", "軸受 608ZZ", "4個"),
        ("6", "巻き胴 φ60", "1"),
        ("7", "減速ギア列 約60:1 (市販ギア)", "1式"),
        ("8", "滑車 φ30", "2個"),
        ("9", "重り 5 kg", "1"),
        ("10", "紐 φ2 x 3 m", "1"),
    ]
    for i, (n, name, qty) in enumerate(rows):
        yy = by - 11 - i * 12.5
        sh.line([bx, bx + 66], [yy + 4.6, yy + 4.6], lw=0.4,
                color="#bbbbbb", z=1)
        sh.text(bx + 1, yy, n, size=7.5, ha="left")
        sh.text(bx + 8, yy, name, size=7.5, ha="left")
        sh.text(bx + 65, yy, qty, size=7.5, ha="right")
    # ---- 注記 ----
    sh.notes([
        "1. 本図は試作1号の配置概略図である。主要寸法のみを示し、詳細は各部品図",
        "   (PE-101〜106)・完成設計・開発記録 (第2段) による。",
        "2. 振り子支点とアンクル軸は同位置に置く概略とし、クラッチで連結する。",
        "3. 減速列と滑車の配置は模式図である。ギアは製作時に市販品から選ぶ。",
        "4. 架台は転倒防止のため壁面へ固定する事。重りの落下範囲に物を置かない事。",
        "5. 成功の判定基準: 重りの落下だけで30分以上連続運転する事、",
        "   振幅 4.5〜5.5度、周期 約2.0秒。",
        "6. 運転時間の概算は約4〜12時間 (開発記録 第2段の概算)。現物調整で変わる。",
        "7. 本図は設計段階の図面であり、実物の製作・実機確認は未実施。",
    ], x=12, y_top=56, size=7.4, lh=4.4)
    sh.titleblock("試作1号 組立図", "PE-001", "1:5", "部品表による")
    sh.save()


# ---------- 寸法照合 ----------
# 図面に記した寸法 (設計値) と、STL の読み戻し寸法を照合する
DRAW_DIMS = {
    "gangi_wheel_30t.stl": ("ガンギ車", [("外径 XY", 60.0, 0.35),
                                        ("厚さ Z", 3.0, 0.05)]),
    "anchor_7t.stl": ("アンクル", [("厚さ Z", 3.0, 0.05)]),
    "worm_1start.stl": ("ウォーム", [("外径 XY", 23.0, 0.05),
                                     ("長さ Z", 40.0, 0.05)]),
    "worm_wheel_40t.stl": ("ウォームホイール",
                           [("外径 XY", 63.0, 0.35), ("幅 Z", 12.0, 0.05)]),
    "flywheel.stl": ("はずみ車", [("外径 XY", 180.0, 0.05),
                                  ("全幅 Z", 14.0, 0.05)]),
    "pendulum.stl": ("振り子", [("おもり径 X", 90.0, 0.05),
                                ("全長 Z", 1057.0, 0.05)]),
}


def verify():
    lines = ["=== 振り子エンジン設計図 寸法照合 (図面寸法 vs 3Dモデル読み戻し) ==="]
    ok_all = True
    for fname, (label, dims) in DRAW_DIMS.items():
        mesh = trimesh.load(os.path.join(MODEL, fname))
        size = mesh.bounds[1] - mesh.bounds[0]
        measured = {"外径 XY": max(size[0], size[1]), "厚さ Z": size[2],
                    "長さ Z": size[2], "幅 Z": size[2], "全幅 Z": size[2],
                    "おもり径 X": size[0], "全長 Z": size[2]}
        for name, expect, tol in dims:
            got = measured[name]
            ok = abs(got - expect) <= tol
            ok_all = ok_all and ok
            lines.append(
                f"{label} {name}: 図面 {expect:.2f} / モデル実測 {got:.2f} / "
                f"許容 ±{tol:.2f} / {'一致' if ok else '不一致'}")
    sheets = ["PE-001_組立図-試作1号", "PE-101_部品図-ガンギ車",
              "PE-102_部品図-アンクル", "PE-103_部品図-ウォーム",
              "PE-104_部品図-ウォームホイール", "PE-105_部品図-はずみ車",
              "PE-106_部品図-振り子"]
    for stem in sheets:
        for ext in ("svg", "pdf"):
            p = os.path.join(OUT, stem + "." + ext)
            exists = os.path.exists(p) and os.path.getsize(p) > 0
            ok_all = ok_all and exists
            lines.append(f"出力 {stem}.{ext}: {'あり' if exists else 'なし'} "
                         f"({os.path.getsize(p) if exists else 0} バイト)")
    lines.append("総合判定: " + ("全て一致" if ok_all else "不一致あり (要確認)"))
    path = os.path.join(OUT, "図面・寸法照合結果.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    return ok_all


def main():
    sheet_escape_wheel()
    sheet_anchor()
    sheet_worm()
    sheet_worm_wheel()
    sheet_flywheel()
    sheet_pendulum()
    sheet_assembly()
    verify()


if __name__ == "__main__":
    main()
