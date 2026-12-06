# -*- coding: utf-8 -*-
"""
新規開発B: 中子式量子化器

既存技術で合わなかったピース:
  中子式 Z(x) = Zmax * (Χ*x) / (1 + Χ*x) は、無限の入力範囲 [0, ∞) を
  有限の範囲に写す関数として記録にあるが、それを「値を符号化する部品」
  として動かす形は既存の記録にも既存技術の標準部品にもなかった。
  （近い既存技術に μ-law 圧伸があるが、式そのものが中子式とは違う。）

そこで、中子式をそのまま量子化器（圧伸器）として実装した:
  符号化: q = round( Zmax * (Χ*x) / (1 + Χ*x) )   (0 <= q <= Zmax)
  復号  : t = q / Zmax,  x' = t / (Χ * (1 - t))   (q = Zmax は飽和域)
小さい値では細かく、大きい値では粗く量子化される（圧伸特性）。
誤差を実測して、届く範囲を正直に示す。
"""
import math

ZMAX = 255          # 符号は 0..255 の256段（8ビット）
CHI = 1.0 / 16.0    # 圧縮の強さを決める係数 Χ

def encode(x: float) -> int:
    if x < 0:
        raise ValueError('x must be >= 0')
    return int(round(ZMAX * (CHI * x) / (1.0 + CHI * x)))

def decode(q: int) -> float:
    if q >= ZMAX:
        return math.inf  # 飽和域: これ以上は区別できない
    t = q / ZMAX
    return t / (CHI * (1.0 - t))

def saturation_point() -> float:
    """q が ZMAX に達し始める x（これ以上は1つの符号に潰れる）。"""
    # ZMAX * (CHI x)/(1+CHI x) >= ZMAX - 0.5 となる最小の x
    t = (ZMAX - 0.5) / ZMAX
    return t / (CHI * (1.0 - t))

def measure(limit: int):
    worst = 0.0
    sat = 0
    for x in range(limit + 1):
        q = encode(x)
        xr = decode(q)
        if math.isinf(xr):
            sat += 1
            continue
        err = abs(xr - x) / max(1, x)
        worst = max(worst, err)
    return worst, sat

if __name__ == '__main__':
    print(f'Zmax={ZMAX}, Χ={CHI}, 飽和開始 x ≈ {saturation_point():,.0f}')
    for limit in [10, 100, 1000, 10000, 100000]:
        worst, sat = measure(limit)
        print(f'  x in [0, {limit:>6,}]: 飽和 {sat} 件, 非飽和域の最大相対誤差 {worst:.3%}')
    # 量子化の段の粗さの例
    for x in [0, 1, 2, 5, 10, 50, 100, 500, 1000, 5000]:
        q = encode(x)
        print(f'  x={x:>6,} -> q={q:>3} -> x\'={decode(q)}')
