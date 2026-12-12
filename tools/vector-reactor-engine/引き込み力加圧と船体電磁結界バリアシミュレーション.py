#!/usr/bin/env python3
"""引き込み力加圧と船体全体の多重電磁結界バリア - 設計計算
静止体が地球中心へ引き込まれ続ける力(=支えが受け止める荷重)を面積比で集中して高圧化し、
船体全体の多重電磁結界バリアで高圧を保持して勾配を作る仕組みの物差し計算。
保存則の内側: 圧力差はエネルギーの源ではなく、保持・集中・整流の仕組み。
力/電力の天井は排気速度と効率が決める。一体上昇の割合や可否判定は含まない。"""
import math

g0 = 9.80665
mu0 = 4 * math.pi * 1e-7
M_ship = 5.0e7            # 50,000 t (kg)
W = M_ship * g0           # 地上での重量 N
N_unit = 1200
F_unit = 408_800.0        # 1基の受け持ち荷重 N (登録済み構成)
A_panel = 9.0             # 1基の受け持ち面積 m2
A_throat = math.pi * 0.25**2 / 4   # 喉口面積 (径0.25m)
A_throat_all = A_throat * N_unit
A_bottom = 300 * 36       # 艦底盤面積 m2
# 船体表面積: 全長400m・全幅59mを円筒 (r=29.5m) で近似
r_hull, L_hull = 29.5, 400.0
A_hull = 2 * math.pi * r_hull * L_hull + 2 * math.pi * r_hull**2

print("=== 0. 土台 (登録済み構成との照合) ===")
print(f"船体質量 {M_ship:,.0f} kg, 地上重量 W = {W:.3e} N")
print(f"1基受け持ち {F_unit:,.0f} N x {N_unit} 基 = {F_unit*N_unit:.3e} N (Wとの差 {(F_unit*N_unit-W)/W*100:+.2f}%)")
print(f"喉口面積 {A_throat:.4f} m2/基, 全基 {A_throat_all:.1f} m2")
print(f"艦底盤 {A_bottom:,} m2, 艦底平均面圧 {W/A_bottom/1e3:.1f} kPa")
print(f"船体表面積 (円筒近似) {A_hull:,.0f} m2, 全表面平均では {W/A_hull/1e3:.2f} kPa")

print("\n=== 1. 引き込み力による加圧: 状態ごと ===")
print("--- (a) 地上に静止し、支えが重量を受け止める状態 ---")
ratio = A_panel / A_throat
print(f"圧力集中比 (受け持ち9m2 -> 喉口) {ratio:.0f} 倍")
print(f"艦底平均 {W/A_bottom/1e3:.1f} kPa -> 喉口集中圧 {F_unit/A_throat/1e6:.2f} MPa (登録値 8.33 MPa)")
print("段階: 重量 -> 艦底平均面圧 -> 1基の受け持ち荷重 -> 面積比で喉口へ集中")
print("--- (b) 係留・支持された状態 (支えが重量の割合 f を受け持つ) ---")
for f in (1.0, 0.5, 0.25, 0.1):
    print(f"f={f:g}: 支え荷重 {f*W:.3e} N, 喉口集中圧 {f*F_unit/A_throat/1e6:.2f} MPa")
print("--- (c) 高度で静止保持される状態 (周回ではなく支えられる場合) ---")
GM = 3.986e14
R_e = 6.371e6
for name, h in (("高度400km", 4.0e5), ("静止軌道高度", 3.5786e7)):
    gh = GM / (R_e + h)**2
    Wh = M_ship * gh
    print(f"{name}: g={gh:.3f} m/s2, 支え荷重 {Wh:.3e} N (地上の {Wh/W*100:.1f}%), "
          f"喉口集中圧 {Wh/A_throat_all/1e6:.3f} MPa")
print("※ 静止軌道を周回する自由落下の静止衛星は (d) であり、支え荷重は立たない")
print("--- (d) 軌道上・自由落下 ---")
r_leo = R_e + 4.0e5
da = 2 * GM * L_hull / r_leo**3     # 全長400mの両端の潮汐加速度差
F_tidal = M_ship * da / 8           # 一様な棒の内部張力の最大値の物差し
print(f"高度400km: 潮汐加速度差 {da:.2e} m/s2, 内部張力の物差し {F_tidal:,.0f} N "
      f"(地上重量の {F_tidal/W:.1e}) -> 引き込み力の加圧は事実上消える")
for T in (1e5, 1e6, 1e7):
    print(f"係留張力 {T:.0e} N を別に立てた場合: 喉口圧 {T/A_throat_all/1e3:.1f} kPa")
print("軌道上では磁気圧で加圧し直すのが登録済みの使い分け (宇宙空間推進用 25073119)")
print("--- (e) 圧力集中の上限 (材料と構造) ---")
for p_MPa in (8.33, 20, 50, 100):
    p = p_MPa * 1e6
    for sig, name in ((250e6, "鋼・許容250MPa"), (1000e6, "複合材・許容1GPa")):
        t = p * 0.125 / sig
        print(f"集中圧 {p_MPa:g} MPa, {name}: 喉口リング (r=0.125m) 必要厚さ {t*1000:.1f} mm")
    print()

