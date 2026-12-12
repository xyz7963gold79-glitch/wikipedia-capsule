#!/usr/bin/env python3
"""引き込み力加圧と多重電磁結界バリア【艦底部版】 - 設計計算
多重電磁結界バリアを船体全体 (表面積約79,600 m2) から艦底部のみ
(艦底盤 300 m x 36 m = 10,800 m2) へ縮小した改良版の物差し計算。
土台の登録値 (1基の受け持ち荷重408.8kN、圧力集中比183倍、喉口集中圧8.33MPa、
艦底平均面圧45.4kPa、面圧に要する磁場0.338T、船体全体1Tで蓄積15.8GJ) との
照合を先に行い、全体版と艦底部版を同じ物差しで比べる。
圧力差はエネルギー勾配を作成し、高圧方向へ推力と揚力を生み出す仕組みの中心。
一体上昇の割合や可否判定は含まない。"""
import math

g0 = 9.80665
mu0 = 4 * math.pi * 1e-7
M_ship = 5.0e7            # 50,000 t (kg)
W = M_ship * g0           # 地上での重量 N
N_unit = 1200
F_unit = 408_800.0        # 1基の受け持ち荷重 N (登録済み構成)
A_panel = 9.0             # 1基の受け持ち面積 m2
A_throat = math.pi * 0.25**2 / 4
A_bottom = 300 * 36       # 艦底盤面積 m2
P_bottom = 2 * (300 + 36)  # 艦底盤の周長 m
r_hull, L_hull = 29.5, 400.0
A_hull = 2 * math.pi * r_hull * L_hull + 2 * math.pi * r_hull**2
t_shell = 0.5             # 結界の厚さ (置き値) m


def u_mag(B):
    return B**2 / (2 * mu0)   # 磁気圧 = 蓄積エネルギー密度 Pa = J/m3


print("=== 0. 土台 (登録済み構成との照合) ===")
print(f"地上重量 W = {W:.3e} N, 艦底平均面圧 {W/A_bottom/1e3:.1f} kPa (登録値 45.4)")
print(f"1基受け持ち {F_unit:,.0f} N, 集中比 {A_panel/A_throat:.0f} 倍 (登録値 183), "
      f"喉口集中圧 {F_unit/A_throat/1e6:.2f} MPa (登録値 8.33)")
print(f"船体表面積 (円筒近似) {A_hull:,.0f} m2 (登録値 約79,600)")
B_need = math.sqrt(2 * mu0 * W / A_bottom)
print(f"艦底平均面圧に要する磁場 {B_need:.3f} T (登録値 0.338)")
E_hull_1T = u_mag(1.0) * A_hull * t_shell
print(f"船体全体 1T の蓄積エネルギー {E_hull_1T/1e9:.1f} GJ (登録値 15.8)")

print("\n=== 1. 面積の縮小と単純比例 ===")
ratio = A_bottom / A_hull
print(f"艦底部 {A_bottom:,} m2 / 船体全体 {A_hull:,.0f} m2 = {ratio*100:.1f}% "
      f"(面積は {1/ratio:.2f} 分の 1)")
print(f"艦底盤の周長 {P_bottom} m")

print("\n=== 2. 端部の効果 (比例通りにならない部分) ===")
V_hull = A_hull * t_shell + (2 * 2 * math.pi * r_hull) * t_shell**2
V_bottom = A_bottom * t_shell + P_bottom * t_shell**2
print(f"殻体積 船体全体 {V_hull:,.0f} m3 (端部項 +{(V_hull-A_hull*t_shell)/(A_hull*t_shell)*100:.2f}%)")
print(f"殻体積 艦底部   {V_bottom:,.0f} m3 (端部項 +{(V_bottom-A_bottom*t_shell)/(A_bottom*t_shell)*100:.1f}%)")
print(f"体積比 {V_bottom/V_hull*100:.1f}% (面積比 {ratio*100:.1f}% より端部ぶん大きい)")
for delta in (0.5, 1.0):
    A_eff = (300 - 2 * delta) * (36 - 2 * delta)
    print(f"フリンジ幅 {delta:g} m: 実効面積 {A_eff:,.0f} m2 "
          f"({(A_eff-A_bottom)/A_bottom*100:+.1f}%)")
A_coil = 302 * 38
print(f"対策: コイルを盤の外へ片側1m張り出すと対象 {A_coil:,} m2 "
      f"(盤より {(A_coil-A_bottom)/A_bottom*100:+.1f}%)")
for depth in (1.0, 2.0):
    A_skirt = P_bottom * depth
    print(f"縁スカート深さ {depth:g} m: 追加面積 {A_skirt:,.0f} m2 "
          f"(盤の {A_skirt/A_bottom*100:+.1f}%), 漏れの経路はそのぶん長くなる")
