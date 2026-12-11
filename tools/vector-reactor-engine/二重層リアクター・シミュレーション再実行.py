# -*- coding: utf-8 -*-
"""
二重層ベクトル合成転換リアクター（重力加圧型）― シミュレーション再実行

位置づけ改訂（DOI 10.5281/zenodo.25107053）の訂正をすべて反映して、
単位1モジュールと12基パネルの運転を再計算する。

反映した訂正：
1. 位置づけ：真空管内部の二重構造その物がリアクター。エネルギーは第二層
   （中和反応の海）で生まれる前提で組む。4.25MWは「外から受ける入力」
   ではなく「単位の出力規模（発生規模）」。外部から要るのは点火・始動と
   制御の分だけ。発電は主目的ではなく回生として内部を回る。
   ※ 第二層でのエネルギー発生は未実証の前提である。発生規模は物差し。
2. ローレンツ力：ラーモア半径、E×Bドリフト、j×B体積力、磁場を横切る
   流れの制動損失（段効率とは分けて数える）、コイルの構造荷重。
3. 向きの原則（代表の確定）：エネルギーは高圧から低圧へ流れ、ベクトル
   合成が働き、推力と揚力は高圧の方向へ働く。流れの向きと力の向きを
   分けて計算する。
4. 悲観耐性の設計点（DOI 10.5281/zenodo.25106698）と多連装モジュール化
   を土台にする。熱モデルは同書の較正済みモデルをそのまま使う。

土台の登録値（悲観耐性改良シミュレーションの較正）：
- 熱：R_new = 3.529 K/kW（除去コンダクタンス×1.50）、C_new = 134.4 kJ/K、
  正味壁熱の係数 0.92、T_sink = 299 K、τ = R*C = 474 秒。
  釣り合い壁温：中立分担4%で 851 K、悲観分担6%で 1,127 K（公称規模）。
- 力の鎖：噴流動力 = (規模 - 寄生) × 0.71914（3006/4180 で較正）。
  寄生（改良後）= 12 + 0.0172×規模[kW]（公称で 85 kW）。
  保持率 = (1+cosθ)/2（θ=25度で 0.953、35度で 0.910）。
  排気速度 4.5 km/s（揚力モード）。改訂前の力：公称 1,269 N、悲観保証 1,029 N。
- 回生：回生率10%で約105 kW、20%で約211 kW（公称規模での登録値）。
  点火維持＋制御＋計測に要る電気は 52 kW（置き値）。
- アバランシェの立ち上がり時定数 20 秒（実機想定シミュレーションの置き値）。

制動損失の置き方（ローレンツ力計算の感度を設計に織り込む）：
- 制動は荷電成分にだけ直接働く。損失の設計織り込み値は 10%
  （伝導度σ=0.1 S/m・完全結合なら上限目安20%、荷電成分の割合を
  半分と置いた中央の目安）。感度として 0/5/10/20% を出す。
- 悲観保証の再計算では、従来の悲観値（効率-15%）と制動10%を重ねる。
  二重に数えている可能性は文書に明記し、実験で分けて測る対象とする。
"""
import math

# ---------------- 基本の置き値（登録値） ----------------
P_RATED = 4250.0        # 単位の出力規模（発生規模の物差し）kW
V_EX = 4500.0           # 排気速度 m/s
CHAIN = 3006.0 / 4180.0  # 噴流動力の鎖の係数 0.71914
T_SINK = 299.0          # K
R_NEW = 5.294 / 1.50    # 3.529 K/kW（悲観耐性改良後の熱の抵抗）
C_NEW = 134.4           # kJ/K（同・熱容量）
RECOVERY = 0.92         # 正味壁熱の係数（壁熱の8%を回収・変換で差し引く）
TAU_TH = R_NEW * C_NEW  # 熱の時定数 474 秒
T_TRIP = 1500.0         # 連動停止の判定温度 K
T_TARGET = 1400.0       # 連続運転の設計上限 K
T_LIMIT = 1650.0        # 壁の置き上限 K
NEED_ELEC = 52.0        # 点火維持＋制御＋計測に要る電気 kW（置き値）
REGEN_BASE = 1055.0     # 回生電力 = 回生率 × REGEN_BASE × (規模/公称) kW
TAU_AV = 20.0           # アバランシェ立ち上がり時定数 秒
BATTERY_KWH = 20.0      # バッテリー緩衝（置き値）

