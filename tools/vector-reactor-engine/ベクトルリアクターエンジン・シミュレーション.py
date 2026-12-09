# -*- coding: utf-8 -*-
"""ベクトルリアクターエンジン ― 検証と改良版シミュレーション

設計文（原文）の数字を再計算して照合し、改良案A（進行波型磁場・DBD・
多極コイル・ハルバッハシールド・核融合直結）と改良案B（磁気ミラー・
ノズル・多相位相制御）の要点を取り入れた改良版を再計算する。
物理定数: mu0 = 4*pi*1e-7 H/m, c = 299792458 m/s
"""
import math

mu0 = 4.0 * math.pi * 1e-7
c = 299792458.0

print("=" * 70)
print("第1部 原文の数字の再計算と照合")
print("=" * 70)

# --- 空洞 ---
L, D = 60.0, 12.0
r = D / 2.0
V = math.pi * r**2 * L
print(f"空洞体積 pi*6^2*60 = {V:.1f} m3  (原文 約6786)")

# --- 磁気圧 ---
B = 20.0
p_mag = B**2 / (2 * mu0)
print(f"磁気圧 B^2/(2mu0), B=20T = {p_mag/1e6:.2f} MPa  (原文 約159.2)")

p_plasma = 1.04e6
print(f"磁気圧/プラズマ圧 = {p_mag/p_plasma:.1f} 倍  (原文 約153倍)")
print(f"ベータ値 beta = {p_plasma/p_mag:.4f}")

# --- 蓄積磁気エネルギー ---
U = p_mag * V
print(f"蓄積エネルギー u*V = {U:.3e} J = {U/1e12:.3f} TJ  (原文 約1.08 TJ)")
print(f"1秒放出時の電力 = {U/1e9:.0f} GW  (原文 約1080 GW)")
print(f"TNT換算 = {U/4.184e9:.0f} t  (クエンチ時の放出規模の目安)")

# --- 喉部の勾配 ---
for Lt in (5.0, 10.0, 60.0):
    print(f"喉部 {Lt:.0f} m の勾配 = {p_mag/Lt/1e6:.2f} MPa/m")

# --- 喉部面積と電力密度 ---
A_th = math.pi * 3.0**2
P_flow = 127.9e6
print(f"喉部面積 pi*3^2 = {A_th:.2f} m2  (原文 約28.3)")
print(f"単位面積電力 = {P_flow/A_th/1e6:.2f} MW/m2  (原文 約4.5)")

# --- アバランシェ増倍 ---
for n in (2, 5, 10):
    print(f"e^{n} = {math.exp(n):.1f} 倍")

# --- 光子推力 ---
F_ph_ideal = 73.0e6 / c
print(f"光子推力 73.0MW/c = {F_ph_ideal:.4f} N  (原文 約0.195 N)")
print(f"  原文0.195Nは理想値の {0.195/F_ph_ideal*100:.0f} % に相当")

# --- マイクロ波推力 ---
F_mw_ideal = 10.0e6 / c
print(f"マイクロ波推力 10MW/c = {F_mw_ideal:.4f} N  (原文 約0.030 N)")

# --- 磁気帆 (1 AU 太陽風) ---
n_sw = 5.0e6        # /m3 (5 /cm3)
v_sw = 400e3        # m/s
m_p = 1.6726e-27
p_sw = n_sw * m_p * v_sw**2
A_mag = math.pi * (10.0e3)**2
F_mag = p_sw * A_mag
print(f"太陽風動圧 (n=5/cm3, v=400km/s) = {p_sw*1e9:.2f} nPa")
print(f"磁気帆推力 動圧*pi*(10km)^2 = {F_mag:.3f} N  (原文 約0.42 N)")

