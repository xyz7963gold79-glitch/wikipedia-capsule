# -*- coding: utf-8 -*-
"""
二重構造真空管エンジン（マグネトロン中和反応核融合炉エンジン）シミュレーション

代表の構想（2026-12-12）：
真空管内部を二重構造にする。第一層（外側）でマグネトロンによりプラズマを作成し、
クライストロンで加速し、電磁結界リングを通して回生させる。第二層（内側）では
中和反応の海（中和浴）へ第一層の流れを照射し、エネルギー勾配とアバランシェを
生み、ベクトル合成転換で流れを一方向へ揃えて揚力を得る。

このプログラムは、公称4.25MW級の単位を土台に、二重構造のエネルギーの輪を
一段ずつ数え、単層（登録済み設計、推進効率67%前提）との正味の差し引き、
電磁結界リングの磁場と応力、壁熱の分担、パルス運転、卓上判定数字を出す。

正直な前提：
- 中和その物は核融合ではない。核融合の熱は炉心側の分担で、このエンジンは
  炉から電力と熱を受けて力を作る変換器として数える。
- 回生はエネルギーを無から増やさない。回した分は流れの運動エネルギーから
  差し引かれ、変換の度に損をする。二重構造の得と損を分けて出す。
- 効率・回生率・倍率は未実証の前提値であり、実測ではない。
"""
import math

MU0 = 4e-7 * math.pi
G = 9.80665

# ---- 土台（登録済み設計の数字） ----
PIN = 4.25e6            # 公称入力 [W]（バスからの電気）
ETA_SINGLE = 0.67       # 単層の推進効率（登録済み前提、未実証）
D_THROAT = 0.25         # 喉口径 [m]
A_THROAT = math.pi * (D_THROAT / 2) ** 2
L_THROAT = 1.5          # 喉口長さ [m]
A_WALL_SINGLE = math.pi * D_THROAT * L_THROAT   # 単層の壁面積 1.178 m2
P_GRAV = 8.33e6         # 重力加圧 [Pa]（荷重408.8kNを喉口面積へ集中）
LOAD_PER_UNIT = 408.8e3 # 1基の受け持ち荷重 [N]

def mag_pressure(B):
    return B ** 2 / (2 * MU0)

def thrust(Pjet, ve):
    """噴流動力と排気速度から力。F = 2*Pjet/ve"""
    return 2 * Pjet / ve

print("=" * 72)
print("0. 土台の確認（単層・登録済み公称）")
print("=" * 72)
print(f"喉口径 {D_THROAT} m / 面積 {A_THROAT:.4f} m2 / 壁面積 {A_WALL_SINGLE:.3f} m2")
print(f"重力加圧 {P_GRAV/1e6:.2f} MPa / 磁気圧12T {mag_pressure(12)/1e6:.2f} MPa"
      f" / 合計 {(P_GRAV+mag_pressure(12))/1e6:.2f} MPa"
      f" / 勾配 {(P_GRAV+mag_pressure(12))/L_THROAT/1e6:.1f} MPa/m")
for ve in (50e3, 10e3, 4.5e3, 2e3):
    print(f"  単層 公称4.25MW 排気{ve/1e3:g}km/s -> {thrust(ETA_SINGLE*PIN, ve):,.0f} N")

# ---- 二重構造のエネルギーの輪 ----
# 寄生負荷：結界リングの冷凍機、追加のポンプと制御
P_RING_CRIO = 80e3
P_AUX = 40e3
P_PARASITIC = P_RING_CRIO + P_AUX

ALPHA = 0.40            # 第一層への入力の割り当て
ETA1 = 0.75             # 第一層（マグネトロン+クライストロン）の変換効率
ETA_CONV = 0.85         # 結界リング回生の電気への変換効率
ETA2 = 0.80             # 第二層・中和浴の結合効率
ETA_INJ = 0.85          # 第一層の流れが中和浴へ渡る時の保持率

