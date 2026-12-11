# -*- coding: utf-8 -*-
"""
二重層ベクトル合成転換エンジン（重力加圧型）― 悲観耐性改良シミュレーション

目的：設計点を公称（中立の前提）から悲観値へ置き直し、前提が悲観側に崩れても
運転が止まらない事を、熱モデル・力・運転曲線・多連装モジュールで計算する。

土台の数字（登録済み文書より）：
- 実用化改良（DOI 10.5281/zenodo.25106110）：公称入力4.25MW、寄生70kW、
  噴流動力3.006MW、力1,273N（排気4.5km/s、保持率0.953＝広がり25度）、
  壁温は中立分担（壁へ4%）で釣り合い1,199K、悲観分担（壁へ6%）で釣り合い1,649K、
  定常から約560秒（9.3分）で連動停止の判定温度1,500Kに到達。置き上限1,650K。
  熱の時定数（公称）約508秒。前提が三つとも悲観で力は81%（1,015N）。
- 二重層（DOI 10.5281/zenodo.25105606）：壁は3面、合計2.686m2
  （外壁1.178、層間0.895、第二層0.613）。悲観分担の内訳は外壁2.5%・層間2.0%・第二層1.5%。
  回生電力は回生率10%で0.105MW、20%で0.211MW。
- 保持率（運動量）：広がり半角θに対し (1+cosθ)/2。45度0.854、30度0.933、25度0.953。

熱モデル（一階遅れ、実用化改良の置き値を較正に使う）：
  T_eq = T_sink + Q_net[kW] * R[K/kW]、dT/dt = (T_eq - T)/τ、τ = R * C
  較正：中立 Q=170kW（4.25MW×4%）で T_eq=1,199K、悲観 Q=255kW（×6%）で1,649K
  → R_old = (1649-1199)/(255-170) = 5.294 K/kW、T_sink = 1199 - 170*5.294 = 299 ≒ 300K
  τ=508秒 → C_old = 508/5.294 = 96.0 kJ/K（寸法からの置き値）

改良の手段（悲観耐性の設計変更）：
  A 壁面積 +25%（3面とも）：2.686 → 3.358 m2。除去コンダクタンスは面積に比例。
  B 再生冷却の流量 +40% と冷却路の拡大：コンダクタンス更に ×1.20。
     合計で除去コンダクタンス ×1.50 → R_new = 5.294/1.50 = 3.529 K/kW。
  C 再生冷却の回収増強とSiGe回生の増強：壁に来た熱の8%を、捨てる前に
     流れへの回収と電気への変換で差し引く（正味の壁熱 = 粗い壁熱 × 0.92）。
  D 壁タイル厚み（3→4mm級）とグラファイト熱拡散層（5→8mm）で熱容量 ×1.40
     → C_new = 134.4 kJ/K、τ_new = 3.529*134.4 = 474秒。
  E 寄生負荷：冷却ポンプ増で 70kW → 85kW（固定分12kW＋入力比例1.72%で較正）。
"""
import math

# ---------- 基本定数（土台文書の登録値） ----------
P_NOM = 4250.0          # 公称入力 kW
T_SINK = 299.0          # K（較正値。1199 - 170*5.294 = 299）
T_TRIP = 1500.0         # 連動停止の判定温度 K
T_LIMIT = 1650.0        # 壁の置き上限 K
T_TARGET = 1400.0       # 連続運転の設計上限（判定温度まで100Kの余裕）
R_OLD = (1649.0 - 1199.0) / (255.0 - 170.0)   # 5.294 K/kW
C_OLD = 508.0 / R_OLD                          # 96.0 kJ/K
V_EX = 4500.0           # 排気速度 m/s（揚力モード）

# ---------- 改良後の熱の置き値 ----------
AREA_FACTOR = 1.25
COOL_FACTOR = 1.20
R_NEW = R_OLD / (AREA_FACTOR * COOL_FACTOR)    # 3.529 K/kW
C_NEW = C_OLD * 1.40                           # 134.4 kJ/K
RECOVERY = 0.92                                # 正味の壁熱の係数（8%を回収・変換）
TAU_NEW = R_NEW * C_NEW

