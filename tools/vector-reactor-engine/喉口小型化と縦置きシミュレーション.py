# -*- coding: utf-8 -*-
"""喉口小型化と縦置きの設計スクリーニング計算。

土台:
  適正化版 DOI 10.5281/zenodo.25054025
  分離型50,000t設計 DOI 10.5281/zenodo.25066479
  宇宙空間推進用 DOI 10.5281/zenodo.25073119

現行宇宙版は喉部「長さ」3 m、断面積0.20 m2の前提であり、
円形なら口径は約0.50 mである。本計算は口径と長さを別々に振る。

コイルは有限長ソレノイドの一次スクリーニング:
  B = mu0 * Je * w * G,  G=(L/2)/sqrt((L/2)^2+r_mean^2)
  Je <= 100 A/mm2（巻線パック全体）, Je*B*r_mean <= 400 MPa
  巻線パック密度7,000 kg/m3、搭載質量=3*パック+1.0 t/基
このモデルは超伝導線の臨界電流の磁場・温度・角度依存、クエンチ、
接続、遮蔽、詳細な三次元応力を含まない。実測ではない。
"""
import math

MU0 = 4 * math.pi * 1e-7
G0 = 9.80665
EV = 1.602176634e-19
M_AR = 39.95 * 1.66053906660e-27
P_PROP = 17.0e6              # 炉1基の推進電力 W
ETA_MAX = 0.75
E_LOSS = 150e6               # J/kg（宇宙版と同じ）
JE_MAX = 100e6               # A/m2 = 100 A/mm2、巻線パック全体
SIGMA_ALLOW = 400e6          # Pa、フープ応力スクリーニング
RHO_PACK = 7000.0
WALL_FRACTION = 0.05         # 推進入力のうち喉部壁へ行く割合（基準）
V_THROAT = 5.0e3             # m/s（宇宙版の喉部流速前提）
T_PLASMA_EV = 40.0           # Te+Ti相当


def eta(ve, eta_max=ETA_MAX, e_loss=E_LOSS):
    k = 0.5 * ve**2
    return eta_max * k / (k + e_loss)


def thrust(power, ve, eta_max=ETA_MAX, e_loss=E_LOSS):
    return 2 * eta(ve, eta_max, e_loss) * power / ve


def magnetic_pressure(b):
    return b**2 / (2 * MU0)


def geometry(a, w, length):
    r = a + w / 2
    return (length / 2) / math.sqrt((length / 2) ** 2 + r**2)


def coil_design(d, b, length):
    """目標磁場に要る巻線厚を、電流密度とフープ応力の上限内で解く。"""
    a = d / 2

    def field(w):
        r = a + w / 2
        je = min(JE_MAX, SIGMA_ALLOW / (b * r))
        return MU0 * je * w * geometry(a, w, length)

    # 有限長係数のため極端に厚い側では単調でない。最小の実用根を走査してから二分法。
    grid = [0.001 + i * 0.001 for i in range(2000)]
    lo = grid[0]
    hi = None
    for w in grid[1:]:
        if field(w) >= b:
            hi = w
            break
        lo = w
    if hi is None:
        raise ValueError(f"到達不能: d={d}, B={b}, L={length}")
    for _ in range(100):
        w = (lo + hi) / 2
        if field(w) < b:
            lo = w
        else:
            hi = w
    w = (lo + hi) / 2
    r = a + w / 2
    je = min(JE_MAX, SIGMA_ALLOW / (b * r))
    pack = math.pi * ((a + w) ** 2 - a**2) * length * RHO_PACK
    return {
        "w": w, "je": je, "stress": je * b * r, "pack_t": pack / 1000,
        "installed_t": 3 * pack / 1000 + 1.0, "g": geometry(a, w, length),
    }


def max_field_screen(d, length=3.0, w=0.25):
    """巻線厚0.25 m固定時の、電流密度／応力だけから見た上限。"""
    a = d / 2
    r = a + w / 2
    g = geometry(a, w, length)
    b_current = MU0 * JE_MAX * w * g
    b_stress = math.sqrt(MU0 * SIGMA_ALLOW * w * g / r)
    return min(b_current, b_stress)


def aperture(d, n=1):
    return n * math.pi * d**2 / 4


def wall_area(d, length, n=1):
    return n * math.pi * d * length