print()
print("=" * 72)
print("1. 二重構造のエネルギーの輪（回生率 r を変えて）")
print("=" * 72)
Pa = PIN - P_PARASITIC
P1 = ALPHA * Pa
P2 = (1 - ALPHA) * Pa
Pf1 = ETA1 * P1
print(f"入力 {PIN/1e6:.2f} MW - 寄生負荷 {P_PARASITIC/1e3:.0f} kW"
      f"（リング冷凍 {P_RING_CRIO/1e3:.0f} kW + 補機 {P_AUX/1e3:.0f} kW）"
      f" = 使える電力 {Pa/1e6:.3f} MW")
print(f"第一層へ {P1/1e6:.3f} MW（{ALPHA:.0%}）/ 第二層へ直接 {P2/1e6:.3f} MW")
print(f"第一層の流れの動力（効率{ETA1:.0%}）: {Pf1/1e6:.3f} MW")
print()
print(f"{'回生率r':>7} {'回生電力':>9} {'浴への照射':>10} {'噴流動力':>9} "
      f"{'系効率':>7} {'単層比':>7}")
results = {}
for r in (0.0, 0.10, 0.20, 0.30):
    P_rec_flow = r * Pf1
    P_rec_elec = ETA_CONV * P_rec_flow       # バスへ戻る電気
    P_inj = (1 - r) * Pf1                    # 中和浴へ照射される流れ
    P2eff = P2 + P_rec_elec                  # 回生電力は第二層の入力へ回す
    Pj = ETA2 * P2eff + ETA_INJ * P_inj
    eta_sys = Pj / PIN
    results[r] = (Pj, eta_sys)
    print(f"{r:>7.0%} {P_rec_elec/1e6:>8.3f}MW {P_inj/1e6:>9.3f}MW "
          f"{Pj/1e6:>8.3f}MW {eta_sys:>7.1%} {eta_sys/ETA_SINGLE:>7.3f}")
print()
print("読み方：回生で戻る電力は、第一層の流れの運動エネルギーから差し引かれる。")
print("回し過ぎると浴への照射が痩せる。r=0.2前後で系効率は単層とほぼ同じ桁、")
print("r=0では二重構造の損（寄生負荷と変換段数）だけが残る。")

# ---- 力の比較（向きの揃い方を含む） ----
# ベクトル合成転換の向きの効率：噴流の広がり半角 theta に対する運動量の保持率
def dir_factor(theta_deg):
    th = math.radians(theta_deg)
    return (1 + math.cos(th)) / 2

print()
print("=" * 72)
print("2. 力の比較 ― 向きの揃い方（ベクトル合成転換の整流）")
print("=" * 72)
for th in (45, 35, 30, 20):
    print(f"  噴流の広がり半角 {th} 度 -> 運動量の保持率 {dir_factor(th):.3f}")
print()
Pj_s = ETA_SINGLE * PIN
Pj_d, eta_d = results[0.20]
for name, Pj, df in (("単層（広がり45度と置く）", Pj_s, dir_factor(45)),
                     ("二重構造 r=0.2（広がり30度と置く）", Pj_d, dir_factor(30)),
                     ("二重構造 r=0.2（広がり20度と置く）", Pj_d, dir_factor(20))):
    row = " / ".join(f"{ve/1e3:g}km/s: {thrust(Pj, ve)*df:,.0f}N"
                     for ve in (50e3, 10e3, 4.5e3, 2e3))
    print(f"{name}\n  噴流動力 {Pj/1e6:.3f} MW, 保持率 {df:.3f}\n  {row}")
print()
print("二重構造の得は、回生その物より、第一層の流れが第二層の浴を包んで")
print("噴流の広がりを抑える所と、壁の分担に出る（次節）。")

