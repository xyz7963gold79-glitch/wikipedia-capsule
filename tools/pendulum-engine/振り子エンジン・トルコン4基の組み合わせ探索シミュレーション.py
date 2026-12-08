# -*- coding: utf-8 -*-
"""
振り子エンジン(回生型システムドライブ)
トルクコンバーター4基の連結組み合わせ探索シミュレーション

土台(第7段と同じ):
  ウォーム出力軸 44.8 rpm / トルク 0.0332 N·m / 仕事率 0.1557 W

トルクコンバーター1基の前提(第7段と同じ):
  順向き        : トルク比 1.13 / 速度比 0.7496 (=0.847/1.13) / 効率 0.847
  逆向き(楽観値): トルク比 1.00 / 速度比 0.70 / 効率 0.70
  逆向き(標準値): トルク比 0.95 / 速度比 0.58 / 効率 0.551

接続の前提:
  直列: 各基のトルク比・速度比・効率を掛け合わせる。
  並列: 入力トルクと流量(仕事率)は各基へ均等に配分され、各基は同じ入力
        回転数で回る。出力は同じ回転数で1軸に合流し、トルクは合算される
        (合流損失なしと仮定)。このため同一機種の並列では、全体のトルク比・
        速度比・効率は1基分と等しくなる。
        順向きと逆向きを混ぜた並列は、出力回転数が基ごとに異なり1軸に
        合流できないため、列挙から除く。
  2直列×2並列: 2分岐へ入力を均等配分し、各分岐は2基直列。分岐同士は
        同じ構成とし、出力は1軸に合流(合流損失なしと仮定)。
  2並列×2直列: 並列対を1段とし、2段を直列に連結。各段の並列対は同一
        機種で構成する。
"""

W_IN_RPM = 44.8
T_IN = 0.0332
P_IN = 0.1557

FWD = {"tr": 1.13, "sr": 0.847 / 1.13, "eff": 0.847}
REV_OPT = {"tr": 1.00, "sr": 0.70, "eff": 0.70}
REV_STD = {"tr": 0.95, "sr": 0.58, "eff": 0.551}


def combine(units):
    """直列連結した単位群の (トルク比, 速度比, 効率)"""
    tr = sr = eff = 1.0
    for u in units:
        tr *= u["tr"]
        sr *= u["sr"]
        eff *= u["eff"]
    return tr, sr, eff


def result(name, variant, tr, sr, eff):
    return {
        "name": name,
        "variant": variant,
        "tr": tr,
        "eff": eff,
        "torque": T_IN * tr,
        "rpm": W_IN_RPM * sr,
        "power": P_IN * eff,
    }


rows = []

# --- 全直列: 向き配分 4順 / 3順1逆 / 2順2逆 / 1順3逆 / 4逆 ---
for n_fwd in (4, 3, 2, 1, 0):
    n_rev = 4 - n_fwd
    if n_fwd == 0:
        label = "全直列 4逆"
    elif n_rev == 0:
        label = "全直列 4順"
    else:
        label = "全直列 {}順{}逆".format(n_fwd, n_rev)
    if n_rev == 0:
        tr, sr, eff = combine([FWD] * 4)
        rows.append(result(label, "-", tr, sr, eff))
    else:
        for vname, rev in (("楽観値", REV_OPT), ("標準値", REV_STD)):
            tr, sr, eff = combine([FWD] * n_fwd + [rev] * n_rev)
            rows.append(result(label, vname, tr, sr, eff))

# --- 全並列: 同一機種のみ (4順 / 4逆) ---
rows.append(result("全並列 4順", "-", FWD["tr"], FWD["sr"], FWD["eff"]))
for vname, rev in (("楽観値", REV_OPT), ("標準値", REV_STD)):
    rows.append(result("全並列 4逆", vname, rev["tr"], rev["sr"], rev["eff"]))

