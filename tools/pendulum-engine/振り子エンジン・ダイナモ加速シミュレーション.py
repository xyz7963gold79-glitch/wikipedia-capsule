# -*- coding: utf-8 -*-
"""
振り子エンジン (回生型システムドライブ) ダイナモ加速シミュレーション (2026-12-09)
代表の指示「ダイナモをギア比で急速回転させればよいはずだが」への数字での回答。

完成設計の条件 (振り子エンジン・完成設計-2026-12-09.md / 完成シミュレーションと同一):
  振り子 L=1.0 m, m=1.0 kg, 設計振幅 5 度, 減衰 cv=0.003 (軸受) + cq=0.010 (空気抵抗)
  脱進機の補給 = 半周期ごとに摩擦損失と同量 (5度で 0.000199 J/個)
  振り子4つ + はずみ車の軸受・風損 = 規制の消費 0.00579 W
  クランク軸 29.9 rpm / ダイナモ効率 0.80 / ギア効率 0.94 / ベルト効率 0.95
  入力源: 重り 20 kg x 2.5 m, 列効率を引いた使える分 417 J

計算の中身:
  条件A: ギア比1:60でダイナモを回し発電負荷を付けた場合の時間シミュレーション。
    A0 負荷なし (基準) / A1 負荷を重りの列が供給する場合 (完成設計の実際の構成)
    A2 負荷が振り子列に直接かかる場合 (脱進機は摩擦分しか補給しない)
  条件B: ギア比 1:10 / 1:30 / 1:60 / 1:120 の比較 (回転数・トルク・電力・持続)
  条件C: ベルトドライブ (効率 0.95) とギア (効率 0.94) の差
  発電負荷は抵抗負荷としてモデル化する: ダイナモの反力トルクは回転数に比例
  (起電力が回転数に比例し、電流=起電力/抵抗、トルクは電流に比例するため)。
  振り子側から見ると粘性減衰と同じ形になる。その係数は「設計振幅5度・
  定格回転の時に目標の電気出力 P_e が出る」ように決める。
"""
import math

g = 9.80665
L = 1.0
m = 1.0
CV = 0.003
CQ = 0.010
ETA_DYN = 0.80
ETA_GEAR = 0.94
ETA_BELT = 0.95
TRAIN_EFF = 0.85
N_PEND = 4


def deriv(th, om, cv, cq, c_ext=0.0):
    return om, -(g / L) * math.sin(th) - (cv + c_ext) * om - cq * om * abs(om)


def rk4_step(th, om, cv, cq, c_ext, dt):
    k1t, k1o = deriv(th, om, cv, cq, c_ext)
    k2t, k2o = deriv(th + 0.5 * dt * k1t, om + 0.5 * dt * k1o, cv, cq, c_ext)
    k3t, k3o = deriv(th + 0.5 * dt * k2t, om + 0.5 * dt * k2o, cv, cq, c_ext)
    k4t, k4o = deriv(th + dt * k3t, om + dt * k3o, cv, cq, c_ext)
    return (th + dt / 6 * (k1t + 2 * k2t + 2 * k3t + k4t),
            om + dt / 6 * (k1o + 2 * k2o + 2 * k3o + k4o))


def energy(th, om):
    return 0.5 * m * L * L * om * om + m * g * L * (1 - math.cos(th))


def calibrate(cv, cq, amp_deg, dt=0.0005):
    E0 = m * g * L * (1 - math.cos(math.radians(amp_deg)))
    th = 0.0
    om = math.sqrt(2 * E0 / (m * L * L))
    E_start = energy(th, om)
    prev = th
    t = 0.0
    while True:
        th, om = rk4_step(th, om, cv, cq, 0.0, dt)
        t += dt
        if prev > 0 and th <= 0:
            break
        prev = th
    return E0, E_start - energy(th, om), t


E0_5, dE_5, halfT_5 = calibrate(CV, CQ, 5.0)
T_period = 2 * halfT_5
rpm_crank = 60.0 / T_period
om_crank = 2 * math.pi * rpm_crank / 60.0
om_max0 = math.sqrt(2 * E0_5 / (m * L * L))   # 設計振幅での最大角速度
P_pend_loss = dE_5 / halfT_5                  # 振り子1つの損失率 [W]
P_reg = N_PEND * P_pend_loss + 0.005          # 規制だけの消費 [W]
E_reservoir = 20 * g * 2.5 * TRAIN_EFF        # 重りの使える分 [J]

