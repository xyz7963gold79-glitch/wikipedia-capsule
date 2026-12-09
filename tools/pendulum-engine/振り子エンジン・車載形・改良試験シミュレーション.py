# -*- coding: utf-8 -*-
"""
回生型システムドライブ（振り子エンジン）車載形・改良試験シミュレーション（2026-12-09）
ミカエラ案の改良・試験項目 1〜8 を、既存の最終統合シミュレーションと同じモデルで計算する。

モデルの前提（既存シミュレーションから引き継ぎ）：
- 摩擦＝1周期あたり蓄積の0.2%（粘性）。潤滑条件で係数を変える（項目4・8）。
- 取り出し＝粘性（振れ幅の2乗に比例）。運転点＝1周期に全体蓄積の5%。
- クランクギア規制＝位相結合（最大トルク m*g*L の2%）＋振れ幅規制
  （誤差の半分を補正、上限1%/周期、はずみ車バッファから出し入れ）。
- 外乱＝最下点通過ごとにエネルギー±0.3%・位相±0.15%（一様乱数）。走行時は3倍。
- 車載形：L=0.20m・錘9kg・振れ幅30度・12基、バッファ＝全体蓄積の2倍（56.8J）。
- 増幅段の効率：ウォーム40:1＝0.623（トルク24.9倍）／ベルト1:60＝0.941／
  トルクコンバーター順向き4基並列＝0.847（トルク1.13倍・速度比0.75）／合流0.98／ダイナモ0.85。
確認の段階：実走確認（シミュレーション実行）。実物の製作・実機確認は未実施。
"""
import math, random, statistics as st

G = 9.81

def period_corrected(L, amp_deg=30.0):
    th = math.radians(amp_deg)
    Tlin = 2*math.pi*math.sqrt(L/G)
    f = 1 + th**2/16 + 11*th**4/3072 + 173*th**6/737280
    return Tlin*f

