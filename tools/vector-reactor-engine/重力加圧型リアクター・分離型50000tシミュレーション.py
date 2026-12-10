# -*- coding: utf-8 -*-
"""
重力加圧型リアクター・分離型 50,000t 設計シミュレーション (2026-12-11, AIS)

条件: 総質量50,000t厳守 / 時間無制限 / 確実に大気圏外(高度100km)へ /
      主方式は推進剤なし / 補助推進剤は最後の手段のみ / 発電機とエンジンの分離

計算するもの:
 1. 極低速上昇の機械的動力 (時間無制限で下がる分)
 2. 重量を支え続ける力の作り方ごとの動力 (吸気揚力=誘導動力, 翼, 光子)
 3. 浮力(大型エンベロープ)の高度ごとの規模と質量
 4. 分離型の炉規模・勾配・蓄積・電磁バリア
 5. 補助エンジン(化学)の鉛直シミュレーションによる推進剤量
 6. 軌道投入まで含めた場合 / テザー(構造物)方式の比較
 7. 質量収支
前提はすべて定数として明記する。実測ではない。
"""
import math

# ---------- 定数・前提 ----------
G0 = 9.80665
RE = 6371e3
MU = 3.986004418e14
MU0 = 4 * math.pi * 1e-7
C = 299792458.0
M_SHIP = 50_000e3          # kg 総質量(厳守)
H_TARGET = 100e3           # m 大気圏外の定義(カーマン線)
# 適正化版A(登録版) 1基: 核融合81MW 熱94MW 発電37.6MW 正味19MW
REACTOR_NET = 19e6
REACTOR_GROSS = 37.6e6
REACTOR_MASS = 400e3       # kg/基 炉+コイル+遮蔽+ラジエーター(数百トン級の公称前提)
# 大気密度 (US標準大気の代表値 kg/m3)
ATM = [(0,1.225),(10e3,0.4135),(20e3,0.0889),(30e3,0.01841),(40e3,0.003996),
       (50e3,0.001027),(60e3,0.0003097),(70e3,8.283e-5),(80e3,1.846e-5),
       (90e3,3.396e-6),(100e3,5.604e-7)]

def rho_atm(h):
    if h <= 0: return ATM[0][1]
    for (h1,r1),(h2,r2) in zip(ATM, ATM[1:]):
        if h1 <= h <= h2:
            return math.exp(math.log(r1) + (math.log(r2)-math.log(r1))*(h-h1)/(h2-h1))
    return ATM[-1][1]

def g_at(h): return MU/(RE+h)**2
W0 = M_SHIP*G0

print("="*72)
print("0. 基本量")
print(f"総質量 {M_SHIP/1e3:,.0f} t  重量(地表) {W0/1e6:.1f} MN  重量(100km) {M_SHIP*g_at(100e3)/1e6:.1f} MN")
pe100 = M_SHIP*MU*(1/RE - 1/(RE+H_TARGET))
print(f"100kmまでの位置エネルギー {pe100/1e12:.2f} TJ")

print()
print("="*72)
print("1. 時間無制限の効果: 機械的動力 = 重量 x 上昇速度 (地表値)")
for v in (5.0, 1.0, 0.5, 0.1, 0.05):
    p = W0*v
    t = H_TARGET/v
    print(f"  {v:5.2f} m/s : 動力 {p/1e6:8.1f} MW   100kmまで {t/86400:6.2f} 日"
          f"   (適正化版A 正味19MW x {p/REACTOR_NET:.1f} 基分, 効率100%換算)")
print("  -> 動力は速度でいくらでも下げられる。壁は動力ではなく『支える力』。")

print()
print("="*72)
print("2. 支える力の作り方ごとの動力 (ホバリング, 重量=揚力)")
print(" (a) 吸気プラズマ揚力: 誘導動力 P = T^1.5 / sqrt(2 rho A)  (理想, 効率100%)")
for h in (0, 10e3, 20e3, 30e3, 50e3):
    rho = rho_atm(h); T = M_SHIP*g_at(h)
    row = []
    for A in (1e4, 1e5, 1e6):
        row.append(f"A={A:,.0f}m2:{T**1.5/math.sqrt(2*rho*A)/1e9:8.2f}GW")
    print(f"  高度{h/1e3:5.0f}km rho={rho:.3e}  " + "  ".join(row))