print("=== 振り子エンジン・ダイナモ加速シミュレーション ===")
print(f"振り子: L={L} m / m={m} kg / 設計振幅 5 度 / cv={CV} + cq={CQ}")
print(f"半周期 {halfT_5:.4f} s / 周期 {T_period:.3f} s / クランク軸 {rpm_crank:.1f} rpm "
      f"(omega {om_crank:.3f} rad/s)")
print(f"脱進機の補給量: 半周期ごと {dE_5:.6f} J/個 (4つで {N_PEND * dE_5:.6f} J) / "
      f"振り子1つの損失率 {P_pend_loss:.6f} W")
print(f"規制だけの消費 {P_reg:.5f} W / 重りの使える分 {E_reservoir:.0f} J")


def c_ext_for(P_e, eta_trans):
    """電気出力 P_e (設計点) に対応する、振り子1つあたりの抽出減衰係数。"""
    P_mech = P_e / (eta_trans * ETA_DYN)     # クランク軸で取り出す機械仕事率 (合計)
    P_x = P_mech / N_PEND                    # 振り子1つあたり
    return 2 * P_x / (om_max0 ** 2), P_mech


def run_sim(c_ext, t_end, feed=True, targets=(), dt=0.002, reservoir=None,
            P_drain=0.0):
    """振り子1つの時間シミュレーション。
    feed: 最下点通過ごとに dE_5 を補給 (reservoir がある場合は残量がある間だけ)。
    reservoir: 初期残量 [J]。P_drain [W] で減り、0 になったら補給停止し、
    その時刻を t_empty として返す (負荷が振り子列に移る想定は呼び出し側で扱う)。
    戻り値: samples {t: 振幅deg}, 閾値を割った時刻 dict, 抽出エネルギー積算の系列。
    """
    th = math.radians(5.0)
    om = 0.0
    samples = {}
    targets = sorted(targets)
    ti = 0
    peak = abs(th)
    last_amp = 5.0
    cross_times = []       # (t, last_amp)
    below = {}
    E_ext_acc = 0.0
    ext_series = []        # (t, E_ext_acc)
    t_empty = None
    res = reservoir
    steps = int(t_end / dt)
    for i in range(steps + 1):
        t = i * dt
        while ti < len(targets) and t >= targets[ti]:
            samples[targets[ti]] = last_amp
            ti += 1
        prev_th = th
        th, om = rk4_step(th, om, CV, CQ, c_ext, dt)
        E_ext_acc += c_ext * om * om * dt
        if i % 500 == 0:
            ext_series.append((t, E_ext_acc))
        if res is not None:
            res -= P_drain * dt
            if res <= 0 and t_empty is None:
                t_empty = t
        if abs(th) > peak:
            peak = abs(th)
        if prev_th != 0 and th != 0 and (prev_th > 0) != (th > 0):
            last_amp = math.degrees(peak)
            peak = abs(th)
            cross_times.append((t, last_amp))
            for thr in (2.5, 1.0, 0.5):
                if last_amp < thr and thr not in below:
                    below[thr] = t
            do_feed = feed and (reservoir is None or t_empty is None)
            if do_feed:
                om = math.copysign(math.sqrt(om * om + 2 * dE_5 / (m * L * L)), om)
    ext_series.append((t_end, E_ext_acc))
    return samples, below, cross_times, ext_series, t_empty


def settled_amp(cross_times, t_from):
    vals = [a for (t, a) in cross_times if t >= t_from]
    return sum(vals) / len(vals) if vals else float('nan')


def avg_ext_power(ext_series, t_from, t_to):
    def acc_at(tt):
        prev = (0.0, 0.0)
        for (t, e) in ext_series:
            if t > tt:
                break
            prev = (t, e)
        return prev[1]
    return (acc_at(t_to) - acc_at(t_from)) / (t_to - t_from)


# ---------------------------------------------------------------- 条件A
print("\n===== 条件A: ギア比 1:60 でダイナモを急速回転させた場合 =====")
G = 60
rpm_dyn = rpm_crank * G
print(f"ダイナモ回転数: {rpm_crank:.1f} rpm x {G} = {rpm_dyn:,.0f} rpm")

print("\n--- A0: 負荷なし (基準) ---")
s0, _, _, _, _ = run_sim(0.0, 1800.0, targets=[0, 300, 600, 1200, 1800])
for t in [0, 300, 600, 1200, 1800]:
    print(f"  t={t:>5d}s : 振幅 {s0[t]:.3f} 度")