def plasma_state(area, mdot):
    n = mdot / (M_AR * V_THROAT * area)
    return n, n * T_PLASMA_EV * EV


F_NOM = thrust(P_PROP, 50e3)
MDOT_NOM = F_NOM / 50e3
F_HIGH = thrust(P_PROP, 20e3)
MDOT_HIGH = F_HIGH / 20e3

print("=== 土台の再現と用語の区別 ===")
print(f"現行: 喉部長さ3.0 m、断面積0.20 m2前提 -> 円形口径 {2*math.sqrt(0.20/math.pi):.3f} m")
print(f"炉1基 推進17 MW: 公称推力 {F_NOM:.0f} N、流量 {MDOT_NOM*1000:.2f} g/s")
print(f"高推力モード: {F_HIGH:.0f} N、流量 {MDOT_HIGH*1000:.2f} g/s")
print(f"10 T磁気圧 {magnetic_pressure(10)/1e6:.2f} MPa、3 m勾配 {magnetic_pressure(10)/3/1e6:.1f} MPa/m")
print(f"注意: 磁気圧x現行面積 = {magnetic_pressure(10)*0.20/1e6:.2f} MNだが実推力は{F_NOM:.0f} N。"
      f"比は約{magnetic_pressure(10)*0.20/F_NOM:,.0f}倍で、圧力x面積を推力に数えてはならない")

print("\n=== 口径スイープ（長さ3 m、目標12 T、単一喉口へ17 MW） ===")
print("口径m 面積m2 巻線厚m JeA/mm2 応力MPa パックt 搭載t 厚0.25m時B上限T 電力密度MW/m2 壁熱5%MW/m2 密度公称/m3")
for d in (3.0, 1.5, 1.0, 0.5, 0.3, 0.2, 0.1):
    c = coil_design(d, 12, 3.0)
    a = aperture(d)
    n, _ = plasma_state(a, MDOT_NOM)
    print(f"{d:4.1f} {a:7.3f} {c['w']:7.3f} {c['je']/1e6:7.1f} {c['stress']/1e6:7.0f} "
          f"{c['pack_t']:7.2f} {c['installed_t']:7.2f} {max_field_screen(d):7.1f} "
          f"{P_PROP/a/1e6:9.1f} {WALL_FRACTION*P_PROP/wall_area(d,3)/1e6:8.3f} {n:.2e}")

print("\n=== 小型単一喉口の壁（L=6d、17 MWを1基へ集中） ===")
print("口径m 長さm 電力密度MW/m2 現行比 壁熱5% 壁熱10% 密度公称 密度高推力 壁熱0.5MW/m2で通せるMW(5%/10%)")
base_density = P_PROP / aperture(0.5)
for d in (0.5, 0.35, 0.3, 0.25, 0.2, 0.15, 0.1):
    length = 6 * d
    a, wa = aperture(d), wall_area(d, length)
    n1, p1 = plasma_state(a, MDOT_NOM)
    n2, _ = plasma_state(a, MDOT_HIGH)
    pmax5 = 0.5e6 * wa / 0.05 / 1e6
    pmax10 = 0.5e6 * wa / 0.10 / 1e6
    print(f"{d:4.2f} {length:5.2f} {P_PROP/a/1e6:9.1f} {P_PROP/a/base_density:6.2f} "
          f"{.05*P_PROP/wa/1e6:7.3f} {.10*P_PROP/wa/1e6:7.3f} {n1:.2e} {n2:.2e} "
          f"{pmax5:6.1f}/{pmax10:5.1f}  プラズマ圧公称{p1/1000:.2f}kPa")

print("\n=== 長さスイープ（口径0.25 m、12 T、1基4.25 MW） ===")
for length in (0.75, 1.5, 2.5, 3.0):
    c = coil_design(0.25, 12, length)
    print(f"L={length:.2f} m (L/d={length/0.25:.0f}): 勾配 {magnetic_pressure(12)/length/1e6:.1f} MPa/m、"
          f"搭載 {c['installed_t']:.2f} t/基、壁熱5% {.05*4.25e6/wall_area(.25,length)/1e6:.3f} MW/m2、"
          f"滞在 {length/V_THROAT*1000:.2f} ms")
