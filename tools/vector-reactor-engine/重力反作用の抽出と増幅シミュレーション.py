#!/usr/bin/env python3
"""重力反作用の抽出と増幅システム - 設計計算
保存則の内側: 力(荷重)とエネルギー(荷重×変位)を分け、増幅の電源は炉。
一体上昇の割合や可否判定は含まない。"""
import math

g = 9.80665
F_unit = 408_800.0          # 1基の受け持ち荷重 N (登録済み構成)
A_panel = 9.0               # 受け持ち面積 m2
A_throat = math.pi*0.25**2/4
mu0 = 4*math.pi*1e-7
eta = 0.67                  # 推進効率前提(未実証)
P_nom = 4.25e6

print("=== 1. 反作用の抽出: 荷重と圧力集中 ===")
print(f"喉口面積 {A_throat:.4f} m2, 盤平均面圧 {F_unit/A_panel/1e3:.1f} kPa")
print(f"喉口集中圧 {F_unit/A_throat/1e6:.2f} MPa, 圧力集中比 {A_panel/A_throat:.0f} 倍 (力は保存、面積比)")
for B in (12,15):
    p=B**2/(2*mu0); print(f"磁気圧 {B}T: {p/1e6:.2f} MPa, 重力加圧込み {(p+F_unit/A_throat)/1e6:.2f} MPa")

print("\n=== 2. エネルギーが取り出せるのは荷重が動く時 ===")
for dx in (0.0001,0.001,0.01,0.1,1.0):
    print(f"変位 {dx:g} m: 仕事 F*dx = {F_unit*dx:,.1f} J/基 (一回限り)")
for v in (0.01,0.1,1.0):
    print(f"制御して {v} m/s で下げる間: 回生動力 F*v = {F_unit*v/1e3:.1f} kW/基 (位置エネルギーの回収)")
# 圧電/弾性スタック: 三角形の力-変位
for dx,f in ((0.0001,10),(0.001,1),(0.001,10)):
    e=0.5*F_unit*dx; print(f"弾性変位 {dx*1000:g} mm x {f} Hz: {e:.1f} J/周期, 理想上限 {e*f:.0f} W (振動源が別に要る)")

print("\n=== 3. 電磁バリア: 地上コイルを押す反作用 (一様磁場の理想化) ===")
for B in (0.338,0.5,1.0):
    p=B**2/(2*mu0); print(f"隙間 {B} T: 面圧 {p/1e3:.1f} kPa, 9m2で {p*9/1e3:,.0f} kN")

print("\n=== 4. 増幅: 小さな合図と種を、炉の電力で大きな流れへ ===")
for ve in (2000,4500,10000,50000):
    thrust=2*eta*P_nom/ve; mdot=thrust/ve
    print(f"排気 {ve/1000:g} km/s: 公称4.25MWで力 {thrust:,.0f} N, 流量 {mdot*1000:.1f} g/s, 噴流動力 {eta*P_nom/1e6:.2f} MW")
print("電力増幅率 = 噴流動力 / (抽出・制御・点火の合図電力)  ※電源は炉")
for p_sig in (10,100,1000,10000):
    print(f"合図 {p_sig:,} W: 増幅率 {eta*P_nom/p_sig:,.0f} 倍")
print("種ビームだけの力との比較 (排気4.5km/s, 同じ効率換算):")
for p_seed in (100,1000,10000):
    f_seed=2*eta*p_seed/4500; f_out=2*eta*P_nom/4500
    print(f"種 {p_seed:,} W: 種単独 {f_seed:.3f} N -> 主電源込み {f_out:,.0f} N ({f_out/f_seed:,.0f} 倍)")
print("アバランシェ担い手倍率: 参考文 約148倍, 帰還制御 約185倍 (担い手と電流の倍率)")

print("\n=== 5. 既存原理との対応 ===")
print(f"油圧面積比 {A_panel/A_throat:.0f}:1 = 圧力集中。てこ/巻数比も力と変位(電圧と電流)の交換で、仕事は増えない")
print("トランジスタ/真空管: 小さな合図が大きな電源の流れを制御する = 本システムの増幅の形")

print("\n=== 6. 卓上実験の判定数字 ===")
for m in (10,50,100):
    F=m*g
    print(f"重り {m} kg: 荷重 {F:.0f} N, 1cm2集中で {F/1e-4/1e6:.2f} MPa, 10mm変位で {F*0.01:.2f} J")
for P,eff,ve in ((5000,0.30,3000),(10000,0.40,3000),(50000,0.40,4500)):
    f=2*eff*P/ve
    print(f"主電源 {P/1000:g} kW 効率{eff:.0%} 排気{ve/1000:g}km/s: 力 {f:.2f} N ({f/g*1000:.0f} g重), 流量 {f/ve*1e6:.0f} mg/s")
print(f"合図10W・主電源5kW・効率30%: 電力増幅率 {0.30*5000/10:.0f} 倍")
print("荷重計分解能0.01Nなら 1N級の力は100目盛。対照: 重りなし/アバランシェ切り/流れ反転")
