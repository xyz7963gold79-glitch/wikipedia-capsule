# -*- coding: utf-8 -*-
"""
振り子エンジン完成シミュレーション (2026-12-09)
完成設計の性能裏付け。項目:
1) 最終仕様の減衰モデル (粘性=軸受 + 2次=空気抵抗) での振幅比較と損失率
2) 脱進機の補給ありで 1800 秒の持続運転 (設計振幅 5 度)
3) 歯車列 (平歯車の加速段) と高速側はずみ車 (回転エネルギーは回転数の2乗)
4) ウォームギア段 (ギア比によるトルク増幅、効率、セルフロックの検討)
5) ダイナモ発電と負荷の釣り合い、コンデンサによる平滑
6) 運転時間の再計算 (重り駆動 / 電磁駆動)
"""
import math

g = 9.80665
L = 1.0           # 振り子の長さ [m]
m = 1.0           # おもりの質量 [kg]

# 最終仕様の減衰: ボールベアリング化 + 流線型おもり + 小振幅化を反映した設計値
CV = 0.003        # 粘性減衰係数 (軸受)
CQ = 0.010        # 2次減衰係数 (空気抵抗)


def deriv(th, om, cv, cq):
    return om, -(g / L) * math.sin(th) - cv * om - cq * om * abs(om)


def rk4_step(th, om, cv, cq, dt):
    k1t, k1o = deriv(th, om, cv, cq)
    k2t, k2o = deriv(th + 0.5 * dt * k1t, om + 0.5 * dt * k1o, cv, cq)
    k3t, k3o = deriv(th + 0.5 * dt * k2t, om + 0.5 * dt * k2o, cv, cq)
    k4t, k4o = deriv(th + dt * k3t, om + dt * k3o, cv, cq)
    return (th + dt / 6 * (k1t + 2 * k2t + 2 * k3t + k4t),
            om + dt / 6 * (k1o + 2 * k2o + 2 * k3o + k4o))


def energy(th, om):
    return 0.5 * m * L * L * om * om + m * g * L * (1 - math.cos(th))


def calibrate(cv, cq, amp_deg, dt=0.0005):
    """最下点から次の最下点までの半周期で失われる量 (=脱進機の1回の補給量) と半周期を測る。"""
    E0 = m * g * L * (1 - math.cos(math.radians(amp_deg)))
    th = 0.0
    om = math.sqrt(2 * E0 / (m * L * L))
    E_start = energy(th, om)
    prev = th
    t = 0.0
    while True:
        th, om = rk4_step(th, om, cv, cq, dt)
        t += dt
        if prev > 0 and th <= 0:
            break
        prev = th
    return E0, E_start - energy(th, om), t


def simulate_feed(cv, cq, amp_deg, dE, t_end=1800.0, dt=0.001):
    """最下点の通過ごとに dE を補給する持続運転。サンプルと補給統計を返す。"""
    th = math.radians(amp_deg)
    om = 0.0
    E0 = energy(th, om)
    targets = [0, 300, 600, 900, 1200, 1500, 1800]
    samples = {}
    ti = 0
    peak = abs(th)
    last_amp = amp_deg
    n_feed = 0
    E_fed = 0.0
    steps = int(t_end / dt)
    for i in range(steps + 1):
        t = i * dt
        if ti < len(targets) and abs(t - targets[ti]) < dt / 2:
            samples[targets[ti]] = (last_amp, energy(th, om) / E0 * 100)
            ti += 1
        prev_th = th
        th, om = rk4_step(th, om, cv, cq, dt)
        if abs(th) > peak:
            peak = abs(th)
        if prev_th != 0 and th != 0 and (prev_th > 0) != (th > 0):
            last_amp = math.degrees(peak)
            peak = abs(th)
            if dE > 0:
                om = math.copysign(math.sqrt(om * om + 2 * dE / (m * L * L)), om)
                n_feed += 1
                E_fed += dE
    return samples, n_feed, E_fed


print("=== 振り子エンジン完成シミュレーション ===")
print(f"振り子: 長さ {L} m / おもり {m} kg / 最終仕様の減衰 cv={CV} (軸受) + cq={CQ} (空気抵抗)")

print("\n--- 1) 振幅の最適化: 最終仕様での振幅ごとの損失 ---")
loss_by_amp = {}
for amp in [30.0, 10.0, 5.0, 3.0]:
    E0, dE, halfT = calibrate(CV, CQ, amp)
    P = dE / halfT
    loss_by_amp[amp] = (E0, dE, halfT, P)
    print(f"  振幅 {amp:>4.0f} 度: 初期エネルギー {E0:.5f} J / 半周期 {halfT:.4f} s / "
          f"補給量(半周期ごと) {dE:.6f} J (エネルギーの {dE / E0 * 100:.2f} %) / "
          f"損失率 {P:.6f} W")
