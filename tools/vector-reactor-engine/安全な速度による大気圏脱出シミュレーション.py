# -*- coding: utf-8 -*-
"""安全な速度による大気圏脱出・宇宙空間への上昇 ― シミュレーション

2026-12-10 代表の指示。ロケットのように大気圏内を高速で抜けるのではなく、
安全な速度（50 / 100 / 200 m/s）でゆっくり上昇して大気圏（高度100 km）を出て、
真空に出てから軌道速度まで加速する形を数字で詰める。

正直な前提（すべて明記）:
- 上昇は鉛直・定速度（発進と停止の加減速は別に小さく見積もる）。
- 連続して要る力 = その高度の重量 + 空気抵抗。ゆっくりでも重量以上を
  出し続けなければ落ちる。
- 機械的仕事の下限 = 位置エネルギーの増加 + 空気抵抗の仕事。
  推進方式によらず、これより小さいエネルギーでは上がれない（エネルギー保存）。
- 重力損失はロケット工学の Δv 換算（∫g dt）で示す。ゆっくり上がるほど増える。
- 空気抵抗: 指数大気（地表密度1.225 kg/m3、スケールハイト8.5 km）、
  機首を上に向けて上がる想定の正面面積500 m2、抵抗係数0.4。
  感度は小さい（抵抗は重量の1%級以下）ことを結果で確認する。
- 現行設計: 質量50,000 t。エンジン前提（熱200.9 MW・正味138.5 MW）と
  核融合炉登録版の実力（核融合81 MW・発電gross 37 MW・正味+7〜+28 MW、
  DOI 10.5281/zenodo.25011153）の両方で照合する。
- 電磁バリアの対地反発は地面の近く（バリア寸法10 m級の高度）でしか効かない。
  パルス揚力は蓄積分（高性能モジュール1基2.43 TJ）だけである。
- 軌道速度その物は避けられない。安全にできるのは大気圏内の速度と加速度だけ。
- 実機確認は未実施。すべての数字は前提の上での計算である。
"""
import json
import math

MU = 3.986004418e14      # 地球の重力定数 m3/s2
R = 6.371e6              # 地球半径 m
G0 = MU / R**2           # 9.820 m/s2（平均半径での値）
H = 100_000.0            # 目標高度 100 km（カーマン線）
RHO0 = 1.225             # 地表の大気密度 kg/m3
HSCALE = 8_500.0         # スケールハイト m
CD = 0.4                 # 抵抗係数
AREA = 500.0             # 正面面積 m2（機首上向きの想定）
M_SHIP = 50_000_000.0    # 50,000 t

P_ENGINE_NET = 138.5e6   # エンジン前提の正味電力 W
P_FUSION_GROSS = 37e6    # 核融合炉登録版の発電gross W
P_FUSION_NET_LO = 7e6    # 同 正味（下限）
P_FUSION_NET_HI = 28e6   # 同 正味（上限）
E_MODULE = 2.43e12       # 高性能モジュール1基の蓄積 J
M_MODULE_COIL_LO = 8_600_000.0   # コイル構造質量の下限 kg/基（前版の評価）
M_MODULE_COIL_HI = 17_300_000.0


def g(h):
    return MU / (R + h) ** 2


def rho(h):
    return RHO0 * math.exp(-h / HSCALE)


def drag(v, h):
    return 0.5 * rho(h) * v * v * CD * AREA


def ascent(m, v, n=20000):
    """定速度vで0→100km。数値積分（台形）で時間・力・エネルギー・損失を出す。"""
    dh = H / n
    e_pot = MU * m * (1.0 / R - 1.0 / (R + H))     # 位置エネルギー増加（厳密）
    e_drag = 0.0
    dv_grav = 0.0
    dv_drag = 0.0
    for i in range(n):
        h = (i + 0.5) * dh
        d = drag(v, h)
        e_drag += d * dh
        dv_grav += g(h) * dh / v
        dv_drag += (d / m) * dh / v
    t = H / v
    f_start = m * g(0) + drag(v, 0)
    f_top = m * g(H) + drag(v, H)
    p_mech_start = f_start * v      # 発進直後の機械的動力の下限（力×速度）
    p_mech_avg = (e_pot + e_drag) / t
    return dict(v=v, t_s=t, t_min=t / 60, e_pot_TJ=e_pot / 1e12,
                e_drag_GJ=e_drag / 1e9, e_total_TJ=(e_pot + e_drag) / 1e12,
                dv_grav_kms=dv_grav / 1000, dv_drag_ms=dv_drag,
                f_start_MN=f_start / 1e6, f_top_MN=f_top / 1e6,
                drag_start_MN=drag(v, 0) / 1e6,
                p_mech_start_GW=p_mech_start / 1e9, p_mech_avg_GW=p_mech_avg / 1e9)


