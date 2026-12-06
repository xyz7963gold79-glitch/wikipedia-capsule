# -*- coding: utf-8 -*-
"""
4値（PAM4）と2値（PAM2）の雑音余裕の比較シミュレーション

クウタル四値を、既存技術の4レベル信号（PAM4: 高速有線通信で実用化済みの方式）に
写した場合の、雑音に対する弱さを実測する。記録（スレッド5）で論点化された
「4つだと2つより分けにくい。4つの間距離をどう保つか」を数値で確かめるためのもの。

条件: 平均電力をそろえたAWGN（加算性白色ガウス雑音）チャネル。
判定は最も近いレベルへの量子化。シンボル誤り率（SER）を測る。
"""
import numpy as np

rng = np.random.default_rng(7)
N = 400_000

def ser(levels, snr_db):
    # 平均電力1に正規化したレベル配置
    x = np.arange(levels, dtype=float)
    lev = (x - (levels - 1) / 2.0)
    lev = lev / np.sqrt(np.mean(lev ** 2))
    idx = rng.integers(0, levels, N)
    tx = lev[idx]
    p_noise = 10 ** (-snr_db / 10.0)  # 信号平均電力=1
    rx = tx + rng.normal(0, np.sqrt(p_noise), N)
    dec = np.argmin(np.abs(rx[:, None] - lev[None, :]), axis=1)
    return float(np.mean(dec != idx))

print("SNR(dB)  PAM2(2値) SER     PAM4(4値) SER")
for snr in [4, 6, 8, 10, 12, 14, 16, 18, 20]:
    s2 = ser(2, snr)
    s4 = ser(4, snr)
    print(f"{snr:5d}   {s2:12.3e}   {s4:12.3e}")
