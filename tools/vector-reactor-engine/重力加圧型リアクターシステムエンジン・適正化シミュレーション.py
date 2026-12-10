#!/usr/bin/env python3
"""重力加圧型リアクターシステムエンジン・適正化版の計算。
矛盾（出力規模・カルノー限界・H-生成・揚力の二重計上）を解消した
一貫した数字を出す。実測ではなく、前提を明記した設計計算。
"""
import math

MU0 = 4 * math.pi * 1e-7
G = 9.80665
SIGMA = 5.670374419e-8
C = 299_792_458

def mag_pressure(B):  # Pa
    return B**2 / (2 * MU0)

print("=== 1. 規模の統一 ===")
# 登録版A: 核融合81MW, ブラランケット増倍込み熱94MW, 熱効率40%
# 拡大版B: エンジン旧前提の熱200.9MWに合わせ、Rだけを伸ばす（壁負荷・密度・温度・ベータ不変）
eta_th = 0.40
carnot = 1 - 600/2000
print(f"カルノー限界(2000K->600K) = {carnot:.1%}  採用熱効率 = {eta_th:.0%} (限界の{eta_th/carnot:.0%})")
cases = {}
for name, heat, R in [("A 登録版", 94.0, 1.5), ("B 拡大版", 200.9, 1.5*200.9/94.0)]:
    scale = heat/94.0
    fusion = 81*scale
    gross = heat*eta_th
    net_nom, net_lo, net_hi = 19*scale, 7*scale, 28*scale  # 所内動力を比例と置く保守側
    a = 0.55
    wall = 4*math.pi**2*R*a
    vol = 2*math.pi**2*R*a**2
    cases[name] = dict(heat=heat, fusion=fusion, gross=gross, net=net_nom)
    print(f"{name}: R={R:.2f}m a={a}m 壁面積={wall:.1f}m2 体積={vol:.1f}m3 "
          f"核融合={fusion:.0f}MW 熱={heat:.1f}MW 発電gross={gross:.1f}MW "
          f"正味(公称tau=0.7s)={net_nom:.1f}MW 範囲{net_lo:.0f}-{net_hi:.0f}MW 排熱={heat-gross:.1f}MW")
# 正味138.5MWが本当に要る場合
s = 138.5/19
print(f"参考: 正味138.5MWには登録版の{s:.1f}倍 = 核融合{81*s:.0f}MW・熱{94*s:.0f}MW・R={1.5*s:.1f}m級が要る")

print("\n=== 2. 高圧から低圧へのエネルギー勾配（適正化設計） ===")
B_hi, B_lo, throat, area = 10.0, 0.5, 3.0, 100.0
p_hi, p_lo = mag_pressure(B_hi), mag_pressure(B_lo)
print(f"高圧側マス: B={B_hi}T 磁気圧={p_hi/1e6:.2f}MPa / 低圧側(真空+漏れ磁場{B_lo}T): {p_lo/1e6:.3f}MPa")
print(f"喉部{throat}mの磁気圧勾配 = {(p_hi-p_lo)/throat/1e6:.2f} MPa/m")
for B in (5, 10, 20, 30):
    print(f"  参考 B={B}T: 磁気圧{mag_pressure(B)/1e6:.1f}MPa 勾配(3m,低圧側0.5T){(mag_pressure(B)-p_lo)/3/1e6:.1f}MPa/m")
print("プラズマ自体の気体圧は炉心で約1.11MPa（登録版）。磁気圧は閉じ込めとノズルの壁の圧力であり、")
print("気体のように自由に噴き出す圧力ではない。勾配が仕事をする相手は荷電粒子（磁気ミラー・磁気ノズル）。")
for m_t in (500, 5000, 50000):
    print(f"  重力荷重: {m_t:,}t / {area:.0f}m2 = {m_t*1000*G/area/1e6:.3f} MPa（荷重であって揚力の源ではない）")

print("\n=== 3. エネルギーの流れ（A登録版・正味19MWの配分） ===")
net = cases["A 登録版"]["net"]
alloc = {"プラズマ推進（磁気ノズル）": 15.0, "コイル励磁・SMES充電": 2.0,
          "RF電離・クライストロン": 1.0, "補機・熱制御・航法": 1.0}
print("配分合計", sum(alloc.values()), "MW =", net, "MW")
for k, v in alloc.items(): print(f"  {k}: {v} MW")
for name, p_thr in [("A", 15.0), ("B", 32.0)]:
    eta, ve = 0.60, 50_000.0
    F = 2*eta*p_thr*1e6/ve
    mdot = F/ve
    print(f"{name}: 推進電力{p_thr}MW 効率{eta:.0%} 排気速度{ve/1000:.0f}km/s -> 推力{F:.0f}N "
          f"推進剤{mdot*86400:.0f}kg/日 比推力{ve/G:.0f}s")
    print(f"   光子・マイクロ波だけなら {p_thr*1e6/C:.3f}N（推進剤を使う形との桁の違い）")
# ラジエーター
for name, c in cases.items():
    waste = (c["heat"]-c["gross"])*1e6
    for T in (600, 700, 800):
        print(f"{name} 排熱{waste/1e6:.0f}MW ラジエーター{T}K: 片面換算{waste/(SIGMA*T**4):,.0f}m2")

print("\n=== 4. 蓄積（SMES）とパルス ===")
E = 5e9  # 5 GJ
vol_field = E/mag_pressure(10)
m_struct = E*4500/8e8  # ビリアル下限: 密度4500kg/m3, 許容応力800MPa
print(f"SMES 5GJ: 10T磁場体積{vol_field:.0f}m3 構造質量の下限{m_struct/1000:.0f}t（コイル・冷凍容器込み実物は数倍）")
print(f"再充電: 2MWで{E/2e6/60:.0f}分 / 正味19MW全量で{E/19e6/60:.1f}分")
for m_t in (50, 500, 5000, 50000):
    h = E/(m_t*1000*G)
    print(f"  {m_t:,}t: 5GJの理想持ち上げ高さ{h:,.0f}m（効率50%で{h/2:,.0f}m）")

print("\n=== 5. 船の規模と出来る事（A登録版・推力360N） ===")
F = 360.0
for m_t in (50, 500, 5000, 50000):
    m = m_t*1000
    print(f"{m_t:,}t: 重量{m*G/1e6:.2f}MN / 正味19MW理想の上昇速度上限{19e6/(m*G):.2f}m/s / "
          f"宇宙での加速度{F/m*1000:.3f}mm/s2 Δv {F/m*86400:.1f}m/s/日 {F/m*86400*365/1000:.1f}km/s/年(推進剤が続く限り)")
print("推進剤: 622kg/日 -> 1年で227t。長期運用は推進剤量で決まる。")
print("\n確認の段階: 計算の実走確認。実物未製作・実機確認未実施。")
