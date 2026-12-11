#!/usr/bin/env python3
"""50,000t級を静止軌道(GEO)へ上げる組み合わせ設計の計算。

前提は登録済み設計に合わせる:
- 適正化版 DOI 10.5281/zenodo.25054025 (炉A: 核融合81MW・熱94MW・熱効率40%・正味19MW、壁32.6m2)
- 分離型50,000t DOI 10.5281/zenodo.25066479 (浮力60km、補助推進剤11,029tで100km弾道)
- 宇宙空間推進用 DOI 10.5281/zenodo.25073119 (炉1基455N、排気50km/s公称)
- 喉口小型化と縦置き DOI 10.5281/zenodo.25084712 (口径0.25m×4基並列/炉、塔型縦置き)

旧前提(熱200.9MW・正味138.5MW・カルノー限界超えの効率・蓄積2.43TJ/台・
揚力15.92GN)は使わない。すべて設計計算であり実測ではない。
"""
import math

MU = 3.986004418e14      # m3/s2
R_E = 6_371_000.0        # m
G0 = 9.80665
R_LEO = R_E + 400_000.0  # 高度400km円軌道
R_GEO = 42_164_000.0     # 静止軌道半径
M_SHIP = 50_000.0        # t、静止軌道に残る船の質量(厳守)

def line(t=""):
    print(t)

line("=" * 72)
line("1. 2段循環の評価(適正化した数字)")
line("=" * 72)
# 炉A 1基
P_FUS, P_TH, ETA, WALL = 81.0, 94.0, 0.40, 32.6   # MW, MW, -, m2
P_GROSS = P_TH * ETA                                # 37.6 MW
P_NET = 19.0
P_HOUSE = P_GROSS - P_NET                           # 所内動力 18.6 MW
neutron = lambda pf: 0.8 * pf / WALL                # D-T中性子壁負荷 MW/m2
line(f"炉A 1基: 核融合{P_FUS}MW 熱{P_TH}MW 発電gross{P_GROSS:.1f}MW 所内{P_HOUSE:.1f}MW 正味{P_NET}MW")
line(f"中性子壁負荷(公称): {neutron(P_FUS):.2f} MW/m2 (材料の目安2.5 MW/m2)")

# D-T燃料消費: 17.6MeV/反応、D+T=5u
def fuel_kg_yr(p_mw):
    reactions = p_mw * 1e6 / (17.6e6 * 1.602176634e-19)
    return reactions * 5 * 1.66053906660e-27 * 365.25 * 86400
line(f"D-T燃料消費(公称): {fuel_kg_yr(P_FUS):.1f} kg/年/基")
line()
line("帰還利得gの定常状態(増えた分は燃料の燃焼増として数える):")
line(f"{'g':>5} {'倍率':>6} {'熱MW':>8} {'核融合MW':>9} {'壁負荷':>8} {'燃料kg/年':>10} {'正味MW*':>8}")
for g in (0.0, 0.1, 0.2, 0.3, 0.4):
    k = 1.0 / (1.0 - g)
    line(f"{g:5.1f} {k:6.2f} {P_TH*k:8.1f} {P_FUS*k:9.1f} {neutron(P_FUS*k):8.2f} "
         f"{fuel_kg_yr(P_FUS*k):10.1f} {P_NET*k:8.1f}")
line("*所内動力も同率で増えると置いた上限側。壁負荷2.5 MW/m2はg=0.2でほぼ使い切る。")
g_max = 1.0 - neutron(P_FUS) / 2.5
line(f"壁負荷2.5 MW/m2に当たる帰還利得: g={g_max:.3f} (余裕ゼロ)")

# 循環の損失: 熱1MWを回すと加熱として戻る分
eta_kly, eta_cpl = 0.60, 0.80   # クライストロン効率、プラズマ結合
back = ETA * eta_kly * eta_cpl
line()
line(f"循環の損失: 熱1MW -> 電気{ETA:.2f}MW -> クライストロン後{ETA*eta_kly:.3f}MW "
     f"-> プラズマ加熱{back:.3f}MW")
