# -*- coding: utf-8 -*-
"""
振り子エンジン（回生型システムドライブ）第6段 統合シミュレーション
最新の設計条件を全て反映した再計算：
 - 多連装モジュール（第4段：1/2/4/8連装、接口損失 0.0008 W/モジュール込み）
 - ベルトドライブ（第5段：タイミングベルト2段 効率0.941、同期段はギアのまま）
 - 改良ウォーム（第5段：2条・ホイール80歯、効率0.623、トルク増幅24.9倍、逆転防止はラチェット）
 - トルクコンバーター1基化（0.85、着脱式）
 - ダイナモ高効率化（第5段改良4：0.80 -> 0.85）
 - はずみ車の軸受・風損低減（第5段改良3：0.005 -> 0.002 W、密着カバー想定の見込み値）
 - 回生経路 R1〜R5（第5段）の収支
 - ダイナモ加速（ギア比は回転数と電圧だけを決める：確認済みの結果を前提として使う）
土台の値：完成設計（振り子損失 0.000198 W/個、列効率 0.851、使える分 104.2 J/モジュール）
実物の製作・実機確認は未実施。数値は全て計算上の値。
"""
import math

g = 9.8

# ---- 基本パラメータ ----
P_PEND = 0.000198      # 振り子1つの損失率 [W]（完成設計）
P_IFACE = 0.0008       # 接口損失 [W/モジュール]（第4段の見込み値）
P_FLY_OLD = 0.005      # はずみ車の軸受・風損（完成設計・第4段の固定損失）
P_FLY_NEW = 0.002      # 同・改良後（第5段改良3の見込み値）
ETA_COLUMN = 0.851     # 入力列効率（重り->クランク、完成設計）
E_PER_MOD = 104.2      # 使える分 [J/モジュール]（5kg x 2.5m x 9.8 x 0.851 = 104.2）
ETA_BELT = 0.941       # タイミングベルト2段（第5段）
ETA_GEAR_ACCEL = 0.94  # 従来の平歯車2段（比較用）
ETA_DYN_OLD = 0.80
ETA_DYN_NEW = 0.85
ETA_WORM_OLD = 0.459
ETA_WORM_NEW = 0.623
TORQUE_AMP_OLD = 18.3
TORQUE_AMP_NEW = 24.9
ETA_TC1 = 0.85
ETA_TC4 = 0.85 ** 4
E_FLY_USABLE = 71.0    # はずみ車の使える蓄積 [J]（完成設計）
E_FLY_TOTAL = 95.1     # はずみ車の蓄積（全量）[J]
E_CAP = 30.2           # スーパーキャパシタ容量 [J]
P_GEN = 0.2            # 発電設定 [W]

print("=" * 78)
print("第6段 統合シミュレーション（全改良条件の反映）")
print("=" * 78)

# ---- 1) 基準（完成設計・第4段条件）の再現 ----
print("\n--- 1) 基準値の再現（照合） ---")
reg_base_4 = 4 * P_PEND + P_FLY_OLD
req_base = P_GEN / (ETA_GEAR_ACCEL * ETA_DYN_OLD) + reg_base_4
t_base = 417.0 / req_base
print(f"完成設計・4連装: 規制消費 {reg_base_4:.5f} W / 規制のみ {417.0/reg_base_4/3600:.1f} 時間")
print(f"  発電0.2W併用: 必要入力 {req_base:.4f} W / 運転 {t_base:.0f} s ({t_base/60:.1f} 分) / 発電総量 {P_GEN*t_base:.0f} J")
reg_s4_4 = 4 * P_PEND + 4 * P_IFACE + P_FLY_OLD
req_s4 = P_GEN / (ETA_GEAR_ACCEL * ETA_DYN_OLD) + reg_s4_4
t_s4 = 4 * E_PER_MOD / req_s4
print(f"第4段条件・4連装（接口損失込み）: 規制消費 {reg_s4_4:.5f} W / 規制のみ {4*E_PER_MOD/reg_s4_4/3600:.1f} 時間")
print(f"  発電0.2W併用: 運転 {t_s4:.0f} s ({t_s4/60:.1f} 分) / 発電総量 {P_GEN*t_s4:.0f} J")

# ---- 2) 第6段 統合条件（連装ごと） ----
print("\n--- 2) 第6段 統合条件（ベルト0.941 / ダイナモ0.85 / はずみ車損失0.002 W / 接口込み） ---")
print(" N | 規制消費[W] | 規制のみ[h] | 発電併用の運転[min] | 発電総量[J] | 接口の割合[%]")
res = {}
for N in (1, 2, 4, 8):
    reg = N * P_PEND + N * P_IFACE + P_FLY_NEW
    E = N * E_PER_MOD
    t_reg = E / reg / 3600
    req = P_GEN / (ETA_BELT * ETA_DYN_NEW) + reg
    t_gen = E / req
    res[N] = dict(reg=reg, E=E, t_reg=t_reg, t_gen=t_gen, egen=P_GEN * t_gen)
    print(f" {N} | {reg:.5f} | {t_reg:.1f} | {t_gen/60:.1f} | {P_GEN*t_gen:.0f} | {100*N*P_IFACE/reg:.0f}")