AREAS_OLD = {"外壁": 1.178, "層間": 0.895, "第二層": 0.613}
AREAS_NEW = {k: v * AREA_FACTOR for k, v in AREAS_OLD.items()}
SPLIT_PESS = {"外壁": 0.025, "層間": 0.020, "第二層": 0.015}   # 悲観分担（合計6%）

# ---------- 力のモデル ----------
CHAIN = 3.006 / (4.250 - 0.070)   # 噴流動力[kW] = (入力-寄生)[kW] * CHAIN（MWで較正→kW換算は下記）
# 較正：(4250-70)kW の入力で噴流動力 3006kW → 係数 0.7193
CHAIN = 3006.0 / (4250.0 - 70.0)

def retention(deg):
    return (1.0 + math.cos(math.radians(deg))) / 2.0

def parasitic(p_kw):
    """改良後の寄生負荷 kW：固定分12kW（安全連動・計測）＋入力比例1.72%（冷凍・補機・冷却ポンプ増）"""
    return 12.0 + 0.0172 * p_kw

def thrust(p_kw, eff_factor=1.0, deg=25.0):
    jet = (p_kw - parasitic(p_kw)) * CHAIN * eff_factor
    return 2.0 * jet * 1000.0 * retention(deg) / V_EX, jet

def wall_Teq(p_kw, frac, R, recovery=1.0):
    q_net = p_kw * frac * recovery
    return T_SINK + q_net * R, q_net

def p_max_for_target(frac, R, recovery=1.0, t_target=T_TARGET):
    """壁温の設計上限に収まる最大入力 kW"""
    return (t_target - T_SINK) / (frac * recovery * R)

def simulate(p_kw, frac, R, C, recovery=1.0, t_end=7200.0, dt=1.0,
             controller_frac=None):
    """一階遅れの時間経過。controller_frac があれば実測分担に応じた自動絞りを入れる。"""
    tau = R * C
    T = 1199.0  # 定常（旧・中立）から異常が始まる置き方（従来文書と同じ）
    marks = {60: None, 300: None, 560: None, 900: None, 1800: None, 3600: None, 7200: None}
    t_trip = None
    t = 0.0
    p_now = p_kw
    while t < t_end:
        if controller_frac is not None:
            p_now = min(p_kw, p_max_for_target(controller_frac, R, recovery))
        q = p_now * frac * recovery
        Teq = T_SINK + q * R
        T += (Teq - T) * dt / tau
        t += dt
        for m in marks:
            if marks[m] is None and t >= m:
                marks[m] = T
        if t_trip is None and T >= T_TRIP:
            t_trip = t
    return marks, t_trip, T

print("=" * 72)
print("較正チェック（従来モデルを再現できるか）")
print(f"  R_old = {R_OLD:.3f} K/kW, C_old = {C_OLD:.1f} kJ/K, T_sink = {T_SINK:.0f} K")
for frac, name in [(0.04, "中立4%"), (0.06, "悲観6%")]:
    Teq, q = wall_Teq(P_NOM, frac, R_OLD)
    print(f"  旧設計 {name}: 壁熱 {q:.0f} kW → 釣り合い壁温 {Teq:.0f} K（登録値と一致する事）")
marks, t_trip, _ = simulate(P_NOM, 0.06, R_OLD, C_OLD)
print(f"  旧設計 悲観6%の時間経過: 判定温度1,500K到達 = {t_trip:.0f} 秒（登録値 約560秒）")

print()
print("=" * 72)
print("改良後の熱の置き値")
print(f"  R_new = {R_NEW:.3f} K/kW（除去コンダクタンス ×{AREA_FACTOR*COOL_FACTOR:.2f}）")
print(f"  C_new = {C_NEW:.1f} kJ/K, τ_new = {TAU_NEW:.0f} 秒, 正味壁熱の係数 {RECOVERY}")
print(f"  壁面積: 合計 {sum(AREAS_OLD.values()):.3f} → {sum(AREAS_NEW.values()):.3f} m2")