f_ci = 1.602176634e-19 * 12 / (2 * math.pi * M_AR)
print(f"アルゴン1価イオンのサイクロトロン周波数（12 T）約 {f_ci/1e6:.2f} MHz。"
      f"1.5 m・5 km/sの滞在0.30 msでも約 {f_ci*1.5/V_THROAT:.0f} 周期（吸収長の実証とは別）")

print("\n=== 並列モジュール候補（炉1基17 MW、総面積を現行級に維持） ===")
candidates = [
    ("現行 1x0.50m", 0.50, 3.0, 10, 1),
    ("現行改良 1x0.50m", 0.50, 3.0, 12, 1),
    ("単一小型 1x0.30m", 0.30, 1.8, 15, 1),
    ("2x0.35m", 0.35, 2.1, 15, 2),
    ("3x0.30m", 0.30, 1.8, 15, 3),
    ("推奨 4x0.25m", 0.25, 1.5, 15, 4),
    ("6x0.20m", 0.20, 1.2, 15, 6),
    ("9x0.167m", 0.167, 1.0, 15, 9),
]
for label, d, length, b, n in candidates:
    c = coil_design(d, b, length)
    a, wa = aperture(d, n), wall_area(d, length, n)
    print(f"{label}: B設計{b} T、磁気圧{magnetic_pressure(b)/1e6:.1f} MPa、勾配{magnetic_pressure(b)/length/1e6:.1f} MPa/m、"
          f"総面積{a:.3f} m2、電力密度{P_PROP/a/1e6:.1f} MW/m2、壁熱5% {.05*P_PROP/wa/1e6:.3f} MW/m2、"
          f"応力{c['stress']/1e6:.0f} MPa、搭載計{n*c['installed_t']:.1f} t、磁気圧x面積指標{magnetic_pressure(b)*a/1e6:.1f} MN（推力ではない）、1基停止時面積{(n-1)/n*100:.0f}%")

print("\n=== 推奨案の運転点と冗長性 ===")
# 15 Tで構造を切り、公称12 Tで運転する
for b in (12, 15):
    print(f"4x0.25 m・L1.5 m・{b} T: 磁気圧 {magnetic_pressure(b)/1e6:.2f} MPa、"
          f"勾配 {magnetic_pressure(b)/1.5/1e6:.1f} MPa/m")
for active in (4, 3, 2):
    a, wa = aperture(.25, active), wall_area(.25, 1.5, active)
    print(f"稼働{active}基へ17 MWを再配分: 1基{17/active:.2f} MW、電力密度{P_PROP/a/1e6:.1f} MW/m2、"
          f"壁熱5% {.05*P_PROP/wa/1e6:.3f} MW/m2、10% {.10*P_PROP/wa/1e6:.3f} MW/m2")
print(f"再配分しなければ推力は4基{F_NOM:.0f} N、3基{F_NOM*3/4:.0f} N、2基{F_NOM/2:.0f} N（効率一定の一次計算）")

print("\n=== 高磁場で見込める物理量（推力への計上はしない） ===")
for b in (10, 12, 15):
    r_larmor = M_AR * V_THROAT / (1.602176634e-19 * b)
    mirror = b / 0.5
    loss_angle = math.degrees(math.asin(math.sqrt(1 / mirror)))
    print(f"{b} T: Arイオン旋回半径(5 km/s) {r_larmor*1000:.3f} mm、出口0.5 Tならミラー比{mirror:.0f}、"
          f"損失円錐半角{loss_angle:.1f}度")
print(f"効率感度: 基準 {F_NOM:.0f} N / eta_max0.78なら {thrust(P_PROP,50e3,.78):.0f} N / "
      f"損失200MJ/kgなら {thrust(P_PROP,50e3,e_loss=200e6):.0f} N / eta_max0.60相当の旧前提は408 N級")
print("結論: 小型化その物では推力は増えない。公称推力は455 Nのまま計上し、効率の伸びは実験後のみ。")

