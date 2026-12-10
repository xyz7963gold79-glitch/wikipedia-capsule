# -*- coding: utf-8 -*-
"""宇宙空間推進用ベクトル合成転換リアクターエンジン 設計計算

土台: 適正化版 (DOI 10.5281/zenodo.25054025)
  炉1基 核融合81MW・熱94MW・熱効率40%・発電37.6MW・正味19MW
  旧公称 推進15MW・効率60%・排気50km/s -> 推力360N・比推力5,099秒
分離型 (DOI 10.5281/zenodo.25066479) の発電機/エンジン分離・2段勾配を宇宙用に組み替える。

前提を明記した設計計算であり実測ではない。
"""
import math

g0 = 9.80665
c = 299_792_458.0
mu0 = 4 * math.pi * 1e-7
sigma = 5.670374419e-8
eV = 1.602176634e-19

# ---------- 電力配分 (炉1基あたり) ----------
NET = 19.0e6
alloc = {"推進": 17.0e6, "RF電離・アバランシェ予備電離": 0.8e6,
         "コイル励磁・SMES充電": 0.4e6, "補機・熱制御・航法": 0.8e6}
assert abs(sum(alloc.values()) - NET) < 1
P_PROP = alloc["推進"]
print("=== 電力配分 (炉1基, 正味19MW) ===")
for k, v in alloc.items():
    print(f"  {k}: {v/1e6:.1f} MW")

# ---------- 効率モデル ----------
# eta(ve) = eta_max * (0.5 ve^2) / (0.5 ve^2 + e_loss)
# e_loss: 電離+励起+壁損失の等価エネルギー (アルゴン, 電離15.8eV=38MJ/kgに損失込みで150MJ/kg)
ETA_MAX = 0.75      # 磁気ノズル+ICRH結合の上限目標 (旧一律60%からの改良目標)
E_LOSS = 150e6      # J/kg

def eta(ve):
    k = 0.5 * ve**2
    return ETA_MAX * k / (k + E_LOSS)

def thrust(P, ve):
    return 2 * eta(ve) * P / ve

print("\n=== 旧公称の再現 ===")
print(f"  15MW・効率60%・50km/s: 推力 {2*0.60*15e6/50e3:.0f} N, 比推力 {50e3/g0:.0f} 秒, "
      f"推進剤 {2*0.60*15e6/50e3/50e3*86400:.0f} kg/日")

print("\n=== 可変比推力モード (炉1基, 推進17MW, アルゴン) ===")
modes = [("高推力", 20e3), ("公称", 50e3), ("巡航", 100e3), ("長距離", 150e3)]
for name, ve in modes:
    F = thrust(P_PROP, ve)
    print(f"  {name}: 排気 {ve/1e3:.0f} km/s, 効率 {eta(ve)*100:.1f}%, 推力 {F:.0f} N, "
          f"比推力 {ve/g0:.0f} 秒, 推進剤 {F/ve*86400:.0f} kg/日")

print("\n=== 改良の伸び (50km/s, 炉1基) ===")
base = 360.0
step1 = 2 * 0.60 * P_PROP / 50e3
step2 = thrust(P_PROP, 50e3)
print(f"  旧公称 {base:.0f} N -> 電力配分15->17MWで {step1:.0f} N -> 効率60->{eta(50e3)*100:.1f}%で {step2:.0f} N "
      f"(合計 +{(step2/base-1)*100:.0f}%)")

print("\n=== 発電機の台数 (公称50km/s / 高推力20km/s) ===")
for n in (1, 4, 8, 16):
    P = P_PROP * n
    print(f"  炉{n}基: 正味 {19*n} MW, 推進 {17*n} MW, 公称推力 {thrust(P,50e3):.0f} N, "
          f"高推力 {thrust(P,20e3):.0f} N, 推進剤(公称) {thrust(P,50e3)/50e3*86400:.0f} kg/日")

# ---------- 勾配とプラズマ ----------
print("\n=== 磁気圧勾配 (重力加圧の代わり) ===")
for B in (10, 12, 15, 20):
    p = B**2 / (2 * mu0)
    print(f"  B={B} T: 磁気圧 {p/1e6:.2f} MPa, 喉部3mで約 {p/3/1e6:.1f} MPa/m")
# 喉部のプラズマ: アルゴン, 公称モード炉1基
m_ar = 39.95 * 1.66053906660e-27
mdot = thrust(P_PROP, 50e3) / 50e3
A_throat, v_throat = 0.20, 5.0e3   # 喉部断面積0.20m2, 喉部流速5km/s (前提)
n = mdot / (m_ar * v_throat * A_throat)
p_plasma = n * 40 * eV              # Te+Ti=40eV 相当
p_mag10 = 10**2 / (2 * mu0)
print(f"  喉部: 質量流量 {mdot*1000:.1f} g/s, 密度 {n:.2e} /m3, プラズマ圧 約{p_plasma:.0f} Pa, "
      f"ベータ(10T) {p_plasma/p_mag10:.1e}")