line("燃料の追加燃焼が無ければ、1周で約81%が熱として捨てられる。帰還その物は")
line("エネルギーを増やさず、増えた出力は必ず燃料消費と壁負荷の増加で払う。")
# 同じ出力を炉の拡大で出す場合: Rだけ伸ばす(壁負荷一定)
k = 1.25
line(f"g=0.2と同じ1.25倍の出力を拡大で出す場合: 大半径R 1.50m -> {1.50*k:.2f}m、"
     f"壁負荷は{neutron(P_FUS):.2f} MW/m2のまま。")
line("結論: 2段循環は出力増幅装置としては炉の拡大に劣る。採用するのは")
line("炉同士の加熱融通・点火維持・負荷追従の制御系として、g<=0.1、")
line("設計出力への増し分は計上しない形。")

line()
line("=" * 72)
line("2. 低軌道から静止軌道: 電気推進スパイラル")
line("=" * 72)
v_leo = math.sqrt(MU / R_LEO); v_geo = math.sqrt(MU / R_GEO)
dv_spiral = v_leo - v_geo            # 低推力スパイラルのΔv(同一平面)
DV = dv_spiral + 200.0               # 運用余裕200m/s
line(f"高度400km円軌道速度 {v_leo/1000:.3f} km/s、静止軌道速度 {v_geo/1000:.3f} km/s")
line(f"低推力スパイラルΔv = {dv_spiral/1000:.3f} km/s、余裕込み設計Δv = {DV/1000:.2f} km/s")
line("(赤道面の低軌道で組む前提。傾斜角のある軌道からの面変更は含まない)")

# 炉1基あたり: (推力N, 排気速度m/s) 登録済み宇宙空間推進用の可変比推力
MODES = {"高推力 20km/s": (729.0, 20_000.0),
         "公称 50km/s":   (455.0, 50_000.0),
         "巡航 100km/s":  (248.0, 100_000.0),
         "長距離 150km/s": (168.0, 150_000.0)}
for name, (f1, ve) in MODES.items():
    prop = M_SHIP * (math.exp(DV / ve) - 1.0)
    row = f"{name}: 推進剤{prop:,.0f}t"
    for n in (8, 16):
        mdot = f1 * n / ve           # kg/s
        days = prop * 1000.0 / mdot / 86400.0
        row += f" / 炉{n}基 {days:,.0f}日({days/365.25:.1f}年)"
    line(row)

N_REACTOR = 16
F1, VE = MODES["公称 50km/s"]
PROP = M_SHIP * (math.exp(DV / VE) - 1.0)
M_LEO = M_SHIP + PROP
thrust = F1 * N_REACTOR
mdot = thrust / VE
days = PROP * 1000.0 / mdot / 86400.0
line()
line(f"推奨: 炉{N_REACTOR}基・公称50km/s。推力{thrust:,.0f}N、推進剤(アルゴン){PROP:,.0f}t、")
line(f"低軌道出発質量{M_LEO:,.0f}t、噴射{days:,.0f}日({days/365.25:.2f}年)、"
     f"初期加速度{thrust/(M_LEO*1000)*1e6:.0f} µm/s2 ({thrust/(M_LEO*1000)*86400:.2f} m/s/日)")
# 1基停止時
line(f"炉1基停止(15基)でも噴射は{days*16/15:,.0f}日で、行程は止まらない。")
# 抗力の目安: 高度400km密度1e-12 kg/m3、ラジエーター全面80,464m2を正面に向けた上限側、Cd2
drag = 0.5 * 1e-12 * v_leo**2 * 2.0 * 80_464.0
line(f"高度400kmの大気抗力の目安: 約{drag:.1f}N (推力{thrust:,.0f}Nに対して無視できる)")

line()
line("静止軌道の定点維持:")
dv_yr = 50.0    # 南北45-50m/s/年+東西、南北制御込みの目安
prop_yr = M_SHIP * (math.exp(dv_yr / VE) - 1.0)
line(f"Δv約{dv_yr:.0f}m/s/年 -> 推進剤約{prop_yr:.0f}t/年、10年で約{prop_yr*10:,.0f}t (船の質量に含めて数える)")
# 墓場軌道 +300km
dv_grave = abs(math.sqrt(MU/R_GEO) - math.sqrt(MU/(R_GEO+300_000.0))) * 2
line(f"寿命後の墓場軌道(+300km級)へのΔv目安: 約{dv_grave:.0f} m/s (定点維持の余裕の内側)")

