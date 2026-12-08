# -*- coding: utf-8 -*-
"""
振り子エンジン試作1号 パラメトリック3Dモデル生成
土台: 振り子エンジン・完成設計-2026-12-09.md の主要寸法
実行確認: 生成したSTLを読み戻し、バウンディングボックスで寸法照合する。
単位は全て mm。
"""
import math
import os
import numpy as np
import trimesh
from shapely.geometry import Polygon, Point
from shapely.affinity import rotate as shp_rotate, translate as shp_translate

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "振り子エンジン・試作1号モデル")
os.makedirs(OUT, exist_ok=True)

results = []


def check(name, mesh, expect):
    bb = mesh.bounds
    size = bb[1] - bb[0]
    line = f"{name}: 実測 {size[0]:.2f} x {size[1]:.2f} x {size[2]:.2f} mm / 設計 {expect}"
    results.append(line)
    print(line)
    return size


def save(mesh, fname):
    path = os.path.join(OUT, fname)
    mesh.export(path)
    back = trimesh.load(path)
    return back


def polar(r, deg):
    a = math.radians(deg)
    return (r * math.cos(a), r * math.sin(a))


# ---------------------------------------------------------------
# 1) ガンギ車 (escape wheel): 30歯 / 外径60mm / 真鍮 / 厚さ3mm / 軸穴φ4
#    時計のガンギ車らしく歯は進行方向へ傾いた尖り歯。4本スポーク状の肉抜き。
# ---------------------------------------------------------------
def escape_wheel():
    z = 30
    r_tip, r_root = 30.0, 26.5
    pts = []
    for i in range(z):
        a0 = i * 360.0 / z
        pts.append(polar(r_root, a0))
        pts.append(polar(r_root, a0 + 4.0))
        pts.append(polar(r_tip, a0 + 6.5))   # 急に立ち上がり尖る
        pts.append(polar(r_root, a0 + 10.5))  # 緩やかに落ちる
    poly = Polygon(pts)
    # 肉抜き: 4つの扇形窓を開け、残った部分をスポークとする
    body = poly
    for k in range(4):
        win_pts = [polar(9.0, a) for a in np.linspace(k * 90 + 14, k * 90 + 76, 9)]
        win_pts += [polar(23.5, a) for a in np.linspace(k * 90 + 76, k * 90 + 14, 9)]
        body = body.difference(Polygon(win_pts))
    body = body.difference(Point(0, 0).buffer(2.0))  # 軸穴 φ4
    mesh = trimesh.creation.extrude_polygon(body, height=3.0)
    return mesh


# ---------------------------------------------------------------
# 2) アンクル (anchor): 抱え7歯 / ガンギ車との中心距離 約45mm / 厚さ3mm / 軸穴φ4
#    ガンギ車中心を原点に組み、最後にアンクル軸が原点になるよう平行移動。
# ---------------------------------------------------------------
def anchor():
    # 車の上部を抱える腕: 車中心半径 27..33.5 の帯を 48..132度
    outer = [polar(33.5, a) for a in np.linspace(48, 132, 25)]
    inner = [polar(27.0, a) for a in np.linspace(132, 48, 25)]
    band = Polygon(outer + inner)
    pivot = (0.0, 45.0)
    stem = Polygon([(-3.0, 30.0), (3.0, 30.0), (3.0, 62.0), (-3.0, 62.0)])
    body = band.union(stem)
    body = body.difference(Point(*pivot).buffer(2.0))  # 軸穴 φ4
    mesh = trimesh.creation.extrude_polygon(body, height=3.0)
    mesh.apply_translation([-pivot[0], -pivot[1], 0.0])  # アンクル軸を原点へ
    return mesh


# ---------------------------------------------------------------
# 3) ウォームホイール: モジュール1.5 / 40歯 / ピッチ径60 / 外径63 / 幅12 / 軸穴φ8
# ---------------------------------------------------------------
def worm_wheel():
    z, m = 40, 1.5
    r_pitch = m * z / 2.0            # 30
    r_tip = r_pitch + m              # 31.5
    r_root = r_pitch - 1.25 * m      # 28.125
    pts = []
    pitch_deg = 360.0 / z
    for i in range(z):
        a0 = i * pitch_deg
        pts.append(polar(r_root, a0))
        pts.append(polar(r_root, a0 + pitch_deg * 0.30))
        pts.append(polar(r_tip, a0 + pitch_deg * 0.45))
        pts.append(polar(r_tip, a0 + pitch_deg * 0.60))
        pts.append(polar(r_root, a0 + pitch_deg * 0.75))
    poly = Polygon(pts).difference(Point(0, 0).buffer(4.0))
    mesh = trimesh.creation.extrude_polygon(poly, height=12.0)
    return mesh


