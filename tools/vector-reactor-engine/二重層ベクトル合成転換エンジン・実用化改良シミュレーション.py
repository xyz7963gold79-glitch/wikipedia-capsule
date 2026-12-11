# -*- coding: utf-8 -*-
"""
二重層ベクトル合成転換エンジン（重力加圧型）― 実用化改良シミュレーション

正式名：二重層ベクトル合成転換エンジン（重力加圧型）
元の構想名：マグネトロン中和反応核融合炉エンジン
土台：二重構造真空管エンジン（DOI 10.5281/zenodo.25105606）の数字。

実用化改良の要点を、改良前（v1.0.0）と改良後で同じ物差しで数え直す。
1. 寄生負荷の削減：結界リング冷凍機の効率化と断熱、補機の統合。
   ただし安全・連動停止・計測の電力は新規に足す（削らない）。
2. 交換単位（カートリッジ）化の代償：継ぎ手が増える分、段効率がわずかに下がる。
3. 整流区間の延長で噴流の広がりを抑える（保持率の改善）。
4. 退避運転：第二層を迂回する単層モードの数字。
5. 壁の実用定格：材質の天井ではなく、余裕を持たせた連続定格を置く。
6. 卓上実証機（5kW級・50kW級）の実用仕様での数字。

正直な前提：効率・回生率・分担・広がりは未実証の前提値であり、実測ではない。
中和その物は核融合ではなく、このエンジンは炉から電力を受けて力を作る変換器。
"""
import math

G = 9.80665
PIN = 4.25e6  # 公称入力 [W]

def thrust(Pjet, ve):
    return 2 * Pjet / ve

def dir_factor(theta_deg):
    th = math.radians(theta_deg)
    return (1 + math.cos(th)) / 2

def double_layer(Pin, parasitic, eta1, eta_inj, r=0.20,
                 alpha=0.40, eta_conv=0.85, eta2=0.80):
    """二重構造のエネルギーの輪（v1.0.0の計算と同じ式）。"""
    Pa = Pin - parasitic
    P1 = alpha * Pa
    P2 = (1 - alpha) * Pa
    Pf1 = eta1 * P1
    P_rec_elec = eta_conv * r * Pf1
    P_inj = (1 - r) * Pf1
    P2eff = P2 + P_rec_elec
    Pj = eta2 * P2eff + eta_inj * P_inj
    return Pj, Pj / Pin, P_rec_elec

print("=" * 72)
print("1. 公称単位 4.25MW ― 改良前（v1.0.0）と実用化改良版")
print("=" * 72)
# 改良前：寄生120kW（冷凍80+補機40）、ETA1 0.75、ETA_INJ 0.85、広がり30度
Pj_old, eta_old, rec_old = double_layer(PIN, 120e3, 0.75, 0.85)
# 改良後：寄生70kW（冷凍40+補機18+安全連動・計測12）、ETA1 0.74、ETA_INJ 0.84
# （カートリッジ継ぎ手の代償）、広がり25度（整流区間を0.3m延長）
Pj_new, eta_new, rec_new = double_layer(PIN, 70e3, 0.74, 0.84)
for name, Pj, eta, df in (("改良前 v1.0.0（広がり30度）", Pj_old, eta_old, dir_factor(30)),
                          ("実用化改良版（広がり25度）", Pj_new, eta_new, dir_factor(25))):
    row = " / ".join(f"{ve/1e3:g}km/s: {thrust(Pj, ve)*df:,.0f}N"
                     for ve in (50e3, 10e3, 4.5e3, 2e3))
    print(f"{name}\n  噴流動力 {Pj/1e6:.3f} MW / 系効率 {eta:.1%} / 保持率 {df:.3f}\n  {row}")
print(f"  回生電力：改良前 {rec_old/1e3:.0f} kW -> 改良後 {rec_new/1e3:.0f} kW"
      "（第二層の点火維持・制御へ直接回す）")
print(f"  効率の差：{eta_new-eta_old:+.1%} ポイント。"
      "寄生負荷の削減が、カートリッジ化の段損失をほぼ相殺する。")

print()
print("=" * 72)
print("2. 寄生負荷の内訳（公称単位）")
print("=" * 72)
print("  改良前：結界リング冷凍機 80 kW + 補機 40 kW = 120 kW")
print("  改良後：冷凍機 40 kW（高温超伝導リング＋多層断熱＋輻射シールド）")
print("          + 補機 18 kW（電源・ポンプの統合）")
print("          + 安全連動・計測 12 kW（新規追加。ここは削らない）= 70 kW")
print(f"  入力に対する割合：{120e3/PIN:.2%} -> {70e3/PIN:.2%}")