print()
print("=" * 72)
print("1. 悲観保証運転点（設計点を悲観値に置く）")
Teq, q = wall_Teq(P_NOM, 0.06, R_NEW, RECOVERY)
print(f"  悲観分担6%・公称入力4.25MW: 正味壁熱 {q:.1f} kW → 釣り合い壁温 {Teq:.0f} K")
print(f"    判定温度まで余裕 {T_TRIP-Teq:.0f} K / 置き上限まで余裕 {T_LIMIT-Teq:.0f} K → 無期限の定常運転")
Teq_n, q_n = wall_Teq(P_NOM, 0.04, R_NEW, RECOVERY)
print(f"  中立分担4%が実現した場合: 正味壁熱 {q_n:.1f} kW → 釣り合い壁温 {Teq_n:.0f} K（余裕として現れる）")
print("  面ごとの壁熱流束（悲観分担・公称入力・面積拡大後）:")
for k in AREAS_OLD:
    qkw = P_NOM * SPLIT_PESS[k]
    print(f"    {k}: {qkw:.2f} kW / {AREAS_NEW[k]:.3f} m2 = {qkw/AREAS_NEW[k]/1000:.3f} MW/m2（天井0.5 MW/m2）")
# デレーティングだけで解く場合（改良なし）
p_derate_old = p_max_for_target(0.06, R_OLD)
print(f"  比較：改良なしで絞りだけで悲観6%を設計上限1,400Kに収めるには入力 {p_derate_old:.0f} kW"
      f"（公称の {p_derate_old/P_NOM*100:.0f}%）まで落とす必要がある")

print()
print("=" * 72)
print("2. 力の保証値（悲観値を設計点にした時の力）")
F_nom, jet_nom = thrust(P_NOM)
print(f"  公称運転点（中立の前提・改良後）: 寄生 {parasitic(P_NOM):.0f} kW, 噴流動力 {jet_nom:.0f} kW, 力 {F_nom:.0f} N")
F_g, jet_g = thrust(P_NOM, eff_factor=0.85, deg=35.0)
print(f"  悲観保証運転点（効率-15%・広がり35度・壁分担6%）: 噴流動力 {jet_g:.0f} kW, 力 {F_g:.0f} N"
      f"（公称の {F_g/F_nom*100:.0f}%）→ 最低保証の力 約{F_g:.0f} N")
for deg in (45.0,):
    F45, _ = thrust(P_NOM, eff_factor=0.85, deg=deg)
    print(f"  参考：広がりが45度まで崩れた場合の力 {F45:.0f} N")

print()
print("=" * 72)
print("3. 運転曲線 ― 実測の壁分担に応じて入力を自動で絞る（設計上限1,400K）")
print("   壁分担の実測 f → 改良後の許容入力 / 旧設計の許容入力")
for f in (0.04, 0.05, 0.06, 0.07, 0.08, 0.09, 0.10, 0.12):
    pn = p_max_for_target(f, R_NEW, RECOVERY)
    po = p_max_for_target(f, R_OLD)
    note_n = "公称で可" if pn >= P_NOM else f"公称の {pn/P_NOM*100:.0f}% へ絞る"
    print(f"   f = {f*100:.0f}% : {pn:6.0f} kW（{note_n}） / 旧 {po:6.0f} kW")

print()
print("=" * 72)
print("4. 実機シミュレーションの更新（時間経過）")
cases = [
    ("旧設計・悲観6%", P_NOM, 0.06, R_OLD, C_OLD, 1.0, None),
    ("改良後・悲観6%（三つとも悲観でも壁は同じ）", P_NOM, 0.06, R_NEW, C_NEW, RECOVERY, None),
    ("改良後・中立4%", P_NOM, 0.04, R_NEW, C_NEW, RECOVERY, None),
    ("改良後・分担10%（設計の外）絞りなし", P_NOM, 0.10, R_NEW, C_NEW, RECOVERY, None),
    ("改良後・分担10%＋自動絞り", P_NOM, 0.10, R_NEW, C_NEW, RECOVERY, 0.10),
]
for name, p, f, R, C, rec, ctrl in cases:
    marks, t_trip, Tend = simulate(p, f, R, C, rec, controller_frac=ctrl)
    trip_s = f"{t_trip:.0f} 秒で判定温度到達" if t_trip else "判定温度に到達しない"
    print(f"  {name}: 300秒 {marks[300]:.0f} K / 900秒 {marks[900]:.0f} K / "
          f"3600秒 {marks[3600]:.0f} K / 7200秒 {marks[7200]:.0f} K → {trip_s}")