print("\n--- A2: 発電負荷が振り子列に直接かかる場合 (脱進機は摩擦分のみ補給) ---")
print("    電気出力の設定ごとに、振幅の時間変化と落ち着き先を示す。")
a2_results = {}
for P_e, eta_tr, label in [(0.05, ETA_GEAR, "ギア"), (0.1, ETA_GEAR, "ギア"),
                           (0.2, ETA_GEAR, "ギア"), (0.5, ETA_GEAR, "ギア")]:
    cx, P_mech = c_ext_for(P_e, eta_tr)
    tg = [0, 1, 2, 5, 10, 30, 60, 300, 900]
    s, below, ct, es, _ = run_sim(cx, 900.0, targets=tg)
    amp_eq = settled_amp(ct, 800.0)
    P_ext_settled = avg_ext_power(es, 800.0, 900.0) * N_PEND   # 機械抽出 (合計)
    P_e_settled = P_ext_settled * eta_tr * ETA_DYN
    a2_results[P_e] = (amp_eq, P_e_settled, below)
    print(f"  [電気 {P_e} W 設定 / {label}] 機械抽出 {P_mech:.4f} W / "
          f"半周期の取り出し {P_mech * halfT_5:.4f} J (補給 {N_PEND * dE_5:.6f} J の "
          f"{P_mech * halfT_5 / (N_PEND * dE_5):,.0f} 倍)")
    print(f"    振幅: " + " / ".join(f"{t}s {s[t]:.2f}度" for t in tg))
    b = ", ".join(f"{thr}度以下 {below[thr]:.0f}s" if thr in below else f"{thr}度以下 ならず"
                  for thr in (2.5, 1.0, 0.5))
    print(f"    閾値: {b}")
    print(f"    落ち着き先: 振幅 {amp_eq:.2f} 度 / 実際に発電できる電気 {P_e_settled:.5f} W")

print("\n--- A1: 発電負荷を重りの列が供給する場合 (完成設計の実際の構成) ---")
print("    振り子は脱進機の補給で振幅を保ち、発電のエネルギーは重りの残量から出る。")
for P_e in [0.1, 0.2, 0.5]:
    P_mech = P_e / (ETA_GEAR * ETA_DYN)
    P_drain = P_reg + P_mech
    t_run = E_reservoir / P_drain
    print(f"  [電気 {P_e} W / ギア 1:60] 必要な入力 {P_drain:.3f} W / 重りが保つ時間 "
          f"{t_run:,.0f} s (約 {t_run / 60:.0f} 分) / 発電量の合計 {P_e * t_run:.0f} J / "
          f"その間 振幅は 4.995 度で持続")

print("\n--- A1+A2 連続: 0.2 W 発電を続け、重りが尽きた後どうなるか (時間シミュレーション) ---")
P_e = 0.2
cx, P_mech = c_ext_for(P_e, ETA_GEAR)
P_drain = P_reg + P_mech
# 第1相: 重りが供給 (負荷は列にかかり振り子は補給のみ) -> 残量が尽きるまで
# 第2相: 補給停止 + 負荷が振り子列へ移る
th = math.radians(5.0)
om = 0.0
dt = 0.002
res = E_reservoir
peak = abs(th)
last_amp = 5.0
phase2_start = None
marks = {}
t = 0.0
t_end = 2400.0
steps = int(t_end / dt)
for i in range(steps + 1):
    t = i * dt
    prev_th = th
    if phase2_start is None:
        th, om = rk4_step(th, om, CV, CQ, 0.0, dt)
        res -= P_drain * dt
    else:
        th, om = rk4_step(th, om, CV, CQ, cx, dt)
    if abs(th) > peak:
        peak = abs(th)
    if prev_th != 0 and th != 0 and (prev_th > 0) != (th > 0):
        last_amp = math.degrees(peak)
        peak = abs(th)
        if phase2_start is None:
            om = math.copysign(math.sqrt(om * om + 2 * dE_5 / (m * L * L)), om)
            if res <= 0:
                phase2_start = t
    for mt in [0, 600, 1200, 1500, 1534, 1560, 1600, 1700, 1800, 2400]:
        if abs(t - mt) < dt / 2:
            marks[mt] = last_amp
print(f"  重りの残量が尽きる時刻: {phase2_start:,.0f} s (約 {phase2_start / 60:.0f} 分)")
for mt in sorted(marks):
    print(f"  t={mt:>5d}s : 振幅 {marks[mt]:.3f} 度")

print("\n--- 反力トルク (電気 0.2 W, ギア 1:60) ---")
P_mech = P_e / (ETA_GEAR * ETA_DYN)
tau_crank = P_mech / om_crank
tau_dyn = P_mech / (om_crank * G)
tau_pend_max = m * g * L * math.sin(math.radians(5.0))
print(f"  機械抽出 {P_mech:.4f} W")
print(f"  ダイナモ軸のトルク: {tau_dyn:.6f} N m (回転数 {rpm_dyn:,.0f} rpm)")
print(f"  クランク軸に返る反力トルク: {tau_crank:.4f} N m (ギア比によらず同じ)")
print(f"  比較: 振り子1つの重力トルクの最大 {tau_pend_max:.3f} N m / "
      f"脱進機が半周期に渡す量 {dE_5:.6f} J")

