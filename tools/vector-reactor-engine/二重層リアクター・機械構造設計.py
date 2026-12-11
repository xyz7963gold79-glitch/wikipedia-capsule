# -*- coding: utf-8 -*-
"""二重層ベクトル合成転換リアクター（重力加圧型）― 機械構造設計の計算。

土台の登録値（先行文書）：
- 喉口径0.25m・勾配長1.5m・喉口面積0.0491m²・取り付け荷重408.8kN（DOI 10.5281/zenodo.25105606）
- 壁3面：外壁（径0.25m）1.178m²、層間（径0.19m）0.895m²、第二層（径0.13m）0.613m²、合計2.686m²
- 悲観耐性改良で壁面積+25%（合計3.357m²）（DOI 10.5281/zenodo.25106698）
- 結界リング半径0.35m・厚さ20mm・2〜4T、フープ応力28〜111MPa
- 主磁場12T：磁気圧57.30MPa、同寸法の輪ではフープ応力1,003MPa級（DOI 10.5281/zenodo.25107053）
- コイル拘束の厚さ：許容350MPaで約57mm、250MPaで約80mm（DOI 10.5281/zenodo.25107227）
- 力1,142N（排気4.5km/s、制動10%織り込み）（同上）
- 壁層構成：C/C-SiCタイル3mm、グラファイト熱拡散層5mm、再生冷却路、窒化ケイ素、SiGe（壁材質の検討）
物性と密度は公知の代表値の置き値であり、実測ではない。
"""
import math

mu0 = 4 * math.pi * 1e-7

print("=== 1. 幾何の整合（壁面積と径・長さ） ===")
L0 = 1.5
for name, d, A in [("外壁", 0.25, 1.178), ("層間筒", 0.19, 0.895), ("第二層内壁", 0.13, 0.613)]:
    Acalc = math.pi * d * L0
    print(f"{name}: 径{d} m × 長さ{L0} m → πdL = {Acalc:.3f} m²（登録値 {A} m²）")
print("合計（登録値）:", 1.178 + 0.895 + 0.613, "m²")
L1 = 1.875  # +25% を長さで作る
Anew = sum(math.pi * d * L1 for d in (0.25, 0.19, 0.13))
print(f"長さを {L1} m にすると壁面積合計 = {Anew:.3f} m²（悲観耐性改良の登録値 3.357 m²）")

print()
print("=== 2. 主磁場コイル（12T）の拘束厚さ ===")
B = 12.0
p = B**2 / (2 * mu0)
print(f"磁気圧 p = B^2/(2μ0) = {p/1e6:.2f} MPa（登録値 57.30 MPa）")
r = 0.35  # 拘束の内半径（巻線外側）
for sig in (350e6, 300e6, 250e6):
    t = p * r / sig
    print(f"許容応力 {sig/1e6:.0f} MPa → 必要厚さ t = p·r/σ = {t*1000:.0f} mm")
# 分割拘束：複合材オーバーラップ（許容250MPa）＋鋼の端リング
t_design = 0.080
sig_check = p * r / t_design
print(f"設計厚さ {t_design*1000:.0f} mm（複合材オーバーラップ）→ 応力 {sig_check/1e6:.0f} MPa")
print(f"フープ張力（単位長さ） = p·r = {p*r/1e3:.0f} kN/m")

print()
print("=== 3. 結界リング（2〜4T、半径0.35m・厚さ20mm） ===")
for B in (2.0, 3.0, 4.0):
    p = B**2 / (2 * mu0)
    sig = p * 0.35 / 0.020
    print(f"B={B:.0f}T: 磁気圧 {p/1e6:.2f} MPa, フープ応力 {sig/1e6:.0f} MPa")

print()
print("=== 4. 取り付け部と荷重の経路 ===")
F_mount = 408.8e3  # N, 重力加圧の取り付け荷重（登録値）
F_thrust = 1142.0  # N（再実行の公称値）
print(f"取り付け荷重 {F_mount/1e3:.1f} kN に対し、推力 {F_thrust:.0f} N は {F_thrust/F_mount*100:.2f}%")
# 推力リング：内径0.55m・外径0.75m の環状面で受ける
A_ring = math.pi * (0.375**2 - 0.275**2)
print(f"推力リング環状面（内径0.55/外径0.75m）面積 {A_ring:.3f} m² → 面圧 {F_mount/A_ring/1e6:.2f} MPa")
# 支柱4本、各25mm径の鋼
A_strut = math.pi * 0.0125**2
for n in (4,):
    s = F_mount / n / A_strut
    print(f"支柱 {n} 本（径25mm）: 1本 {F_mount/n/1e3:.1f} kN, 応力 {s/1e6:.0f} MPa")
# パルス時（1秒33.5kN級、二重層のパルス登録値）
F_pulse = 33.5e3
print(f"パルス推力 {F_pulse/1e3:.1f} kN でも面圧 {F_pulse/A_ring/1e6:.3f} MPa（取り付け荷重が支配的）")

print()
print("=== 5. 熱膨張とタイルの目地 ===")
cases = [
    ("C/C-SiCタイル", 2.0e-6, 1000),
    ("グラファイト層", 4.0e-6, 900),
    ("窒化ケイ素層", 3.2e-6, 700),
    ("鋼製の外殻（冷側）", 12.0e-6, 200),
]
for name, a, dT in cases:
    print(f"{name}: α={a*1e6:.1f}e-6/K, ΔT={dT}K → 伸び率 {a*dT*1000:.2f} mm/m")