print()
print("=" * 72)
print("3. 退避運転 ― 単層モード（第二層を迂回）")
print("=" * 72)
Pj_fb = 0.67 * (PIN - 30e3)  # 単層の登録済み効率67%、補機のみ30kWと置く
for ve in (10e3, 4.5e3):
    print(f"  排気{ve/1e3:g}km/s: 力 {thrust(Pj_fb, ve)*dir_factor(45):,.0f} N"
          f"（二重層の改良版 {thrust(Pj_new, ve)*dir_factor(25):,.0f} N に対して"
          f" {thrust(Pj_fb, ve)*dir_factor(45)/(thrust(Pj_new, ve)*dir_factor(25)):.0%}）")
print("  第二層（中和浴・照射系）が故障しても、第一層から直接放つ単層モードで")
print("  8割台の力を保ち、止めずに帰る・安全に落とす退避ができる。")

print()
print("=" * 72)
print("4. 壁の実用定格（中立分担、壁熱流束の上限で数える）")
print("=" * 72)
A_OUT = math.pi * 0.25 * 1.5
f_out = 0.022
for q_lim, label in ((0.5e6, "材質の天井 0.5 MW/m2"),):
    Pmax = q_lim * A_OUT / f_out
    print(f"  {label}: 連続入力の上限 {Pmax/1e6:.1f} MW（v1.0.0と同じ）")
    for derate in (0.7, 0.8):
        print(f"    実用定格（上限の{derate:.0%}に抑制）: {Pmax*derate/1e6:.1f} MW")
print("  公称4.25MWは実用定格に対しても余裕が大きい。定格を置く意味は、")
print("  将来入力を上げる時に、壁の天井ぎりぎりで運転しない約束を先に作る事。")

print()
print("=" * 72)
print("5. 卓上実証機 ― 実用仕様（安全・計測込み）での数字")
print("=" * 72)
# 卓上では超伝導リングは使わず常伝導電磁石。寄生割合は公称より大きい。
# 効率は単層・二重層の卓上前提30%から、カートリッジ化と安全系で28%に置く。
for P, ve, par, eta_b, df_old, df_new in (
        (5e3, 3e3, 0.08, 0.28, 0.93, dir_factor(25)),
        (50e3, 4.5e3, 0.05, 0.28, 0.93, dir_factor(25))):
    F_old = thrust(0.30 * P, ve) * df_old
    F_new = thrust(eta_b * P * (1 - par), ve) * df_new
    print(f"  入力 {P/1e3:g} kW / 排気 {ve/1e3:g} km/s")
    print(f"    v1.0.0の卓上前提（効率30%・寄生なし）: {F_old:.2f} N（{F_old/G*1000:.0f} g重）")
    print(f"    実用仕様（効率28%・寄生{par:.0%}・整流25度）: {F_new:.2f} N"
          f"（{F_new/G*1000:.0f} g重）= 前提比 {F_new/F_old:.0%}")
print("  実用仕様では1割前後痩せる。痩せた分が、安全・計測・交換のしやすさの")
print("  値段である。荷重計の分解能0.01N級で、どちらの段でも力は十分に測れる。")

print()
print("=" * 72)
print("6. パルス（実用化改良版・中立効率）")
print("=" * 72)
E_store = PIN * 60
for t in (1.0, 0.1):
    Pj_p = eta_new * (E_store / t)
    F = thrust(Pj_p, 10e3) * dir_factor(25)
    print(f"  60秒蓄積 {E_store/1e6:.0f} MJ を {t:g} 秒で放つ -> {F/1e3:.1f} kN"
          "（排気10km/s）")
print("  パルスは平均の力を増やさない。離床の蹴りと姿勢の立て直しの道具。")
print()
print("まとめ：実用化改良版は、系効率 約" f"{eta_new:.0%}" "（改良前 約"
      f"{eta_old:.0%}）、寄生負荷 120->70 kW、力は排気4.5km/sで"
      f" {thrust(Pj_new, 4.5e3)*dir_factor(25):,.0f} N（改良前"
      f" {thrust(Pj_old, 4.5e3)*dir_factor(30):,.0f} N）。")
print("得は効率ではなく、止められる・直せる・測れる形と、退避運転と、")
print("寄生負荷の半減にある。犠牲は質量+15%級（カートリッジ前提値）と")
print("部品点数の増加、卓上段での力の1割前後の痩せである。")