E0_leg, dE_leg, halfT_leg = calibrate(0.05, 0.0, 30.0)
print(f"  (参考) 従来想定 c=0.05・振幅30度: 補給量 {dE_leg:.4f} J / 損失率 {dE_leg / halfT_leg:.4f} W")
E0_5, dE_5, halfT_5, P_5 = loss_by_amp[5.0]
print(f"  設計振幅は 5 度を採用: 損失率は振幅30度(最終仕様)の "
      f"{loss_by_amp[30.0][3] / P_5:.1f} 分の1、従来想定の {dE_leg / halfT_leg / P_5:,.0f} 分の1")

print("\n--- 2) 持続運転 (設計振幅 5 度、脱進機の補給あり、1800 秒) ---")
samples, n_feed, E_fed = simulate_feed(CV, CQ, 5.0, dE_5)
for t in [0, 300, 600, 900, 1200, 1500, 1800]:
    amp_s, pct = samples[t]
    print(f"  t={t:>5d}s : 振幅 {amp_s:6.3f} 度 / エネルギー 初期の {pct:7.2f} %")
P_pend = E_fed / 1800.0
print(f"  補給回数 {n_feed} 回 / 補給総量 {E_fed:.4f} J / 平均損失率(振り子1つ) {P_pend:.6f} W")
P_pend4 = 4 * P_pend
print(f"  振り子4つの合計損失率 {P_pend4:.6f} W")

print("\n--- 3) 加速段 (平歯車) と高速側はずみ車 ---")
T_period = 2 * halfT_5
rpm_crank = 60.0 / T_period
om_crank = 2 * math.pi * rpm_crank / 60.0
ratio_spur = 6.0 * 10.0     # 平歯車2段 (1:6 と 1:10) で 1:60 に加速
rpm_hi = rpm_crank * ratio_spur
om_hi = om_crank * ratio_spur
M_rim, R_rim = 0.6, 0.09
I_fw = M_rim * R_rim ** 2 * 1.11    # リム + ハブ・スポーク分 約11% を見込む
E_fw_hi = 0.5 * I_fw * om_hi ** 2
E_fw_lo = 0.5 * I_fw * om_crank ** 2
print(f"  クランク軸: 周期 {T_period:.3f} s より {rpm_crank:.1f} rpm (omega {om_crank:.3f} rad/s)")
print(f"  加速段: 平歯車2段 (1:6 x 1:10) = 1:{ratio_spur:.0f} -> 高速軸 {rpm_hi:,.0f} rpm "
      f"(omega {om_hi:.1f} rad/s)")
print(f"  はずみ車: リム {M_rim} kg / 半径 {R_rim} m / 慣性モーメント {I_fw:.5f} kg m^2")
print(f"  蓄積エネルギー: クランク軸に置けば {E_fw_lo:.4f} J / 高速軸に置けば {E_fw_hi:.1f} J "
      f"-> {E_fw_hi / E_fw_lo:,.0f} 倍 (= 加速比 {ratio_spur:.0f} の2乗)")
print(f"  同じ {E_fw_hi:.0f} J をクランク軸側で蓄えるには慣性モーメント "
      f"{2 * E_fw_hi / om_crank ** 2:,.1f} kg m^2 が要る (非現実的な大きさ)")
P_draw_reg = P_pend4 + 0.005   # はずみ車の軸受・風損の見込み 0.005 W を加える
E_pulse = P_draw_reg * T_period
print(f"  回転の滑らかさ: 1周期の通過エネルギー 約 {E_pulse:.4f} J に対し蓄積 {E_fw_hi:.0f} J、"
      f"速度変動の目安は 約 {E_pulse / (2 * E_fw_hi) * 100:.3f} %")
for P_net in [0.2]:
    print(f"  充電時間の目安: 正味 {P_net} W で充電すると満充電まで 約 {E_fw_hi / P_net:,.0f} 秒 "
          f"(約 {E_fw_hi / P_net / 60:.0f} 分)")

print("\n--- 4) ウォームギア段 (ギア比によるトルク増幅) ---")
module_w = 1.5            # モジュール [mm]
z_wheel = 40              # ウォームホイールの歯数
starts = 1                # ウォームの条数 (1条)
d_worm = 20.0             # ウォームのピッチ円直径 [mm]
lead = math.pi * module_w * starts
gamma = math.atan(lead / (math.pi * d_worm))     # リード角
phi = math.radians(5.0)                          # 摩擦角の設計値
eta_worm = math.tan(gamma) / math.tan(gamma + phi)
ratio_worm = z_wheel / starts
rpm_out = rpm_hi / ratio_worm
om_out = om_hi / ratio_worm
print(f"  仕様: {starts}条ウォーム / ホイール {z_wheel} 歯 (直径 {module_w * z_wheel:.0f} mm) / "
      f"ギア比 {ratio_worm:.0f}:1 (1段)")
print(f"  リード角 {math.degrees(gamma):.2f} 度 < 摩擦角 {math.degrees(phi):.0f} 度 -> "
      f"セルフロック成立 (ホイール側からは回せない = 逆転防止として規制に働く)")
