#!/usr/bin/env python3
"""引き込み力加圧と多重電磁結界バリア【運用モードと検証】 - 設計計算
代表の確定事項 (2026-12-12) を設計へ反映し、検証する物差し計算。
1. 艦底部バリアは、静止軌道上では船体全体を覆うバリアへ構成し直す
   (スペースデブリ対策)。運用モードの切り替えと各モードの数字。
2. デブリ対策としての検証: 荷電粒子は磁場で曲げられる (ラーモア半径)、
   中性の固体デブリは磁場では曲がらない事を数字で分ける。
3. 無重力下の推力の検証: 推力は噴流の運動量流束であり重力の項を含まない。
   登録済みの数字 (1基1,142N、12基パネル13,703N、宇宙空間推進用455N・
   比推力15,296秒) の算術照合と、無重力で変わる点の切り分け。
土台の登録値との照合を先に行う。一体上昇の割合や可否判定は含まない。"""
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
V_hull = A_hull * t_shell + (2 * 2 * math.pi * r_hull) * t_shell**2
V_bottom = A_bottom * t_shell + P_bottom * t_shell**2


def u_mag(B):
    return B**2 / (2 * mu0)   # 磁気圧 = 蓄積エネルギー密度 Pa = J/m3


print("=== 0. 土台 (登録済み構成との照合) ===")
print(f"地上重量 W = {W:.3e} N, 艦底平均面圧 {W/A_bottom/1e3:.1f} kPa (登録値 45.4)")
print(f"1基受け持ち {F_unit:,.0f} N, 集中比 {A_panel/A_throat:.0f} 倍 (登録値 183), "
      f"喉口集中圧 {F_unit/A_throat/1e6:.2f} MPa (登録値 8.33)")
print(f"船体表面積 (円筒近似) {A_hull:,.0f} m2 (登録値 約79,600), "
      f"殻体積 {V_hull:,.0f} m3 / 艦底部 {V_bottom:,.0f} m3")
B_need = math.sqrt(2 * mu0 * W / A_bottom)
print(f"艦底平均面圧に要する磁場 {B_need:.3f} T (登録値 0.338)")
print(f"船体全体 1T の蓄積 {u_mag(1.0)*V_hull/1e9:.2f} GJ (登録値 15.8), "
      f"艦底部 0.90T の蓄積 {u_mag(0.90)*V_bottom/1e9:.2f} GJ (v1.2.0 の設計点予算 約1.8)")

print("\n=== 1. 運用モード: 静止軌道上の全船体防御モード ===")
print("軌道上では引き込み力の加圧は消える (P-12)。全船体バリアの役目は加圧ではなく防御。")
print("防御モードは低い磁場で広く覆う。同じ物差し (全体版の式) で数字を出す。")
for B in (0.1, 0.2, 0.3, 0.338):
    p = u_mag(B)
    E = p * V_hull
    line = f"B={B:g}T 全船体: 磁気圧 {p/1e3:.1f} kPa, 蓄積 {E/1e9:.2f} GJ"
    for sig, rho, mname in ((250e6, 7800, "鋼"), (1000e6, 1600, "複合材")):
        t = p * r_hull / sig
        edge = V_hull / (A_hull * t_shell)
        mass = A_hull * t * rho * edge / 1e3
        line += f" | {mname}拘束 {mass:,.0f} t"
    line += f" | 巻線系 {E/20e3/1e3:,.0f}~{E/5e3/1e3:,.0f} t"
    print(line)
E_bottom_design = u_mag(0.90) * V_bottom
B_same = math.sqrt(2 * mu0 * E_bottom_design / V_hull)
print(f"艦底部モードの設計点予算 {E_bottom_design/1e9:.2f} GJ を全船体へ広げると "
      f"B = {B_same:.3f} T (蓄積エネルギーの規模は同じ。切り替えは配分の組み直し)")
for leak in (0.05, 0.5):
    q = leak * A_hull
    print(f"全船体: 熱漏れ {leak:g} W/m2 x {A_hull:,.0f} m2 = {q/1e3:.1f} kW (低温側), "
          f"冷凍入力換算 {q*300/1e6:.2f} MW級 (全体版と同じ置き値)")
print("船体側コイルの最小構成の物差し: 船体を輪 (フープ) の籠で覆う場合、")
for pitch in (10.0, 20.0, 40.0):
    print(f"  輪の間隔 {pitch:g} m -> 輪の数 {L_hull/pitch+1:.0f} 本 "
          f"(+縦の戻り線)。間隔が粗いほど輪の間の磁場の谷が深くなる")
print("艦底コイルの寄与: 磁場は距離の3乗級で落ちるため、艦底コイルだけでは")
print("  船体の反対側 (距離 約60~400 m) は覆えない。船体側コイルは追加で要る (最小構成が上の籠)")

print("\n=== 2. デブリ検証 (その1): 荷電粒子は磁場で曲がる ===")


def pc_proton(E_MeV):
    return math.sqrt(E_MeV**2 + 2 * E_MeV * 938.272) / 1000.0  # GeV/c


def pc_electron(E_MeV):
    return math.sqrt(E_MeV**2 + 2 * E_MeV * 0.511) / 1000.0    # GeV/c


def larmor(pc_GeV, B, z=1):
    return pc_GeV / (0.2998 * z * B)


EXTENT = 30.0   # 磁場の効く範囲の物差し (船体半径 29.5 m と同じ桁) m
print(f"物差し: 磁場の効く範囲を船体規模の約 {EXTENT:g} m と置く。"
      "ラーモア半径がこれより桁で小さければ粒子は磁場の中で回って向きを変える")