print("  -> 吸気揚力は時間によらずGW級。薄くなるほど悪化する。")
# 船載電力で出せる吸気揚力
P_avail = 120e6; eff = 0.70; A_disk = 1e5
for h in (0, 10e3, 20e3):
    T = (P_avail*eff)**(2/3) * (2*rho_atm(h)*A_disk)**(1/3)
    print(f"  船載120MW(効率70%)・円板10万m2の吸気揚力 高度{h/1e3:.0f}km: {T/1e6:.2f} MN"
          f" = 重量の {T/W0*100:.2f}%")
print(" (b) 翼: P = W*v/(L/D),  S=20万m2 CL=1.0 L/D=15 と置く")
for h in (0, 10e3, 20e3, 30e3, 40e3):
    rho = rho_atm(h); W = M_SHIP*g_at(h)
    v = math.sqrt(2*W/(rho*2e5*1.0))
    print(f"  高度{h/1e3:5.0f}km: 必要速度 {v:7.0f} m/s  動力 {W*v/15/1e9:6.2f} GW")
print(" (c) 光子・マイクロ波のみ: F = P/c")
for P in (19e6, 152e6, 1e9):
    print(f"  {P/1e6:7.0f} MW -> {P/C:.3f} N (重量490MNの {P/C/W0:.2e})")
print(f"  重量を光子で支えるには {W0*C/1e15:.3f} PW (ペタワット) が要る")
print(" (d) 炉の比出力の壁")
print(f"  適正化版A: 正味19MW / {REACTOR_MASS/1e3:.0f}t = {REACTOR_NET/REACTOR_MASS:.1f} W/kg")
print(f"  船50,000t全部を炉にしても正味 {M_SHIP/REACTOR_MASS*REACTOR_NET/1e9:.2f} GW"
      f" (構造も積荷もゼロの上限)")
print("  -> 地表ホバリングだけでも吸気で約22GW(円板10万m2)・翼で約2GW級。")
print("     船載炉のままでは、空気を相手に重量を支える形は閉じない。")

print()
print("="*72)
print("3. 浮力: ヘリウム大型エンベロープ(外部構造) の高度ごとの規模")
print("   前提: 球形, 膜+継ぎ目 0.030 kg/m2, 吊索=ケブラー級(強度3GPa, 安全率2, 長さ=直径)")
print("         ヘリウム密度=空気の0.138倍。船50,000t+膜+吊索を釣り合わせる反復計算")
def balloon(h, m_ship=M_SHIP):
    rho = rho_atm(h)
    m = m_ship
    for _ in range(200):
        V = m/(rho*(1-0.138))
        r = (3*V/(4*math.pi))**(1/3)
        env = 4*math.pi*r*r*0.030
        tapes = (m_ship*G0)*2.0*(2*r)/(3e9/1440)   # F*SF*L / 比強度
        m_new = m_ship + env + tapes
        if abs(m_new-m) < 1.0: m = m_new; break
        m = m_new
    V = m/(rho*(1-0.138)); r = (3*V/(4*math.pi))**(1/3)
    return r, 4*math.pi*r*r*0.030, (m_ship*G0)*2.0*(2*r)/(3e9/1440), V
for h in (30e3,40e3,50e3,60e3,70e3,80e3,90e3):
    r, env, tapes, V = balloon(h)
    print(f"  高度{h/1e3:5.0f}km: 直径 {2*r/1e3:6.2f} km  膜 {env/1e3:8.0f} t  吊索 {tapes/1e3:7.0f} t"
          f"  外部構造計 {(env+tapes)/1e3:8.0f} t  体積 {V:.2e} m3")
print("  -> 算術は80km級まで収束するが、直径数km〜20km級・膜と吊索だけで数万トン。")
print("     風・展開・膜応力・荷重集中は未検証で、実在の気球(数トン級)とは4桁違う。")

print()
print("="*72)
print("4. 分離型の船側設計 (発電機=上デッキ / リアクターエンジン=下デッキ)")
N_GEN = 8
print(f" 発電機: 適正化版A x {N_GEN} 基  核融合 {81*N_GEN} MW 熱 {94*N_GEN} MW"
      f" 発電gross {37.6*N_GEN:.0f} MW 正味 {19*N_GEN} MW  排熱 {56*N_GEN} MW")
