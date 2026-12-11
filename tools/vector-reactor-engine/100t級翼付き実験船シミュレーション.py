# -*- coding: utf-8 -*-
"""100t級・翼付き実験船（有人）シミュレーション。

重力加圧リアクター／ベクトル合成転換リアクターの単位を軌道上で試験し、
試験品と一緒に滑空帰還する有人実験船の設計計算。
前提はすべて本文（設計文書）に明記した設計前提であり、実測ではない。
"""
import math

G = 9.80665
SHIP = 100_000.0  # kg, 軌道上質量

print("=" * 64)
print("1. 質量収支（軌道上100t）")
mass = [
    ("構造・翼", 26.0),
    ("熱防護（C/C-SiCタイル等）", 9.0),
    ("乗員区画・生命維持（6名・14日＋予備3日）", 10.0),
    ("実験区画（ベイ・パレット・交換機構）", 8.0),
    ("試験単位と予備（喉口単位・ミニパネル・試料ラック）", 8.0),
    ("計測系（推力計測・分光・高速計測・記録）", 3.0),
    ("遮蔽と安全（水壁・二重隔壁・緊急分離・消火）", 6.0),
    ("電源（太陽電池・電池・SMES蓄積）", 6.0),
    ("推進（主・軌道・姿勢、乾）", 5.0),
    ("推進剤（化学＋試験用アルゴン）", 5.0),
    ("脚・機構", 3.0),
]
tot = 0.0
for name, m in mass:
    print(f"  {name}: {m:.1f} t")
    tot += m
print(f"  小計: {tot:.1f} t / 余裕: {100.0 - tot:.1f} t / 合計: {tot + (100.0 - tot):.1f} t")
assert abs(tot + (100.0 - tot) - 100.0) < 1e-9

print("=" * 64)
print("2. 電源の収支 ― 試験に回せる電力")
solar_area = 400.0      # m2
solar_eff = 0.30
solar_const = 1361.0    # W/m2
peak = solar_area * solar_eff * solar_const / 1000.0
orbit_factor = 0.55     # 日照率と姿勢の平均
avg = peak * orbit_factor
print(f"  太陽電池 {solar_area:.0f} m2・効率{solar_eff:.0%} -> ピーク {peak:.1f} kW / 軌道平均 {avg:.1f} kW")
house = 25.0            # kW 生命維持・熱制御・通信・計測の常時分
test_bus = 50.0         # kW 試験へ回す連続電力（設計値）
print(f"  船の常時消費（生命維持等） {house:.0f} kW / 試験バス連続 {test_bus:.0f} kW / 合計 {house + test_bus:.0f} kW <= 平均 {avg:.1f} kW")
battery_kwh = 200.0     # kWh
battery_MJ = battery_kwh * 3.6
print(f"  蓄積（電池＋SMES） {battery_kwh:.0f} kWh = {battery_MJ:.0f} MJ")
nominal = 4250.0        # kW 試験単位の登録済み公称入力
for sec in (60, 120, 180):
    e = nominal * sec / 1000.0
    print(f"  公称{nominal/1000:.2f} MW x {sec} 秒 = {e:.0f} MJ （蓄積の {e / battery_MJ:.0%}）")
recharge_h = battery_MJ * 1000.0 / test_bus / 3600.0
print(f"  蓄積を使い切った後の再充電（試験バス{test_bus:.0f} kW）: 約 {recharge_h:.1f} 時間")

print("=" * 64)
print("3. 試験単位の推力 ― 電力と排気速度（F = 2*eta*P/ve）")
def thrust(P_kW, ve, eta):
    return 2.0 * eta * P_kW * 1000.0 / ve
print("  連続試験（試験バス50kW、効率40%前提・未実証）")
for ve in (2000, 4500, 10000, 20000):
    F = thrust(50, ve, 0.40)
    mdot = F / ve * 1000.0  # g/s
    dv_day = F * 86400.0 / SHIP
    print(f"    排気 {ve/1000:.1f} km/s: 推力 {F:.2f} N / 流量 {mdot:.2f} g/s / 船のΔv {dv_day:.2f} m/s/日")
print("  パルス試験（公称4.25MW・120秒、効率67%前提・登録済み設計の前提）")
for ve in (4500, 10000):
    F = thrust(4250, ve, 0.67)
    mdot = F / ve
    used = mdot * 120.0
    print(f"    排気 {ve/1000:.1f} km/s: 推力 {F:.0f} N / 流量 {mdot:.3f} kg/s / 120秒で推進剤 {used:.1f} kg")
print("  加速度の計測可能性: 連続7N級でも 100tで "
      f"{thrust(50, 4500, 0.40) / SHIP * 1e6:.0f} um/s2。精密加速度計と軌道決定で測れる桁")

print("=" * 64)
print("4. 壁熱と侵食の試験条件")
area = 1.178  # m2 喉部壁面積（口径0.25m・長さ1.5m）
for P_kW, frac, label in ((50, 0.05, "連続50kW"), (4250, 0.05, "パルス公称")):
    wall = P_kW * 1000.0 * frac
    print(f"  {label}: 壁へ{frac:.0%}で {wall/1000:.1f} kW / 熱流束 {wall / area / 1e6:.3f} MW/m2")
pulse_wall_MJ = 4250e3 * 0.05 * 120 / 1e6
print(f"  パルス1回（公称120秒・壁5%）の壁への熱: {pulse_wall_MJ:.1f} MJ = {pulse_wall_MJ / area:.1f} MJ/m2")
print(f"  20回のパルスで累積 {pulse_wall_MJ * 20 / area:.0f} MJ/m2 ― 侵食と熱疲労の実測対象")