def run_unit(L, m, P0_unit=0.0, buffer_ratio=2.0, duration=600.0, regulated=True,
             seed=12345, amp0_deg=30.0, friction_pct=0.20, inplane_g=0.0,
             vert_amp=0.0, vert_freq=0.0, mount_trans=1.0, disturb=1.0,
             ref_offset=0.0, steps_per_cycle=1000):
    """振り子1基のシミュレーション。車の加速度・垂直振動つき。
    振れ幅は釣り合い位置から測る。返り値に周期・位相・振れ幅・バッファ・取り出し量。"""
    rng = random.Random(seed)
    I = m*L*L
    E_t = m*G*L*(1-math.cos(math.radians(30.0)))
    T0 = period_corrected(L, 30.0)
    w0 = 2*math.pi/T0
    a_in = inplane_g*G
    geff = math.sqrt(G*G + a_in*a_in)
    w_ref = w0*math.sqrt(geff/G)
    th_eq = math.atan2(-a_in, G)
    va = vert_amp*mount_trans
    gamma_f = (friction_pct/100.0)/T0
    gamma_e = (P0_unit/E_t) if P0_unit > 0 else 0.0
    Ks = 0.02*(G/L)
    buf_cap = buffer_ratio*E_t
    buf = buf_cap
    dt = T0/steps_per_cycle
    th = th_eq + math.radians(amp0_deg); om = 0.0; t = 0.0
    periods = []; amps = []; amp_times = []; dphi_samples = []
    last_bottom_t = None; cur_amp = amp0_deg; armed = True
    E_ext = 0.0
    E_fric = 0.0
    steps = int(duration/dt)
    two_pi = 2*math.pi
    for i in range(steps):
        # 位相誤差（このステップでは一定としてRK4へ渡す）
        E_now = 0.5*I*om*om + m*G*L*(1-math.cos(th)) + m*a_in*L*math.sin(th)
        U_eq = m*G*L*(1-math.cos(th_eq)) + m*a_in*L*math.sin(th_eq)
        E_rel = max(E_now - U_eq, 0.0)
        A_est = math.sqrt(max(2*E_rel/(m*geff*L), 1e-12))
        u = th - th_eq
        phi_p = math.atan2(u/A_est, om/(w_ref*A_est))
        phi_r = w_ref*(t + ref_offset) + math.pi/2
        dphi = (phi_p - phi_r + math.pi) % two_pi - math.pi
        if i % 5 == 0:
            dphi_samples.append(dphi)
        sin_dphi = math.sin(dphi)
        def acc(th_, om_, t_):
            gv = G*(1.0 + va*math.sin(two_pi*vert_freq*t_)) if va > 0 else G
            a = -(gv*math.sin(th_) + a_in*math.cos(th_))/L - gamma_f*om_ - gamma_e*om_
            if regulated:
                a += -Ks*sin_dphi
            return a
        k1o = om;              k1a = acc(th, om, t)
        k2o = om + 0.5*dt*k1a; k2a = acc(th + 0.5*dt*k1o, om + 0.5*dt*k1a, t + 0.5*dt)
        k3o = om + 0.5*dt*k2a; k3a = acc(th + 0.5*dt*k2o, om + 0.5*dt*k2a, t + 0.5*dt)
        k4o = om + dt*k3a;     k4a = acc(th + dt*k3o, om + dt*k3a, t + dt)
        th_new = th + dt*(k1o + 2*k2o + 2*k3o + k4o)/6
        om_new = om + dt*(k1a + 2*k2a + 2*k3a + k4a)/6
        t_new = t + dt
        E_ext += gamma_e*I*om_new*om_new*dt
        E_fric += gamma_f*I*om_new*om_new*dt
        cur_amp = max(cur_amp, abs(math.degrees(th_new - th_eq)))
        if not armed and (th_new - th_eq) < -0.5*A_est:
            armed = True
        if armed and (th - th_eq) > 0 and (th_new - th_eq) <= 0 and om_new < 0:
            armed = False
            if last_bottom_t is not None:
                periods.append(t_new - last_bottom_t)
                amps.append(cur_amp); amp_times.append(t_new)
            last_bottom_t = t_new
            cur_amp = abs(math.degrees(th_new - th_eq))
            E_b = max(0.5*I*om_new*om_new + rng.uniform(-0.003, 0.003)*disturb*E_t, 1e-9)
            om_new = -math.sqrt(2*E_b/I)
            dph = rng.uniform(-0.0015, 0.0015)*disturb*two_pi
            dtt = dph/w_ref
            a_now = -(G*math.sin(th_new) + a_in*math.cos(th_new))/L - gamma_f*om_new
            th_new, om_new = th_new + om_new*dtt, om_new + a_now*dtt
            if regulated:
                E_cur = 0.5*I*om_new*om_new + m*G*L*(1-math.cos(th_new)) + m*a_in*L*math.sin(th_new)
                E_target = U_eq + E_t*(geff/G)
                err = E_target - E_cur
                corr = max(-0.01*E_t, min(0.01*E_t, 0.5*err))
                if corr > 0:
                    draw = min(corr, buf); buf -= draw
                    E_new = E_cur + draw
                else:
                    dep = min(-corr, buf_cap - buf); buf += dep
                    E_new = E_cur + corr
                # 位置は最下点付近（u≒0）として運動エネルギーへ換算し直す
                pot = m*G*L*(1-math.cos(th_new)) + m*a_in*L*math.sin(th_new)
                om_new = -math.sqrt(2*max(E_new - pot, 1e-9)/I)
        th, om, t = th_new, om_new, t_new
    res = {}
    if len(periods) > 10:
        pm = st.mean(periods)
        res['period_mean'] = pm
        res['period_var_pct'] = st.pstdev(periods)/pm*100
    if amps:
        res['amp_min'] = min(amps); res['amp_max'] = max(amps)
    if dphi_samples:
        res['phase_rms'] = math.sqrt(sum(x*x for x in dphi_samples)/len(dphi_samples))
        res['phase_max'] = max(abs(x) for x in dphi_samples)
    res['buffer_final_pct'] = buf/buf_cap*100 if buf_cap > 0 else 0.0
    res['extracted_J_unit'] = E_ext
    res['friction_J_unit'] = E_fric
    res['E_final_J_unit'] = 0.5*I*om*om + m*G*L*(1-math.cos(th)) + m*a_in*L*math.sin(th)
    res['amp_series'] = list(zip(amp_times, amps))
    res['pass'] = (res.get('amp_min', 0) >= 28.5 and res.get('phase_max', 9) <= 0.5)
    return res

