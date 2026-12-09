# -*- coding: utf-8 -*-
"""
プラズマ核融合炉リアクター（岡崎幸雄論文集成・完全プラズマ核融合炉 Angel-8 統一テーゼ v2）
の登録内容に基づく検証シミュレーションと改良設計の再計算。
- Part A: 原文の算術の再現確認
- Part B: 物理的な線引き（放射圧と気体圧の区別、受動増幅の可否、回生ループの自己整合性）
- Part C: 原文の構成（REBCO 20T・重ね合わせ40T・1m3・1e8K・D-T）を
          通常の磁場閉じ込め核融合として計算した場合の到達点
- Part D: 改良設計（動力付き多重コイル・大型化・トリチウム増殖ブランケット）と再計算
"""
import math

mu0 = 4 * math.pi * 1e-7
kB = 1.380649e-23
a_rad = 7.5657e-16          # 放射定数 J/m3/K4
E_FUS = 17.6e6 * 1.602176634e-19   # D-T 反応エネルギー J
ALPHA_FRAC = 3.5 / 17.6
KEV = 11604.5                # 1 eV = 11604.5 K

# Bosch-Hale 近似の代表値表 (T[keV], <sigma v>[m3/s])
SV_TABLE = [(0.5, 6.8e-29), (1, 5.5e-27), (2, 2.1e-25), (5, 1.3e-23),
            (10, 1.1e-22), (20, 4.2e-22), (50, 8.7e-22), (100, 8.5e-22)]

def sigmav(TkeV):
    """log-log 補間で <sigma v> を返す"""
    if TkeV <= SV_TABLE[0][0]:
        return SV_TABLE[0][1]
    for (t1, s1), (t2, s2) in zip(SV_TABLE, SV_TABLE[1:]):
        if t1 <= TkeV <= t2:
            f = (math.log(TkeV) - math.log(t1)) / (math.log(t2) - math.log(t1))
            return math.exp(math.log(s1) + f * (math.log(s2) - math.log(s1)))
    return SV_TABLE[-1][1]

def u_mag(B):
    return B * B / (2 * mu0)

def p_brem(n, TkeV):
    """制動放射損失 W/m3 (Zeff=1)"""
    return 5.34e-37 * n * n * math.sqrt(TkeV)

print("=" * 70)
print("Part A: 原文の算術の再現確認")
print("=" * 70)
print(f"u(20T+20T=40T) = {u_mag(40):.3e} J/m3   (原文 6.366e8)")
for T, rho_doc, p_doc, B_doc in [(1e8, 7.564e16, 2.521e16, 2.517e5),
                                 (3.5e10, 1.135e27, 3.784e26, 3.084e10)]:
    rho = a_rad * T**4
    p = rho / 3.0
    B = math.sqrt(2 * mu0 * p)
    print(f"T={T:.2e} K: aT^4 = {rho:.3e} (原文 {rho_doc:.3e}), "
          f"p=aT^4/3 = {p:.3e} (原文 {p_doc:.3e}), "
          f"B=sqrt(2 mu0 p) = {B:.3e} T (原文 {B_doc:.3e})")
print(f"68^100 = {68.0**100:.3e}  (原文 1.782e183)")
E_tot = 1.135e27
E_regen = E_tot * 0.01 * 0.80
print(f"回生量 = 1.135e27 x 1% x 80% = {E_regen:.3e} J (原文 9.081e24)")
print(f"比率 = {E_regen:.3e} / 6.37e-157 = {E_regen/6.37e-157:.3e} (原文 1.426e181)")
print(f"Isp検算: ve = 199680 x 9.80665 = {199680*9.80665:.3e} m/s (原文 1.959e6)")