# --- 混合: 分岐/段の構成 (順,順)=4順 / (順,逆)=2順2逆 / (逆,逆)=4逆 ---
for topo in ("2直列×2並列", "2並列×2直列"):
    for alloc, pair in (("4順", ("F", "F")), ("2順2逆", ("F", "R")), ("4逆", ("R", "R"))):
        label = "{} {}".format(topo, alloc)
        if "R" not in pair:
            tr, sr, eff = combine([FWD, FWD])
            rows.append(result(label, "-", tr, sr, eff))
        else:
            for vname, rev in (("楽観値", REV_OPT), ("標準値", REV_STD)):
                units = [FWD if p == "F" else rev for p in pair]
                tr, sr, eff = combine(units)
                rows.append(result(label, vname, tr, sr, eff))

rows.sort(key=lambda r: (-r["power"], -r["tr"]))

print("振り子エンジン(回生型システムドライブ)")
print("トルクコンバーター4基の組み合わせ探索シミュレーション結果")
print("土台: ウォーム出力軸 44.8 rpm / トルク 0.0332 N·m / 仕事率 0.1557 W")
print("TC1基の前提: 順向き トルク比1.13・速度比0.7496・効率0.847 / "
      "逆向き 楽観値 1.00・0.70・0.70、標準値 0.95・0.58・0.551")
print("並列の前提: 入力トルクと流量は均等配分、各基は同じ入力回転数、"
      "出力は同回転数で1軸に合流しトルク合算(合流損失なしと仮定)。")
print("順逆混合の並列は出力回転数が基ごとに異なり合流できないため除く。")
print()
header = "{:<22} {:<6} {:>8} {:>7} {:>12} {:>12} {:>12}".format(
    "組み合わせ", "逆向き前提", "トルク増幅率", "効率", "出力トルク(N·m)", "出力回転数(rpm)", "出力仕事率(W)")
print(header)
print("-" * len(header))
for r in rows:
    print("{:<22} {:<6} {:>8.4f} {:>7.4f} {:>12.4f} {:>12.2f} {:>12.4f}".format(
        r["name"], r["variant"], r["tr"], r["eff"], r["torque"], r["rpm"], r["power"]))
print()
best = rows[0]
print("最も出力仕事率が大きい組み合わせ: {}".format(best["name"]))
print("  トルク増幅率 {:.4f}倍 / 効率 {:.4f} / 出力トルク {:.4f} N·m / "
      "出力回転数 {:.2f} rpm / 出力仕事率 {:.4f} W".format(
          best["tr"], best["eff"], best["torque"], best["rpm"], best["power"]))
print("  (入力仕事率 0.1557 W に対する割合 {:.1f}%)".format(best["power"] / P_IN * 100))
second = rows[1]
print("次点: {} (逆向き前提 {})".format(second["name"], second["variant"]))
print("  トルク増幅率 {:.4f}倍 / 効率 {:.4f} / 出力トルク {:.4f} N·m / "
      "出力回転数 {:.2f} rpm / 出力仕事率 {:.4f} W".format(
          second["tr"], second["eff"], second["torque"], second["rpm"], second["power"]))
print("  最良との差: 仕事率 {:.4f} W (次点が {:.1f}% 小さい) / "
      "トルク増幅率は次点が {:.4f}倍 大きい".format(
          best["power"] - second["power"],
          (best["power"] - second["power"]) / best["power"] * 100,
          second["tr"] - best["tr"]))
tmax = max(rows, key=lambda r: r["tr"])
print("トルク増幅率が最大の組み合わせ: {} (逆向き前提 {}) "
      "= {:.4f}倍 / 効率 {:.4f} / 出力仕事率 {:.4f} W".format(
          tmax["name"], tmax["variant"], tmax["tr"], tmax["eff"], tmax["power"]))
print("注: どの組み合わせでも出力仕事率は入力仕事率 0.1557 W を超えない。"
      "増幅できるのはトルクであり、その場合は回転数と仕事率が下がる。")