# ---- 壁熱の分担 ----
print()
print("=" * 72)
print("3. 壁熱の分担 ― 二重構造で壁はどう変わるか")
print("=" * 72)
# 面積：第一層の外壁（単層と同格）＋層の間の壁（内筒）＋第二層の内壁
A_OUTER = A_WALL_SINGLE
A_MID = math.pi * 0.19 * L_THROAT     # 内筒 径0.19mと置く
A_CORE = math.pi * 0.13 * L_THROAT    # 第二層の内壁 径0.13mと置く
A_TOT = A_OUTER + A_MID + A_CORE
print(f"壁面積：外壁 {A_OUTER:.3f} / 層間 {A_MID:.3f} / 第二層内壁 {A_CORE:.3f}"
      f" / 合計 {A_TOT:.3f} m2（単層の {A_TOT/A_WALL_SINGLE:.2f} 倍）")
# 壁へ来る割合の分担（入力に対する%）：単層は5%が一面に来る。
# 二重構造では第一層の流れが第二層を包むため、熱い第二層の壁へ来る分が下がり、
# 代わりに温度の低い第一層の外壁が受ける。前提値として三つの場合を置く。
cases = {
    "悲観（分担が効かない）": (2.5, 2.0, 1.5),
    "中立": (2.2, 1.2, 0.6),
    "楽観（包みが効く）": (2.0, 0.9, 0.35),
}
for name, (f_out, f_mid, f_core) in cases.items():
    tot = f_out + f_mid + f_core
    q_core = PIN * f_core / 100 / A_CORE / 1e6
    q_out = PIN * f_out / 100 / A_OUTER / 1e6
    print(f"{name}: 合計 {tot:.2f}%（外壁 {f_out}% / 層間 {f_mid}% / 第二層 {f_core}%）"
          f" 第二層の壁熱流束 {q_core:.3f} MW/m2 / 外壁 {q_out:.3f} MW/m2")
print()
print("第二層（いちばん熱い所）の壁熱流束が下がる事が、二重構造の壁の得。")
print("単層では5%が一面に来て0.180MW/m2だった所、二重構造の中立分担では")
print("第二層の壁は約0.042MW/m2と、材質の天井0.5MW/m2の1割以下になる。")
print("合計の逃げ割合その物は単層5%と大きくは変わらない。")

# 壁が天井を決める場合の連続入力の上限（中立分担、三つの壁それぞれ）
f_out_m, f_mid_m, f_core_m = (c / 100 for c in cases["中立"])
for q_lim in (0.5e6, 2.0e6):
    caps = {"外壁": q_lim * A_OUTER / f_out_m,
            "層間": q_lim * A_MID / f_mid_m,
            "第二層": q_lim * A_CORE / f_core_m}
    bind = min(caps, key=caps.get)
    Pmax = caps[bind]
    print(f"  壁の上限 {q_lim/1e6:g} MW/m2（中立分担）"
          f" -> 外壁 {caps['外壁']/1e6:.1f} MW / 層間 {caps['層間']/1e6:.1f} MW"
          f" / 第二層 {caps['第二層']/1e6:.1f} MW")
    print(f"    いちばん先に当たるのは{bind}で、連続入力の上限 {Pmax/1e6:.1f} MW"
          f"（排気4.5km/s・中立効率の力 {thrust(eta_d*Pmax, 4.5e3)*dir_factor(30):,.0f} N）")
print("単層では壁1面が5%を受けて上限11.8MW（0.5MW/m2）だった。天井は")
print("外壁へ移るが、二重構造では約2.3倍に上がる。これが壁の得の大きさ。")

# ---- 電磁結界リング ----
print()
print("=" * 72)
print("4. 電磁結界リング ― 磁場、磁気圧、フープ応力")
print("=" * 72)
R_RING = 0.35     # リング半径 [m]
T_RING = 0.020    # リングの厚さ [m]
for B in (1.0, 2.0, 3.0, 4.0):
    p = mag_pressure(B)
    sigma = p * R_RING / T_RING
    print(f"  B={B:g} T: 磁気圧 {p/1e6:.2f} MPa / フープ応力 {sigma/1e6:.0f} MPa"
          f"（構造用鋼・複合材の射程）")
