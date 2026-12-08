# -*- coding: utf-8 -*-
"""
回生型システムドライブ（振り子エンジン）最終統合シミュレーション（2026-12-09）

最終構成：
- 原動機＝短い振り子その物（L=0.30m・錘20kg・振れ幅30度）を64基の多連装モジュール化
  （4列×16基、位相は全体で均等に分散）。
- クランクギア規制：振り子の運動がクランクギアを回し、クランクギアが逆に振り子へ
  規制をかける（位相結合＋振れ幅規制、はずみ車バッファから出し入れ）。
  モデルの前提は「振り子エンジン・クランクギア規制のシミュレーション結果-2026-12-09.md」
  を引き継ぐ：摩擦=1周期あたり蓄積の0.2%（粘性）、取り出し=粘性（振れ幅の2乗に比例）、
  外乱=最下点通過ごとにエネルギー±0.3%・位相±0.15%（一様乱数）、
  位相結合の最大トルク=m*g*Lの2%、振れ幅規制=誤差の半分（上限1%/周期）。
- 増幅器も多連装モジュール方式：増幅モジュール（加速段タイミングベルト1:60＋
  はずみ車＋ダイナモ／ウォーム段2条80歯40:1／トルクコンバーター順向き1基）を
  振り子16基（1列）ごとに1基置き、4基を並列に接続して共通出力軸へ合流させる。
  直列接続は段を重ねるほど効率が落ちるため採らない（第7段・第8段の結論）。
確認の段階：実走確認（シミュレーション実行）。実物の製作・実機確認は未実施。
"""
import math, random, statistics as st

G = 9.81

def period_corrected(L, amp_deg=30.0):
    th = math.radians(amp_deg)
    Tlin = 2*math.pi*math.sqrt(L/G)
    f = 1 + th**2/16 + 11*th**4/3072 + 173*th**6/737280
    return Tlin*f

def run_module(L, m, P0_module, buffer_ratio, duration=600.0, regulated=True,
               seed=12345, amp_deg=30.0):
    """振り子1基の規制シミュレーション。P0_module=初期機械取り出し[W]（1基あたり）"""
    rng = random.Random(seed)
    I = m*L*L
    E_t = m*G*L*(1-math.cos(math.radians(amp_deg)))
    T0 = period_corrected(L, amp_deg)
    w0 = 2*math.pi/T0
    gamma_f = 0.002/T0
    gamma_e = (P0_module/E_t) if P0_module > 0 else 0.0
    Ks = 0.02*(G/L)
    buf_cap = buffer_ratio*E_t
    buf = buf_cap
    dt = T0/1000.0
    th = math.radians(amp_deg); om = 0.0; t = 0.0
    periods = []; amps = []; dphi_samples = []
    last_bottom_t = None; cur_amp = amp_deg; armed = True
    steps = int(duration/dt)
    for i in range(steps):
        E_now = 0.5*I*om*om + m*G*L*(1-math.cos(th))
        A_est = math.sqrt(max(2*E_now/(m*G*L), 1e-12))
        phi_p = math.atan2(th/A_est, om/(w0*A_est))
        phi_r = w0*t + math.pi/2
        dphi = (phi_p - phi_r + math.pi) % (2*math.pi) - math.pi
        if i % 5 == 0:
            dphi_samples.append(dphi)
        def acc(th_, om_, t_):
            E_ = 0.5*I*om_*om_ + m*G*L*(1-math.cos(th_))
            A_ = math.sqrt(max(2*E_/(m*G*L), 1e-12))
            pp = math.atan2(th_/A_, om_/(w0*A_))
            pr = w0*t_ + math.pi/2
            dp = (pp - pr + math.pi) % (2*math.pi) - math.pi
            a = -(G/L)*math.sin(th_) - gamma_f*om_ - gamma_e*om_
            if regulated:
                a += -Ks*math.sin(dp)
            return a
        k1o = om;              k1a = acc(th, om, t)
        k2o = om + 0.5*dt*k1a; k2a = acc(th + 0.5*dt*k1o, om + 0.5*dt*k1a, t + 0.5*dt)
        k3o = om + 0.5*dt*k2a; k3a = acc(th + 0.5*dt*k2o, om + 0.5*dt*k2a, t + 0.5*dt)
        k4o = om + dt*k3a;     k4a = acc(th + dt*k3o, om + dt*k3a, t + dt)
        th_new = th + dt*(k1o + 2*k2o + 2*k3o + k4o)/6
        om_new = om + dt*(k1a + 2*k2a + 2*k3a + k4a)/6
        t_new = t + dt
        cur_amp = max(cur_amp, abs(math.degrees(th_new)))
        if not armed and th_new < math.radians(-15.0):
            armed = True
        if armed and th > 0 and th_new <= 0 and om_new < 0:  # 最下点通過（1周期に1回）
            armed = False
            if last_bottom_t is not None:
                periods.append(t_new - last_bottom_t)
                amps.append(cur_amp)
            last_bottom_t = t_new
            cur_amp = abs(math.degrees(th_new))
            # 外乱：エネルギー ±0.3%
            E_b = max(0.5*I*om_new*om_new + rng.uniform(-0.003, 0.003)*E_t, 1e-9)
            om_new = -math.sqrt(2*E_b/I)
            # 外乱：位相 ±0.15%（軌道に沿って状態を進める/戻す）
            dph = rng.uniform(-0.0015, 0.0015)*2*math.pi
            dtt = dph/w0
            a_now = -(G/L)*math.sin(th_new) - gamma_f*om_new
            th_new, om_new = th_new + om_new*dtt, om_new + a_now*dtt
            if regulated:
                E_cur = 0.5*I*om_new*om_new
                err = E_t - E_cur
                corr = max(-0.01*E_t, min(0.01*E_t, 0.5*err))
                if corr > 0:
                    draw = min(corr, buf); buf -= draw
                    E_new = E_cur + draw
                else:
                    dep = min(-corr, buf_cap - buf); buf += dep
                    E_new = E_cur + corr
                om_new = -math.sqrt(2*max(E_new, 1e-9)/I)
        th, om, t = th_new, om_new, t_new
    res = {}
    if len(periods) > 10:
        pm = st.mean(periods)
        res['period_mean'] = pm
        res['period_var_pct'] = st.pstdev(periods)/pm*100
    if amps:
        res['amp_min'] = min(amps); res['amp_max'] = max(amps)
        res['amp_jitter_pct'] = st.pstdev(amps)/st.mean(amps)*100
    if dphi_samples:
        res['phase_rms'] = math.sqrt(sum(x*x for x in dphi_samples)/len(dphi_samples))
        res['phase_max'] = max(abs(x) for x in dphi_samples)
    res['buffer_final_pct'] = buf/buf_cap*100 if buf_cap > 0 else 0.0
    res['pass'] = (res.get('amp_min', 0) >= 28.5 and res.get('period_var_pct', 9) <= 0.1
                   and res.get('phase_max', 9) <= 0.5)
    return res