def show(tag, r):
    print(f"[{tag}] 周期 {r.get('period_mean', float('nan')):.4f}s ばらつき {r.get('period_var_pct', float('nan')):.3f}% / "
          f"位相 RMS {r.get('phase_rms', float('nan')):.3f} 最大 {r.get('phase_max', float('nan')):.3f} / "
          f"振れ幅 {r.get('amp_min', float('nan')):.2f}〜{r.get('amp_max', float('nan')):.2f}度 / "
          f"バッファ残 {r['buffer_final_pct']:.1f}% / 判定 {'保持' if r['pass'] else '崩れる'}")
    return r

# 車載形の基本値
L0, M0, N0 = 0.20, 9.0, 12
E1 = M0*G*L0*(1-math.cos(math.radians(30)))
E_TOT = E1*N0
T0 = period_corrected(L0)
print(f"=== 車載形の基本値：L={L0}m 錘{M0}kg ×{N0}基 / 1基の蓄積 {E1:.3f} J / 全体 {E_TOT:.1f} J / 周期 {T0:.4f} s / バッファ {2*E_TOT:.1f} J ===")
print()

# ---------- 項目1：枠と重さの見直し ----------
print("=== 項目1：枠と重さの見直し（規制のみ・取り出しなし・600秒・停車時） ===")
# 変種： (名前, L, 錘, 架台質量kg, 全体質量kg)
variants = [
    ("A 基準（鋼製枠）",       0.20, 9.0,  30.0, 210.0),
    ("B アルミ枠",             0.20, 9.0,  16.5, 196.5),
    ("C 小型枠（L=0.18）",     0.18, 9.0,  26.0, 206.0),
    ("D 重い錘（12kg）",       0.20, 12.0, 30.0, 246.0),
]
for name, L, m, frame_kg, total_kg in variants:
    e1 = m*G*L*(1-math.cos(math.radians(30)))
    e_tot = e1*N0
    T = period_corrected(L)
    mech = 0.05*e_tot/T
    if L == L0 and m == M0:
        r = show(name, run_unit(L, m, 0.0, 2.0, duration=600.0))
    else:
        r = show(name, run_unit(L, m, 0.0, 2.0, duration=600.0))
    drained = 100.0 - r['buffer_final_pct']
    endurance = 600.0*100.0/drained if drained > 0 else float('inf')
    print(f"    蓄積 {e_tot:.1f} J / バッファ {2*e_tot:.1f} J / 全力取り出し機械 {mech:.3f} W / "
          f"持続 約{43*T:.0f}秒（43周期） / 規制のみ持続の目安 約{endurance:.0f}秒 / "
          f"全体質量 {total_kg:.0f} kg（架台 {frame_kg:.0f} kg） / 質量あたり蓄積 {e_tot/total_kg:.3f} J/kg")
print()

# ---------- 項目2：振り子の配置 ----------
print("=== 項目2：振り子の配置（出力の平滑さ：取り出し仕事率∝cos^2(位相) の合計で評価） ===")
def ripple(offsets_deg, tag):
    offs = [math.radians(o) for o in offsets_deg]
    vals = []
    for k in range(1440):
        ph = 2*math.pi*k/1440
        vals.append(sum(math.cos(ph + o)**2 for o in offs))
    mean = st.mean(vals); mx = max(vals); mn = min(vals)
    rms = math.sqrt(st.mean([(v-mean)**2 for v in vals]))
    print(f"[{tag}] 平均 {mean:.2f}（1基平均0.5×基数） / 最小 {mn:.2f} / 最大 {mx:.2f} / "
          f"変動幅 {(mx-mn)/mean*100:.1f}% / RMS変動 {rms/mean*100:.1f}%")
    return (mx-mn)/mean*100