A_band = P_bottom * 2.0 - 4 * 2.0 * 2.0
for k in (1.3, 1.5):
    extra = u_mag(0.338) * (k**2 - 1) * A_band * t_shell
    E_base = u_mag(0.338) * V_bottom
    print(f"縁増強 x{k:g} (帯 {A_band:,.0f} m2): 追加 {extra/1e6:.0f} MJ "
          f"(0.338T の艦底部全体 {E_base/1e9:.2f} GJ の {extra/E_base*100:+.1f}%)")

print("\n=== 3. 全体版と艦底部版の比較 (同じ磁場) ===")
FIXED_MASS = 5.0   # 制御・ダンプ・フィードスルーの固定分 (置き値) t
for B in (0.338, 0.5, 1.0):
    p = u_mag(B)
    for name, A, V in (("全体", A_hull, V_hull), ("艦底部", A_bottom, V_bottom)):
        E = p * V
        line = f"B={B:g}T {name}: 磁気圧 {p/1e3:.1f} kPa, 蓄積 {E/1e9:.2f} GJ"
        for sig, rho, mname in ((250e6, 7800, "鋼"), (1000e6, 1600, "複合材")):
            t = p * r_hull / sig
            edge = V / (A * t_shell)
            mass = A * t * rho * edge / 1e3
            line += f" | {mname}拘束 {mass:,.0f} t"
        line += f" | 巻線系 {E/20e3/1e3:,.0f}~{E/5e3/1e3:,.0f} t"
        print(line)
    print()
print(f"固定分 (置き値) 制御・ダンプ等 {FIXED_MASS:g} t は面積に比例せず両版に同じだけ乗る")

print("\n=== 4. 同じ予算を艦底部へ集中した場合 ===")
for B_ref in (0.338, 1.0):
    E_budget = u_mag(B_ref) * V_hull
    u_new = E_budget / V_bottom
    B_new = math.sqrt(2 * mu0 * u_new)
    print(f"全体版 {B_ref:g}T の蓄積 {E_budget/1e9:.1f} GJ を艦底部へ: "
          f"B = {B_new:.2f} T, 磁気圧 {u_new/1e3:.0f} kPa "
          f"(艦底平均面圧の {u_new/(W/A_bottom):.1f} 倍, 圧力は {u_new/u_mag(0.338):.1f} 倍)")
print("拘束・巻線の質量は蓄積エネルギーに比例する物差しでは同じ予算のまま (面積と磁場の交換)")

print("\n=== 5. 冷凍の桁 ===")
for name, A in (("全体", A_hull), ("艦底部", A_bottom)):
    for leak in (0.05, 0.5):
        q = leak * A
        print(f"{name}: 熱漏れ {leak:g} W/m2 x {A:,.0f} m2 = {q/1e3:.1f} kW (低温側), "
              f"入力換算 {q*300/1e6:.2f} MW級")
print("固定分: 冷凍機・制御の最小規模 (置き値) 0.05 MW級が別に乗るため、"
      "艦底部版の冷凍は面積比どおりには下がらない")

print("\n=== 6. 区画分割と退避 ===")
n_sec = 25
for B in (0.338, 0.905):
    E_sec = u_mag(B) * V_bottom / n_sec
    print(f"{n_sec} 区画 (12m x 36m) B={B:g}T: 1区画の蓄積 {E_sec/1e6:.0f} MJ, "
          f"1区画喪失で残り {(n_sec-1)/n_sec*100:.0f}%, "
          f"その下のモジュール {N_unit//n_sec} 基が絞りの対象")
print("バリア全喪失時は登録済みのモジュール単独運転へ退避 (バリアは上乗せ)")

print("\n=== 7. 端部の力の偏り ===")
p = u_mag(0.338)
A_edge = P_bottom * 0.5
F_edge = p * A_edge
print(f"0.338T: 縁の帯 (周長 {P_bottom} m x 幅0.5 m = {A_edge:,.0f} m2) の力の総量 "
      f"{F_edge/1e6:.1f} MN (対称なら横向きは打ち消し合う)")
print(f"1% の非対称が残ると横向き {F_edge*0.01/1e3:,.0f} kN "
      f"(1基の取り付け荷重 {F_unit/1e3:.0f} kN と同じ桁) -> 区画を対で制御する理由")

print("\n=== 8. 圧力差を大きく作る限界の動き ===")
print(f"磁場の保持: 同じ蓄積予算で保持できる圧力差は {u_mag(0.905)/u_mag(0.338):.1f} 倍 "
      f"(45.5 kPa -> {u_mag(0.905)/1e3:.0f} kPa)")
print("材料と壁熱: モジュール側の喉口集中 (8.33 MPa) は艦底部版でも同じ土台")
print("電源と流れ: 冷凍の食い分が 1.2~12 MW級 -> 0.16~1.62 MW級 (+固定分) へ下がり、"
      "回生の積み上げ約127 MW に対する割合が下がる")