def retention(deg):
    return (1.0 + math.cos(math.radians(deg))) / 2.0

def parasitic(p_kw):
    return 12.0 + 0.0172 * p_kw

def jet_power(p_kw, eff_factor=1.0):
    return (p_kw - parasitic(p_kw)) * CHAIN * eff_factor

def thrust(p_kw, eff_factor=1.0, deg=25.0, brake=0.0):
    """力 N。brake は制動損失の割合（噴流動力から差し引く）。"""
    jet = jet_power(p_kw, eff_factor) * (1.0 - brake)
    return 2.0 * jet * 1000.0 * retention(deg) / V_EX, jet

def wall_Teq(p_kw, frac):
    q = p_kw * frac * RECOVERY
    return T_SINK + q * R_NEW, q

def p_max_for_target(frac, t_target=T_TARGET):
    return (t_target - T_SINK) / (frac * RECOVERY * R_NEW)

def regen_power(p_kw, rate):
    return rate * REGEN_BASE * (p_kw / P_RATED)

print("=" * 74)
print("較正チェック（改訂前の登録値を再現できるか）")
F_old, jet_old = thrust(P_RATED)
F_old_g, _ = thrust(P_RATED, eff_factor=0.85, deg=35.0)
print(f"  改訂前の公称の力（制動なし）: {F_old:.0f} N（登録値 1,269 N）")
print(f"  改訂前の悲観保証（制動なし）: {F_old_g:.0f} N（登録値 1,029 N）")
for frac, reg in ((0.04, 851), (0.06, 1127)):
    Teq, q = wall_Teq(P_RATED, frac)
    print(f"  釣り合い壁温 分担{frac*100:.0f}%: {Teq:.0f} K（登録値 {reg} K）")

print()
print("=" * 74)
print("1. ローレンツ力の基礎数（改訂正本の計算を再掲・照合）")
e = 1.602176634e-19
amu = 1.66053906660e-27
mu0 = 4 * math.pi * 1e-7
m_ar = 39.948 * amu
v_ar = math.sqrt(2 * 100 * e / m_ar)
r_l = m_ar * v_ar / (e * 3.0)
print(f"  ラーモア半径 Ar+ 100eV・3T: {r_l*1000:.2f} mm（改訂正本 3.03 mm）")
print(f"  E×Bドリフト E=450V/m・B=0.1T: {450/0.1:,.0f} m/s（排気速度4,500 m/s と同桁）")
grad = 43.8e6  # N/m3（磁気圧勾配の登録値 43.8 MPa/m）
for B in (3.0, 12.0):
    print(f"  勾配と釣り合う電流密度 B={B:.0f}T: j = {grad/B:.3g} A/m2")
r_ring, t_ring = 0.35, 0.020
for B in (4.0, 12.0):
    p = B * B / (2 * mu0)
    print(f"  磁気圧 B={B:.0f}T: {p/1e6:.2f} MPa / フープ応力（厚さ20mm）: {p*r_ring/t_ring/1e6:.0f} MPa")
print("  主磁場12Tのコイル拘束に要る厚さ（半径0.35mの輪として）:")
p12 = 12.0 ** 2 / (2 * mu0)
for sig_allow in (250e6, 350e6, 500e6):
    t_req = p12 * r_ring / sig_allow
    print(f"    許容応力 {sig_allow/1e6:.0f} MPa なら厚さ {t_req*1000:.0f} mm")
print("  制動の時定数（喉口の流れの密度 1.34e-3 kg/m3、B=3T、通過0.33ms）:")
rho_flow = 1.34e-3
transit = 1.5 / V_EX
for sigma in (0.1, 1.0):
    tau_b = rho_flow / (sigma * 9.0)
    loss_full = 1 - math.exp(-transit / tau_b)
    print(f"    σ={sigma} S/m: τ={tau_b*1e3:.3g} ms / 完全結合の上限目安 {loss_full*100:.0f}%"
          f" / 荷電成分の割合を半分と置くと {loss_full*50:.0f}%")
