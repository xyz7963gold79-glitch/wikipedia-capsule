# -*- coding: utf-8 -*-
"""
回生型システムドライブ（振り子エンジン）構造図 PE-003 生成（レイアウト修正版）
最終構成：短い振り子モジュール64基（4列×16基）＋増幅モジュール4基（並列）。
正面・側面・平面の配置概略図、主要寸法入り。単位は全て mm。
設計段階の図面であり、実物の製作・実機確認は未実施。
"""
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Rectangle

plt.rcParams["font.family"] = "Noto Sans CJK JP"
plt.rcParams["svg.fonttype"] = "none"

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "振り子エンジン・設計図")
os.makedirs(OUT, exist_ok=True)

INK = "#1a1a1a"; DIMC = "#444444"; PHANTOM = "#999999"
FILL = "#e8e8e8"; FILL2 = "#d4d4d4"

MOD_ZONE = 2720.0; AMP_ZONE = 600.0; TOTAL_X = MOD_ZONE + AMP_ZONE
TOTAL_Y = 2300.0; TOTAL_Z = 950.0
PIVOT_Z = 800.0; CRANK_Z = 380.0
PITCH_X = 160.0; ROW_PITCH = 560.0; ROW_Y0 = 350.0
L_PEND = 300.0; BOB_D = 160.0; BOB_W = 120.0; SWING = 150.0

fig = plt.figure(figsize=(16.54, 11.69))  # A3横
ax = fig.add_axes([0.01, 0.01, 0.98, 0.98])
ax.set_xlim(0, 420); ax.set_ylim(0, 297)
ax.set_aspect("equal"); ax.axis("off")
S = 0.065

def view(ox, oy):
    return lambda x, y: (ox + x * S, oy + y * S)

def rect(v, x, y, w, h, fc=FILL, ec=INK, lw=0.8, ls="-"):
    X, Y = v(x, y)
    ax.add_patch(Rectangle((X, Y), w * S, h * S, facecolor=fc, edgecolor=ec, lw=lw, linestyle=ls))

def line(v, pts, c=INK, lw=0.8, ls="-"):
    xs = [v(x, y)[0] for x, y in pts]; ys = [v(x, y)[1] for x, y in pts]
    ax.plot(xs, ys, color=c, lw=lw, linestyle=ls)

def txt(v, x, y, s, size=7.5, ha="center", va="center", c=INK):
    X, Y = v(x, y)
    ax.text(X, Y, s, fontsize=size, ha=ha, va=va, color=c)

def dim_h(v, x1, x2, y, s):
    X1, Y = v(x1, y); X2, _ = v(x2, y)
    ax.annotate("", xy=(X1, Y), xytext=(X2, Y),
                arrowprops=dict(arrowstyle="<->", color=DIMC, lw=0.7))
    ax.text((X1 + X2) / 2, Y + 2.2, s, fontsize=7.5, ha="center", va="bottom", color=DIMC)

def dim_v(v, z1, z2, x, s):
    X, Y1 = v(x, z1); _, Y2 = v(x, z2)
    ax.annotate("", xy=(X, Y1), xytext=(X, Y2),
                arrowprops=dict(arrowstyle="<->", color=DIMC, lw=0.7))
    ax.text(X + 2.2, (Y1 + Y2) / 2, s, fontsize=7.5, ha="left", va="center", color=DIMC, rotation=90)

# ---------- 正面図（X-Z） ----------
vf = view(15, 205)
txt(vf, TOTAL_X / 2, TOTAL_Z + 300, "正面図", size=10)
rect(vf, 0, 0, TOTAL_X, 60, fc=FILL2)
for cx in (30, 1360, 2690, 3290):
    rect(vf, cx - 30, 0, 60, TOTAL_Z - 70, fc=FILL)
rect(vf, 0, TOTAL_Z - 70, TOTAL_X, 40, fc=FILL)
rect(vf, 0, 430, TOTAL_X, 30, fc=FILL)
line(vf, [(0, PIVOT_Z), (MOD_ZONE, PIVOT_Z)], lw=1.4)
line(vf, [(0, CRANK_Z), (MOD_ZONE, CRANK_Z)], lw=1.4)
for i in range(16):
    x = 80 + i * PITCH_X
    line(vf, [(x, PIVOT_Z), (x, PIVOT_Z - L_PEND)], lw=0.7)
    rect(vf, x - BOB_W / 2, PIVOT_Z - L_PEND - 60, BOB_W, 120, fc=FILL2, lw=0.6)
rect(vf, MOD_ZONE + 20, 120, AMP_ZONE - 40, 700, fc="none", ec=INK, lw=1.0, ls="--")
fx, fz = MOD_ZONE + 300, 700
X, Y = vf(fx, fz)
ax.add_patch(Circle((X, Y), 150 * S, facecolor=FILL, edgecolor=INK, lw=0.9))
ax.add_patch(Circle((X, Y), 30 * S, facecolor=FILL2, edgecolor=INK, lw=0.7))
rect(vf, MOD_ZONE + 380, 620, 140, 70, fc=FILL2)
rect(vf, MOD_ZONE + 180, 300, 240, 130, fc=FILL2)
line(vf, [(MOD_ZONE, CRANK_Z), (TOTAL_X, CRANK_Z)], lw=1.0)
txt(vf, MOD_ZONE + 300, 210, "増幅モジュール ×4（並列）", size=8)
txt(vf, MOD_ZONE + 300, 1030, "はずみ車 φ300", size=7.5)
txt(vf, 1360, PIVOT_Z + 90, "支点レール（通し材）", size=7.5)
txt(vf, 40, PIVOT_Z - 90, "支点高さ 800", size=7.5, ha="left")
txt(vf, 1360, CRANK_Z - 110, "クランク軸（列ごと）高さ 380", size=7.5)
txt(vf, 700, PIVOT_Z - L_PEND - 200, "振り子モジュール ×64（4列×16基）", size=8)
dim_h(vf, 0, MOD_ZONE, -220, "2,720（モジュール部）")
dim_h(vf, MOD_ZONE, TOTAL_X, -220, "600（増幅部）")
dim_h(vf, 0, TOTAL_X, -480, "全長 3,320")
dim_v(vf, 0, TOTAL_Z, TOTAL_X + 150, "全高 950")