print()
print("=" * 70)
print("Part B: 物理的な線引き")
print("=" * 70)
T = 1e8
p_rad = a_rad * T**4 / 3
n_needed = p_rad / (2 * kB * T)
print(f"原文の圧力 {p_rad:.3e} Pa は黒体放射圧 aT^4/3 そのもの。")
print(f"この圧力を気体圧として出すのに要る密度 n = p/(2kT) = {n_needed:.2e} /m3")
print(f"  (固体密度の原子数密度 ~1e29 /m3 の約 {n_needed/1e29:.0f} 倍 = 慣性閉じ込めを超える領域)")
n_typ = 1e20
print(f"通常の磁場閉じ込め (n=1e20 /m3, T=1e8 K) の気体圧 = {2*n_typ*kB*T:.3e} Pa")
print(f"  -> 放射圧の主張値より {p_rad/(2*n_typ*kB*T):.1e} 倍小さい (希薄プラズマは光学的に薄く放射圧を出さない)")
print(f"40T から必要磁場 2.517e5 T までの隔たり: 磁場で {2.517e5/40:.2e} 倍, 圧力で {(2.517e5/40)**2:.2e} 倍")
print("実在の定常磁場の記録: 全超伝導 32 T, ハイブリッド 45.5 T (いずれも電源供給あり)")
# カシミール比較
hbar, c = 1.054571817e-34, 2.99792458e8
for gap in (1e-9, 1e-10):
    u_cas = math.pi**2 * hbar * c / (720 * gap**3)
    print(f"カシミールエネルギー密度 (間隔 {gap:.0e} m) = {u_cas:.2e} J/m3"
          f"  -> 主張値 1.135e27 J/m3 より {1.135e27/u_cas:.0e} 倍小さい")
kT_zp = kB * 3.5e10 / 1.602176634e-19 / 1e6
print(f"ゼロ点側 3.5e10 K の kT = {kT_zp:.2f} MeV (電子対生成の閾値 1.022 MeV を超過 = 物質は対生成・光核分解の領域)")
print(f"1.135e27 J の換算: TNT {1.135e27/4.184e9:.2e} トン, "
      f"世界の年間一次エネルギー (~6.2e20 J) の {1.135e27/6.2e20:.2e} 年分")
print()
print("回生ループの自己整合性 (増幅なしで原文の抽出・回生率だけを回した場合):")
E = E_tot
for cyc in range(0, 16):
    print(f"  サイクル {cyc:2d}: 炉内エネルギー {E:.3e} J")
    E *= 0.01 * 0.80
print(f"  -> 毎サイクル残るのは 0.8% のみ。定常維持には毎回 E_total の "
      f"{(1-0.008)*100:.1f}% を外部から補う必要がある。")
print(f"  点火入力 6.37e-157 J はプランクエネルギー {1.956e9:.2e} J の {6.37e-157/1.956e9:.0e} 倍"
      " = 68^100 で割った算術上の帰結で、物理的な点火エネルギーではない。")

print()
print("=" * 70)
print("Part C: 原文の構成を通常の磁場閉じ込め D-T 炉として計算")
print("  B=40T (20Tコイル2組の同方向重ね合わせ), V=1 m3, T=1e8 K")
print("=" * 70)
B, V = 40.0, 1.0
TK = 1e8
TkeV = TK / KEV / 1000
r = (3 * V / (4 * math.pi)) ** (1 / 3)
A_wall = 4 * math.pi * r * r
WALL_LIMIT = 2e6  # 中性子壁負荷の上限 W/m2 (材料の目安)
P_fus = WALL_LIMIT * A_wall / 0.8
sv = sigmav(TkeV)
n_half = math.sqrt(P_fus / (sv * E_FUS * V))
n = 2 * n_half
p = 2 * n * kB * TK
beta = p / u_mag(B)
W = 3 * n * kB * TK * V
Pb = p_brem(n, TkeV) * V
Pa = P_fus * ALPHA_FRAC
tau_ign = W / (Pa - Pb)
print(f"T = {TkeV:.2f} keV, <sigma v> = {sv:.2e} m3/s")
print(f"壁面積 {A_wall:.2f} m2, 壁負荷上限 {WALL_LIMIT/1e6:.0f} MW/m2 -> 核融合出力上限 {P_fus/1e6:.1f} MW")
print(f"必要密度 n = {n:.2e} /m3, 圧力 p = {p:.3e} Pa, ベータ = {beta*100:.2f} %")
print(f"蓄積エネルギー W = {W/1e6:.2f} MJ, アルファ加熱 {Pa/1e6:.2f} MW, 制動放射 {Pb/1e6:.2f} MW")
print(f"点火に要る閉じ込め時間 tau_E >= {tau_ign:.2f} s")
for tau in (0.05, 0.1, 0.2, 0.5, 1.0):
    loss = W / tau + Pb
    Pext = max(loss - Pa, 0.0)
    Q = P_fus / Pext if Pext > 0 else float("inf")
    print(f"  tau_E = {tau:.2f} s: 損失 {loss/1e6:6.2f} MW, 外部加熱 {Pext/1e6:6.2f} MW, Q = {Q:.2f}")