print("  → 制動損失の設計織り込み値は 10% と置く（感度は第3節）")

print()
print("=" * 74)
print("2. 向きの原則 ― 流れの向きと力の向きを分けて計算する")
jet_nom = jet_power(P_RATED)
mdot = 2 * jet_nom * 1000.0 / V_EX ** 2
F_b10, _ = thrust(P_RATED, brake=0.10)
print("  エネルギーの流れ：高圧側（艦内・第二層、重力加圧と磁気圧で 65.63 MPa）")
print("   → 勾配 43.8 MPa/m を下り → 低圧側（艦底の下）へ放たれる")
print(f"  流れの向き（低圧方向）：排気速度 {V_EX:,.0f} m/s、流量 {mdot*1000:.0f} g/s、"
      f"運動量流（保持率を掛ける前） {mdot*V_EX:,.0f} N")
print(f"  力の向き（高圧方向）：反作用として艦を持ち上げる向きに {F_b10:,.0f} N"
      "（制動10%・保持率込みの新しい公称値）")
print("  ※ 流れは低圧へ、力は高圧へ。向きは逆であり、混同しない事")

print()
print("=" * 74)
print("3. 新しい公称値と悲観保証（制動を織り込んだ再計算）")
for brake in (0.0, 0.05, 0.10, 0.20):
    Fn, _ = thrust(P_RATED, brake=brake)
    Fg, _ = thrust(P_RATED, eff_factor=0.85, deg=35.0, brake=brake)
    print(f"  制動 {brake*100:.0f}%: 公称の力 {Fn:,.0f} N / 悲観保証 {Fg:,.0f} N")
print("  → 設計織り込み値（制動10%）: 公称 1,142 N級 / 悲観保証 926 N級")
print("  制動で失われる分の熱の行き先の感度（噴流動力3,006kW×制動10%＝301kW のうち")
print("  壁へ回る割合を置いた場合の釣り合い壁温の上乗せ）:")
base_T, _ = wall_Teq(P_RATED, 0.06)
for share in (0.0, 0.05, 0.10):
    dT = 3006.0 * 0.10 * share * R_NEW
    print(f"    壁へ {share*100:.0f}%: +{dT:.0f} K → 悲観分担の釣り合い {base_T + dT:.0f} K"
          f"（設計上限1,400Kまで {1400 - (base_T + dT):.0f} K）")

print()
print("=" * 74)
print("4. 発生規模の3ケース（第二層での発生は未実証の前提。物差しとして置く）")
print("   他の前提は中立（分担4%・広がり25度・制動10%）。自立は回生率の下限10%で判定")
CASES = [("下限", 3000.0), ("中立", 4250.0), ("上限", 5100.0)]
for name, P in CASES:
    F, jet = thrust(P, brake=0.10)
    Teq, q = wall_Teq(P, 0.04)
    Teq_p, _ = wall_Teq(P, 0.06)
    reg10 = regen_power(P, 0.10)
    breakeven = NEED_ELEC / (REGEN_BASE * (P / P_RATED))
    print(f"  {name} {P:,.0f} kW級: 寄生 {parasitic(P):.0f} kW / 噴流動力 {jet:,.0f} kW"
          f" / 力 {F:,.0f} N")
    print(f"    壁温の釣り合い: 中立分担 {Teq:.0f} K / 悲観分担 {Teq_p:.0f} K")
    print(f"    回生（率10%） {reg10:.0f} kW は必要 {NEED_ELEC:.0f} kW の {reg10/NEED_ELEC:.2f} 倍"
          f" → {'自立できる' if reg10 >= NEED_ELEC else '自立できない'}"
          f"（自立に要る回生率の下限 {breakeven*100:.1f}%）")
print("  注：下限ケースにアバランシェ下限の結合低下（80%→62%）と悲観の前提が")
print("  重なれば、登録済みの縮退運転の力 562 N級（悲観耐性改良）になる")