print("\n=== 2. 磁気圧の物差し B^2/(2*mu0) ===")
for B in (0.05, 0.1, 0.124, 0.2, 0.338, 0.5, 1, 2, 4, 8, 12, 20):
    p = B**2 / (2 * mu0)
    print(f"B={B:g} T: 磁気圧 {p/1e6:.4f} MPa ({p/1e3:.1f} kPa)")
B_need_bottom = math.sqrt(2 * mu0 * W / A_bottom)
B_need_hull = math.sqrt(2 * mu0 * W / A_hull)
print(f"艦底平均面圧 {W/A_bottom/1e3:.1f} kPa に要する磁場 {B_need_bottom:.3f} T (登録値 0.338 T)")
print(f"全表面平均 {W/A_hull/1e3:.2f} kPa に要する磁場 {B_need_hull:.3f} T")

print("\n=== 3. 船体全体バリアの規模 ===")
print(f"対象表面積 {A_hull:,.0f} m2, 結界の厚さ (置き値) 0.5 m の殻で計算")
for B in (0.124, 0.338, 0.5, 1.0):
    p = B**2 / (2 * mu0)
    E = p * A_hull * 0.5
    line = f"B={B:g} T: 磁気圧 {p/1e3:.1f} kPa, 蓄積エネルギー {E:.2e} J ({E/1e9:.1f} GJ)"
    for sig, rho, name in ((250e6, 7800, "鋼250MPa"), (1000e6, 1600, "複合材1GPa")):
        t = p * r_hull / sig
        line += f" | {name} 拘束厚 {t*1000:.1f} mm・質量 {A_hull*t*rho/1e3:,.0f} t"
    print(line)
    for dens in (5e3, 20e3):
        print(f"    巻線系の蓄積エネルギー/質量を {dens/1e3:g} kJ/kg (置き値) とすると巻線系質量 {E/dens/1e3:,.0f} t")
print("--- 艦底だけの局所バリア (登録済みの形) ---")
for B in (0.338, 0.5, 1.0):
    p = B**2 / (2 * mu0)
    E = p * A_bottom * 0.5
    print(f"B={B:g} T: 面圧 {p/1e3:.1f} kPa, 艦底 {A_bottom:,} m2 での力 {p*A_bottom:.3e} N "
          f"(重量の {p*A_bottom/W:.2f} 倍), 蓄積エネルギー {E:.2e} J")
print("--- 冷凍の桁 (超伝導を前提とした置き値) ---")
for leak in (0.05, 0.5):
    q = leak * A_hull
    print(f"冷表面への熱漏れ {leak:g} W/m2 x {A_hull:,.0f} m2 = {q/1e3:.0f} kW (低温側), "
          f"冷凍機効率1/300 (置き値) で入力 {q*300/1e6:.1f} MW級")

print("\n=== 4. 圧力差の天井 ===")
print("圧力差が効く範囲: 保持 (高圧を逃がさない), 集中 (面積比), 整流 (向きを揃える)")
print("天井1 磁場: 船体規模で現実的な 0.1-1 T -> 磁気圧 4-398 kPa。局所コイル 2-4 T -> 1.6-6.4 MPa")
print(f"天井2 材料: 喉口集中圧は現在 8.33 MPa。リング厚さは圧力に比例して増える (第1(e)節)")
print("天井3 電源と流れ: 下流が真空なら、上流圧を上げても力/電力は排気速度と効率で決まる")
eta = 0.67
for ve in (2000, 4500, 10000):
    print(f"排気 {ve/1000:g} km/s, 効率{eta:.0%}: 力/電力 = {2*eta/ve*1e6:.0f} N/MW (圧力差では変わらない)")
print("つまり圧力差を大きくするほど保持・整流は良くなるが、力その物の天井は別にある")

print("\n=== 5. リアクターとの接続と電源 ===")
regen_unit = 106e3    # 1基の回生の下限設計値 (位置づけ改訂の読み替え)
print(f"回生の下限 {regen_unit/1e3:.0f} kW/基 x {N_unit} 基 = {regen_unit*N_unit/1e6:.0f} MW")
print("バリアの定常の食い分は主に冷凍入力と制御 (第3節の桁) で、回生の積み上げの内側に置ける")
print("2段循環は帰還利得 g<=0.1 の制御 (点火維持・負荷追従) として接続し、増し分は計上しない")
print("退避: バリアが切れても 1,200 基は単独運転を続ける (バリアは上乗せであり単一障害点にしない)")

print("\n=== 6. 卓上・小型モデルでの判定数字 ===")
for m in (10, 100):
    F = m * g0
    print(f"重り {m} kg を 1 cm2 へ集中: {F/1e-4/1e6:.2f} MPa (圧力集中の実測の土台)")
for B in (0.1, 0.2, 0.338, 0.5):
    p = B**2 / (2 * mu0)
    print(f"小型バリア B={B:g} T, 面積0.01 m2: 理想面圧 {p/1e3:.1f} kPa, 力 {p*0.01:.0f} N")
print("判定: 実測の面圧が B^2/(2mu0) の 50% 以上、保持の漏れが時間で測れる事、")
print("直交変調の有無で流れの向き (E×B ドリフト) が変わる事をプローブで示せる事")