print(f"   質量 {N_GEN*REACTOR_MASS/1e3:,.0f} t  ラジエーター(700K) 約{4143*N_GEN:,} m2  熱効率40% (カルノー限界70%の内側)")
print(f" 電気の勾配: 高圧バス 100 kV, 正味{19*N_GEN}MW の電流 {19*N_GEN*1e6/100e3:,.0f} A (4系統に分けて1系統 {19*N_GEN*1e6/100e3/4:,.0f} A)")
B = 10.0; p_mag = B*B/(2*MU0)
print(f" 圧力の勾配: 高圧側マス B={B:.0f}T 磁気圧 {p_mag/1e6:.2f} MPa -> 喉部3m 約{p_mag/3/1e6:.1f} MPa/m -> 低圧側 真空/薄い大気")
for Bt in (20,30):
    print(f"   参考 B={Bt}T: 磁気圧 {Bt*Bt/(2*MU0)/1e6:.1f} MPa 勾配 {Bt*Bt/(2*MU0)/3/1e6:.1f} MPa/m (コイル質量は磁場の2乗で増)")
A_barrier = 2000.0
p_grav = W0/A_barrier
print(f" 重力加圧(荷重): バリア面積 {A_barrier:,.0f} m2 (4基x500m2) で {p_grav/1e6:.3f} MPa"
      f"  / 旧版の100m2では {W0/100/1e6:.2f} MPa")
print(f" 電磁バリア離床: 地上側コイルとの隙間で要る磁場 B=sqrt(2 mu0 p) = {math.sqrt(2*MU0*p_grav):.2f} T"
      f"  (地上設備と組む数cm〜数十cm級の浮上。高度を稼ぐ力ではない)")
print(f" 蓄積: SMES 5GJ x 4基 = 20 GJ (旧版2.43TJ/基は構造だけで万トン級のため廃止)")
print(f"   20GJ は 50,000t の位置エネルギー換算で {20e9/W0:.1f} m 分。姿勢・緊急・離床補助用で、上昇の主役ではない")
print(f"   再充電: 16MW配分で {20e9/16e6/60:.0f} 分")
# 宇宙での低推力
P_prop = 120e6; eff_p = 0.60; ve = 50e3
F_plasma = 2*eff_p*P_prop/ve
print(f" 真空でのプラズマ推進(推進剤使用時): {P_prop/1e6:.0f}MW 効率60% 排気50km/s -> 推力 {F_plasma:,.0f} N"
      f"  50,000tで {F_plasma/M_SHIP*86400:.2f} m/s/日")

print()
print("="*72)
print("5. 補助エンジン(最後の手段): 浮力の天井から100km到達までの化学推進")
print("   前提: LOX/LH2 比推力450秒, 鉛直, 空気抵抗込み(正面500m2 Cd0.4), 推力は初期推力重量比で固定")
def rocket_apex(h0, m_prop, tw, isp=450.0, m0=M_SHIP, dt=0.05):
    h, v, m, t = h0, 0.0, m0, 0.0
    thrust = tw*m0*g_at(h0)
    mdot = thrust/(isp*G0)
    burned = 0.0; t_burn = 0.0
    apex = h
    while t < 4000:
        F = 0.0
        if burned < m_prop:
            F = thrust; dm = min(mdot*dt, m_prop-burned)
            burned += dm; m -= dm; t_burn = t
        drag = 0.5*rho_atm(h)*v*abs(v)*0.4*500
        a = F/m - g_at(h) - drag/m
        v += a*dt; h += v*dt; t += dt
        apex = max(apex, h)
        if v < 0 and burned >= m_prop: break
        if h < h0 - 1000: break
    return apex, t_burn
def solve_prop(h0, tw, target=H_TARGET):
    lo, hi = 0.0, 0.60*M_SHIP
    for _ in range(40):
        mid = (lo+hi)/2
        apex, _ = rocket_apex(h0, mid, tw)
        if apex < target: lo = mid
        else: hi = mid
    apex, tb = rocket_apex(h0, hi, tw)
    return hi, apex, tb
results = {}
for h0 in (40e3, 50e3, 60e3, 70e3, 80e3):
    for tw in (1.5, 2.5):
        mp, apex, tb = solve_prop(h0, tw)
        results[(h0,tw)] = mp
        print(f"  分離高度{h0/1e3:5.0f}km 推力重量比{tw}: 推進剤 {mp/1e3:8.0f} t"
              f" (総質量の {mp/M_SHIP*100:4.1f}%)  燃焼 {tb:5.0f} 秒  到達 {apex/1e3:.1f} km"
              f"  推力 {tw*M_SHIP*g_at(h0)/1e9:.2f} GN")