print()
print("=" * 74)
print("5. 時間経過の再計算（単位1モジュール、中立の発生規模）")
def run_phases():
    dt = 1.0
    T = 300.0
    rows = []
    # 第1段 始動（0-600秒）：発生はアバランシェ時定数で立ち上がる。分担4%。
    ext_energy = 0.0  # 外部（バッテリー）から要る電気の積算 kWh
    t = 0.0
    marks = {}
    while t < 600:
        Pg = P_RATED * (1 - math.exp(-t / TAU_AV))
        reg = regen_power(max(Pg, 0.0), 0.20)
        deficit = max(0.0, NEED_ELEC - reg)
        ext_energy += deficit * dt / 3600.0
        q = Pg * 0.04 * RECOVERY
        T += (T_SINK + q * R_NEW - T) * dt / TAU_TH
        t += dt
        if int(t) in (10, 30, 60, 120, 300, 600):
            F, _ = thrust(max(Pg, 1.0), brake=0.10)
            marks[int(t)] = (Pg, F, T)
    rows.append(("始動", marks, ext_energy))
    # 第2段 定常（600-3600秒）
    marks = {}
    while t < 3600:
        q = P_RATED * 0.04 * RECOVERY
        T += (T_SINK + q * R_NEW - T) * dt / TAU_TH
        t += dt
        if int(t) in (1800, 3600):
            marks[int(t)] = (P_RATED, F_b10, T)
    rows.append(("定常", marks, None))
    # 第3段 異常（3600-7200秒）：分担6%へ悲観化、制動10%→20%、回生率20%→10%
    F_anom, _ = thrust(P_RATED, brake=0.20)
    marks = {}
    while t < 7200:
        q = P_RATED * 0.06 * RECOVERY
        T += (T_SINK + q * R_NEW - T) * dt / TAU_TH
        t += dt
        if int(t) in (3900, 4500, 7200):
            marks[int(t)] = (P_RATED, F_anom, T)
    rows.append(("異常（分担6%・制動20%）", marks, None))
    # 第4段 設計の外（7200-10800秒）：分担10%。自動絞りあり／なし
    p_thr = min(P_RATED, p_max_for_target(0.10))
    F_thr, _ = thrust(p_thr, brake=0.20)
    marks = {}
    T2 = T
    while t < 10800:
        q = p_thr * 0.10 * RECOVERY
        T += (T_SINK + q * R_NEW - T) * dt / TAU_TH
        T2 += (T_SINK + P_RATED * 0.10 * RECOVERY * R_NEW - T2) * dt / TAU_TH
        t += dt
        if int(t) in (7500, 8100, 10800):
            marks[int(t)] = (p_thr, F_thr, T, T2)
    rows.append(("設計の外（分担10%）", marks, (p_thr, F_thr)))
    # 第5段 停止と冷却：発生を60秒で落とし、その後は冷却のみ
    marks = {}
    t0 = t
    while t < t0 + 3601:
        el = t - t0
        Pg = P_RATED * max(0.0, 1 - el / 60.0) if el < 60 else 0.0
        q = Pg * 0.10 * RECOVERY
        T += (T_SINK + q * R_NEW - T) * dt / TAU_TH
        t += dt
        if int(el) in (300, 600, 1200, 3600):
            marks[int(el)] = T
    rows.append(("停止・冷却", marks, None))
    return rows

