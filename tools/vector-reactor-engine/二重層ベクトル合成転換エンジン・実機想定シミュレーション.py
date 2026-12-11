# -*- coding: utf-8 -*-
"""
二重層ベクトル合成転換エンジン（重力加圧型）― 実機想定シミュレーション

実機の寸法と構成を置いた上で、運転の時間経過を計算する。
対象は3つの段：卓上実証機 5kW級、実験室大型 50kW級、公称単位 4.25MW級。

計算する時間経過：
- 始動：点火とアバランシェの立ち上がり（時定数つき）、力の立ち上がり
- 定常：力、流量、壁温度の上昇と釣り合い、回生と寄生負荷
- パルス運転：蓄積と放出、壁の熱衝撃
- 異常：壁熱の超過（分担の悲観化）、回生の喪失、1系統の故障
  -> 連動停止の判定と単層退避、停止までの冷却

熱のモデルは集中定数（壁の熱容量C、冷却の除去係数k）の一階遅れ。
前提値（熱容量、除去係数、時定数）は実機の寸法からの置き値であり実測ではない。
効率・広がり・壁分担は未実証の前提値。前提が崩れた場合の感度も出す。
"""
import math

G = 9.80665

def dir_factor(theta_deg):
    th = math.radians(theta_deg)
    return (1 + math.cos(th)) / 2

def thrust(Pjet, ve):
    return 2 * Pjet / ve

# 実機の段の定義：(名前, 入力W, 効率, 寄生割合, 排気m/s, 壁へ来る割合,
#                壁の熱容量J/K, 冷却除去係数W/K, アバランシェ時定数s)
STAGES = [
    ("卓上 5kW級",   5e3,   0.28, 0.08, 3e3,  0.05, 2.4e3,  2.0,   2.0),
    ("大型 50kW級",  50e3,  0.28, 0.05, 4.5e3, 0.05, 2.4e4, 20.0,  5.0),
    # 公称段の効率0.707は寄生負荷込みの系効率（実用化改良シミュレーション）なので寄生割合は0
    ("公称 4.25MW級", 4.25e6, 0.707, 0.0, 4.5e3, 0.04, 9.6e4, 189.0, 20.0),
]
T_AMB = 300.0     # 周囲・冷却材の基準温度 [K]
T_WALL_LIMIT = 1650.0  # 壁材（C/C-SiC級）の連続使用の置き上限 [K]
T_TRIP = 1500.0   # 連動停止（トリップ）の置き判定温度 [K]

print("=" * 76)
print("1. 始動と定常 ― 力と壁温度の時間経過")
print("=" * 76)
for name, Pin, eta, par, ve, f_wall, C, k, tau_av in STAGES:
    Pjet = eta * Pin * (1 - par)
    F_ss = thrust(Pjet, ve) * (dir_factor(25) if Pin > 1e5 else dir_factor(25))
    mdot = 2 * Pjet / ve ** 2
    Q_wall = f_wall * Pin
    dT_eq = Q_wall / k
    tau_th = C / k
    print(f"\n[{name}] 入力 {Pin/1e3:g} kW / 噴流動力 {Pjet/1e3:.1f} kW"
          f" / 定常の力 {F_ss:.2f} N / 流量 {mdot*1000:.1f} g/s")
    print(f"  壁への熱 {Q_wall/1e3:.2f} kW / 壁の釣り合い温度 "
          f"{T_AMB + dT_eq:.0f} K（上昇 {dT_eq:.0f} K）/ 熱の時定数 {tau_th:.0f} s")
    print(f"  {'時刻':>8} {'力の立ち上がり':>14} {'壁温':>8}")
    for t in (0, 5, 30, 60, 300, 900, 1800, 3600):
        grow = 1 - math.exp(-t / tau_av) if t > 0 else 0.0
        ramp = min(1.0, t / 60.0)  # 入力の立ち上げは60秒ランプと置く
        frac = grow * ramp
        Tw = T_AMB + dT_eq * (1 - math.exp(-t / tau_th))
        print(f"  {t:>6} s {F_ss*frac:>12.2f} N {Tw:>7.0f} K")
    print(f"  判定：釣り合い壁温 {T_AMB+dT_eq:.0f} K は置き上限 "
          f"{T_WALL_LIMIT:.0f} K に対して余裕 {T_WALL_LIMIT-(T_AMB+dT_eq):.0f} K。"
          f"トリップ判定 {T_TRIP:.0f} K に {'届かない' if T_AMB+dT_eq < T_TRIP else '届く'}。")

