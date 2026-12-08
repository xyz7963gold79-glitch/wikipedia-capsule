# -*- coding: utf-8 -*-
"""
回生型システムドライブ（振り子エンジン）構造図 PE-002 生成
4連装・全段統合機の全体構造（架台・モジュール配置・軸系・はずみ車・
ウォーム段・ダイナモ・重りと滑車・ベルト経路）を、正面・側面・平面の
配置概略図として描く。主要寸法は完成設計と第4段・第5段の設計値による。
単位は全て mm。図面は設計段階の物で、実物の製作・実機確認は未実施。
"""
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Rectangle, Polygon as MplPolygon
import numpy as np

plt.rcParams["font.family"] = "Noto Sans CJK JP"
plt.rcParams["svg.fonttype"] = "none"

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "振り子エンジン・設計図")
os.makedirs(OUT, exist_ok=True)

INK = "#1a1a1a"
DIMC = "#444444"
PHANTOM = "#999999"
FILL = "#e8e8e8"
FILL2 = "#d4d4d4"

W, D, H = 700.0, 350.0, 2800.0     # 架台 全幅・奥行・全高（完成設計）
BASE_H = 1550.0                    # モジュール基準面Aの高さ
PIVOT_H = 2600.0                   # 支点軸心（基準面Aの上方 1050）
BOB_H = PIVOT_H - 1000.0           # おもり中心
DROP = 2500.0                      # 重りの落下距離
PITCH = 120.0
STATIONS = [-180.0, -60.0, 60.0, 180.0]

fig = plt.figure(figsize=(16.54, 11.69))  # A3横
ax = fig.add_axes([0.02, 0.02, 0.96, 0.96])
ax.set_xlim(0, 420)
ax.set_ylim(0, 297)
ax.set_aspect("equal")
ax.axis("off")

S = 0.085  # 1:10 相当（紙面mm / 実mm）: 2800mm -> 238mm


def view(ox, oy):
    """実座標(mm) -> 紙面座標(mm) の変換関数を返す"""
    return lambda x, y: (ox + x * S, oy + y * S)


def rect(v, x, y, w, h, fc=FILL, ec=INK, lw=0.8, ls="-"):
    X, Y = v(x, y)
    ax.add_patch(Rectangle((X, Y), w * S, h * S, facecolor=fc, edgecolor=ec, lw=lw, linestyle=ls))


def line(v, pts, c=INK, lw=0.8, ls="-"):
    xs = [v(x, y)[0] for x, y in pts]
    ys = [v(x, y)[1] for x, y in pts]
    ax.plot(xs, ys, color=c, lw=lw, linestyle=ls)


def circ(v, x, y, r, fc="none", ec=INK, lw=0.8, ls="-"):
    X, Y = v(x, y)
    ax.add_patch(Circle((X, Y), r * S, facecolor=fc, edgecolor=ec, lw=lw, linestyle=ls))


def text(v, x, y, s, size=6.5, ha="center", va="center", c=INK):
    X, Y = v(x, y)
    ax.text(X, Y, s, fontsize=size, ha=ha, va=va, color=c)


def dim_h(v, x1, x2, y, label, off=-90):
    """水平寸法線（実座標の y の位置に引く）"""
    X1, Y = v(x1, y)
    X2, _ = v(x2, y)
    ax.annotate("", xy=(X1, Y), xytext=(X2, Y),
                arrowprops=dict(arrowstyle="<->", color=DIMC, lw=0.6))
    ax.text((X1 + X2) / 2, Y + off * S * 10, label, fontsize=6.5, ha="center", va="bottom", color=DIMC)


def dim_v(v, x, y1, y2, label, dx=8):
    X, Y1 = v(x, y1)
    _, Y2 = v(x, y2)
    ax.annotate("", xy=(X, Y1), xytext=(X, Y2),
                arrowprops=dict(arrowstyle="<->", color=DIMC, lw=0.6))
    ax.text(X + dx, (Y1 + Y2) / 2, label, fontsize=6.5, ha="left", va="center", color=DIMC, rotation=90)


# ============ 正面図 ============
vf = view(30, 25)
# 柱（30x30角パイプ想定）と上下梁
for cx in (-W / 2 + 15, W / 2 - 45):
    rect(vf, cx, 60, 30, H - 60, fc=FILL2)
rect(vf, -W / 2, H - 40, W, 40, fc=FILL2)          # 上梁
rect(vf, -W / 2, 0, W, 60, fc=FILL2)               # 土台梁
rect(vf, -W / 2 - 20, -25, W + 40, 25, fc="none")  # 脚プレート
for fx in (-W / 2 + 30, W / 2 - 30):
    circ(vf, fx, -12, 9, ec=DIMC)                  # アンカー穴