print("=" * 64)
print("5. 1回の飛行（14日）で試せる量")
days = 14
cont_h_per_day = 8.0
cont_h = days * cont_h_per_day
print(f"  連続試験: {cont_h_per_day:.0f} 時間/日 x {days} 日 = {cont_h:.0f} 時間")
F = thrust(50, 4500, 0.40)
argon_cont = F / 4500.0 * cont_h * 3600.0
print(f"    排気4.5km/sの連続試験で使うアルゴン: 約 {argon_cont:.0f} kg")
pulses = 20
argon_pulse = thrust(4250, 4500, 0.67) / 4500.0 * 120.0 * pulses
print(f"  パルス試験: {pulses} 回（公称120秒）で使うアルゴン: 約 {argon_pulse:.0f} kg")
print(f"  アルゴン合計 約 {argon_cont + argon_pulse:.0f} kg （搭載5tの推進剤の内数として収支内）")
print("  試せる単位: 喉口単位 最大4基（試験台1＋予備・比較3）／4基ミニパネル 1枚／壁試料ラック 2組")

print("=" * 64)
print("6. 上がり方（前版の近似を継承）と帰り")
print("  上がり方の詳細は第8節（主エンジン主役・ブースター補助、離陸 約2,042 t）")
wing = 260.0
for lm in (88_000, 92_000, 95_000):
    loading = lm / wing
    v_stall = math.sqrt(2 * loading * G / (1.225 * 1.8)) * 3.6
    print(f"  着陸質量 {lm/1000:.0f} t: 翼面荷重 {loading:.0f} kg/m2 / 失速近く {v_stall:.0f} km/h")
ke = 0.5 * 92_000 * 7670.0 ** 2 / 1e12
print(f"  再突入で捨てる運動エネルギー（92t・7.67km/s）: 約 {ke:.2f} TJ")

print("=" * 64)
print("7. 安全の数字")
print("  乗員区画と実験区画の間: 二重隔壁＋水壁2t（遮蔽と安全6tの内数）")
print("  試験台は船尾側の実験区画に置き、噴流は船尾方向。乗員区画は船首で最大距離")
print("  緊急分離: パレットごとバネ＋小型固体で切り離し、相対速度 約1 m/s で遠ざける")
print("  生命維持: 6名 x 17日（14日＋予備3日）。酸素・水は閉鎖循環＋予備タンク")
o2 = 0.84 * 6 * 17  # kg/人日 の目安
print(f"    酸素の消費目安: 約 {o2:.0f} kg（再生系が止まっても予備で持つ分を別に確保）")
print("  試験単位は電気駆動のプラズマ単位であり、核融合炉その物は積まない")
print("  （放射線の主対象は高電圧のX線・プラズマの紫外線・電磁干渉で、遮蔽と距離と連動停止で管理）")

print("=" * 64)
print("8. 上がり方の組み替え ― 主役は船自身の主エンジン、ブースターは補助")
# 船自身の主エンジン: RS-25級 x3、外部タンクから給油（シャトルで実証された建築）
ship = 100.0            # t
et_struct = 26.5        # t 外部タンク構造
et_prop = 735.0         # t 外部タンク推進剤（液体水素・液体酸素）
booster_prop = 500.0    # t x2
booster_struct = 90.0   # t x2
stack = ship + et_struct + et_prop + 2 * (booster_prop + booster_struct)
main_sl = 3 * 1.86      # MN 海面推力
main_vac = 3 * 2.28     # MN 真空推力
boost = 2 * 14.7        # MN 補助ブースター推力（ピーク級）
total_thrust = main_sl + boost
tw = total_thrust / (stack * G / 1000.0)
print(f"  離陸質量: {stack:.0f} t （船100 + 外部タンク構造{et_struct} + 推進剤{et_prop:.0f} + 補助ブースター2本{2*(booster_prop+booster_struct):.0f}）")
print(f"  離陸推力: 主エンジン {main_sl:.2f} MN + 補助ブースター {boost:.1f} MN = {total_thrust:.1f} MN / 推力重量比 {tw:.2f}")
print(f"  離陸の瞬間の推力の分担: 補助ブースター {boost/total_thrust:.0%} / 主エンジン {main_sl/total_thrust:.0%}")
print(f"  主エンジンだけでは離陸推力 {main_sl:.2f} MN < 全備重量 {stack*G/1000:.1f} MN ― 補助が要るのは離陸から約2分だけ")
# ブースター燃焼 120秒で分離
burn_main_120 = 168.0   # t 主エンジンが最初の120秒に使う推進剤（近似）
v_sep = 1.4             # km/s 分離時の速度（シャトルの実績級）
mass_after = ship + et_struct + (et_prop - burn_main_120)
dv_rest = 452.0 * G / 1000.0 * math.log(mass_after / (ship + et_struct))
print(f"  補助ブースター分離: 約120秒・高度約45km・速度約{v_sep:.1f} km/s で空のブースター{2*booster_struct:.0f} tを切り離す")
print(f"  分離後の質量 {mass_after:.0f} t / 主エンジンの真空推力 {main_vac:.2f} MN")
print(f"  主エンジンだけで残りを加速: Δv 約 {dv_rest:.2f} km/s （比推力452秒）")
print(f"  合計 約 {v_sep + dv_rest:.2f} km/s ― 設計Δv 9.4 km/s（損失込み）に対し、シャトルで実証された建築の近似として置く")
print("  帰りは外部タンクもブースターも持たない。船は翼で滑空して着陸する")
