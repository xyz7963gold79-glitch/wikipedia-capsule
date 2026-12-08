# 振り子エンジン・開発記録 第5段（回生と効率）の計算
# 土台：完成設計（振り子1つの損失率 0.000198 W／規制の総消費 0.00579 W／列効率 0.851／
#       ウォーム効率 0.459・トルク増幅 18.3倍／はずみ車蓄積 95.1 J・使える分 71 J／
#       発電 0.2 W・総量 約307 J／重り20 kg・落下2.5 m で使える分 417 J）
# 実行した計算：(1) 振り子の損失の内訳（軸受の粘性／空気抵抗）
#               (2) 列効率の内訳の推定分解
#               (3) 回生の収支（経路ごとの効率と、負荷パターン別の助かる量）
#               (4) 効率改良案の効果（ウォーム2条化／トルクコンバーター段数／
#                   はずみ車の風損・軸受／ダイナモ効率）と統合後の性能
import numpy as np

g = 9.8
print("=" * 70)
print("1. 振り子の損失の内訳（振り子1つ、設計振幅5度）")
print("=" * 70)
m, L = 1.0, 1.0                      # おもり 1.0 kg、長さ 1.0 m
th0 = np.radians(5.0)                # 設計振幅 5度
Om = np.sqrt(g / L)                  # 角周波数
T = 2 * np.pi / Om
w_max = th0 * Om                     # 最大角速度
v_max = w_max * L                    # おもりの最大速度
E = m * g * L * (1 - np.cos(th0))    # 振り子のエネルギー
print(f"周期 {T:.3f} s／最大角速度 {w_max:.4f} rad/s／おもり最大速度 {v_max:.4f} m/s")
print(f"振り子のエネルギー {E:.4f} J")

# 空気抵抗：おもり（φ90 円盤、正面面積 A、抗力係数 Cd=1.1）の2次抵抗を第一原理で計算
rho, Cd = 1.2, 1.1
A = np.pi * 0.045**2
kq = 0.5 * rho * Cd * A              # 力 = kq * v^2
mean_v3 = v_max**3 * 4 / (3 * np.pi)  # <|v|^3>（正弦波近似）
P_air = kq * mean_v3
print(f"空気抵抗による損失（第一原理の計算）: {P_air*1000:.4f} mW")

# 軸受の粘性：完成設計の損失率 0.000198 W に合うよう粘性係数を定め、内訳を出す（推定）
P_total = 0.000198
P_brg = P_total - P_air
mean_w2 = w_max**2 / 2               # <ω^2>
c_v = P_brg / mean_w2
print(f"軸受の粘性による損失（残りとして定めた推定）: {P_brg*1000:.4f} mW（粘性係数 {c_v:.5f} N・m・s/rad）")
print(f"内訳：軸受 {P_brg/P_total*100:.1f}%／空気抵抗 {P_air/P_total*100:.1f}%")
print(f"半周期ごとの損失 {P_total*T/2:.6f} J（エネルギーの {P_total*T/2/E*100:.2f}%、完成設計の補給量 0.53% と一致）")
print(f"振り子4つの合計損失 {4*P_total:.6f} W")

print()
print("=" * 70)
print("2. 規制の総消費と列効率の内訳（推定分解）")
print("=" * 70)
P_reg = 0.00579                      # 完成設計：規制だけの総消費
P_fly = P_reg - 4 * P_total          # はずみ車の軸受・風損の見込み分（差し引き）
print(f"規制の総消費 {P_reg} W の内訳：振り子4つ {4*P_total:.6f} W（{4*P_total/P_reg*100:.1f}%）"
      f"／はずみ車の軸受・風損の見込み {P_fly:.5f} W（{P_fly/P_reg*100:.1f}%）")
eta_col = 0.851
eta_red = 0.97**3                    # 減速列3段（1段 0.97 と置く）
eta_esc = eta_col / eta_red
print(f"列効率 {eta_col} の推定分解：減速列3段 {eta_red:.3f}（1段0.97の仮定）× 脱進機 {eta_esc:.3f}")
print("（この分解は仮定に基づく推定であり、実測ではありません）")

print()
print("=" * 70)
print("3. 回生の収支")
print("=" * 70)
eta_gear, eta_dyn, eta_cap = 0.94, 0.80, 0.90   # 平歯車2段／ダイナモ／スーパーキャパシタ往復
E_use = 417.0                                    # 重り20 kg・2.5 m で使える分
# 経路ごとの往復効率
print(f"経路R2 はずみ車への蓄積→ダイナモで取り出し：{eta_gear}（充電）× {eta_gear*eta_dyn:.3f}（放電）"
      f"＝ 往復 {eta_gear*eta_gear*eta_dyn:.3f}")
print(f"経路R3 ダイナモ出力→スーパーキャパシタ→負荷：往復 {eta_cap}（蓄積 30.2 J が上限）")
# R4 はずみ車の制動回生
E_fly_usable = 71.0
E_brake = E_fly_usable * eta_gear * eta_dyn
print(f"経路R4 はずみ車の制動回生：使える蓄積 {E_fly_usable} J × {eta_gear} × {eta_dyn} ＝ {E_brake:.1f} J を電気に変換可能"
      f"（ただし蓄えられるのはスーパーキャパシタ容量 30.2 J まで。摩擦制動なら 0 J）")