# --- 合計とベクトル合成 ---
tot_orig = 0.195 + 0.030 + 0.42
tot_ideal = F_ph_ideal + F_mw_ideal + F_mag
print(f"1AU合計 (原文の部品値) = {tot_orig:.3f} N  (原文 約0.645)")
print(f"1AU合計 (理想値で再計算) = {tot_ideal:.3f} N")
print(f"深宇宙 (原文の部品値) = {0.195+0.030:.3f} N  (原文 約0.225)")
print(f"深宇宙 (理想値) = {F_ph_ideal+F_mw_ideal:.3f} N")
th = math.radians(10.0)
print(f"10度傾斜: 推力 {tot_orig*math.cos(th):.3f} N / 揚力成分 {tot_orig*math.sin(th):.3f} N"
      f"  (原文 0.635 / 0.112)")

print()
print("=" * 70)
print("第2部 改良版の再計算")
print("=" * 70)
print("前提: 一次電源は改良版プラズマ核融合炉 (核融合出力81MW, 熱94MW,")
print("発電総量37MW, 正味 +7〜+28MW) に直結する (改良案A)。")
print("排熱 = 熱出力94MW - 発電37MW = 57MW を光子放射に使う。")

P_heat = 57.0e6
F_ph2 = P_heat / c
F_mw2 = 10.0e6 / c
tot2 = F_ph2 + F_mw2 + F_mag
print(f"光子推力 57MW/c = {F_ph2:.3f} N")
print(f"マイクロ波推力 10MW/c = {F_mw2:.3f} N")
print(f"磁気帆推力 (1AU) = {F_mag:.3f} N")
print(f"改良版 1AU合計 = {tot2:.3f} N")
print(f"改良版 深宇宙合計 = {F_ph2+F_mw2:.3f} N")
print(f"10度傾斜: 推力 {tot2*math.cos(th):.3f} N / 揚力成分 {tot2*math.sin(th):.3f} N")

# --- 任意モード: 核融合アルファ粒子の直接排気 ---
P_alpha = 81.0e6 * 0.20          # D-T出力の約20%がアルファ
v_alpha = math.sqrt(2 * 3.5e6 * 1.602e-19 / (4 * 1.6605e-27))
F_alpha = P_alpha / v_alpha
mdot_alpha = 2 * P_alpha / v_alpha**2
print(f"アルファ排気 (任意モード): 出力 {P_alpha/1e6:.1f} MW, "
      f"速度 {v_alpha:.2e} m/s, 推力 {F_alpha:.2f} N, "
      f"燃料消費 {mdot_alpha*86400*365:.1f} kg/年")

# --- 構造質量の下限 (ビリアル評価) ---
for sigma_GPa in (0.5, 1.0):
    M_min = 8000.0 * U / (sigma_GPa * 1e9)
    print(f"磁場構造質量の下限目安 (許容応力{sigma_GPa}GPa) = {M_min:,.0f} kg "
          f"= {M_min/1000:,.0f} t")

M_ship = 1.0e7  # 10,000 t を仮定
a = tot2 / M_ship
print(f"質量10,000t仮定の加速度 = {a:.2e} m/s2, 1年のΔv = {a*86400*365:.2f} m/s")

# --- 大気中モード (進行波誘導+DBD) の上限評価 ---
rho_air = 1.2
A = A_th
for P_MW, eff, label in ((127.9, 1.00, "原文電力・結合100%(理想上限)"),
                         (127.9, 0.01, "原文電力・結合1%"),
                         (127.9, 0.001, "原文電力・結合0.1%"),
                         (37.0, 0.01, "核融合直結37MW・結合1%")):
    Pk = P_MW * 1e6 * eff
    v = (2 * Pk / (rho_air * A)) ** (1.0 / 3.0)
    F = rho_air * A * v**2
    print(f"大気モード {label}: 空気流速 {v:.0f} m/s, 推力 {F:,.0f} N "
          f"(支えられる質量 {F/9.80665:,.0f} kg)")
print(f"参考: 質量10,000tの重量 = {M_ship*9.80665:,.0f} N")