print("リングの役目は二つ。第一層の流れを閉じ込めて壁から離す事と、")
print("流れが膨らむ所で誘導によりエネルギーの一部を電気へ戻す事（回生）。")
print("超伝導コイルと置けば定常の電力は冷凍機の分だけ（この設計では80kW）。")

# ---- アバランシェと中和浴 ----
print()
print("=" * 72)
print("5. 第二層の中和浴とアバランシェ ― 倍率は担い手の倍率")
print("=" * 72)
for M in (1, 148, 185):
    print(f"  増倍率 {M:>4} 倍：担い手の密度は種の {M} 倍。"
          f"担い手1個あたりのエネルギーは {1/M:.4f} 倍に分かれる（合計は保存）")
print("中和浴はプラスとマイナスの担い手が混ざる海であり、照射された流れは")
print("この海の中で担い手を増やしながらエネルギーを分け合う。増えたのは")
print("担い手と電流の通り道であり、エネルギーは第一層と炉の電力で払う。")
print("電離率の低い太い流れを運べるかどうかが、単層と同じく実証の中心。")

# ---- パルス ----
print()
print("=" * 72)
print("6. パルス運転（二重構造・中立効率）")
print("=" * 72)
E_store = PIN * 60
for t in (1.0, 0.1):
    Pp = E_store / t
    Pj_p = eta_d * Pp
    F = thrust(Pj_p, 10e3) * dir_factor(30)
    mdot = 2 * Pj_p / (10e3 ** 2)
    print(f"  60秒蓄積 {E_store/1e6:.0f} MJ を {t:g} 秒で放つ"
          f" -> 入力 {Pp/1e6:.0f} MW / 排気10km/sで力 {F/1e3:.1f} kN"
          f" / 推進剤 {mdot*t:.2f} kg")
print("平均の力は蓄積の時間で割った分しかない。パルスは離床の蹴りと")
print("姿勢の立て直しの道具であり、二重構造でもこの読み方は変わらない。")

# ---- 卓上・実験船の判定数字 ----
print()
print("=" * 72)
print("7. 試験の判定数字")
print("=" * 72)
print("実験E（第一層と結界リングの回生率）：")
print("  小型の第一層だけを回し、リングを通る前後の流れの動力と、")
print("  リングから戻る電力を測る。判定：回生率 r が 10% 以上、次に 20%。")
print("  リングを切った対照で回生電力が消える事。")
print("実験F（第二層のアバランシェと照射の効き）：")
print("  第一層の照射がある場合と無い場合で、中和浴の放電電流の増倍率と")
print("  下向きの力を比べる。判定：増倍率まず10倍、次に100倍級。")
print("  力＝流量×排気速度の収支が実測と合う事。")
print("実験B'（二重構造まるごとの力）：5kW級の卓上単位、効率30%・")
print("  向きの保持率0.93の前提で：")
for P, ve in ((5e3, 3e3), (10e3, 3e3), (50e3, 4.5e3)):
    F = thrust(0.30 * P, ve) * 0.93
    print(f"  入力 {P/1e3:g} kW 排気 {ve/1e3:g} km/s -> 力 {F:.2f} N"
          f"（{F/G*1000:.0f} g重）")
print("  判定：単層の単位と同入力で比べ、力と噴流の広がり（下向き集中）が")
print("  数字で示せる事。広がりは遠方の面での流れの分布で測る。")
print()
print("まとめ：二重構造の正味は、回生率2割・中立の分担で系効率 約"
      f"{eta_d:.0%}（単層67%と同桁）、得は第二層の壁熱流束の低下と")
print("噴流の広がりの抑制と回生による制御の自立にあり、損は寄生負荷")
print(f"{P_PARASITIC/1e3:.0f} kWと変換段の損失である。")