rows = run_phases()
for name, marks, extra in rows:
    print(f"  [{name}]")
    if name == "始動":
        for tt in (10, 30, 60, 120, 300, 600):
            Pg, F, T = marks[tt]
            print(f"    t={tt:>4} 秒: 発生規模 {Pg:,.0f} kW / 力 {F:,.0f} N / 壁温 {T:.0f} K")
        print(f"    始動に外部（バッテリー）から要る電気の積算: 約 {extra:.2f} kWh"
              f"（緩衝 {BATTERY_KWH:.0f} kWh の置き値に対して小さい）")
    elif name == "定常":
        for tt in (1800, 3600):
            Pg, F, T = marks[tt]
            print(f"    t={tt:>4} 秒: 力 {F:,.0f} N / 壁温 {T:.0f} K（釣り合い 851 K へ）")
    elif name.startswith("異常"):
        for tt in (3900, 4500, 7200):
            Pg, F, T = marks[tt]
            print(f"    異常後 {tt-3600:>4} 秒: 力 {F:,.0f} N / 壁温 {T:.0f} K"
                  "（釣り合い 1,127 K。判定温度に届かない）")
    elif name.startswith("設計の外"):
        p_thr, F_thr = extra
        print(f"    自動絞り: 発生規模を {p_thr:,.0f} kW（公称の {p_thr/P_RATED*100:.0f}%）へ。"
              f"絞った後の力 {F_thr:,.0f} N")
        for tt in (7500, 8100, 10800):
            Pg, F, T, T2 = marks[tt]
            print(f"    t={tt:>5} 秒: 絞りあり壁温 {T:.0f} K（1,400 K で頭打ち）"
                  f" / 絞りなし壁温 {T2:.0f} K")
    elif name == "停止・冷却":
        for el in (300, 600, 1200, 3600):
            print(f"    停止後 {el:>4} 秒: 壁温 {marks[el]:.0f} K")

print()
print("=" * 74)
print("6. 12基パネル（モジュール連装）の再計算 ― 新しい前提でも保てるか")
F_mod, _ = thrust(P_RATED, brake=0.10)
panel = 12 * F_mod
print(f"  標準モジュール1基の新しい力 {F_mod:,.0f} N → 12基パネル {panel:,.0f} N"
      f"（改訂前 15,226 N）")
fracs = [0.04] * 6 + [0.05] * 3 + [0.06] * 2 + [0.09] * 1
tot = 0.0
for i, f in enumerate(fracs):
    p_i = min(P_RATED, p_max_for_target(f))
    F_i, _ = thrust(p_i, brake=0.10)
    tot += F_i
    if p_i < P_RATED:
        print(f"  分担 {f*100:.0f}% の基{i+1}: 発生規模を {p_i:,.0f} kW"
              f"（公称の {p_i/P_RATED*100:.0f}%）へ自動で絞る → 力 {F_i:,.0f} N")
print(f"  混合分担のパネル合計 {tot:,.0f} N（全基公称の {tot/panel*100:.1f}%）"
      " → 悪い基だけ絞る運転は新しい前提でも保てる")
F_low, _ = thrust(3000.0, brake=0.10)
print(f"  1基が故障停止: {panel - F_mod:,.0f} N（{(panel-F_mod)/panel*100:.1f}%、段々に落ちる）")
print(f"  1基の発生が下限（3,000 kW級・力 {F_low:,.0f} N）に落ちた場合: "
      f"{panel - F_mod + F_low:,.0f} N（{(panel-F_mod+F_low)/panel*100:.1f}%）")

print()
print("=" * 74)
print("7. 変更点の対照（改訂前のシミュレーション → 再実行）")
print(f"  力の公称値: 1,269 N → {F_mod:,.0f} N（制動10%を織り込み）")
Fg_new, _ = thrust(P_RATED, eff_factor=0.85, deg=35.0, brake=0.10)
print(f"  悲観保証: 1,029 N → {Fg_new:,.0f} N（同上。従来の悲観値との二重数えの可能性つき）")
Teq_n, _ = wall_Teq(P_RATED, 0.04)
Teq_p, _ = wall_Teq(P_RATED, 0.06)
print(f"  壁温の釣り合い: 中立 {Teq_n:.0f} K / 悲観分担 {Teq_p:.0f} K（発生が中立なら不変）")
print("  収支の意味: 外部入力 4.25 MW → 発生規模 4.25 MW級（物差し）。")
print("   定常の自立は発生3ケースとも回生の下限で保てる（第4節）")
print("  始動: 入力ランプの置き方 → 発生の立ち上がり＋外部は点火・制御の不足分のみ")
print("  コイル荷重: 磁気圧のみ → 12T拘束の要厚さ（許容350MPaで約57mm）を提示")
print("  向き: 流れと力を分離（流れは低圧へ、力は高圧へ）")