print("\n=== 大気圏内吸気との切り分け（分離型50,000 t） ===")
# 分離型と同じ理想誘導動力モデル。地表、120 MW、効率70%、円板100,000 m2。
rho_air, a_disk, p_air, eff_air = 1.225, 1e5, 120e6, 0.70
t_air = (p_air * eff_air) ** (2 / 3) * (2 * rho_air * a_disk) ** (1 / 3)
v_i = math.sqrt(t_air / (2 * rho_air * a_disk))
mdot_air = rho_air * a_disk * v_i
area_32 = aperture(.25, 32)
print(f"吸気微調整力 約{t_air/1e6:.1f} MN、誘導速度 {v_i:.1f} m/s、空気流量 約{mdot_air/1000:.0f} t/s")
print(f"炉8基分の推奨喉口32基の総面積は {area_32:.2f} m2。同じ空気を地表密度のまま通す単純換算速度は "
      f"{mdot_air/(rho_air*area_32)/1000:.0f} km/sで、吸気全体を小喉口へ集める形は成立しない")
print("大気圏内は大面積の低圧吸気・分散加速が別に要る。小喉口は宇宙用プラズマ核と微調整用に限る")
print(f"1モジュール4.25 MWは既存200 kW級磁気ノズル試験の約{4.25/.2:.0f}倍（単一17 MWでは85倍）")
print(f"搭載質量の差: 現行スクリーニング10.3 t/炉 -> 推奨22.2 t/炉（+11.9 t）。"
      f"500 t船へ単純加算すると加速度は約{(1-500/511.9)*100:.1f}%下がる")

print("\n=== 縦置き・横置きの力学 ===")
# 推奨モジュール搭載質量（15T設計）
module_t = coil_design(.25, 15, 1.5)["installed_t"]
print(f"推奨モジュール搭載質量 約{module_t:.2f} t/基、地上重量 {module_t*1000*G0/1000:.1f} kN/基")
print(f"公称推力は1基 {F_NOM/4:.0f} N。地上重量は推力の約 {module_t*1000*G0/(F_NOM/4):.0f} 倍")
for mass_t, reactors in ((500, 1), (1000, 4), (50000, 8)):
    f = F_NOM * reactors
    print(f"{mass_t:,} t・炉{reactors}基: 推力{f:,.0f} N、重量{mass_t*1000*G0/1e6:.2f} MN、"
          f"推力/重量 {f/(mass_t*1000*G0)*100:.4f}%、加速度 {f/(mass_t*1000)*1000:.3f} mm/s2")
for offset in (0.1, 0.5, 2.0, 5.0):
    print(f"推力線の重心ずれ{offset:.1f} m: トルク {F_NOM*offset:.0f} N m（炉1基公称）")
for deg in (10, 15, 25):
    print(f"噴流半角{deg}度: 後方20 mで半径 {20*math.tan(math.radians(deg)):.1f} m、"
          f"50 mで {50*math.tan(math.radians(deg)):.1f} m（ラジエーター・構造をこの円錐外へ）")
print(f"直交縦置きを15度だけ偏向: 船軸成分 {F_NOM*math.sin(math.radians(15)):.0f} N、"
      f"残る直交成分 {F_NOM*math.cos(math.radians(15)):.0f} N。90度転換にはならない")
for h in (5, 10, 30):
    print(f"液体アルゴン落差{h} mの静水圧 約 {1395*G0*h/1000:.0f} kPa（地上では重力供給を助けるが宇宙では消える）")
print(f"遮蔽距離20 m→50 mで幾何学的な束は {(50/20)**2:.2f} 分の1（細長い船軸配置が有利な理由）")
print(f"補助化学エンジン推力重量比2.5ではモジュール荷重 約{module_t*1000*G0*2.5/1000:.0f} kN/基。"
      "縦軸なら圧縮・引張の素直な荷重経路、横軸なら支持部の曲げとして受ける")

print("\n=== 配置の結論（計算からの読み） ===")
print("1 塔型縦置き（船体長軸=エンジン軸、噴流は真下）: 地上荷重と大気圏内微調整・宇宙巡航を同じ軸で兼ねられる")
print("2 横長・船軸配置（船体長軸=エンジン軸、噴流は真後ろ）: 宇宙専用巡航では遮蔽距離とラジエーター展開に有利")
print("3 横長船への直交縦置き（エンジン軸が船体長軸に直交）: 船全体を90度向け直すか噴流を90度曲げる必要があり不採用")
print("宇宙では1と2の推進性能は同じ。差は重心、構造、遮蔽、噴流干渉、整備、地上兼用で決まる")