line()
line("=" * 72)
line("3. 地上から低軌道: 組み合わせの比較")
line("=" * 72)

def multistage(payload_t, dv, isp, n_stage, eps):
    """等Δv配分の多段。eps=段の乾燥質量/(乾燥+推進剤)。初期質量を返す。"""
    ve = isp * G0
    r = math.exp(dv / n_stage / ve)
    stage_per_payload = (r - 1.0) / (1.0 - r * eps)
    return payload_t * (1.0 + stage_per_payload) ** n_stage

line(f"届ける物: 船{M_SHIP:,.0f}t + スパイラル推進剤{PROP:,.0f}t = {M_LEO:,.0f}t (低軌道)")
line()
line("A. 一体型(地上から化学多段):")
for frac in (0.035, 0.05):
    line(f"   実機の積荷率{frac*100:.1f}%と置くと離陸質量 約{M_LEO/frac:,.0f}t")
ideal = multistage(M_LEO, 9400.0, 380.0, 3, 0.10)
line(f"   理想化した3段計算(Δv9.4km/s・平均比推力380秒・構造10%)でも 約{ideal:,.0f}t")
line(f"   離陸推力は重量の1.3倍で約{M_LEO/0.035*1000*G0*1.3/1e9:.0f} GN級。実在の最大ロケットの2桁上。")

line()
line("B. 浮力60km + 外部化学ブースター(一体型のまま):")
m60 = multistage(M_LEO, 8600.0, 450.0, 3, 0.10)
line(f"   60km・速度ゼロからΔv8.6km/s、LOX/LH2 3段・構造10%の理想計算で、")
line(f"   60kmの時点で要る総質量 約{m60:,.0f}t (船と推進剤{M_LEO:,.0f}tを含む)")
# エンベロープ: 60kmの正味揚力密度0.000266 kg/m3(分離型設計の反復計算と整合)、膜0.030kg/m2
LIFT, MEMBRANE = 0.000266, 0.030
def envelope(mass_t):
    d = 1000.0
    for _ in range(200):
        vol = math.pi * d**3 / 6.0
        membrane_t = math.pi * d**2 * MEMBRANE / 1000.0
        tether_t = 0.07 * mass_t          # 吊索の目安(分離型: 3,527t/50,000t)
        need = (mass_t + membrane_t + tether_t) * 1000.0 / LIFT
        d_new = (6.0 * need / math.pi) ** (1.0/3.0)
        if abs(d_new - d) < 0.1:
            d = d_new; break
        d = d_new
    return d, math.pi * d**2 * MEMBRANE / 1000.0
d_ship, _ = envelope(M_SHIP)
d_all, mem_all = envelope(m60)
line(f"   検算: 船50,000tだけなら直径約{d_ship/1000:.1f}km (分離型設計7.49kmと整合)")
line(f"   ブースター込み{m60:,.0f}tでは直径約{d_all/1000:.1f}km、膜だけで約{mem_all:,.0f}t。")
line("   浮力は速度をくれないため、軌道速度の仕事は結局ブースターが全部払う。")
line("   高度60kmで数十万トンの化学ブースターに点火する形は、算術以前に運用が閉じない。")

line()
line("C. 軌道上給油(一体型の船+推進剤だけ後送り):")
line(f"   船{M_SHIP:,.0f}t一体の離陸質量は積荷率3.5%で約{M_SHIP/0.035:,.0f}t。")
line(f"   給油で減るのはスパイラル推進剤{PROP:,.0f}t分(約{PROP/M_LEO*100:.0f}%)だけで、桁は変わらない。")

line()
line("D. テザー(構造物):")
e_geo = (-MU/(2*R_GEO)) - (-MU/R_E + 0.5*(2*math.pi*R_E/86164.0)**2)  # J/kg
line(f"   地表から静止軌道の比エネルギー 約{e_geo/1e6:.1f} MJ/kg、50,000tで約{e_geo*M_SHIP*1000/1e15:.2f} PJ")
# 電力制限+速度上限の登攀を数値積分(回転系の有効重力)
OMEGA = 2*math.pi/86164.0
def climb(power_w, vmax):
    r, t, dr = R_E, 0.0, 10_000.0
    while r < R_GEO:
        g_eff = MU/r**2 - OMEGA**2 * r
        v = vmax if g_eff <= 0 else min(vmax, power_w / (M_SHIP*1000.0*g_eff))
        v = max(v, 0.01)
        t += dr / v; r += dr
    return t / 86400.0