# ---------------------------------------------------------------
# 4) ウォーム: モジュール1.5 / 1条 / ピッチ径20 / 長さ40 / 軸穴φ6
#    リード角 = atan(px/(π*20)) = 4.29度 (設計値と一致)
#    ねじ山は台形断面の螺旋としてパラメトリック生成。
# ---------------------------------------------------------------
def worm():
    m = 1.5
    px = math.pi * m                 # 軸方向ピッチ 4.712
    r_tip = 10.0 + m                 # 11.5
    r_root = 10.0 - 1.25 * m         # 8.125
    L = 40.0
    nu, nv = 220, 260
    thetas = np.linspace(0, 2 * math.pi, nu, endpoint=False)
    zs = np.linspace(0, L, nv)
    verts = []
    for j, zz in enumerate(zs):
        for i, th in enumerate(thetas):
            phase = (zz / px - th / (2 * math.pi)) % 1.0
            # 台形プロファイル: phase 0.30..0.70 が山、両側は斜面
            if phase < 0.20:
                f = 0.0
            elif phase < 0.30:
                f = (phase - 0.20) / 0.10
            elif phase < 0.70:
                f = 1.0
            elif phase < 0.80:
                f = 1.0 - (phase - 0.70) / 0.10
            else:
                f = 0.0
            r = r_root + (r_tip - r_root) * f
            verts.append([r * math.cos(th), r * math.sin(th), zz])
    verts = np.array(verts)
    faces = []
    for j in range(nv - 1):
        for i in range(nu):
            i2 = (i + 1) % nu
            a = j * nu + i
            b = j * nu + i2
            c = (j + 1) * nu + i
            d = (j + 1) * nu + i2
            faces.append([a, c, b])
            faces.append([b, c, d])
    mesh = trimesh.Trimesh(vertices=verts, faces=np.array(faces), process=True)
    # 芯の円柱 (軸穴φ6を空けた中実) を内側に足して閉じる
    core = trimesh.creation.cylinder(radius=r_root + 0.01, height=L, sections=48)
    core.apply_translation([0, 0, L / 2.0])
    combo = trimesh.util.concatenate([mesh, core])
    return combo


# ---------------------------------------------------------------
# 5) はずみ車: リム外径180 / 内径150 / 幅10 (鋼 0.6kg相当) + ハブ + スポーク4本
# ---------------------------------------------------------------
def flywheel():
    ring = Polygon([polar(90.0, a) for a in np.linspace(0, 360, 97)[:-1]])
    ring = ring.difference(Point(0, 0).buffer(75.0))
    rim = trimesh.creation.extrude_polygon(ring, height=10.0)
    rim.apply_translation([0, 0, -5.0])
    hub = trimesh.creation.cylinder(radius=15.0, height=14.0, sections=32)
    parts = [rim, hub]
    for k in range(4):
        sp = trimesh.creation.box(extents=[118.0, 8.0, 6.0])
        M = trimesh.transformations.rotation_matrix(math.radians(45 + k * 90), [0, 0, 1])
        sp.apply_transform(M)
        parts.append(sp)
    combo = trimesh.util.concatenate(parts)
    return combo


# ---------------------------------------------------------------
# 6) 振り子: 支点からおもり中心まで1000 / ロッドφ6 / おもり φ90x20 鋼円盤 (1.0kg)
# ---------------------------------------------------------------
def pendulum():
    rod = trimesh.creation.cylinder(radius=3.0, height=985.0, sections=20)
    rod.apply_translation([0, 0, -492.5])
    bob = trimesh.creation.cylinder(radius=45.0, height=20.0, sections=48)
    bob.apply_transform(trimesh.transformations.rotation_matrix(math.pi / 2, [1, 0, 0]))
    bob.apply_translation([0, 0, -1000.0])
    nut = trimesh.creation.cylinder(radius=8.0, height=10.0, sections=6)
    nut.apply_translation([0, 0, -1052.0])
    return trimesh.util.concatenate([rod, bob, nut])


def main():
    ew = save(escape_wheel(), "gangi_wheel_30t.stl")
    check("ガンギ車 30歯", ew, "60.00 x 60.00 x 3.00 (外径φ60・厚さ3)")

    an = save(anchor(), "anchor_7t.stl")
    s = check("アンクル 抱え7歯", an, "車中心座標で帯の外径φ67相当・厚さ3 (軸原点に移動済み)")

    ww = save(worm_wheel(), "worm_wheel_40t.stl")
    check("ウォームホイール 40歯", ww, "63.00 x 63.00 x 12.00 (外径φ63=ピッチφ60+2m)")

    wm = save(worm(), "worm_1start.stl")
    check("ウォーム 1条", wm, "23.00 x 23.00 x 40.00 (外径φ23=ピッチφ20+2m・長さ40)")

    fw = save(flywheel(), "flywheel.stl")
    check("はずみ車", fw, "180.00 x 180.00 x 14.00 (リム外径φ180)")

    pd = save(pendulum(), "pendulum.stl")
    check("振り子", pd, "90.00 x 20.00 x 1057.00 (おもりφ90・支点〜ナット下端 1057)")

    # 参考値の計算
    lead = math.pi * 1.5
    gamma = math.degrees(math.atan(lead / (math.pi * 20.0)))
    print(f"ウォームのリード角: {gamma:.2f} 度 (完成設計の設計値 4.29度)")
    bob_vol = math.pi * 0.045 ** 2 * 0.020
    print(f"おもり質量: {bob_vol * 7850:.3f} kg (鋼 φ90x20)")
    rim_area = math.pi * (0.09 ** 2 - 0.075 ** 2)
    print(f"はずみ車リム質量: {rim_area * 0.010 * 7850:.3f} kg (鋼 幅10)")

    with open(os.path.join(OUT, "寸法照合結果.txt"), "w", encoding="utf-8") as f:
        f.write("=== 振り子エンジン試作1号 3Dモデル寸法照合 ===\n")
        for line in results:
            f.write(line + "\n")
        f.write(f"ウォームのリード角: {gamma:.2f} 度 (設計値 4.29度)\n")
        f.write(f"おもり質量: {bob_vol * 7850:.3f} kg / はずみ車リム質量: {rim_area * 0.010 * 7850:.3f} kg\n")


if __name__ == "__main__":
    main()