def orbit(m):
    """高度100kmの円軌道。速度・運動エネルギー・地表静止からの総エネルギー。"""
    r = R + H
    vc = math.sqrt(MU / r)
    e_kin = 0.5 * m * vc**2
    e_pot = MU * m * (1.0 / R - 1.0 / r)
    return dict(vc_kms=vc / 1000, e_kin_TJ=e_kin / 1e12, e_pot_TJ=e_pot / 1e12,
                e_total_TJ=(e_kin + e_pot) / 1e12,
                mj_per_kg=(e_kin + e_pot) / m / 1e6,
                kin_share=e_kin / (e_kin + e_pot))


def main():
    out = {}
    print("=" * 72)
    print("安全な速度による大気圏脱出 ― シミュレーション（2026-12-10）")
    print(f"質量 {M_SHIP/1000:,.0f} t / 地表の重量 {M_SHIP*G0/1e6:.1f} MN / 目標高度100 km")
    print("=" * 72)

    print("\n[1] 定速度上昇プロファイル（50,000 t）")
    rows = []
    for v in (50, 100, 200):
        a = ascent(M_SHIP, v)
        rows.append(a)
        print(f"  {v:3d} m/s: 時間 {a['t_min']:.1f} 分 / 連続推力 発進 {a['f_start_MN']:.1f} MN"
              f" → 100km {a['f_top_MN']:.1f} MN（うち空気抵抗は発進時 {a['drag_start_MN']:.2f} MN）")
        print(f"          位置エネルギー {a['e_pot_TJ']:.1f} TJ + 抵抗の仕事 {a['e_drag_GJ']:.1f} GJ"
              f" = 機械的仕事の下限 {a['e_total_TJ']:.2f} TJ")
        print(f"          重力損失 Δv {a['dv_grav_kms']:.2f} km/s / 抵抗損失 {a['dv_drag_ms']:.1f} m/s")
        print(f"          機械的動力の下限 発進時 {a['p_mech_start_GW']:.1f} GW / 平均 {a['p_mech_avg_GW']:.1f} GW")
    out["ascent_50000t"] = rows

    print("\n[2] 真空での軌道投入（高度100 kmの円軌道）")
    o = orbit(M_SHIP)
    out["orbit_50000t"] = o
    print(f"  軌道速度 {o['vc_kms']:.2f} km/s（避けられない）")
    print(f"  運動エネルギー {o['e_kin_TJ']:.0f} TJ / 位置 {o['e_pot_TJ']:.1f} TJ"
          f" / 合計 {o['e_total_TJ']:.0f} TJ（{o['mj_per_kg']:.1f} MJ/kg、運動が {o['kin_share']*100:.0f}%）")
    print("  → 大気圏を出るのは全体の約3%。仕事の大半は真空での加速にある。")
    for name, p in (("エンジン正味138.5 MW", P_ENGINE_NET), ("核融合gross 37 MW", P_FUSION_GROSS)):
        days = o["e_kin_TJ"] * 1e12 / p / 86400
        print(f"  {name}を損失ゼロで運動エネルギーに変えても、加速だけで {days:.0f} 日かかる。")
    # 電気推進の推力（排気速度50 km/s、効率70%）
    ve, eta = 50_000.0, 0.7
    f_ep = 2 * eta * P_ENGINE_NET / ve
    acc = f_ep / M_SHIP
    print(f"  電気推進の例（排気速度50 km/s・効率70%・138.5 MW）: 推力 {f_ep:,.0f} N、"
          f"50,000 tでは加速度 {acc:.2e} m/s2。重量（{M_SHIP*g(H)/1e6:.0f} MN）は支えられない。")
    print("  高度100 kmで静止してから水平加速する形は、加速の間ずっと重量を支える力が別に要る。")
    print("  低推力で軌道へ入るには、最初から軌道に近い速度で大気圏を出ているか、")
    print("  何か月もかける渦巻き上昇（すでに軌道上にある事が前提）しかない。")
    out["electric_propulsion"] = dict(thrust_N=f_ep, accel_ms2=acc)

    print("\n[3] 現行設計との照合（50,000 t、50 m/s上昇）")
    a50 = rows[0]
    need = a50["p_mech_start_GW"] * 1e9
    for name, p in (("エンジン前提 正味138.5 MW", P_ENGINE_NET),
                    ("核融合炉登録版 発電gross 37 MW", P_FUSION_GROSS),
                    ("核融合炉登録版 正味+28 MW（上限）", P_FUSION_NET_HI),
                    ("核融合炉登録版 正味+7 MW（下限）", P_FUSION_NET_LO)):
        print(f"  {name}: 要る機械的動力の下限 {need/1e9:.1f} GW の {p/need*100:.2f}%"
              f"（約 {need/p:.0f} 分の1）。変換効率100%でも足りない。")
    v_max = P_ENGINE_NET / (M_SHIP * G0)
    print(f"  138.5 MWを損失ゼロで使っても、50,000 tが上がれる速度は秒速 {v_max*100:.1f} cm まで。")
    print(f"  その速度では100 kmに {H/v_max/86400:.0f} 日かかり、しかも重量を支える力の出し方が別に要る")
    print("  （反応推進で浮き続ける動力は排気速度に比例してさらに大きい。翼・気球・構造物で")
    print("   支える場合だけ、この下限に近づける）。")
    n_mod = a50["e_total_TJ"] * 1e12 / E_MODULE
    print(f"  パルス（蓄積2.43 TJ/基）: 100 kmの位置エネルギーだけで約 {n_mod:.0f} 基分。")
    print(f"  ただしコイル構造だけで1基 {M_MODULE_COIL_LO/1000:,.0f}〜{M_MODULE_COIL_HI/1000:,.0f} t あり、")
    print("  基数を増やすと総質量が増えて必要エネルギーが追いかける（前版の発散の結論と同じ）。")
    print("  電磁バリアの対地反発は高度10 m級まで。上昇の支えにはならない。")
    out["check"] = dict(need_GW=need / 1e9, v_max_138MW_ms=v_max, modules_for_potential=n_mod)

    print("\n[4] 成立する規模の逆算（電力で上がれる質量の上限）")
    print("  前提: 機械的動力 = 重量×上昇速度。変換効率100%（理想の下限）と50%の両方。")
    print("  反応推進で浮く場合は排気の運動エネルギーの分だけさらに悪くなる。")
    inv = {}
    for name, p in (("138.5 MW", P_ENGINE_NET), ("37 MW", P_FUSION_GROSS), ("28 MW", P_FUSION_NET_HI)):
        inv[name] = {}
        for v in (50, 100, 200):
            m100 = p / (G0 * v) / 1000
            inv[name][v] = dict(ideal_t=m100, eff50_t=m100 / 2)
            print(f"  {name} / {v:3d} m/s: 理想でも {m100:,.0f} t まで（効率50%で {m100/2:,.0f} t）")
    out["mass_limits"] = inv
    print(f"  参考: 現行モジュールのコイル構造だけで {M_MODULE_COIL_LO/1000:,.0f} t 級。")
    print("  炉とコイル自体が上限を大きく超えるため、この電源のままでは船は閉じない。")

    print("\n[5] 安全な速度が物理的に閉じる構成の条件")
    print("  (a) 翼で支える形（空気吸い込み併用）: 揚力は密度×速度の2乗で決まる。")
    print("      地表で100 m/sで浮く機体が同じ揚力を保つ速度:")
    wing = {}
    for h in (10_000, 20_000, 30_000, 50_000, 80_000):
        v = 100 * math.exp(h / (2 * HSCALE))
        wing[h] = v
        print(f"        高度 {h//1000:3d} km: 約 {v:,.0f} m/s")
    out["wing_speed"] = wing
    print("      → 翼では「ゆっくりしたまま」大気圏を出られない。薄い空気ほど速く飛ぶ必要があり、")
    print("        実際の宇宙往還機の構想が高度とともに加速していくのはこのため。")
    print("        安全にできるのは加速度と加熱の管理であって、速度その物ではない。")
    print("  (b) 気球で支える形: 浮力も密度で決まり、実用は高度30〜40 km級まで。")
    print("      そこから先はロケットが要る（ロックーン方式）。小さい荷物には成立する。")
    print("  (c) 構造物で支える形（テザー・軌道エレベーター・高い塔）: 重量を構造が受け持つので、")
    print("      ゆっくり・安全に・効率よく上がれる唯一の形。動力は重量×速度のままだが、")
    print(f"      地上から供給できる。50,000 tを50 m/sなら約 {need/1e9:.0f} GW 級の地上電源が要り、")
    print("      材料の強さ（現存材料では地球用テザーは未成立）が未解決。物理は閉じるが工学が未到達。")
    print("  (d) 地上側の支援（磁気カタパルト・ビーム送電）: エネルギーを船に積まないので")
    print("      質量の追いかけ合いが消える。カタパルトは低高度で高速になるため安全速度の")
    print("      趣旨とは逆向きで、高地・真空チューブと組んで初めて意味を持つ。")
    print("      ビーム送電は、地上からギガワット級を送れれば中型機の緩上昇が物理的に閉じる")
    print("      （現存技術の実証はキロワット〜メガワット級で、桁が3つ以上足りない）。")
    print("  (e) 推進剤を使う形の重力損失: 50 m/s上昇の重力損失だけで Δv 約"
          f" {rows[0]['dv_grav_kms']:.1f} km/s。")
    for name, isp in (("化学（比推力450秒）", 450), ("核熱（比推力900秒）", 900)):
        ve_r = isp * 9.80665
        dv = rows[0]["dv_grav_kms"] * 1000 + o["vc_kms"] * 1000
        ratio = math.exp(dv / ve_r)
        print(f"      {name}: 軌道までの合計 Δv 約 {dv/1000:.1f} km/s で質量比 約 {ratio:,.0f} 倍 ― 閉じない。")
    print("      ロケットが速く上がるのは好みではなく、ゆっくりだと推進剤が重力に食われるため。")

    print("\n[5b] 規模を下げた例（動力の下限だけで見た場合）")
    examples = {}
    for m_t in (10, 50, 100, 282, 1000):
        m = m_t * 1000.0
        p50 = m * G0 * 50 / 1e6
        oo = orbit(m)
        examples[m_t] = dict(p50_MW=p50, orbit_TJ=oo["e_total_TJ"])
        print(f"  {m_t:5d} t: 50 m/s上昇の機械的動力の下限 {p50:,.1f} MW /"
              f" 軌道までの総エネルギー {oo['e_total_TJ']:.2f} TJ")
    out["small_examples"] = examples
    print("  ただし、これは重量を支える仕組み（翼・浮力・構造物・十分な推力）が別に成立し、")
    print("  電源自体の質量が船の中に収まる場合だけの話である。現行の炉とコイルは収まらない。")

    print("\n[6] 結論の数字")
    print(f"  100 kmまで: 50 m/sで {rows[0]['t_min']:.0f} 分 / 100 m/sで {rows[1]['t_min']:.0f} 分 /"
          f" 200 m/sで {rows[2]['t_min']:.0f} 分。時間その物は短い。")
    print(f"  壁は時間ではなく動力と力: 50,000 tでは連続 {rows[0]['f_start_MN']:.0f} MN 級の力と"
          f" {rows[0]['p_mech_start_GW']:.0f}〜{rows[2]['p_mech_start_GW']:.0f} GW の機械的動力が要り、")
    print("  現行電源（138.5 MW / 37 MW）とは2〜3桁違う。")
    print("  安全な速度の上昇が閉じるのは、重量を構造物か浮力か翼が受け持つか、")
    print("  エネルギーを地上から送るか、船を数十〜数百トン級まで小さくして電源を軽くするか、")
    print("  のいずれか。軌道速度7.8 km/sと、その運動エネルギー（全体の約97%）は避けられない。")

    print("\nJSON:")
    print(json.dumps(out, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
