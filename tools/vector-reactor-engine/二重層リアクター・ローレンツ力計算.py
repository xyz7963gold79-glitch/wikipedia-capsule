# -*- coding: utf-8 -*-
"""二重層ベクトル合成転換リアクター（重力加圧型）― ローレンツ力の代表値計算

第一層・第二層でのローレンツ力の働きを、代表値で計算する。
- 荷電粒子の旋回（ラーモア半径、回転周波数）
- E×Bドリフト速度
- j×B 体積力と、磁気圧勾配との対応
- 電磁結界リング／コイルが受ける反作用（磁気圧とフープ応力）
- 磁場を横切る流れの制動（運動起電力による誘導電流の抗力）と通過時間の比較
- ホールパラメータ（電子）
前提値はすべて置き値であり、実測ではない。
"""
import math

e = 1.602176634e-19      # C
me = 9.1093837e-31       # kg
amu = 1.66053906660e-27  # kg
mu0 = 4 * math.pi * 1e-7

def v_of_energy(m, E_eV):
    return math.sqrt(2 * E_eV * e / m)

def larmor(m, q, E_eV, B):
    v = v_of_energy(m, E_eV)
    return m * v / (abs(q) * B), v

print("=== 1. ラーモア半径（旋回半径） ===")
particles = [("電子", me, -e), ("H+ (プロトン)", 1.007 * amu, e),
             ("Ar+ (アルゴンイオン)", 39.948 * amu, e),
             ("H- (負イオン)", 1.008 * amu, -e)]
for name, m, q in particles:
    for E_eV in (10, 100, 1000):
        for B in (3.0,):
            r, v = larmor(m, q, E_eV, B)
            fc = abs(q) * B / (2 * math.pi * m)
            print(f"{name}: E={E_eV}eV B={B}T v={v:,.0f} m/s r_L={r*1000:.3f} mm 回転周波数={fc:.3g} Hz")
print()
print("磁場依存（Ar+, 100eV）:")
for B in (2.0, 3.0, 4.0, 12.0):
    r, v = larmor(39.948 * amu, e, 100, B)
    print(f" B={B}T r_L={r*1000:.2f} mm")
print("磁場依存（電子, 100eV）:")
for B in (2.0, 3.0, 4.0, 12.0):
    r, v = larmor(me, -e, 100, B)
    print(f" B={B}T r_L={r*1000:.4f} mm")

print()
print("=== 2. E×Bドリフト ===")
for E, B in ((450, 0.1), (1000, 0.5), (4500, 1.0), (100, 3.0)):
    print(f" E={E} V/m, B={B} T -> v_E = E/B = {E/B:,.0f} m/s")

print()
print("=== 3. j×B 体積力 ===")
for j in (1e4, 1e5, 1e6):
    for B in (3.0, 12.0):
        print(f" j={j:.0e} A/m2, B={B}T -> f = jB = {j*B:.3g} N/m3")
print(" 磁気圧勾配（登録値）43.8 MPa/m = 4.38e7 N/m3")
for B in (3.0, 12.0):
    j_need = 4.38e7 / B
    print(f" 勾配と釣り合う電流密度（B={B}T）: j = {j_need:.3g} A/m2")

print()
print("=== 4. 磁気圧とコイルのフープ応力（リング半径0.35m, 厚さ20mm） ===")
r_ring, t_ring = 0.35, 0.020
for B in (1.0, 2.0, 3.0, 4.0, 12.0):
    p = B * B / (2 * mu0)
    sigma = p * r_ring / t_ring
    # 円周1mあたりの外向き力の目安（圧力×投影面積/周長）: F/L = p * (2r) / (2*pi*r) * ... 簡易に p*r を張力として表示
    tension = p * r_ring  # N/m（軸方向単位長さあたりのフープ張力）
    print(f" B={B}T 磁気圧={p/1e6:.2f} MPa フープ応力={sigma/1e6:.0f} MPa フープ張力={tension/1e3:.0f} kN/m")

print()
print("=== 5. 磁場を横切る流れの制動 ===")
# 抗力の体積力 f = sigma * v * B^2（運動起電力による誘導電流が作る j×B 抗力）
# 制動の時定数 tau = rho / (sigma B^2)
mdot = 0.2968   # kg/s（公称単位・排気4.5km/sの登録値）
A_throat = 0.0491  # m2
v_ex = 4500.0
rho = mdot / (A_throat * v_ex)
print(f" 喉口の流れの密度（置き値）rho = {rho:.3g} kg/m3")
transit = 1.5 / v_ex
print(f" 喉部1.5mの通過時間 = {transit*1e3:.2f} ms")
for sigma in (0.1, 1.0, 10.0, 100.0):
    for B in (3.0,):
        tau = rho / (sigma * B * B)
        loss = 1 - math.exp(-transit / tau) if tau > 0 else 1.0
        print(f" 電気伝導度 sigma={sigma} S/m, B={B}T -> 制動時定数 tau={tau*1e3:.3g} ms, 通過中の速度損失の上限目安={loss*100:.1f}%")

print()
print("=== 6. ホールパラメータ（電子, B=3T） ===")
B = 3.0
omega_ce = e * B / me
print(f" 電子サイクロトロン角周波数 omega_ce = {omega_ce:.3g} rad/s")
for nu in (1e7, 1e8, 1e9):
    print(f" 衝突周波数 nu={nu:.0e} /s -> ホールパラメータ beta = {omega_ce/nu:.3g}")

print()
print("=== 7. 向きの保持と力への効き（既存の保持率の物差し） ===")
for ang in (20, 25, 30, 35, 45):
    th = math.radians(ang)
    keep = (1 + math.cos(th)) / 2  # 円錐一様分布の軸方向運動量保持率（従来文書の置き方と同系）
    print(f" 広がり半角 {ang}度 -> 保持率 {keep:.3f}")
print(" 公称の力（悲観耐性改良, 排気4.5km/s）: 公称運転点 1,269N / 悲観保証 1,029N")
print(" 制動損失が段効率へ上乗せされる場合の感度（力は噴流動力に比例して痩せる置き方）:")
for loss in (0.0, 0.05, 0.10, 0.20):
    print(f"  制動損失 {loss*100:.0f}% -> 公称 {1269*(1-loss):,.0f} N / 保証 {1029*(1-loss):,.0f} N")