print("  -> 浮力の天井を上げるほど推進剤は減るが、エンベロープが桁で膨らむ。")
print("     到達後は落下する(弾道)。『大気圏外到達』と『軌道に留まる』は別物。")

print()
print("="*72)
print("6. 軌道投入まで含めた場合 / 構造物(テザー)方式")
v_orb = math.sqrt(MU/(RE+100e3))
print(f" 高度100km円軌道速度 {v_orb/1e3:.2f} km/s  運動エネルギー {0.5*M_SHIP*v_orb**2/1e12:.0f} TJ"
      f" (位置48TJの約{0.5*M_SHIP*v_orb**2/pe100:.0f}倍)")
for dv, isp, name in ((8500,450,"化学450秒"),(8500,900,"核熱900秒"),(7800,450,"浮力60kmから化学")):
    mr = math.exp(dv/(isp*G0))
    print(f"  Δv {dv/1e3:.1f}km/s {name}: 質量比 {mr:.2f}  50,000t総質量なら到達質量 {M_SHIP/mr/1e3:,.0f} t"
          f" / 50,000tを届けるなら初期 {M_SHIP*mr/1e3:,.0f} t (単段・構造ゼロの理想)")
print("  -> 船50,000tを総質量のまま軌道へ留める形は、化学でも核熱でも単段では閉じない。")
print(f"     実機の軌道積荷率3.5%と置くと、50,000tを届ける外部多段ブースターの初期質量は約{M_SHIP/0.035/1e3:,.0f} t")
print("     軌道に留まるには、その外部ブースターか軌道上給油か構造物(テザー)が要る。")
for v in (0.5, 1.0, 2.0):
    print(f"  浮力上昇 {v} m/s なら 60kmまで {60e3/v/3600:.1f} 時間 (風と熱の管理が実務の壁)")
for v in (0.1, 0.5, 1.0):
    print(f"  テザー/塔を {v} m/s で登る機械的動力 {W0*v/1e6:.0f} MW"
          f"  100kmまで {100e3/v/86400:.1f} 日  (重量は構造が受け持つ)")
for sigma, name in ((3e9,"ケブラー級3GPa"), (50e9,"CNT理論50GPa")):
    print(f"  490MNを吊る断面積({name}, 安全率2): {W0*2/sigma:.3f} m2  (自重とテーパーは別。地球用テザー材料は未到達)")

print()
print("="*72)
print("7. 質量収支 (推奨構成: 浮力60km + 補助化学・推力重量比2.5)")
mp = results[(60e3, 2.5)]
items = [
    ("発電機 適正化版A x8 (炉・コイル・遮蔽・ラジエーター)", N_GEN*REACTOR_MASS),
    ("リアクターエンジン x4 (ミラー・喉部・ノズル・吸気・バリアコイル)", 4*600e3),
    ("SMES 5GJ x4 + 電源変換・100kVバス", 4*150e3 + 200e3),
    ("補助推進剤 LOX/LH2 (シミュレーション値)", mp),
    ("補助エンジン+タンク+配管 (推力1.2GN級, 前提)", 2500e3),
    ("船体構造・枡形シリンダー・デッキ・翼(ラジエーター支持)", 9000e3),
    ("熱制御・航法・通信・生命維持・予備", 2000e3),
]
subtotal = sum(m for _, m in items)
for name, m in items:
    print(f"  {name}: {m/1e3:8.0f} t")
print(f"  小計: {subtotal/1e3:,.0f} t")
print(f"  積荷・余裕として残る分: {(M_SHIP-subtotal)/1e3:,.0f} t  (総質量50,000t厳守)")
r, env, tapes, V = balloon(60e3)
print(f"  ※外部構造(船の50,000tの外): エンベロープ直径{2*r/1e3:.2f}km 膜{env/1e3:,.0f}t 吊索{tapes/1e3:,.0f}t"
      f" + 地上コイル設備")
print(f"  ※構造・エンジン質量は前提値であり、詳細設計で数倍に振れ得る。余裕がその吸収先。")
print()
print("確認の段階: 実走確認(このプログラムの実行)。実物未製作・実機確認未実施。")