print()
print("=" * 76)
print("2. パルス運転（公称単位）")
print("=" * 76)
Pin = 4.25e6; eta = 0.707
E_store = Pin * 60
C_wall = 9.6e4; A_hot = 0.613  # 第二層内壁の面積（二重構造の文書より）
for t_pulse in (1.0, 0.1):
    Pj = eta * E_store / t_pulse
    F = thrust(Pj, 10e3) * dir_factor(25)
    # パルスで壁へ来る分（入力の4%と置く）の熱衝撃：第二層の壁に集中した場合
    Q_pulse = 0.04 * E_store
    dT_shock = Q_pulse / C_wall
    print(f"  {t_pulse:g} 秒放出：力 {F/1e3:.1f} kN / 壁への熱 {Q_pulse/1e6:.1f} MJ"
          f" / 壁全体の温度衝撃 +{dT_shock:.0f} K"
          f"（第二層の面だけなら熱流束 {Q_pulse/t_pulse/A_hot/1e6:.1f} MW/m2）")
print("  読み方：パルスの熱衝撃その物は小さいが、面の熱流束は材質の天井を")
print("  一時的に超える前提であり、繰り返しの熱疲労が実測の対象になる。")

print()
print("=" * 76)
print("3. 異常と連動停止・単層退避（公称単位）")
print("=" * 76)
name, Pin, eta, par, ve, f_wall, C, k, tau_av = STAGES[2]
Q0 = f_wall * Pin; dT0 = Q0 / k; tau_th = C / k
print(f"[壁熱の超過] 分担が悲観化し、壁へ来る割合が {f_wall:.0%} -> 6% に悪化")
Q1 = 0.06 * Pin; dT1 = Q1 / k
print(f"  新しい釣り合い壁温は {T_AMB+dT1:.0f} K（上限 {T_WALL_LIMIT:.0f} K を"
      f"{'超える' if T_AMB+dT1 > T_WALL_LIMIT else '超えない'}）")
# トリップ温度へ達する時刻（指数接近）
if dT1 > (T_TRIP - T_AMB):
    frac = (T_TRIP - T_AMB) / dT1
    t_trip = -tau_th * math.log(1 - frac) if frac < 1 else float('inf')
    # ただし異常の発生は定常（壁温=T_AMB+dT0）から
    frac2 = (T_TRIP - (T_AMB + dT0)) / (dT1 - dT0)
    t_trip2 = -tau_th * math.log(1 - frac2) if 0 < frac2 < 1 else float('inf')
    print(f"  定常から異常が始まると、トリップ判定 {T_TRIP:.0f} K へ "
          f"約 {t_trip2:.0f} s（{t_trip2/60:.1f} 分）で達する")
    print(f"  -> 連動停止は温度の実測で自動判定し、人の判断を待たない。")
    print(f"     停止後は冷却のみが残り、壁温は時定数 {tau_th:.0f} s で下がる：")
    for t in (60, 300, 900, 1800):
        Tw = T_AMB + (T_TRIP - T_AMB) * math.exp(-t / tau_th)
        print(f"     停止後 {t:>5} s：壁温 {Tw:.0f} K")
print()
print("[回生の喪失] 結界リングの回生率が 20% -> 0% に落ちた場合")
print("  噴流動力はわずかに増える側（v1.0.0の計算）だが、第二層の点火維持と")
print("  制御の電気が発電機群側へ戻り、自立が失われる。力の異常ではなく")
print("  制御の異常として検出し、定格を下げて運転継続か停止かを人が判断する。")
print()
print("[1系統の故障] 第二層（中和浴・照射系）の故障 -> 単層退避")
Pj_fb = 0.67 * (Pin - 30e3)
F_fb = thrust(Pj_fb, ve) * dir_factor(45)
F_nom = thrust(eta * Pin * (1 - par), ve) * dir_factor(25)
print(f"  退避後の力 {F_fb:,.0f} N（定常 {F_nom:,.0f} N の {F_fb/F_nom:.0%}）。"
      "第一層から直接放ち、")
print("  故障した第二層は切り離して冷却する。退避は自動で入り、復帰だけ人が判断する。")

print()
print("=" * 76)
print("4. 感度 ― 前提値が実測で崩れた場合（公称単位・定常の力）")
print("=" * 76)
base = thrust(eta * Pin * (1 - par), ve) * dir_factor(25)
cases = [
    ("前提どおり", eta, 25, 0.04),
    ("効率が15%低い", eta * 0.85, 25, 0.04),
    ("広がりが35度に広がる", eta, 35, 0.04),
    ("壁分担が悲観（6%）", eta, 25, 0.06),
    ("三つとも悲観", eta * 0.85, 35, 0.06),
]
for label, e, th, fw in cases:
    F = thrust(e * Pin * (1 - par), ve) * dir_factor(th)
    dT = fw * Pin / k
    print(f"  {label}: 力 {F:,.0f} N（前提比 {F/base:.0%}）"
          f" / 釣り合い壁温 {T_AMB+dT:.0f} K"
          f"（上限まで {T_WALL_LIMIT-(T_AMB+dT):+.0f} K）")
print("  読み方：力は効率と広がりに素直に効き、壁温は分担に効く。")
print("  三つとも悲観でも力は前提の8割台に残るが、壁温の余裕が細る。")
print("  実験で先に潰すべき前提は、壁分担（実験D）と広がり（実験B'）である。")