# モジュール基準レール
rect(vf, -260, BASE_H - 15, 520, 15, fc=FILL2)
# 振り子モジュール x4
for sx in STATIONS:
    line(vf, [(sx, PIVOT_H), (sx, BOB_H)], lw=1.0)                 # ロッド
    circ(vf, sx, PIVOT_H, 12, fc=FILL)                             # 支点
    circ(vf, sx, BOB_H, 45, fc=FILL)                               # おもり φ90
    rect(vf, sx - 30, PIVOT_H - 95, 60, 60, fc="none", ec=PHANTOM, ls="--")  # 脱進機まわり
    line(vf, [(sx - 40, BASE_H), (sx + 40, BASE_H)], lw=1.0)       # ベースプレート
# 共通クランク軸（基準レールの下）
line(vf, [(-300, BASE_H - 70), (300, BASE_H - 70)], lw=1.4)
for bx in (-300, 0, 300):
    rect(vf, bx - 14, BASE_H - 95, 28, 50, fc=FILL)
text(vf, 0, BASE_H - 150, "共通クランク軸 φ20（軸受台 x3）", size=6)
# 分配軸
line(vf, [(-300, PIVOT_H + 80), (300, PIVOT_H + 80)], lw=1.0)
text(vf, 0, PIVOT_H + 170, "分配軸 φ12", size=6)
# 重りと滑車（左側・シュート内）
rect(vf, -330, 120, 70, DROP + 130, fc="none", ec=PHANTOM, ls="--")
circ(vf, -295, H - 70, 35, fc=FILL)                # 滑車
rect(vf, -320, H - 320, 50, 90, fc=FILL2)          # 重り 20kg（上端位置）
line(vf, [(-295, H - 70), (-295, H - 230)], lw=0.8)
text(vf, -295, 60, "重り 20 kg\n落下 2500\n（安全シュート）", size=6)
# はずみ車・高速軸（右側）
circ(vf, 250, 1050, 90, fc=FILL)                   # はずみ車 φ180
circ(vf, 250, 1050, 15, fc=FILL2)
text(vf, 250, 1050, "はずみ車\nφ180", size=6)
# ベルト経路（クランク軸 -> 中間軸 -> 高速軸）
circ(vf, 300, BASE_H - 70, 60, fc="none")          # クランク側プーリ φ120
circ(vf, 300, 2000, 75, fc="none")                 # 中間 大プーリ φ150
circ(vf, 300, 2000, 10, fc=FILL2)
circ(vf, 250, 1050, 8, fc="none")                  # 高速側 小プーリ
line(vf, [(240, BASE_H - 70), (225, 2000)], c=DIMC, lw=0.7)
line(vf, [(360, BASE_H - 70), (375, 2000)], c=DIMC, lw=0.7)
line(vf, [(292, 2000), (242, 1050)], c=DIMC, lw=0.7)
line(vf, [(308, 2000), (258, 1050)], c=DIMC, lw=0.7)
text(vf, 385, 1750, "ベルト2段\n1:60", size=6, ha="left")
# ウォーム段・トルクコンバーター・ダイナモ（右下）
circ(vf, 250, 800, 60, fc=FILL)                    # ウォームホイール φ120（改良）
text(vf, 250, 800, "ウォーム段\nφ120・80歯", size=5.5)
rect(vf, 120, 745, 60, 50, fc=FILL)                # トルクコンバーター（着脱式）
text(vf, 150, 700, "TC 1基\n（着脱式）", size=5.5)
rect(vf, 250, 420, 90, 70, fc=FILL)                # ダイナモ
text(vf, 295, 380, "ダイナモ（スライド台・張力調整）", size=6)
line(vf, [(250, 960), (250, 495)], c=DIMC, lw=0.7)  # ダイナモ駆動ベルト
# 寸法
dim_h(vf, -W / 2, W / 2, -70, "700")
dim_v(vf, W / 2 + 60, 0, H, "2800")
dim_v(vf, -W / 2 - 90, PIVOT_H, BOB_H, "")
text(vf, -W / 2 - 130, (PIVOT_H + BOB_H) / 2, "振り子 1000", size=6, ha="center")
dim_h(vf, STATIONS[0], STATIONS[-1], BASE_H + 330, "モジュール列 120 x 4 = 480")
text(vf, 0, H + 260, "正面図（縮尺 1:10 相当）", size=8)