def show(tag, r):
    print(f"[{tag}] 周期 {r.get('period_mean', float('nan')):.4f}s ばらつき {r.get('period_var_pct', float('nan')):.3f}% / "
          f"位相 RMS {r.get('phase_rms', float('nan')):.3f} 最大 {r.get('phase_max', float('nan')):.3f} / "
          f"振れ幅 {r.get('amp_min', float('nan')):.2f}〜{r.get('amp_max', float('nan')):.2f}度 ジッタ {r.get('amp_jitter_pct', float('nan')):.3f}% / "
          f"バッファ残 {r['buffer_final_pct']:.1f}% / 判定 {'合格' if r['pass'] else '不合格'}")

print("=== モデル検証：段階2（錘50kg・長さ2.0m・4連装、バッファ=1基分） ===")
show("段階2 規制なし（既知 0.212% / RMS1.92 / →23.98度）",
     run_module(2.0, 50.0, 0.0, 1.0, regulated=False))
show("段階2 規制あり（既知 0.086% / 0.047・0.093 / 29.95〜30.00度 / 残47.3%）",
     run_module(2.0, 50.0, 0.0, 1.0, regulated=True))
for P in (0.5, 0.6, 0.65):
    show(f"段階2 規制あり 取り出し合計{P}W（既知 0.6合格・0.65不合格）",
         run_module(2.0, 50.0, P/4.0, 1.0, regulated=True))

print()
print("=== 最終標準形：短い振り子 L=0.30m・錘20kg・64連装＋増幅モジュール4基（並列） ===")
E_mod = 20*G*0.30*(1-math.cos(math.radians(30)))
T_std = period_corrected(0.30)
print(f"振り子1基の蓄積 {E_mod:.3f} J / 全体 {E_mod*64:.1f} J / 目標周期 {T_std:.4f} s")
show("標準形 規制なし 取り出しなし", run_module(0.30, 20.0, 0.0, 1.0, regulated=False))
show("標準形 規制あり バッファ1倍 取り出しなし", run_module(0.30, 20.0, 0.0, 1.0, regulated=True))
show("標準形 規制あり バッファ2倍（最終設計値） 取り出しなし", run_module(0.30, 20.0, 0.0, 2.0, regulated=True))
limit = None
for P in (0.3, 0.6, 0.9, 1.2, 1.5, 1.8):
    r = run_module(0.30, 20.0, P/64.0, 2.0, regulated=True)
    show(f"標準形 規制あり バッファ2倍 取り出し合計{P}W", r)
    if r['pass']:
        limit = P
print(f"規制を保てる取り出しの境目（機械・合計）: 約 {limit} W")

print()
print("=== 規模の展開（短い振り子の多連装＋増幅モジュール並列） ===")
EFF_GEN = 0.612*0.98   # 発電までの総合効率×合流ギア0.98（増幅モジュール並列化の代価）
for name, L, m, N, Namp in (("標準形", 0.30, 20, 64, 4),
                            ("展開A", 0.30, 50, 128, 8),
                            ("展開B", 0.50, 100, 256, 16),
                            ("展開C", 0.50, 200, 512, 32)):
    E1 = m*G*L*(1-math.cos(math.radians(30)))
    E = E1*N
    T = period_corrected(L)
    mech = 0.05*E/T
    elec = mech*EFF_GEN
    gen_tot = E*0.9*(5/5.2)*EFF_GEN
    crank = 0.05*E/(2*math.pi)
    print(f"[{name}] L={L}m 錘{m}kg ×{N}基（増幅モジュール{Namp}基並列） 蓄積 {E:,.0f} J / 周期 {T:.3f}s / "
          f"初期機械 {mech:,.1f} W / 初期発電 {elec:,.1f} W（{elec/735.5:.3f} PS） / 総発電量 約{gen_tot:,.0f} J / "
          f"持続 約{43*T:.0f}秒（43周期） / クランク平均トルク {crank:,.2f} N・m / "
          f"ウォーム40:1合流後 {crank*24.9:,.0f} N・m / 2段1600:1合流後 {crank*621:,.0f} N・m / "
          f"増幅モジュール1基あたりクランク入力 {crank/Namp:,.2f} N・m")
