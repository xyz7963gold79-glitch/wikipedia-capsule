# -*- coding: utf-8 -*-
"""50,000t級大型宇宙艦・艦底ブースター構成の計算。

確定条件: 艦は水平のまま。艦底に小型ベクトル合成転換リアクターを多数並べ、
翼や航空力学の揚力には頼らない。支える力は運動量保存則で数える。
アバランシェは担い手の増倍であり、エネルギーも運動量も無から作らない。
"""
import math

g = 9.81
M = 50_000_000.0          # kg（基準の総質量50,000 t）
W = M * g                 # 重量 N
ETA = 0.67                # 推進効率（登録済み設計の前提）
SPEC_NOW = 47.5           # 今の炉の比出力 W/kg（正味19 MW／炉まわり400 t）
GEN_MASS = 12_500_000.0   # 発電機群を艦の25%と置く
THROAT_D = 0.25           # 喉口口径 m（DOI 10.5281/zenodo.25084712）
THROAT_A = math.pi * (THROAT_D / 2) ** 2
THROAT_THRUST_NOW = 455.0 / 4      # 登録済み公称: 炉1基455 Nを喉口4基で
THROAT_POWER_NOW = 4.25e6          # 喉口1基あたりの入力 W
COIL_T = 5.54                      # 喉口コイルまわり搭載スクリーニング t/基

print("=== 基本量 ===")
print(f"質量 {M/1000:,.0f} t  重量 {W/1e6:.1f} MN  喉口面積 {THROAT_A:.4f} m2")
print(f"今の喉口1基: 推力 {THROAT_THRUST_NOW:.0f} N  入力 {THROAT_POWER_NOW/1e6:.2f} MW")

