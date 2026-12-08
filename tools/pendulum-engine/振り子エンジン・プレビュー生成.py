# -*- coding: utf-8 -*-
"""
振り子エンジン試作1号: 組立プレビュー図 (2D) と OpenSCAD参考コードの生成
- プレビュー: ガンギ車+アンクル組立図 / ウォーム+ホイール噛み合い図 (matplotlib描画)
- SCAD: 主要部品のパラメトリック参考コード (当方環境にOpenSCAD本体が無いため未実行・参考)
"""
import math
import os
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon as MplPolygon, Circle

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "振り子エンジン・試作1号モデル")
os.makedirs(OUT, exist_ok=True)


def polar(r, deg):
    a = math.radians(deg)
    return (r * math.cos(a), r * math.sin(a))


def escape_pts():
    z, r_tip, r_root = 30, 30.0, 26.5
    pts = []
    for i in range(z):
        a0 = i * 360.0 / z
        pts += [polar(r_root, a0), polar(r_root, a0 + 4.0),
                polar(r_tip, a0 + 6.5), polar(r_root, a0 + 10.5)]
    return pts


def anchor_pts():
    outer = [polar(33.5, a) for a in np.linspace(48, 132, 25)]
    inner = [polar(27.0, a) for a in np.linspace(132, 48, 25)]
    return outer + inner


fig, axes = plt.subplots(1, 2, figsize=(11, 5.2))

ax = axes[0]
ax.add_patch(MplPolygon(escape_pts(), closed=True, fill=False, lw=1.2, color="#8a6d1f"))
ax.add_patch(MplPolygon(anchor_pts(), closed=True, fill=False, lw=1.4, color="#20409a"))
ax.add_patch(Circle((0, 45), 2.0, fill=False, color="#20409a"))
ax.plot([0], [45], marker="+", color="#20409a")
ax.set_title("Escape wheel (30T, D60) + Anchor (span 7T, center dist. 45)")
ax.set_aspect("equal"); ax.set_xlim(-38, 38); ax.set_ylim(-36, 52); ax.grid(alpha=0.3)

ax = axes[1]
# ウォームホイール外形 (ピッチ円と外径円) とウォーム外形 (側面)
ax.add_patch(Circle((0, 0), 31.5, fill=False, lw=1.2, color="#555555"))
ax.add_patch(Circle((0, 0), 30.0, fill=False, lw=0.8, ls="--", color="#999999"))
ax.add_patch(Circle((0, 0), 4.0, fill=False, color="#555555"))
wx, wy = 0.0, 30.0 + 10.0  # 中心距離 = ピッチ半径 30 + 10 = 40
ax.add_patch(plt.Rectangle((wx - 20, wy - 11.5), 40, 23, fill=False, lw=1.2, color="#8a2f1f"))
ax.add_patch(plt.Rectangle((wx - 20, wy - 8.125), 40, 16.25, fill=False, lw=0.8, ls="--", color="#c08070"))
ax.set_title("Worm wheel (40T, pitch D60) + Worm (1-start, pitch D20), center dist. 40")
ax.set_aspect("equal"); ax.set_xlim(-38, 38); ax.set_ylim(-38, 58); ax.grid(alpha=0.3)

fig.tight_layout()
png = os.path.join(OUT, "組立プレビュー図.png")
fig.savefig(png, dpi=110)
print("saved:", png)

scad = r"""// 振り子エンジン試作1号 主要部品 (OpenSCAD参考コード)
// 土台: 完成設計-2026-12-09 の主要寸法。単位 mm。
// 注: 本ファイルは参考コードです。寸法の実行確認は Python 生成の STL 側で行いました。

// --- ガンギ車: 30歯 外径60 厚さ3 (歯形は簡略) ---
module escape_wheel() {
    difference() {
        cylinder(h=3, r=30, $fn=120);
        cylinder(h=5, r=26.5, $fn=120); // 簡略: 歯は別途加工想定
        cylinder(h=5, r=2, $fn=24);
    }
}
// --- ウォームホイール: モジュール1.5 40歯 ピッチ径60 ---
module worm_wheel() {
    difference() {
        cylinder(h=12, r=31.5, $fn=160);
        cylinder(h=14, r=4, $fn=24);
    }
}
// --- はずみ車リム: 外径180 内径150 幅10 ---
module flywheel_rim() {
    difference() {
        cylinder(h=10, r=90, $fn=180);
        cylinder(h=12, r=75, $fn=180);
    }
}
// --- 振り子おもり: φ90 x 20 鋼 (約1.0kg) ---
module bob() { cylinder(h=20, r=45, $fn=96); }

escape_wheel();
"""
with open(os.path.join(OUT, "主要部品.scad"), "w", encoding="utf-8") as f:
    f.write(scad)
print("saved: 主要部品.scad (参考コード・未実行)")