ripple([k*30 for k in range(12)], "A 基準：12位相を均等分散（2列×6基）")
ripple([0]*12, "B 全基が同位相")
ripple([k*30 for k in range(12)][:11], "C 均等分散だが1基停止（11基）")
rng2 = random.Random(777)
ripple([rng2.uniform(0, 360) for _ in range(12)], "D 位相がばらばら（乱数・種777）")
ripple([0]*6 + [90]*6, "E 2群（90度ずらし・各6基）")
print("    ※ 規制の保持その物は1基ごとのモデル（項目6等）で評価。配置は共通クランク軸の")
print("      トルク変動（＝出力の平滑さ）と、規制の基準の安定に効く。")
print()

# ---------- 項目3：増幅の順番 ----------
print("=== 項目3：増幅の順番（入口 0.226 N・m / 65.7 rpm / 1.555 W） ===")
print("    係数の前提：段効率が一定なら順序で最終値は変わらない（積は交換可能）。")
print("    実務差として、ウォーム効率は入力回転数で低下（100rpm超で1000rpmごとに-0.03、下限0.35）、")
print("    トルクコンバーター効率は入力90rpm未満で0.70（低速域の前提係数）とする。")
def eff_worm(n_in):
    if n_in <= 100: return 0.623
    return max(0.35, 0.623 - 0.03*(n_in-100)/1000.0)
def eff_tc(n_in):
    return 0.847 if n_in >= 90 else 0.70
def stage_worm(T, n, P):
    e = eff_worm(n); return T*40*e, n/40.0, P*e
def stage_belt(T, n, P):
    e = 0.941; return T*e/60.0, n*60.0, P*e
def stage_tc(T, n, P):
    e = eff_tc(n); return T*1.13, n*0.75, P*e
STAGES = {'W': ('ウォーム40:1', stage_worm), 'B': ('ベルト1:60', stage_belt), 'T': ('トルコン並列', stage_tc)}
import itertools
results3 = []
for perm in itertools.permutations('WBT'):
    T, n, P = 0.226, 65.7, 1.555
    for s in perm:
        T, n, P = STAGES[s][1](T, n, P)
    Pm = P*0.98; Pe = Pm*0.85
    results3.append(('→'.join(STAGES[s][0] for s in perm), T, n, Pm, Pe))
    print(f"[{'→'.join(perm)}] {'→'.join(STAGES[s][0] for s in perm)}：出口トルク {T:.4f} N・m / {n:.1f} rpm / "
          f"合流後 {Pm:.3f} W / 発電 {Pe:.3f} W")
best3 = max(results3, key=lambda x: x[4])
print(f"    最良：{best3[0]}（発電 {best3[4]:.3f} W）。一定効率の前提では6通りとも合流後0.757W・発電0.643Wで同値。")
print()

# ---------- 項目4：油と冷却とカバー ----------
print("=== 項目4：油（摩擦係数）と冷却とカバー ===")
print("--- 摩擦係数を変えた取り出し運転（全力取り出し・規制あり・200秒） ---")
for f_pct in (0.12, 0.20, 0.30):
    r = run_unit(L0, M0, 1.555/12.0, 2.0, duration=200.0, friction_pct=f_pct)
    mech_tot = r['extracted_J_unit']*12
    elec_tot = mech_tot*0.4136
    drawn_tot = (1-r['buffer_final_pct']/100.0)*2*E_TOT
    print(f"[摩擦 {f_pct:.2f}%/周期] 取り出し機械 合計 {mech_tot:.1f} J / 発電換算 {elec_tot:.1f} J / "
          f"バッファ残 {r['buffer_final_pct']:.1f}%")
    print(f"    収支（全体）：源＝振り子蓄積 {E_TOT:.1f} J＋バッファ引き出し {drawn_tot:.1f} J / "
          f"行き先＝取り出し {mech_tot:.1f} J＋摩擦 {r['friction_J_unit']*12:.1f} J＋残存 {r['E_final_J_unit']*12:.1f} J。"
          f"全力取り出し（5%/周期）は規制の補正上限（1%/周期）を超えるため、振れ幅は30度に保たれず、"
          f"取り出しは蓄積とバッファを使い切るバースト運転になる。")