print(f"  アルゴン電離エネルギー: {15.8*eV/m_ar/1e6:.0f} MJ/kg, "
      f"水素: {13.6*eV/1.6726e-27/1e9:.2f} GJ/kg")

# ---------- 推力ベクトル制御 ----------
print("\n=== 推力ベクトル制御 (磁気ノズル偏向, 炉1基公称) ===")
F = thrust(P_PROP, 50e3)
for deg in (10, 15):
    r = math.radians(deg)
    print(f"  ±{deg}度: 横成分 {F*math.sin(r):.0f} N, 軸推力の損失 {(1-math.cos(r))*100:.1f}%")

# ---------- 推進剤なしの限界 ----------
print("\n=== 推進剤なし (光子・マイクロ波のみ) ===")
for n in (1, 8):
    P = P_PROP * n
    print(f"  炉{n}基 推進{P/1e6:.0f}MW: 放出のみ {P/c:.3f} N, 理想反射でも {2*P/c:.3f} N")
print(f"  推力456Nを光子で出すには {456*c/1e9:.0f} GW (炉 約{456*c/19e6:.0f} 基分)")

# ---------- 排熱 ----------
print("\n=== 排熱とラジエーター (炉1基) ===")
waste_reactor = 56e6
waste_prop = P_PROP * (1 - eta(50e3))
for T in (700, 900):
    q = 0.9 * sigma * T**4
    print(f"  排熱 炉56MW+推進損失{waste_prop/1e6:.1f}MW=約{(waste_reactor+waste_prop)/1e6:.0f}MW, "
          f"{T}K・放射率0.9: {q/1000:.1f} kW/m2, 片面換算 約{(waste_reactor+waste_prop)/q:.0f} m2")

# ---------- SMESパルス ----------
print("\n=== 蓄積とパルス運転 (SMES 5GJ/基) ===")
E = 5e9
for boost in (50e6, 100e6):
    t = E / boost
    Fp = thrust(P_PROP + boost, 20e3)
    print(f"  +{boost/1e6:.0f}MW上乗せ: {t:.0f} 秒持続, 高推力モードで推力 約{Fp:.0f} N, "
          f"500tへのΔv 約{Fp*t/500e3:.2f} m/s")
print(f"  再充電: 0.4MW配分で約{E/0.4e6/3600:.1f} 時間, 推進を止めて17MW回せば約{E/17e6/60:.0f} 分")

# ---------- 航行 ----------
def mission(m0_t, n_reactors, ve, dv, label):
    m0 = m0_t * 1000
    F = thrust(P_PROP * n_reactors, ve)
    m_prop = m0 * (1 - math.exp(-dv / ve))
    mdot = F / ve
    t_days = m_prop / mdot / 86400
    a = F / m0
    print(f"  {label}: 推力 {F:.0f} N, 初期加速度 {a*1000:.3f} mm/s2 ({a*86400:.1f} m/s/日), "
          f"Δv {dv/1000:.1f} km/s, 推進剤 {m_prop/1000:.0f} t, 噴射時間 約{t_days:.0f} 日")
    return t_days, m_prop / 1000

print("\n=== 航行の数字 (ロケット方程式, 噴射時間は連続噴射換算) ===")
mission(500, 1, 50e3, 6.5e3, "500t・炉1基 LEO->月周回(低推力Δv6.5km/s前提)")
mission(500, 1, 50e3, 10e3, "500t・炉1基 地球-火星片道(Δv10km/s予算)")
mission(500, 1, 100e3, 10e3, "500t・炉1基 同・巡航モード100km/s")
mission(1000, 4, 50e3, 10e3, "1,000t・炉4基 地球-火星片道")
mission(1000, 4, 50e3, 20e3, "1,000t・炉4基 往復級Δv20km/s")
mission(50000, 8, 50e3, 0.1e3, "50,000t・炉8基 軌道上機動100m/s")
mission(50000, 8, 50e3, 1e3, "50,000t・炉8基 軌道変更1km/s")
mission(50000, 16, 50e3, 1e3, "50,000t・炉16基 軌道変更1km/s")

print("\n=== 燃料と寿命 ===")
rate = 81e6 / (17.6e6 * eV)          # 反応/秒
d_per_year = rate * 2.014 * 1.66053906660e-27 * 86400 * 365
print(f"  炉1基 重水素消費 約{d_per_year:.1f} kg/年 (トリチウムはブランケットで増殖前提)")
print(f"  推進剤(公称・炉1基) {thrust(P_PROP,50e3)/50e3*86400*365/1000:.0f} t/年連続 -> 寿命は推進剤と部品で決まる")
print(f"  参考: 既存の磁気ノズル系(VASIMR)は200kW級の試験段階。本設計の推進17MW/基は約{17e6/200e3:.0f}倍の規模")