print()
print("=" * 70)
print("Part D: 改良設計と再計算")
print("  変更: (1) 受動68倍増幅を廃し、電源供給の入れ子REBCOコイル")
print("        (軸上20T・コイルピーク40T = 原文の同方向重ね合わせを正規の使い方で)")
print("        (2) 大型化: トーラス R=1.5 m, a=0.55 m")
print("        (3) T=1.5e8 K, (4) 壁負荷で密度を決める")
print("        (5) 回生ループの代わりに Li ブランケットのトリチウム増殖 (TBR>1)")
print("            + ブランケット熱回収 (熱効率40%) でエネルギー収支を閉じる")
print("        (6) 2.45GHz マグネトロンは 20T では電子サイクロトロン共鳴")
print("            (560 GHz) に合わないため、加熱は中性粒子入射 + イオンサイクロトロン加熱へ")
print("=" * 70)
R, a = 1.5, 0.55
V2 = 2 * math.pi**2 * R * a * a
A2 = 4 * math.pi**2 * R * a
B2 = 20.0
TK2 = 1.5e8
TkeV2 = TK2 / KEV / 1000
P_fus2 = WALL_LIMIT * A2 / 0.8
sv2 = sigmav(TkeV2)
n2 = 2 * math.sqrt(P_fus2 / (sv2 * E_FUS * V2))
p2 = 2 * n2 * kB * TK2
beta2 = p2 / u_mag(B2)
W2 = 3 * n2 * kB * TK2 * V2
Pb2 = p_brem(n2, TkeV2) * V2
Pa2 = P_fus2 * ALPHA_FRAC
tau_ign2 = W2 / (Pa2 - Pb2)
print(f"プラズマ体積 {V2:.1f} m3, 壁面積 {A2:.1f} m2, T = {TkeV2:.1f} keV, <sigma v> = {sv2:.2e}")
print(f"核融合出力 (壁負荷上限) {P_fus2/1e6:.0f} MW, 密度 n = {n2:.2e} /m3")
print(f"圧力 {p2:.3e} Pa, ベータ (20T) = {beta2*100:.2f} %, 蓄積エネルギー {W2/1e6:.1f} MJ")
print(f"アルファ加熱 {Pa2/1e6:.1f} MW, 制動放射 {Pb2/1e6:.2f} MW, 点火条件 tau_E >= {tau_ign2:.2f} s")
# 磁場の蓄積エネルギー (ボア体積の概算)
V_bore = math.pi * (R + a) ** 2 * (2 * a) * 1.6
E_mag = u_mag(B2) * V_bore
print(f"磁場の蓄積エネルギー概算 = {E_mag/1e9:.1f} GJ (電源が実際に供給すべき入力の規模)")
for tau in (0.5, 0.7, 1.0):
    loss = W2 / tau + Pb2
    Pext = max(loss - Pa2, 0.0)
    Q = P_fus2 / Pext if Pext > 0 else float("inf")
    P_th = P_fus2 * 1.15                     # ブランケット増倍込みの熱出力
    P_el_gross = P_th * 0.40                 # 熱効率 40%
    P_recirc = (Pext / 0.7 if Pext > 0 else 0.0) + 6e6 + 3e6   # 加熱電源+冷凍機+補機 (仮定)
    print(f"  tau_E = {tau:.1f} s: 外部加熱 {Pext/1e6:5.1f} MW, Q = {Q:5.1f}, "
          f"熱出力 {P_th/1e6:.0f} MW, 発電( gross ) {P_el_gross/1e6:.0f} MW, "
          f"所内動力 {P_recirc/1e6:.0f} MW, 正味 {((P_el_gross-P_recirc)/1e6):+.0f} MW")
print("  トリチウム増殖比 TBR = 1.05-1.15 (Li ブランケットの標準的な設計値) で燃料は自給可能")
print("  ただし tau_E ~ 1 s の達成は仮定であり、この規模での実証は未実施")