cases = [
    ("太陽風の陽子 1 keV", pc_proton(0.001)),
    ("放射線帯の陽子 1 MeV", pc_proton(1.0)),
    ("放射線帯の陽子 10 MeV", pc_proton(10.0)),
    ("放射線帯の陽子 100 MeV", pc_proton(100.0)),
    ("銀河宇宙線の陽子 1 GeV", pc_proton(1000.0)),
    ("電子 1 MeV", pc_electron(1.0)),
    ("電子 10 MeV", pc_electron(10.0)),
]
for name, pc in cases:
    row = f"{name}: pc = {pc*1000:.1f} MeV/c |"
    for B in (0.1, 0.3, 0.9):
        row += f" r(B={B:g}T) = {larmor(pc, B):.2f} m |"
    print(row)
print("読み方: 太陽風と帯の電子・低エネルギー陽子は 0.1~0.3T でも半径が cm~m 級で十分に曲がる。")
print("  100 MeV 級の陽子は 0.3T で約 5 m と船体規模より小さいが余裕は薄く、")
print("  1 GeV 級 (銀河宇宙線) は 0.3T で約 19 m と船体規模と同じ桁になり、実用的な磁場では防ぎ切れない。")
print("  また磁場は粒子を止めるのではなく曲げる。磁力線に沿って入り込む粒子と、")
print("  曲げられた先で船体へ当たる粒子が残るため、防御は磁場だけでは完結しない。")

print("\n=== 3. デブリ検証 (その2): 中性の固体デブリは磁場では曲がらない ===")
rho_al = 2700.0
print("帯電していない固体はローレンツ力を受けない (磁場との結びつきは磁性体の引力のみで桁違いに小さい)。")
print("相手は運動エネルギーとして受ける。アルミ球の物差し:")
for d_mm in (1.0, 10.0):
    d = d_mm / 1000.0
    m = rho_al * 4 / 3 * math.pi * (d / 2)**3
    row = f"直径 {d_mm:g} mm (質量 {m*1e6:,.0f} mg):"
    for v in (100.0, 500.0, 1500.0, 10000.0):
        row += f" {v:,.0f} m/s で {0.5*m*v**2:,.0f} J |"
    print(row)
print("静止軌道の相対速度は低軌道 (10 km/s 級) より低い桁 (すれ違いでも 1.5 km/s 級まで) だが、")
print("  cm 級では数百~数千 J に達し、船体に穴を開ける相手である事に変わりはない。")
print("  -> この相手は電磁バリアの担当外。物理シールド (ホイップルシールド) と検知・回避が担当する。")

print("\n=== 4. 無重力下の推力の検証 ===")
F_nom, F_pes = 1142.0, 926.0     # シミュレーション再実行 (DOI 10.5281/zenodo.25107227)
print(f"パネルの算術照合: 12 基 x {F_nom:,.0f} N = {12*F_nom:,.0f} N "
      f"(登録値 13,703 N、差 {12*F_nom-13703:,.0f} N は1基の値の丸め)")
print(f"悲観保証の合計: 12 基 x {F_pes:,.0f} N = {12*F_pes:,.0f} N")
print("推力の式 F = 質量流量 x 排気速度 には重力の項が無い。推力は第二層の勾配と")
print("  整流と噴流の運動量流束から生まれ、重力加圧は地上での加圧の補助と取り付け荷重の話。")
F_space, ISP = 455.0, 15296.0    # 宇宙空間推進用 (DOI 10.5281/zenodo.25073119)
ve = g0 * ISP
mdot = F_space / ve
print(f"宇宙空間推進用の照合: 排気速度 = g0 x {ISP:,.0f} s = {ve:,.0f} m/s, "
      f"質量流量 = {F_space:g} N / {ve:,.0f} = {mdot*1e3:.2f} g/s, "
      f"噴流の出力 = {0.5*mdot*ve**2/1e6:.1f} MW")
print(f"取り付け荷重との比: 推力 {F_nom:,.0f} N は1基の取り付け荷重 {F_unit:,.0f} N の "
      f"{F_nom/F_unit*100:.2f}% (機械構造設計の登録値 0.28% と一致)")
print("無重力 (自由落下) で変わる点:")
print(f"  - 支え荷重が消える: 1基 {F_unit/1e3:,.1f} kN の取り付け荷重は立たず、"
      "構造が受けるのは推力と機動の荷重 (推力の桁) のみ")
print(f"  - 引き込み力の加圧 (喉口 {F_unit/A_throat/1e6:.2f} MPa) が無い: "
      "喉口の圧力は磁気圧とポンプ側で作る運転点へ移る (登録済みの宇宙空間推進用の使い分け)")
print("  - 潮汐の内部張力は地上重量の 1.3e-5 級 (v1.2.0 第1.2節) で、加圧の代わりにはならない")
print("  - 放熱は対流が無く放射のみ: 壁熱 (P-03) の条件は軌道上で厳しくなる側へ動く")
print("無重力でもそのまま成り立つ範囲:")
print(f"  - 噴流の反作用としての推力の値その物 (1基 {F_nom:,.0f} N、悲観 {F_pes:,.0f} N、"
      f"パネル {12*F_nom:,.0f} N) と宇宙空間推進用の比推力 {ISP:,.0f} 秒")
print("  - ただし前提は、第二層の勾配と整流が設計どおり働く事 (P-01 系の未実証は残る)")