print("--- 発熱と冷却の釣り合い（解析計算） ---")
P_in = 1.555; P_elec = 0.643
loss = P_in - P_elec
worm_loss = P_in*(1-0.623)
print(f"全力取り出し時の損失 全体 {loss:.3f} W（うちウォーム段 {worm_loss:.3f} W）。")
print(f"全体の熱容量の目安：質量210kg×約0.5kJ/(kg・K)≒105 kJ/K → 全体温度の上昇 約{loss/105000*3600:.3f} K/時。")
print(f"ウォーム箱（油＋金属 約2kg・熱容量 約3 kJ/K）の局所上昇（放熱なし）約{worm_loss/3000*3600:.2f} K/時。")
surf = 2*(1.2*0.8 + 1.2*0.6 + 0.8*0.6)
hA = 5.0*surf
print(f"カバー表面積 約{surf:.1f} m2、自然対流 hA≒{hA:.0f} W/K → 定常の温度差 約{loss/hA:.3f} K。冷却は律速にならない。")
print("--- カバーの質量 ---")
for name, add in (("鋼板カバー +6.0kg", 6.0), ("アルミカバー +2.5kg", 2.5), ("カバーなし +0kg", 0.0)):
    print(f"[{name}] 全体質量 {210.0+add:.1f} kg / 蓄積・バッファ・出力は不変。")
print()

# ---------- 項目5：試運転（過渡） ----------
print("=== 項目5：試運転（始動の過渡） ===")
r = run_unit(L0, M0, 0.0, 2.0, duration=300.0, amp0_deg=5.0)
conv = None
for tt, aa in r['amp_series']:
    if aa >= 29.5:
        conv = tt; break
print(f"[小さな押し出し（振れ幅5度）から規制で立て直し] 29.5度へ到達："
      f"{('約%.0f秒（%.0f周期）' % (conv, conv/T0)) if conv else '300秒以内に到達せず'} / "
      f"最終の振れ幅範囲 {r['amp_min']:.2f}〜{r['amp_max']:.2f}度 / バッファ残 {r['buffer_final_pct']:.1f}%")
r2 = run_unit(L0, M0, 0.0, 2.0, duration=300.0, ref_offset=0.5/w0)
print(f"[位相が0.5radずれた状態から開始] 位相誤差 RMS {r2['phase_rms']:.3f} rad / 最大 {r2['phase_max']:.3f} rad / "
      f"振れ幅 {r2['amp_min']:.2f}〜{r2['amp_max']:.2f}度 / バッファ残 {r2['buffer_final_pct']:.1f}%")
r3 = run_unit(L0, M0, 1.555/12.0, 2.0, duration=120.0)
s3 = r3['amp_series']
early = [a for t_, a in s3 if t_ <= 30.0]
print(f"[定常から全力取り出しを開始] 最初の30秒の振れ幅 {min(early):.2f}〜{max(early):.2f}度 / "
      f"120秒での取り出し機械 合計 {r3['extracted_J_unit']*12:.1f} J")
print()

# ---------- 項目6：走行試験 ----------
print("=== 項目6：走行試験（規制のみ・取り出しなし、判定＝振れ幅28.5度以上・位相最大0.5rad以下） ===")
show("停車時（検証・600秒）", run_unit(L0, M0, 0.0, 2.0, duration=600.0))
show("加速0.1g＋垂直0.05g・10Hz・外乱3倍（300秒）", run_unit(L0, M0, 0.0, 2.0, duration=300.0, inplane_g=0.1, vert_amp=0.05, vert_freq=10.0, disturb=3.0))
show("加速0.3g＋垂直0.05g・10Hz・外乱3倍（300秒）", run_unit(L0, M0, 0.0, 2.0, duration=300.0, inplane_g=0.3, vert_amp=0.05, vert_freq=10.0, disturb=3.0))
show("加速0.5g＋垂直0.05g・10Hz・外乱3倍（300秒）", run_unit(L0, M0, 0.0, 2.0, duration=300.0, inplane_g=0.5, vert_amp=0.05, vert_freq=10.0, disturb=3.0))
show("垂直2Hz・0.02g・外乱3倍（300秒）", run_unit(L0, M0, 0.0, 2.0, duration=300.0, vert_amp=0.02, vert_freq=2.0, disturb=3.0))
show("垂直2Hz・0.05g・外乱3倍（300秒）", run_unit(L0, M0, 0.0, 2.0, duration=300.0, vert_amp=0.05, vert_freq=2.0, disturb=3.0))
show("垂直2Hz・0.05g＋防振マウント（伝達率0.25）（300秒）", run_unit(L0, M0, 0.0, 2.0, duration=300.0, vert_amp=0.05, vert_freq=2.0, disturb=3.0, mount_trans=0.25))
show("垂直2Hz・0.1g＋防振マウント（伝達率0.25）（300秒）", run_unit(L0, M0, 0.0, 2.0, duration=300.0, vert_amp=0.10, vert_freq=2.0, disturb=3.0, mount_trans=0.25))
r = run_unit(L0, M0, 0.1/12.0, 2.0, duration=300.0, inplane_g=0.1, vert_amp=0.05, vert_freq=10.0, disturb=3.0)
show("加速0.1g＋取り出し合計0.1W（300秒）", r)
print()

