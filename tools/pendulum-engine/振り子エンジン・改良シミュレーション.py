# -*- coding: utf-8 -*-
"""
振り子エンジン改良シミュレーション (2026-12-09)
改良点: 摩擦で失われる分だけの小さなエネルギーを、脱進機(エスケープメント)が
半周期ごとに少しずつ補給するモデル。
1) 脱進機の1回あたり補給量の較正 (入力なしで半周期走らせ、失われる量を測る)
2) 補給あり/なしで 600 秒走らせ、振幅とエネルギーの推移を比べる
3) 運転時間の目安 (重りの落下エネルギー / 電池) を損失率から概算する
"""
import math

g = 9.80665
L = 1.0           # 振り子の長さ [m]
m = 1.0           # おもりの質量 [kg]
theta0 = math.radians(30.0)   # 初期振幅 30度
E0 = m * g * L * (1 - math.cos(theta0))
T_small = 2 * math.pi * math.sqrt(L / g)   # 小振幅の周期 [s]


def deriv(th, om, c):
    return om, -(g / L) * math.sin(th) - c * om


def rk4_step(th, om, c, dt):
    k1t, k1o = deriv(th, om, c)
    k2t, k2o = deriv(th + 0.5 * dt * k1t, om + 0.5 * dt * k1o, c)
    k3t, k3o = deriv(th + 0.5 * dt * k2t, om + 0.5 * dt * k2o, c)
    k4t, k4o = deriv(th + dt * k3t, om + dt * k3o, c)
    return (th + dt / 6 * (k1t + 2 * k2t + 2 * k3t + k4t),
            om + dt / 6 * (k1o + 2 * k2o + 2 * k3o + k4o))


def energy(th, om):
    return 0.5 * m * L * L * om * om + m * g * L * (1 - math.cos(th))


def calibrate_dE(c, dt=0.0005):
    """脱進機の補給は最下点の通過ごと(半周期ごと)に起こるので、
    最下点から出発して次の最下点に戻るまでの半周期で失われるエネルギーを測り、
    これを脱進機の1回の補給量とする。"""
    th = 0.0
    om = math.sqrt(2 * E0 / (m * L * L))   # 最下点ではエネルギーは全て運動エネルギー
    E_start = energy(th, om)
    prev = th
    while True:
        th, om = rk4_step(th, om, c, dt)
        if prev > 0 and th <= 0:   # 半周期後に最下点へ戻った
            break
        prev = th
    return E_start - energy(th, om)


def simulate(c, dE, t_end=600.0, dt=0.0005):
    """dE>0 なら最下点を通過するたびに脱進機が dE [J] を補給する。
    戻り値: サンプル時刻ごとの (振幅[deg], エネルギー比[%]), 補給回数, 補給総量"""
    th, om = theta0, 0.0
    targets = [0, 60, 120, 180, 300, 450, 600]
    samples = {}
    ti = 0
    peak = abs(th)          # 現在の半周期での最大振幅
    last_amp = math.degrees(abs(th))
    n_feed = 0
    E_fed = 0.0
    steps = int(t_end / dt)
    for i in range(steps + 1):
        t = i * dt
        if ti < len(targets) and abs(t - targets[ti]) < dt / 2:
            samples[targets[ti]] = (last_amp, energy(th, om) / E0 * 100)
            ti += 1
        prev_th = th
        th, om = rk4_step(th, om, c, dt)
        if abs(th) > peak:
            peak = abs(th)
        # 最下点の通過 = 符号反転 → 脱進機が働く瞬間
        if prev_th != 0 and th != 0 and (prev_th > 0) != (th > 0):
            last_amp = math.degrees(peak)
            peak = abs(th)
            if dE > 0:
                # 最下点付近ではエネルギーはほぼ運動エネルギーなので角速度に足す
                om = math.copysign(math.sqrt(om * om + 2 * dE / (m * L * L)), om)
                n_feed += 1
                E_fed += dE
    return samples, n_feed, E_fed


print("=== 振り子エンジン改良シミュレーション ===")
print(f"条件: 振り子 長さ{L} m / 質量{m} kg / 初期振幅30度 / 初期エネルギー {E0:.4f} J")
print(f"小振幅の周期 {T_small:.3f} s (半周期ごとに脱進機が補給)")

results = {}
for c, label in [(0.05, "通常の軸受+空気抵抗 (c=0.05)"),
                 (0.01, "非常に良い軸受の楽観値 (c=0.01)")]:
    dE = calibrate_dE(c)
    print(f"\n===== {label} =====")
    print(f"脱進機の補給量: 半周期ごとに {dE:.4f} J "
          f"(初期エネルギーの {dE / E0 * 100:.2f} %、これが摩擦で失われる分)")
    for dE_use, mode in [(0.0, "補給なし(元の設計)"), (dE, "補給あり(改良版)")]:
        samples, n_feed, E_fed = simulate(c, dE_use)
        print(f"-- {mode} --")
        for t in [0, 60, 120, 180, 300, 450, 600]:
            amp, pct = samples[t]
            print(f"  t={t:>4d}s : 振幅 {amp:6.2f} 度 / エネルギー 初期の {pct:7.2f} %")
        if dE_use > 0:
            P1 = E_fed / 600.0
            print(f"  補給回数 {n_feed} 回 / 補給総量 {E_fed:.3f} J / "
                  f"平均損失率(振り子1つ) {P1:.5f} W")
            results[c] = (dE, P1)