# ============ 側面図 ============
vs = view(120, 25)
for cz in (-D / 2 + 15, D / 2 - 45):
    rect(vs, cz, 60, 30, H - 60, fc=FILL2)
rect(vs, -D / 2, H - 40, D, 40, fc=FILL2)
rect(vs, -D / 2, 0, D, 60, fc=FILL2)
# 振り子の振れ（±5度 -> おもり位置で ±87）
for ang in (-87, 0, 87):
    line(vs, [(0, PIVOT_H), (ang, BOB_H)], c=PHANTOM if ang else INK, lw=0.7 if ang else 1.0, ls="--" if ang else "-")
    circ(vs, ang, BOB_H, 45, fc="none", ec=PHANTOM if ang else INK, ls="--" if ang else "-")
text(vs, 0, BOB_H - 220, "振り子の振れ ±87", size=6)
rect(vs, -D / 2 + 10, 120, 60, DROP + 130, fc="none", ec=PHANTOM, ls="--")  # 重りシュート（後方）
rect(vs, 113, 960, 14, 180, fc=FILL)               # はずみ車（側面: 厚さ14 x 径180）
text(vs, 120, 1050, "", size=6)
rect(vs, 60, 330, 130, 260, fc="none", ec=PHANTOM, ls="--")  # 安全カバー範囲
text(vs, 0, 250, "安全カバー", size=6)
dim_h(vs, -D / 2, D / 2, -70, "350")
text(vs, 0, H + 260, "側面図", size=8)

# ============ 平面図 ============
vp = view(185, 208)
rect(vp, -W / 2, -D / 2, W, D, fc="none", lw=1.2)
rect(vp, -260, -30, 520, 60, fc=FILL)              # モジュール列
for sx in STATIONS:
    circ(vp, sx, 0, 45, fc="none", ec=PHANTOM, ls="--")
line(vp, [(-300, -70), (300, -70)], lw=1.4)         # クランク軸
line(vp, [(-300, 80), (300, 80)], lw=1.0)           # 分配軸
rect(vp, -330, 90, 70, 70, fc=FILL2)               # 重りシュート（左後）
circ(vp, 250, -120, 90, fc=FILL)                   # はずみ車
rect(vp, 270, 60, 130, 60, fc="none", ec=DIMC, ls="--")  # ベルト経路（右側面）
text(vp, 0, D / 2 + 200, "平面図（上: 後方 / 下: 前方）", size=8)
text(vp, 0, -D / 2 - 160, "モジュール列と軸系の配置", size=6)

notes = [
    "構造メモ（詳細は第6段の開発記録）",
    "・架台: 角パイプ柱 x2 + 上梁・土台梁。支点レールと",
    "  モジュールレールは同一の柱に固定し、相対位置を保つ",
    "・モジュールはレールへ M6x4 + 位置決めピンで取り付け、",
    "  前面から1台ずつ着脱できる（クランクウェブは割り締め式）",
    "・軸系: 共通クランク軸 φ20（軸受台 x3）、分配軸 φ12、",
    "  高速軸は右側に寄せ、ベルト経路を右側面に集約",
    "・ベルトの張力: 中間軸台とダイナモ台をスライド式とし、",
    "  アイドラーで調整。同期段（脱進機・分配）はギアのまま",
    "・重り: 左側のシュート内を落下（2500）。落下範囲は",
    "  カバーで囲い、巻き胴にはラチェット（逆転防止）",
    "・転倒防止: 上部の壁固定金具と脚のアンカーを併用",
]
for i, t in enumerate(notes):
    ax.text(262, 258 - i * 6.2, t, fontsize=6.8, ha="left", va="center", color=INK)

# ============ 標題欄 ============
ax.text(185, 17, "PE-002 構造図 ― 回生型システムドライブ（振り子エンジン）4連装・全段統合機", fontsize=10, ha="left", va="center")
ax.text(185, 10.5, "配置概略図（正面・側面・平面）。寸法は完成設計・第4段・第5段の設計値による。一般公差 ±0.5、はめ合い部は ±0.1 目安で現物合わせ。", fontsize=6.5, ha="left", va="center", color=DIMC)
ax.text(185, 4, "設計段階の図面であり、実物の製作・実機確認は未実施。性能はシミュレーション（実走確認）に基づく。", fontsize=6.5, ha="left", va="center", color=DIMC)

for ext in ("svg", "pdf"):
    fig.savefig(os.path.join(OUT, f"PE-002_構造図.{ext}"))
print("saved PE-002")