for p, vmax in ((100e6, 50.0), (100e6, 10.0), (49e6, 50.0)):
    line(f"   登攀電力{p/1e6:.0f}MW・速度上限{vmax:.0f}m/s: 約{climb(p, vmax):,.0f}日")
line("   推進剤なしで物理は閉じる唯一の形。ただし地球用テザーの材料・建造・")
line("   490MN級の荷重を受ける係留は未到達で、完成版の本命にはできない。")

line()
line("E. 分割打ち上げ + 軌道上組立(推奨):")
overhead = 1.05   # 輸送容器・組立消耗品5%
deliver = M_LEO * overhead
line(f"   低軌道へ届ける総量: {M_LEO:,.0f}t × 1.05(容器・消耗品) = 約{deliver:,.0f}t")
for per in (50.0, 100.0, 150.0):
    flights = math.ceil(deliver / per)
    line(f"   1便{per:.0f}t: {flights:,}便 / 週1便で{flights/52.0:.1f}年、週2便で{flights/104.0:.1f}年")
line("   1便100t級は開発中の超大型ロケットの公称級で、便数と頻度が未実証。")
line("   ただし1便ごとの物理と工学は既存技術の延長にあり、失敗しても1モジュールの損失で済む。")

line()
line("=" * 72)
line("4. 推奨の組み合わせ(完成版)と質量収支")
line("=" * 72)
mass = [
    ("発電機 適正化版A×16(炉・コイル・遮蔽・ラジエーター)", 16*400.0),
    ("リアクターエンジン(炉1基に喉口0.25m×4並列、計64喉口・バリアコイル)", 4_800.0),
    ("SMES・電源変換・100kVバス", 1_200.0),
    ("船体構造・枡形シリンダー・デッキ・塔型主構造", 9_000.0),
    ("組立接合部・ドッキング・把持部(モジュール化の代償)", 2_500.0),
    ("熱制御・航法・通信・生命維持・予備", 2_500.0),
    ("定点維持推進剤10年分+墓場軌道分", round(prop_yr*10 + 50.0)),
    ("アルゴンタンク・供給系(スパイラル分を含む)", 800.0),
]
subtotal = sum(m for _, m in mass)
for name, m in mass:
    line(f"   {name}: {m:,.0f}t")
line(f"   小計: {subtotal:,.0f}t / 積荷・余裕: {M_SHIP-subtotal:,.0f}t / 合計 {M_SHIP:,.0f}t")
line(f"   正味電力: 炉16基×19MW = {16*19}MW、推進配分16×17MW = {16*17}MW、排熱は炉1基約62MW×16 = {16*62:,}MW")
line(f"   ラジエーター: 700Kで炉1基約5,029m2(片面)×16 = 約{5029*16:,}m2")
line(f"   D-T燃料: {fuel_kg_yr(P_FUS)*16:.0f}kg/年(16基)。寿命は燃料でなく部品と推進剤で決まる。")

line()
line("全行程の時間(推奨、1便100t・週2便の前提):")
flights = math.ceil(deliver / 100.0)
t_launch = flights / 104.0
t_check = 1.0
t_spiral = days / 365.25
line(f"   分割打ち上げ+組立(並行) 約{t_launch:.1f}年 / 軌道上点検・試運転 約{t_check:.1f}年 / "
     f"電気推進スパイラル 約{t_spiral:.1f}年")
line(f"   合計 約{t_launch + t_check + t_spiral:.1f}年 (週1便なら約{flights/52.0 + t_check + t_spiral:.1f}年)")
line("   離床バリア・浮力・補助エンジンの段は、完成版では実証機と地上試験の役目に置く。")
line("   一体型の上昇は60kmまでの浮力と100km弾道到達までが閉じる範囲で、")
line("   軌道速度の仕事は分割打ち上げと電気推進が払う。")
line()
line("確認の段階: 実走確認(この計算プログラムの実行)。実物未製作・実機確認未実施。")