print("\n=== 運転時間の目安 (振り子4つ分、補給に使うエネルギーが全て届く楽観の概算) ===")
for c, (dE, P1) in results.items():
    P4 = 4 * P1
    print(f"\n-- 損失の想定 c={c} : 振り子4つの合計損失率 {P4:.5f} W --")
    for M, H in [(1, 1), (5, 1.5), (10, 2)]:
        E_w = M * g * H
        t = E_w / P4
        print(f"  重り {M} kg を {H} m 落とす ({E_w:.1f} J): 約 {t:,.0f} 秒 "
              f"= 約 {t / 60:,.1f} 分 = 約 {t / 3600:,.2f} 時間")
    # 電磁パルス駆動: 単3電池1本 約3.75 Wh = 13,500 J、駆動効率50%として使える分 6,750 J
    E_batt = 13500 * 0.5
    t = E_batt / P4
    print(f"  単3電池1本 (約13,500 J、駆動効率50%で使える分 {E_batt:,.0f} J): "
          f"約 {t:,.0f} 秒 = 約 {t / 3600:,.1f} 時間 = 約 {t / 86400:,.2f} 日")
    # 小さな太陽電池: 平均 0.1 W の発電があれば損失を上回るか
    print(f"  小さな太陽電池 (平均0.1 W発電の想定): 損失 {P4:.5f} W を "
          f"{'上回るので、日照がある限り補給が追いつく' if 0.1 > P4 else '下回るので追いつかない'}")

print("\n=== ダイナモ(発電機)を付けた場合の発電量の目安 ===")
eta_dyn = 0.8   # 小型ダイナモの変換効率の楽観値
print(f"構成: 振り子エンジン改良版 -> クランク/ギア段 -> ダイナモ -> 電気")
print(f"ダイナモの変換効率は楽観値 {eta_dyn} とします。")
print("発電に回せるのは、入力のうち摩擦損失を差し引いた残りだけです。")
for c, (dE, P1) in results.items():
    P_loss = 4 * P1
    E_src = 10 * g * 2   # 重り 10 kg を 2 m 落とす = 196.1 J (重り駆動で一番大きい想定)
    print(f"\n-- 損失の想定 c={c}: 振り子4つの摩擦損失 {P_loss:.5f} W / "
          f"入力源は重り10 kg x 2 m = {E_src:.1f} J --")
    print(f"  上限(摩擦を無視した理論値): 全量を発電に回しても "
          f"{E_src * eta_dyn:.1f} J = {E_src * eta_dyn / 3600:.4f} Wh")
    for P_elec in [0.1, 0.5, 1.0]:
        P_in = P_loss + P_elec / eta_dyn
        t = E_src / P_in
        print(f"    発電 {P_elec} W を続ける場合: 必要な入力 {P_in:.3f} W / "
              f"運転 約 {t:,.0f} 秒 (約 {t / 60:.1f} 分) / 発電量の合計 {P_elec * t:.1f} J")
print("注意: 電池で振り子を駆動してダイナモで発電する回し方は、変換のたびに")
print("失うだけの二重の損失になるため、発電は重り駆動(機械入力)の時の話です。")

print("\n=== 電気自動車が動くかの検討 (数字での比較) ===")
m_car = 900.0   # 小型EVの車重の想定 [kg]
Crr = 0.01      # 転がり抵抗係数の一般的な値
for v_kmh in [10, 40]:
    v = v_kmh / 3.6
    P_roll = Crr * m_car * g * v
    print(f"  転がり抵抗だけの仕事率: 時速 {v_kmh} km で 約 {P_roll:,.0f} W "
          f"(空気抵抗・駆動系の損失は含まず、これでも下限の目安)")
print("  実用走行の目安: 小型EVの電費 約100 Wh/km で計算すると、")
print(f"    時速40 km の巡航で 約 {100 * 40:,} W (=4 kW) 級の継続出力が要ります。")
E_best = 10 * g * 2 * eta_dyn   # 改良版の発電量の上限(摩擦無視) [J]
Wh_best = E_best / 3600
dist_m = Wh_best / 100 * 1000   # 電費100 Wh/km で走れる距離 [m]
print(f"  改良版の発電量の上限は 約 {E_best:.0f} J ({Wh_best:.4f} Wh) で、")
print(f"    小型EVの電費では 約 {dist_m:.2f} m 走る分にしかなりません。")
E_ev = 40 * 1000 * 3600   # 小型EVの電池 40 kWh [J]
print(f"    小型EVの電池 (40 kWh = {E_ev:,.0f} J) と比べると 約 {E_ev / E_best:,.0f} 分の1 です。")
print(f"  発電の継続出力も、改良版は 0.1〜1 W 級、EVの最低限の這う動きでも 約300 W 級、")
print(f"    実用走行では 数kW 級と、桁が3〜4つ違います。")
print("  結論: 発電その物はできますが、電気自動車の実用走行には足りません。")
print(f"  成り立つ範囲: LED (0.1 W) なら上限の発電量で 約 {E_best / 0.1 / 60:.0f} 分、")
print(f"    小型玩具モーター (1 W) なら 約 {E_best / 1:.0f} 秒、という模型・玩具級の負荷です。")

print("\n=== 読み方 ===")
print("補給ありでは、振幅が初期の30度付近に保たれたまま 600 秒後も振れ続けます。")
print("止まるかどうかは「補給が続くかどうか」だけの問題になります。")
print("重りの場合は巻き上げ(落下エネルギーの再投入)、電池の場合は交換が、")
print("それぞれ次の補給までの運転時間を決めます。")
print("ただし取り出せる仕事は、補給した分から損失を引いた範囲内です。")
print("改良版は「入力のある機械(時計型)」であり、永久機関ではありません。")