# ---------------------------------------------------------------- 条件B
print("\n===== 条件B: ギア比を変えた場合の比較 (電気 0.2 W, 重り供給あり) =====")
print("  ダイナモの起電力は回転数に比例するとし、1800 rpm で 12 V の小型機を仮定。")
P_e = 0.2
P_mech = P_e / (ETA_GEAR * ETA_DYN)
t_run = E_reservoir / (P_reg + P_mech)
print(f"  {'ギア比':>8} {'ダイナモ回転数':>12} {'起電力の目安':>10} {'ダイナモ軸トルク':>14} "
      f"{'クランク反力':>10} {'運転時間':>10} {'発電合計':>8}")
for G in [10, 30, 60, 120]:
    rpm_d = rpm_crank * G
    emf = 12.0 * rpm_d / 1800.0
    tau_d = P_mech / (om_crank * G)
    print(f"  1:{G:<6d} {rpm_d:>10,.0f} rpm {emf:>8.1f} V {tau_d:>12.6f} N m "
          f"{tau_crank:>8.4f} N m {t_run:>8,.0f} s {P_e * t_run:>6.0f} J")
print(f"  -> 回転数と電圧とダイナモ軸トルクだけが変わり、取り出せる電力・発電合計・")
print(f"     運転時間・クランク反力はギア比によらず同じ。")
print(f"     1:10 (299 rpm) では起電力 約2 V で、5.5 V のスーパーキャパシタに充電できない。")
print(f"     1:120 (3,586 rpm) は 1800 rpm 級ダイナモの定格回転の約2倍 (過回転)。")

# ---------------------------------------------------------------- 条件C
print("\n===== 条件C: ベルトドライブ (効率 0.95) とギア (効率 0.94) の差 (1:60, 電気 0.2 W) =====")
for eta_tr, label in [(ETA_GEAR, "ギア"), (ETA_BELT, "ベルト")]:
    P_mech = P_e / (eta_tr * ETA_DYN)
    tau_c = P_mech / om_crank
    t_run = E_reservoir / (P_reg + P_mech)
    print(f"  [{label}] 機械抽出 {P_mech:.4f} W / クランク反力 {tau_c:.4f} N m / "
          f"運転 {t_run:,.0f} s (約 {t_run / 60:.1f} 分) / 発電合計 {P_e * t_run:.0f} J")
cx_b, P_mech_b = c_ext_for(0.2, ETA_BELT)
tg = [0, 1, 2, 5, 10, 30, 60, 300, 900]
sb, below_b, ctb, esb, _ = run_sim(cx_b, 900.0, targets=tg)
amp_eq_b = settled_amp(ctb, 800.0)
P_e_settled_b = avg_ext_power(esb, 800.0, 900.0) * N_PEND * ETA_BELT * ETA_DYN
print(f"  [ベルト / 負荷が振り子列に直接かかる場合] 振幅: " +
      " / ".join(f"{t}s {sb[t]:.2f}度" for t in tg))
print(f"    落ち着き先: 振幅 {amp_eq_b:.2f} 度 / 実際に発電できる電気 {P_e_settled_b:.5f} W "
      f"(ギアの場合 {a2_results[0.2][1]:.5f} W)")
t_run_gear = E_reservoir / (P_reg + P_e / (ETA_GEAR * ETA_DYN))
t_run_belt = E_reservoir / (P_reg + P_e / (ETA_BELT * ETA_DYN))
print(f"  -> ベルトとギアの差は効率 1 ポイント分だけ (運転時間で約 "
      f"{t_run_belt - t_run_gear:.0f} 秒)。滑りは過負荷の安全弁になるが、")
print(f"     取り出せる電力の桁は変わらない。")

print("\n=== 読み方 ===")
print("ギア比は「回転数と電圧」と「軸ごとのトルク」を決めるだけで、電力その物は生まない。")
print("発電の反力は、ギア比で割られずにそのまま仕事率として振り子側 (クランク軸) に返る。")
print("脱進機の補給は摩擦の穴埋め分しかないため、発電を振り子列から直接取ると、")
print("取り出しが補給を上回る分だけ振幅が落ち、発電できる量は補給の量まで縮む。")
print("完成設計の構成 (発電分は重りの列が供給) では、振幅は保たれ、")
print("代わりに重りの残量が発電の分だけ早く減る。増える物はなく、減る物が変わるだけである。")