# ---- 3) 取り出し経路（ウォーム＋トルクコンバーター） ----
print("\n--- 3) はずみ車71 J の取り出し（出力軸側） ---")
for name, eta in (("従来: ウォーム0.459 x TC4基0.522", ETA_WORM_OLD * ETA_TC4),
                  ("従来: ウォーム0.459 x TC1基0.85", ETA_WORM_OLD * ETA_TC1),
                  ("統合: 改良ウォーム0.623 x TC1基0.85", ETA_WORM_NEW * ETA_TC1),
                  ("統合: 改良ウォーム0.623 x TC0基", ETA_WORM_NEW)):
    print(f"  {name}: {E_FLY_USABLE * eta:.1f} J")
print(f"  ウォームのトルク増幅: {TORQUE_AMP_OLD} 倍 -> {TORQUE_AMP_NEW} 倍（2条・80歯、逆転防止はラチェット）")

# ---- 4) 回生経路 R1〜R5 の統合収支 ----
print("\n--- 4) 回生経路（統合条件での往復効率） ---")
r2 = ETA_BELT * (ETA_BELT * ETA_DYN_NEW)
print(f"  R2 余剰->はずみ車 往復効率: {r2:.3f}（従来 0.707）")
print(f"  R3 発電->スーパーキャパシタ 往復 約0.90（上限 {E_CAP} J）")
r4 = E_FLY_USABLE * ETA_BELT * ETA_DYN_NEW
print(f"  R4 はずみ車の制動回生: 最大 {r4:.0f} J を電気に変換可能（蓄えられるのは容量 {E_CAP} J まで）")
print(f"  R1 振り子の往復: 損失は半周期ごとに 0.53%（変更なし） / R5 逆流防止: ラチェット＋ウォーム（保持）")

# 間欠負荷パターンB（0.2 W を10分に1分、1時間のサービス）
need_elec = 72.0
eta_path = ETA_BELT * ETA_DYN_NEW
reg4 = res[4]['reg']
mech = need_elec / eta_path
standby = reg4 * 3600
total_in = mech + standby
print(f"\n  パターンB（間欠負荷・4連装）: 必要電気 {need_elec:.0f} J/h")
print(f"    生成経路の機械仕事 {mech:.0f} J + 待機の規制消費 {standby:.0f} J = 必要入力 約{total_in:.0f} J")
print(f"    重り1回分（{res[4]['E']:.0f} J）で約 {res[4]['E']/total_in:.1f} 時間まかなえる（第5段の計算では約3.3時間）")
waste = (P_GEN / (ETA_GEAR_ACCEL * ETA_DYN_OLD) + reg_base_4) * 3600 / ETA_COLUMN * ETA_COLUMN  # 捨てる運転の入力(使える分換算)
waste_in = (P_GEN / (ETA_GEAR_ACCEL * ETA_DYN_OLD) + reg_base_4) * 3600
print(f"    余剰を捨てる運転（連続生成）では1時間に約 {waste_in:.0f} J の入力が要る -> 節約割合 約{100*(1-total_in/waste_in):.0f} %")

# ---- 5) 第6段の改良点：接口損失の低減 ----
print("\n--- 5) 第6段の改良点（数字の裏付け） ---")
print(f"  統合条件の規制消費（4連装 {reg4:.5f} W）の内訳: 振り子 {4*P_PEND:.5f} / 接口 {4*P_IFACE:.5f} / はずみ車 {P_FLY_NEW:.5f}")
print(f"  -> 接口損失が最大の項目（{100*4*P_IFACE/reg4:.0f} %）。第5段で はずみ車側を 0.005->0.002 W に下げた後は、接口が次の壁。")
for target in (0.0005, 0.0003):
    reg_t = 4 * P_PEND + 4 * target + P_FLY_NEW
    req_t = P_GEN / (ETA_BELT * ETA_DYN_NEW) + reg_t
    print(f"  接口を {target} W/モジュールへ低減した場合: 規制消費 {reg_t:.5f} W / 規制のみ {res[4]['E']/reg_t/3600:.1f} 時間 / 発電総量 {P_GEN*res[4]['E']/req_t:.0f} J")

# ---- 6) ダイナモ加速（確認済みの前提） ----
print("\n--- 6) ダイナモ加速（前提の確認） ---")
print("  ギア比（ベルト比）で変わるのは回転数と電圧だけ。電力・反力・運転時間は比によらない（ダイナモ加速シミュレーションで確認済み）。")
print("  統合条件でも発電は重りの列から供給し、振り子列へ直接かけない構成を維持する。")
print("\n結論の要点: 統合しても発電は 0.2 W 級・総量 数百 J 級のまま（桁は変わらない）。")
print("延びるのは規制のみの運転時間と、間欠負荷での持ち時間である。")
