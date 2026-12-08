# -*- coding: utf-8 -*-
"""
振り子エンジン: 順向きトルクコンバーター1基 + 逆向きトルクコンバーター4基 直列連結
第6段の統合条件(ウォーム出力軸)を土台に、第7段の1基あたり前提で計算する。
"""
import math

# 土台(第6段 統合条件: ウォーム出力軸)
base_rpm = 44.8        # rpm
base_torque = 0.0332   # N·m
base_power = base_torque * base_rpm * 2 * math.pi / 60  # W (≒0.1557)

# 1基あたりの前提(第7段)
FWD = {"torque_ratio": 1.13, "efficiency": 0.847}
FWD["speed_ratio"] = FWD["efficiency"] / FWD["torque_ratio"]

REV = {
    "楽観値": {"torque_ratio": 1.00, "speed_ratio": 0.70, "efficiency": 0.70},
    "標準値": {"torque_ratio": 0.95, "speed_ratio": 0.58, "efficiency": 0.551},
}
N_REV = 4

def chain(stages):
    """stages: [(torque_ratio, speed_ratio, efficiency), ...] 直列連結の合成"""
    tr = sr = ef = 1.0
    for t, s, e in stages:
        tr *= t; sr *= s; ef *= e
    return tr, sr, ef

def output(tr, sr, ef):
    torque = base_torque * tr
    rpm = base_rpm * sr
    power = base_power * ef
    return torque, rpm, power

lines = []
lines.append("振り子エンジン 順向き1基＋逆向き4基 直列連結シミュレーション結果")
lines.append("土台(第6段 統合条件・ウォーム出力軸): %.1f rpm / %.4f N·m / %.4f W" % (base_rpm, base_torque, base_power))
lines.append("前提(1基あたり・第7段): 順向き トルク比1.13 効率0.847 / 逆向き 楽観値 トルク比1.00 速度比0.70 効率0.70、標準値 トルク比0.95 速度比0.58 効率0.551")
lines.append("")

# 順向き1基だけ
f = (FWD["torque_ratio"], FWD["speed_ratio"], FWD["efficiency"])
tr, sr, ef = chain([f])
tq, rp, pw = output(tr, sr, ef)
lines.append("【比較】順向き1基だけ")
lines.append("  トルク増幅率 %.3f 倍 / 効率 %.3f" % (tr, ef))
lines.append("  出力軸: トルク %.4f N·m / 回転数 %.2f rpm / 仕事率 %.4f W" % (tq, rp, pw))
fwd_only = (tr, ef, tq, rp, pw)
lines.append("")

# 順向き1基 + 逆向き4基
for name, rev in REV.items():
    r = (rev["torque_ratio"], rev["speed_ratio"], rev["efficiency"])
    tr, sr, ef = chain([f] + [r] * N_REV)
    tq, rp, pw = output(tr, sr, ef)
    lines.append("【連結】順向き1基＋逆向き4基 直列(%s)" % name)
    lines.append("  トルク増幅率 %.3f 倍 / 効率 %.4f" % (tr, ef))
    lines.append("  出力軸: トルク %.4f N·m / 回転数 %.2f rpm / 仕事率 %.4f W" % (tq, rp, pw))
    lines.append("  順向き1基だけとの比: トルク %.3f 倍 / 回転数 %.3f 倍 / 仕事率 %.3f 倍" % (tq / fwd_only[2], rp / fwd_only[3], pw / fwd_only[4]))
    lines.append("")

text = "\n".join(lines)
print(text)
with open("/home/hatch/workspace/your_files/振り子エンジン・順向き1基と逆向き4基の連結シミュレーション結果-2026-12-09.txt", "w", encoding="utf-8") as fh:
    fh.write(text + "\n")
