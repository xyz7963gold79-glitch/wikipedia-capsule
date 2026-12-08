# -*- coding: utf-8 -*-
"""
振り子エンジン検証シミュレーション (2026-12-09)
1) 摩擦(粘性減衰)のある振り子: 振幅と機械的エネルギーの時間変化 (RK4積分)
2) ギア段+トルクコンバーター4連動: 仕事率(パワー)の収支計算
"""
import math

g = 9.80665
L = 1.0          # 振り子の長さ [m]
m = 1.0          # おもりの質量 [kg]
theta0 = math.radians(30.0)  # 初期振幅 30度
omega0 = math.sqrt(g / L)

def simulate(c, t_end=600.0, dt=0.001):
    """粘性減衰係数 c [1/s] の振り子をRK4で積分。エネルギーの推移を返す。"""
    def deriv(th, om):
        return om, -(g / L) * math.sin(th) - c * om
    th, om = theta0, 0.0
    E0 = m * g * L * (1 - math.cos(theta0))
    samples = {}
    targets = [0, 10, 30, 60, 120, 300, 600]
    ti = 0
    t = 0.0
    half_time = None
    prev_th = th
    peaks = []
    steps = int(t_end / dt)
    for i in range(steps + 1):
        t = i * dt
        E = 0.5 * m * L * L * om * om + m * g * L * (1 - math.cos(th))
        if ti < len(targets) and abs(t - targets[ti]) < dt / 2:
            samples[targets[ti]] = (math.degrees(abs(th)), E, E / E0 * 100)
            ti += 1
        # 振幅のピーク検出 (符号反転)
        if prev_th != 0 and th != 0 and (prev_th > 0) != (th > 0):
            pass
        if om == 0.0:
            pass
        prev_th = th
        # 半減期: エネルギーが初期の半分になる時刻
        if half_time is None and E < 0.5 * E0:
            half_time = t
        k1t, k1o = deriv(th, om)
        k2t, k2o = deriv(th + 0.5 * dt * k1t, om + 0.5 * dt * k1o)
        k3t, k3o = deriv(th + 0.5 * dt * k2t, om + 0.5 * dt * k2o)
        k4t, k4o = deriv(th + dt * k3t, om + dt * k3o)
        th += dt / 6 * (k1t + 2 * k2t + 2 * k3t + k4t)
        om += dt / 6 * (k1o + 2 * k2o + 2 * k3o + k4o)
    return E0, samples, half_time

print("=== 1) 摩擦のある振り子 (L=1m, m=1kg, 初期振幅30度) ===")
for c, label in [(0.05, "通常の軸受+空気抵抗を想定 (c=0.05)"),
                 (0.01, "非常に良い軸受を想定した楽観値 (c=0.01)"),
                 (0.0,  "摩擦ゼロの理想化 (c=0)")]:
    E0, samples, half = simulate(c)
    print(f"\n-- {label} --")
    print(f"初期エネルギー E0 = {E0:.4f} J")
    for t in [0, 10, 30, 60, 120, 300, 600]:
        if t in samples:
            amp, E, pct = samples[t]
            print(f"  t={t:>4d}s : エネルギー {E:.4f} J (初期の {pct:6.2f} %)")
    if half:
        print(f"  エネルギーが初期の半分になる時刻: 約 {half:.1f} s")
    else:
        print("  600秒以内にエネルギーは半分にならない")

print("\n=== 2) 振り子4つの場合 ===")
print("エネルギーは単純に4倍になるだけで、減衰の割合(時間変化)は1つと同じ。")
print("入力(外から与えるエネルギー)が無ければ、4つ合わせても総量は減り続ける。")

print("\n=== 3) ギアとトルクコンバーターの仕事率収支 ===")
P_in = 1.0  # 入力仕事率 1 W と仮定
eta_gear = 0.95   # ギア1段の効率(楽観値)
eta_tc = 0.85     # トルクコンバーター1基の効率(楽観値)
P = P_in * eta_gear
print(f"入力 {P_in:.3f} W -> ギア段(効率{eta_gear}) 後: {P:.3f} W")
for i in range(4):
    P *= eta_tc
    print(f"  トルクコンバーター{i+1}基目(効率{eta_tc}) 後: {P:.3f} W")
print(f"最終出力 {P:.3f} W = 入力の {P/P_in*100:.1f} % (増えるどころか約半分になる)")
print("\nトルクと回転数の関係(理想ギア, 損失なしの場合):")
tau_in, rpm_in = 1.0, 100.0
ratio = 10.0
tau_out = tau_in / ratio
rpm_out = rpm_in * ratio
print(f"  加速ギア(比{ratio:.0f}:1): トルク {tau_in} N·m @ {rpm_in:.0f} rpm "
      f"-> トルク {tau_out} N·m @ {rpm_out:.0f} rpm")
print(f"  仕事率 入力 {tau_in*rpm_in*2*math.pi/60:.3f} W = 出力 {tau_out*rpm_out*2*math.pi/60:.3f} W (同じ)")
print("  トルクを上げる変速では回転数が下がり、回転数を上げる変速ではトルクが下がる。")
print("  両方を同時に増やす(エネルギーを生む)変速は存在しない。")
print("  トルクコンバーターのトルク増幅は出力回転数が低い時だけ起こり、")
print("  出力が止まった状態(ストール)ではトルク最大でも回転数0のため仕事率は0。")