print()
print("=" * 72)
print("5. 回生の下限と点火維持（縮退の判定）")
NEED = 52.0  # 点火維持40kW＋制御・計測12kW（置き値）
for r in (0.20, 0.10, 0.05, 0.03):
    preg = 1055.0 * r  # 回生率10%→105kW、20%→211kW の登録値から比例で置く
    margin = preg / NEED
    print(f"  回生率 {r*100:.0f}%: 回生電力 約{preg:.0f} kW / 必要 {NEED:.0f} kW = {margin:.1f} 倍"
          + ("（自立）" if margin >= 1.0 else "（不足 → バッテリー緩衝とバス給電へ切替）"))
print("  バッテリー緩衝 20kWh は必要52kWで約23分を賄い、絞り運転への移行時間を確保する（置き値）")

print()
print("=" * 72)
print("6. アバランシェ下限の縮退運転（増倍10倍の段）")
# 増倍が下限（10倍級）では中和浴の結合が80%→62%へ落ちる置き値 → 鎖の係数 ×(62/80)
F_deg, jet_deg = thrust(3000.0, eff_factor=0.85 * (62.0 / 80.0), deg=35.0)
Teq_deg, _ = wall_Teq(3000.0, 0.06, R_NEW, RECOVERY)
print(f"  入力を3.00MWへ絞った縮退運転: 噴流動力 {jet_deg:.0f} kW, 力 {F_deg:.0f} N"
      f"（公称の {F_deg/F_nom*100:.0f}%）, 悲観分担でも壁温 {Teq_deg:.0f} K → 運転は続く")

print()
print("=" * 72)
print("7. 多連装モジュール ― 規模の比較")
def module(p_kw, deg=25.0, eff_factor=1.0):
    par = parasitic(p_kw)
    jet = (p_kw - par) * CHAIN * eff_factor
    F = 2.0 * jet * 1000.0 * retention(deg) / V_EX
    return par, jet, F
parA, jetA, FA = module(4250.0)
parB, jetB, FB = module(1062.5)
print(f"  モジュールA（公称単位そのまま）: 入力 4,250 kW, 寄生 {parA:.0f} kW（{parA/4250*100:.2f}%）, 力 {FA:.0f} N")
print(f"  モジュールB（1/4の小型）      : 入力 1,062.5 kW, 寄生 {parB:.0f} kW（{parB/1062.5*100:.2f}%）, 力 {FB:.0f} N")
print(f"  B×4 と A×1 の力の差: {4*FB:.0f} N 対 {FA:.0f} N（{4*FB/FA*100:.1f}%）")
print(f"  接続点（電力・推進剤・冷却・制御の4バス）: A×1 で4点 / 同じ入力の B×4 で16点")
print(f"  12基パネル（A）: 入力 {12*4250/1000:.1f} MW, 力 {12*FA:.0f} N, 1基停止で -{100/12:.1f}%")
print(f"  48基パネル（B）: 入力 {48*1062.5/1000:.1f} MW, 力 {48*FB:.0f} N, 1基停止で -{100/48:.1f}%")

print()
print("=" * 72)
print("8. モジュールごとの絞り ― 12基パネルの実演（実測分担が基ごとに違う場合）")
fracs = [0.04]*6 + [0.05]*3 + [0.06]*2 + [0.09]*1
total_F = 0.0
detail = []
for i, f in enumerate(fracs):
    p_i = min(P_NOM, p_max_for_target(f, R_NEW, RECOVERY))
    _, _, F_i = module(p_i)
    total_F += F_i
    detail.append((i+1, f, p_i, F_i))
for i, f, p_i, F_i in detail:
    if p_i < P_NOM:
        print(f"  基{i}: 実測分担 {f*100:.0f}% → 入力を {p_i:.0f} kW へ自動で絞る, 力 {F_i:.0f} N")
print(f"  パネル合計の力 {total_F:.0f} N（全基公称 {12*FA:.0f} N の {total_F/(12*FA)*100:.1f}%）")
print("  旧来の考え方（一つの前提で全体を連動停止）なら、分担9%の基が全体を止める所だった")
# 1基が故障停止した場合
print(f"  1基が故障停止した場合: 残り11基で {total_F - FA:.0f} N 級（段々に落ちる縮退運転）")