tile = 0.100  # 100mm角タイル
grow = 2.0e-6 * 1000 * tile
print(f"タイル100mm角の伸び {grow*1000:.2f} mm → 目地は1.0mm（絶縁目地）で吸収可")
dL_hot = 2.0e-6 * 800 * L1   # 熱い芯の平均
dL_shell = 12.0e-6 * 200 * 2.70  # 外殻全長
print(f"芯（L={L1}m, 平均ΔT=800K, α=2e-6）の伸び {dL_hot*1000:.1f} mm")
print(f"外殻（L=2.70m, ΔT=200K, α=12e-6）の伸び {dL_shell*1000:.1f} mm")
print(f"差は芯側の滑り支え＋ベローズで吸収する設計（必要ストローク ±10mm 級）")

print()
print("=== 6. クエンチ時の蓄積エネルギー（主磁場） ===")
V_bore = math.pi * 0.30**2 * L1
E = 57.30e6 * V_bore
print(f"ボア体積（半径0.30m×長さ{L1}m） {V_bore:.3f} m³ × 磁気圧 {57.30} MPa → 蓄積 {E/1e6:.1f} MJ")
E_ring = 3.58e6 * math.pi * 0.35**2 * 0.15
print(f"→ 外部ダンプ抵抗で抜く設計値。結界リング（3T, 幅0.15m）は1個 {E_ring/1e6:.2f} MJ、3個で {E_ring*3/1e6:.2f} MJ")

print()
print("=== 7. 質量の積み上げ（単位モジュール1基） ===")
rho = {"cc_sic": 2000, "graphite": 1800, "si3n4": 3200, "sige": 4500,
       "cu_plate": 8300, "coil": 7000, "composite": 1600, "steel": 7900,
       "ss": 7900}
A_wall = 3.357  # m²（+25%後）
parts = []
parts.append(("壁タイル C/C-SiC 3mm（3面分）", A_wall * 0.003 * rho["cc_sic"]))
parts.append(("グラファイト熱拡散層 5mm", A_wall * 0.005 * rho["graphite"]))
parts.append(("再生冷却路プレート（銅合金 2mm相当）", A_wall * 0.002 * rho["cu_plate"]))
parts.append(("窒化ケイ素 絶縁・構造層 4mm", A_wall * 0.004 * rho["si3n4"]))
parts.append(("SiGe熱電回生層 3mm", A_wall * 0.003 * rho["sige"]))
# 層間筒・第二層芯管の構造（グラファイト基材＋SiC被覆、肉厚8mm相当）
parts.append(("層間筒・芯管の構造体（径0.19/0.13m, 長さ1.875m, 8mm）",
              math.pi * (0.19 + 0.13) * L1 * 0.008 * rho["graphite"]))
# 主磁場コイル巻線（内半径0.30→外0.35, 長さ1.5mの勾配区間）
V_coil = math.pi * (0.35**2 - 0.30**2) * 1.5
parts.append(("主磁場コイル巻線（Nb3Sn/銅 複合, 径0.60→0.70m, 長さ1.5m）", V_coil * rho["coil"]))
# 拘束オーバーラップ（0.35→0.43, 長さ1.5m, 複合材）
V_res = math.pi * (0.43**2 - 0.35**2) * 1.5
parts.append(("拘束オーバーラップ（炭素繊維複合材 80mm）", V_res * rho["composite"]))
parts.append(("拘束の端リング・楔セグメント（鋼）", 120.0))
# 結界リング3個（半径0.35, 厚さ20mm, 幅0.15m, 鋼＋銅）
V_ring = 2 * math.pi * 0.35 * 0.020 * 0.15
parts.append(("電磁結界リング 3個", V_ring * 3 * rho["steel"]))
# 真空容器（外径1.00m, 全長2.70m, 板厚4mm）＋フランジ
V_vessel = math.pi * 1.00 * 2.70 * 0.004
parts.append(("真空容器の胴（ステンレス 4mm）", V_vessel * rho["ss"]))
parts.append(("端フランジ・点検口・継ぎ手類", 90.0))
parts.append(("断熱・輻射シールド（多層断熱材と支持）", 35.0))
parts.append(("冷凍機（結界・主磁場の冷却, 40kW級補機）", 120.0))
parts.append(("マグネトロン源・クライストロン（RF源一式）", 150.0))
parts.append(("磁気ノズル・整流区間（延長0.3m含む）", 80.0))
parts.append(("推力リング・支柱・取り付け金具", 180.0))
parts.append(("推進剤の配管・弁・タンク接続部", 60.0))
parts.append(("電力バスバー・絶縁・制御計測・配線", 60.0))
tot = 0.0
for name, m in parts:
    tot += m
    print(f"{name}: {m:.0f} kg")
print(f"合計: {tot:.0f} kg ≒ {tot/1000:.2f} t（置き値の積み上げ、±3割級の見込み）")
print(f"12基パネルでは {tot*12/1000:.1f} t 級（パネル共通部品を除く単純積み上げ）")

print()
print("=== 8. 縮小版の寸法 ===")
print("卓上50kW級: 喉口径50mm, 熱区間長0.45m, 容器外径0.35m×全長0.8m, 磁場は常伝導1〜2T, 質量 約120kg（置き値）")
print("卓上5kW級 : 喉口径25mm, 熱区間長0.30m, 容器外径0.25m×全長0.55m, 磁場は常伝導1T級, 質量 約35kg（置き値）")
print("実験船の試験単位: 公称モジュールと同一寸法（モジュール規格のまま載せる）")