print(f"  効率 (設計値): tan(gamma)/tan(gamma+phi) = {eta_worm:.3f}")
print(f"  出力軸: {rpm_out:.1f} rpm / トルク増幅は {ratio_worm * eta_worm:.1f} 倍 (ギア比 x 効率)")
P_hi = 0.25   # 高速軸の通過仕事率の例 [W]
T_hi = P_hi / om_hi
T_out = T_hi * ratio_worm * eta_worm
print(f"  例: 高速軸に {P_hi} W が通ると トルク {T_hi:.5f} N m -> ウォーム段の後 "
      f"{P_hi * eta_worm:.3f} W / トルク {T_out:.4f} N m ({T_out / T_hi:.1f} 倍)")
E_burst = E_fw_hi * 0.75    # 半分の回転数まで使える分 (エネルギーの75%)
print(f"  はずみ車からの短時間の取り出し (蓄積の75% = {E_burst:.0f} J が使用可能):")
for eta_tc, label in [(1.0, "ウォーム段のみ"), (0.85, "ウォーム + トルクコンバーター1基"),
                      (0.85 ** 4, "ウォーム + トルクコンバーター4連動 (元の設計)")]:
    E_out = E_burst * eta_worm * eta_tc
    print(f"    {label}: 出力 {E_out:.0f} J / 5 W なら 約 {E_out / 5:.0f} 秒 / "
          f"10 W なら 約 {E_out / 10:.0f} 秒")
print(f"  注意: ウォームは減速とトルク増幅の段であり、加速には使えない "
      f"(セルフロックのため逆向きの伝達は効率ほぼ0)。加速段は平歯車が担う。")

print("\n--- 5) ダイナモ発電と負荷の釣り合い ---")
ETA_GEAR = 0.94     # 平歯車2段
ETA_DYN = 0.80      # ダイナモの変換効率 (楽観値)
TRAIN_EFF = 0.85    # 重りから歯車列を通る効率
print(f"  規制だけの消費 (振り子4つ + はずみ車の軸受・風損): {P_draw_reg:.5f} W")
E_cap = 0.5 * 2.0 * 5.5 ** 2
print(f"  平滑用スーパーキャパシタ 5.5 V / 2 F: 蓄積 {E_cap:.1f} J "
      f"(0.2 W の負荷を 約 {E_cap / 0.2:.0f} 秒 まかなえる緩衝)")
E_wt = 20 * g * 2.5
E_usable = E_wt * TRAIN_EFF
print(f"  入力源 (本命): 重り 20 kg x 落下 2.5 m = {E_wt:.0f} J / 列の効率を引いた使える分 {E_usable:.0f} J")
gen_rows = {}
for P_gen in [0.1, 0.2, 0.5]:
    P_draw = P_draw_reg + P_gen / (ETA_GEAR * ETA_DYN)
    t_run = E_usable / P_draw
    gen_rows[P_gen] = (P_draw, t_run, P_gen * t_run)
    print(f"    発電 {P_gen} W: 必要な入力 {P_draw:.3f} W / 運転 約 {t_run:,.0f} 秒 "
          f"(約 {t_run / 60:.0f} 分) / 発電量の合計 約 {P_gen * t_run:.0f} J")

print("\n--- 6) 運転時間の再計算 ---")
print(f"  [重り駆動]")
for M_w, H_w in [(10, 2.0), (20, 2.5)]:
    E_u = M_w * g * H_w * TRAIN_EFF
    t_reg = E_u / P_draw_reg
    P_draw_g, t_g, E_g = gen_rows[0.2]
    t_gen = E_u / P_draw_g
    print(f"    重り {M_w} kg x {H_w} m (使える分 {E_u:.0f} J): 規制のみ 約 {t_reg:,.0f} 秒 "
          f"(約 {t_reg / 3600:.1f} 時間) / 発電0.2 W 併用 約 {t_gen:,.0f} 秒 (約 {t_gen / 60:.0f} 分)")
print(f"  [電磁パルス駆動] (振り子の補給専用。はずみ車・発電の動力は重り駆動の時の話)")
P_em = P_pend4 + 0.010    # 駆動回路の待機消費 0.010 W を正直に加える
E_batt = 13500 * 0.5
t_em = E_batt / P_em
print(f"    消費: 振り子4つ {P_pend4:.6f} W + 回路の待機 0.010 W = {P_em:.5f} W")
print(f"    単3電池1本 (使える分 {E_batt:,.0f} J): 約 {t_em:,.0f} 秒 = 約 {t_em / 86400:.1f} 日")

print("\n=== 読み方 ===")
print("加速による増幅の実体: はずみ車の回転エネルギーは回転数の2乗で増えるため、")
print("同じはずみ車でも高速軸に置くと蓄積は加速比の2乗 (60の2乗=3600倍) になる。")
print("ただし蓄積の総量は、時間をかけて入力から充電した分を超えない。")
print("増幅されるのは「蓄えられる量」と「短時間に取り出せる仕事率 (ピーク)」であり、")
print("平均の仕事率は入力の範囲内にある。")
print("ウォームギアの増幅の実体: 1段で大きなギア比が得られ、トルクはギア比x効率の倍率で")
print("増幅される。セルフロックは逆転を防ぎ、規制として働く。代償は効率 (約46%) と、")
print("加速には使えない事である。")
print("完成版も「入力のある機械 (時計型)」であり、永久機関ではありません。")