# 負荷パターンA：連続負荷 0.2 W
print()
print("負荷パターンA（連続負荷 0.2 W）：回生の上乗せは平滑化によるダイナモ効率の安定分のみ。")
P_in_cont = 0.2 / (eta_gear * eta_dyn) + P_reg
t_cont = E_use / P_in_cont
print(f"  完成設計の条件：必要入力 {P_in_cont:.3f} W／運転 {t_cont/60:.1f} 分／発電総量 {0.2*t_cont:.0f} J")
print("  バッファ無しで脈動負荷を直接受けると平均効率が下がる分（数%程度）が、回生で戻せる上限の見込み。")
# 負荷パターンB：間欠負荷（0.2 W を10分に1分、1時間）
print()
print("負荷パターンB（間欠負荷：0.2 W を10分に1分だけ使用、1時間のサービス）")
E_load = 0.2 * 360                               # 実際に要る電気エネルギー
E_no_regen = P_in_cont * 3600                    # 回生なし＝連続運転して余剰を捨てる
E_regen = E_load / (eta_gear * eta_dyn * eta_cap) + P_reg * 3600
print(f"  実際に要る電気：{E_load:.0f} J")
print(f"  回生なし（連続運転）：必要入力 {E_no_regen:.0f} J → 重り1回分 {E_use:.0f} J では {E_use/P_in_cont/60:.0f} 分しか持たず、1時間のサービス不可")
print(f"  回生あり（蓄積から供給）：必要入力 {E_regen:.0f} J（生成経路 {E_load/(eta_gear*eta_dyn*eta_cap):.0f} J ＋ 待機中の規制消費 {P_reg*3600:.0f} J）")
print(f"  → 重り1回分で約 {E_use/E_regen:.1f} 時間このパターンをまかなえる。入力の節約割合は約 {(1-E_regen/E_no_regen)*100:.0f}%")
print("  （ただしこれは「余剰を捨てる運転」との比較です。回生は入力をゼロにはしません）")

print()
print("=" * 70)
print("4. 効率改良案の効果")
print("=" * 70)
# ウォーム：1条（現行）→ 2条・ホイール80歯（ギア比40:1 を維持）
def worm_eta(starts, phi_deg=5.0):
    lead = np.arctan(starts * 1.5 / 20.0)        # モジュール1.5、ウォームピッチ円直径20 mm
    return np.degrees(lead), np.tan(lead) / np.tan(lead + np.radians(phi_deg))
gam1, eta_w1 = worm_eta(1)
gam2, eta_w2 = worm_eta(2)
print(f"ウォーム現行（1条・40歯）：リード角 {gam1:.2f}度／効率 {eta_w1:.3f}／トルク増幅 {40*eta_w1:.1f}倍")
print(f"ウォーム改良（2条・80歯、ギア比40:1維持、ホイールは φ120 に大型化）：リード角 {gam2:.2f}度／効率 {eta_w2:.3f}／トルク増幅 {40*eta_w2:.1f}倍")
print(f"  セルフロックは外れる（リード角 {gam2:.2f}度 ＞ 摩擦角 5度）が、第3段で逆転防止はラチェットが主担当のため実害なし")
# トルクコンバーター段数
eta_tc = 0.85
for n in (4, 1, 0):
    print(f"はずみ車71 J の取り出し（現行ウォーム×トルクコンバーター{n}基）: {E_fly_usable*eta_w1*eta_tc**n:.1f} J")
for n in (4, 1, 0):
    print(f"はずみ車71 J の取り出し（改良ウォーム×トルクコンバーター{n}基）: {E_fly_usable*eta_w2*eta_tc**n:.1f} J")
# はずみ車の風損・軸受の低減（見込み）
print()
P_fly_new = 0.0020
P_reg_new = 4 * P_total + P_fly_new
print(f"はずみ車の軸受・風損 {P_fly:.5f} W → {P_fly_new} W（密着カバーと軸受の見直しの見込み値）にできれば、")
print(f"  規制の総消費は {P_reg_new:.5f} W となり、規制のみ運転は {E_use/P_reg_new/3600:.1f} 時間（現行 {E_use/P_reg/3600:.1f} 時間）")
# ダイナモ効率と統合シナリオ
eta_dyn_new = 0.85
P_in_new = 0.2 / (eta_gear * eta_dyn_new) + P_reg_new
t_new = E_use / P_in_new
print(f"ダイナモ効率 {eta_dyn} → {eta_dyn_new}（高効率小型モーターの選定、見込み）と規制消費の低減を合わせると、")
print(f"  発電0.2 W併用：必要入力 {P_in_new:.3f} W／運転 {t_new/60:.1f} 分／発電総量 {0.2*t_new:.0f} J（現行 約307 J）")
print()
print("損失の一覧（大きい順の整理）")
print(f"  動力の伝達経路：ウォーム {eta_w1:.3f}（最大の単段損失）／トルクコンバーター4基 {eta_tc**4:.3f}"
      f"／ダイナモ {eta_dyn}／平歯車2段 {eta_gear}")
print(f"  連続消費：はずみ車の軸受・風損 {P_fly:.5f} W（規制消費の {P_fly/P_reg*100:.0f}%）"
      f"／振り子4つ {4*P_total:.6f} W／列効率の不足分（重り490 J のうち {(1-eta_col)*490:.0f} J）")