# ---------- 項目7：高速度実験 ----------
print("=== 項目7：高速度実験（入力軸の回転数を s 倍。入力仕事率1.555W固定＝振り子側が上限） ===")
print("    係数の前提（仮定）：ウォーム効率は滑り速度で s=3 に山0.66、以後 -0.02/s。")
print("    トルクコンバーター効率 -0.008/(s-1)、トルク比も1.13から低下。ベルト -0.001/s。ダイナモ -0.004/(s-1)。")
def effs7(s):
    ew = 0.623 + 0.037*min(max(s-1, 0), 2)/2 - 0.02*max(0, s-3)
    eb = 0.941 - 0.001*s
    et = 0.847 - 0.008*max(0, s-1)
    ed = 0.85 - 0.004*max(0, s-1)
    return ew, eb, et, ed
for s in (1, 2, 3, 5, 8, 10, 15, 20):
    ew, eb, et, ed = effs7(s)
    tot = ew*eb*et*0.98*ed
    print(f"[s={s:2d}（入口 {65.7*s:,.0f} rpm）] ウォーム {ew:.3f} / ベルト {eb:.3f} / トルコン {et:.3f} / ダイナモ {ed:.3f} "
          f"→ 総合 {tot:.3f} / 発電 {1.555*tot:.3f} W / ウォーム損失 {1.555*(1-ew):.3f} W")
print()

# ---------- 項目8：耐久試験（周期マップによる長期計算） ----------
print("=== 項目8：耐久試験（摩耗で摩擦係数が時間変化。周期マップ） ===")
print("    前提：バッファの減り/周期＝（摩擦係数＋0.0004）×E_t（停車時の実績 750秒に合わせて較正）。")
print("    摩耗：油＋カバーあり＝摩擦が100時間ごとに+10%、なし＝+30%。初期摩擦は給油時0.12%/周期。")
def endurance_s(f_frac):
    cyc = 2.0/(f_frac + 0.0004)
    return cyc*T0
for name, rate in (("油＋カバーあり", 0.10), ("カバーなし（粉塵）", 0.30)):
    f0 = 0.0012
    print(f"--- {name}（摩耗率 100時間で+{rate*100:.0f}%） ---")
    for h in (0, 100, 500, 1000, 2000):
        f = f0*(1 + rate*h/100.0)
        print(f"  {h:5d}時間：摩擦 {f*100:.3f}%/周期 / 規制のみ持続（1回の充電）約{endurance_s(f):.0f}秒 / "
              f"全力取り出しの総機械量の上限 約{E_TOT*0.05/(0.05+f):.1f} J")
    # 持続が初期の80%を切る時間
    target = (f0 + 0.0004)/0.8 - 0.0004
    h80 = (target/f0 - 1)*100.0/rate
    h_oil = (0.0030/f0 - 1)*100.0/rate
    print(f"  持続が初期の80%を切る：約{h80:.0f}時間 / 摩擦が0.30%/周期（設計値の1.5倍）に達する：約{h_oil:.0f}時間（給油・清掃の目安）")
print(f"    2000時間の総周期数：約{2000*3600/T0:,.0f}周期。発熱は項目4の通り小さく、熱による劣化は摩耗より小さい前提。")
print()
print("=== 全項目 終了 ===")