# ---------- 側面図（Y-Z） ----------
vs = view(258, 205)
txt(vs, TOTAL_Y / 2, TOTAL_Z + 300, "側面図", size=10)
rect(vs, 0, 0, TOTAL_Y, 60, fc=FILL2)
for cy in (30, TOTAL_Y - 90):
    rect(vs, cy, 0, 60, TOTAL_Z - 70, fc=FILL)
rect(vs, 0, TOTAL_Z - 70, TOTAL_Y, 40, fc=FILL)
line(vs, [(0, PIVOT_Z), (TOTAL_Y, PIVOT_Z)], lw=1.4)
line(vs, [(0, CRANK_Z), (TOTAL_Y, CRANK_Z)], lw=1.4)
for r in range(4):
    yc = ROW_Y0 + r * ROW_PITCH
    for sgn in (-1, 1):
        line(vs, [(yc, PIVOT_Z), (yc + sgn * SWING, PIVOT_Z - L_PEND)], c=PHANTOM, lw=0.6, ls="--")
    line(vs, [(yc, PIVOT_Z), (yc, PIVOT_Z - L_PEND)], lw=0.9)
    X, Y = vs(yc, PIVOT_Z - L_PEND)
    ax.add_patch(Circle((X, Y), BOB_D / 2 * S, facecolor=FILL2, edgecolor=INK, lw=0.7))
txt(vs, TOTAL_Y / 2, PIVOT_Z - L_PEND - 210, "振れ幅 30度（錘中心 ±150）", size=7.5)
dim_h(vs, 0, TOTAL_Y, -220, "全幅 2,300")
dim_h(vs, ROW_Y0, ROW_Y0 + ROW_PITCH, -480, "列ピッチ 560")
dim_v(vs, 0, TOTAL_Z, TOTAL_Y + 100, "全高 950")

# ---------- 平面図（X-Y） ----------
vp = view(15, 12)
txt(vp, 120, TOTAL_Y - 110, "平面図", size=10, ha="left")
rect(vp, 0, 0, TOTAL_X, TOTAL_Y, fc="none", ec=INK, lw=1.0)
for r in range(4):
    yc = ROW_Y0 + r * ROW_PITCH
    rect(vp, 40, yc - (BOB_D / 2 + SWING), MOD_ZONE - 80, BOB_D + 2 * SWING, fc="none", ec=PHANTOM, lw=0.6, ls="--")
    for i in range(16):
        x = 80 + i * PITCH_X
        rect(vp, x - BOB_W / 2, yc - BOB_D / 2, BOB_W, BOB_D, fc=FILL2, lw=0.5)
    rect(vp, MOD_ZONE + 60, yc - 190, 420, 380, fc=FILL, lw=0.9)
    txt(vp, MOD_ZONE + 270, yc, "増幅", size=7)
line(vp, [(MOD_ZONE + 480, 100), (MOD_ZONE + 480, TOTAL_Y - 100)], lw=1.6)
txt(vp, MOD_ZONE + 480, -200, "共通出力軸", size=7.5)
txt(vp, 1360, -200, "モジュールピッチ 160", size=7.5)
dim_h(vp, 80, 80 + PITCH_X, ROW_Y0 - 340, "160")

# ---------- 表題欄・注記 ----------
ax.text(258, 152, "PE-003 最終構成・構造図", fontsize=13, ha="left", va="top", color=INK, weight="bold")
notes = [
    "回生型システムドライブ（振り子エンジン）最終構成",
    "振り子モジュール：短い振り子 L=300・錘20kg ×64基（4列×16基）",
    "増幅モジュール：加速段1:60＋はずみ車＋ダイナモ／ウォーム40:1／",
    "　トルクコンバーター順向き1基 を1組とし、振り子16基ごとに1基、",
    "　4基を並列接続して共通出力軸へ合流（直列は採らない）",
    "支点レールとクランク軸受台は同じ柱に固定し、支点〜クランク軸",
    "　間距離 420 を構造で保証する",
    "振り子モジュールは上方へ、増幅モジュールは +X 方向へ着脱可能",
    "揺動部は保護パネル、はずみ車はカバーで覆う（安全）",
    "単位 mm ／ 設計段階の図面：実物の製作・実機確認は未実施",
]
for i, s in enumerate(notes):
    ax.text(258, 139 - i * 8.5, s, fontsize=8, ha="left", va="top", color=INK)

fig.savefig(os.path.join(OUT, "PE-003_最終構成・構造図.svg"))
fig.savefig(os.path.join(OUT, "PE-003_最終構成・構造図.pdf"))
print("saved PE-003 SVG/PDF")