print("\n=== 艦底盤の基数（盤300 m x 36 m = 10,800 m2）===")
PANEL_L, PANEL_W = 300.0, 36.0
for pitch in (2.0, 3.0, 4.0, 6.0):
    n = int(PANEL_L // pitch) * int(PANEL_W // pitch)
    print(f"間隔{pitch:.0f} m: {n:,}基  1基の支える力 {W/n/1000:.1f} kN"
          f"  コイルまわり計 {n*COIL_T:,.0f} t"
          f"  今の推力からの倍率 {W/n/THROAT_THRUST_NOW:,.0f}倍")

N = 1200  # 設計点: 3 m間隔
print(f"\n設計点 {N:,}基: 静止して支える力 1基 {W/N/1000:.1f} kN"
      f"（{W/N/g/1000:.1f} t重） / 推重比1.2で {1.2*W/N/1000:.1f} kN")
print(f"重力加圧: 盤全体で受けると {W/(PANEL_L*PANEL_W)/1000:.1f} kPa、"
      f"喉口総面積 {N*THROAT_A:.1f} m2 へ集中させると {W/(N*THROAT_A)/1e6:.2f} MPa")
print("磁気圧（公称12 T）57.30 MPa、設計目標15 Tで89.52 MPa（登録済み）")

print("\n=== 運動量保存則: 排気速度と動力・推進剤（総質量50,000 tの瞬間）===")
print("排気速度 | 静止支持の入力 | 推重比1.2の入力 | 流量(支持) | 1基の入力(1.2)"
      " | 比出力の距離(1.2) | Δv9.4km/sの推進剤比")
for ve in (2_000, 4_500, 10_000, 20_000, 50_000):
    p_hover = W * ve / (2 * ETA)
    p_12 = 1.2 * p_hover
    flow = W / ve
    spec = p_12 / GEN_MASS
    frac = 1 - math.exp(-9_400 / ve)
    print(f"{ve/1000:5.1f} km/s | {p_hover/1e12:6.2f} TW | {p_12/1e12:6.2f} TW |"
          f" {flow/1000:6.1f} t/s | {p_12/N/1e9:5.2f} GW |"
          f" {spec:,.0f} W/kg = 今の{spec/SPEC_NOW:,.0f}倍 | {frac*100:.1f}%")

print("\n=== 何も放たない場合の境界（光子のみ）===")
print(f"重量を光の運動量だけで支える動力 = {W*299_792_458/1e15:.0f} PW")

print("\n=== ゆっくり上がる事の代償（排気10 km/s、静止支持の流量のまま）===")
flow10 = W / 10_000
for t_h in (1/6, 1, 10, 100):
    print(f"支え続ける時間 {t_h:g} 時間: 推進剤 {flow10*t_h*3600/1000:,.0f} t")
print("動力は速度で下がっても、支える力と流量は下がらない。"
      "極低速上昇は推進剤では不利で、上昇は分単位が条件になる。")

print("\n=== 蓄積で賄える時間（推重比1.2）===")
for ve in (4_500, 10_000, 20_000):
    p = 1.2 * W * ve / (2 * ETA)
    print(f"排気{ve/1000:g} km/s・{p/1e12:.2f} TW: 20 GJで{20e9/p:.3f}秒、"
          f"1 TJで{1e12/p:.2f}秒、48.3 TJで{48.3e12/p:.1f}秒")

print("\n=== 喉口1基の研究の距離（排気10 km/s・推重比1.2）===")
p_unit = 1.2 * W * 10_000 / (2 * ETA) / N
print(f"1基の入力 {p_unit/1e9:.2f} GW（今4.25 MWの{p_unit/THROAT_POWER_NOW:,.0f}倍）")
print(f"1基の力 {1.2*W/N/1000:.1f} kN（今114 Nの{1.2*W/N/THROAT_THRUST_NOW:,.0f}倍）")
wall = math.pi * THROAT_D * 1.5
print(f"壁熱が入力の5%なら {0.05*p_unit/wall/1e6:,.0f} MW/m2"
      f"（設計目標0.5 MW/m2の{0.05*p_unit/wall/0.5e6:,.0f}倍）。"
      "壁へ逃げる割合その物を桁で下げる研究が要る。")

print("\n=== 地上を押す形の届く高さ（円形コイル、力は磁場の二乗）===")
for R in (200.0, 1000.0):
    def z_for(frac):
        # (1+(z/R)^2)^-3 = frac
        return R * math.sqrt(frac ** (-1/3) - 1)
    print(f"地上コイル半径{R:.0f} m: 力1/2は高さ{z_for(0.5):.0f} m、"
          f"1割は{z_for(0.1):.0f} m、1%は{z_for(0.01):.0f} m")

print("\n=== 質量の目安（研究が届いた艦の内訳の置き方）===")
items = [("艦底ブースター盤（コイルまわり1,200基）", N * COIL_T),
         ("発電機群（艦の25%）", 12_500),
         ("艦体・構造", 9_000),
         ("艦尾主推進・電源系・熱制御", 5_000),
         ("居住・艦橋・教育と文化の積荷ほか", 4_000)]
subtotal = sum(v for _, v in items)
for k, v in items:
    print(f"{k}: {v:,.0f} t")
print(f"小計 {subtotal:,.0f} t / 50,000 tまでの残り {50_000-subtotal:,.0f} t"
      "（推進剤と余裕。排気20 km/sでΔv9.4 km/sの推進剤は出発質量の37.5%であり、"
      "この残りには収まらない。軽量化と排気速度が質量側の研究課題）")

print("\n=== 低軌道から静止軌道（登録済み設計の延長）===")
dv, ve = 4_800.0, 50_000.0
frac = 1 - math.exp(-dv / ve)
print(f"電気推進 Δv{dv/1000} km/s・排気{ve/1000:.0f} km/s: 推進剤はその時点の質量の"
      f"{frac*100:.1f}%（50,000 tなら約{M*frac/1000:,.0f} t）。"
      "炉16基案で噴射約400日（DOI 10.5281/zenodo.25098820）。")
print("定点維持は年約50 m/s、推進剤約50 t/年級。")

print("\n=== 排熱（熱効率40%のままなら）===")
SIGMA = 5.670374419e-8
for ve in (4_500, 10_000, 20_000):
    p_e = 1.2 * W * ve / (2 * ETA)          # 電気入力
    waste = p_e / 0.40 - p_e + p_e * (1 - ETA)  # 発電側の排熱＋推進側の損失
    area_1500 = waste / (SIGMA * 1500**4) / 1e6  # km2、片面放射の目安
    print(f"排気{ve/1000:g} km/s・電気{p_e/1e12:.2f} TW: 艦内の排熱 約{waste/1e12:.2f} TW、"
          f"1,500 Kラジエーターで約{area_1500:.1f} km2。"
          "熱効率と推進効率を上げる研究、噴流へ熱を持ち去らせる研究が要る。")
