# -*- coding: utf-8 -*-
"""
新規開発A: クウタル四値代数（素子レベルの演算表）

既存技術で合わなかったピース:
  クウタルの4値は、0=1（重なり）と Z（総和＝すべて）を含む。
  既存の4値論理（ベルナップの4値論理）は T / F / Both / Neither で、
  第4の値が Neither（どちらでもない）であり、クウタルの Z（総和）とは違う。
  また VHDL の 'X' は演算の体系を持たない。

そこで本モジュールでは、素子レベルの3値 {0, 1, B(=0=1)} に演算を定義し、
Z は素子の値ではなく「ブロック全体の総和」として別階層で扱う形に開発した。
素子レベルの演算表は、順序 0 < B < 1 の鎖（ラティス）に基づく:
  AND = 小さい方 (min), OR = 大きい方 (max), NOT: 0<->1, B は不動。
これはベルナップ論理の Both を含む部分 {F, Both, T} の演算と一致する
（既存の論理と矛盾しない形で取り込んだ）。新しい部分は:
  - 第4の値 Z を「総和」としてブロック階層に置いたこと
  - 総和演算 total() が Zトークン（個数＋要約）を返すこと（カプセルとの接続）
"""
import hashlib
import itertools

ZERO, BOTH, ONE = 0, 1, 2  # 内部表現: 0 -> 0, B(=0=1) -> 1, 1 -> 2 の順序値
NAMES = {ZERO: '0', BOTH: '0=1', ONE: '1'}
ORDER = [ZERO, BOTH, ONE]

def k_not(a):
    return {ZERO: ONE, BOTH: BOTH, ONE: ZERO}[a]

def k_and(a, b):
    return min(a, b)

def k_or(a, b):
    return max(a, b)

def total(symbols):
    """ブロックの総和 = Zトークン（個数と要約）。素子値ではなくブロック階層の値。"""
    body = ''.join(NAMES[s] for s in symbols)
    digest = hashlib.sha256(body.encode()).digest()[:2]
    return ('Z', len(symbols), digest)

def table(op, name):
    print(f"--- {name} ---")
    if op is k_not:
        for a in ORDER:
            print(f"  NOT {NAMES[a]} = {NAMES[op(a)]}")
    else:
        head = '       ' + '  '.join(f"{NAMES[b]:>4}" for b in ORDER)
        print(head)
        for a in ORDER:
            row = '  '.join(f"{NAMES[op(a, b)]:>4}" for b in ORDER)
            print(f"  {NAMES[a]:>4} {row}")

def check_laws():
    ok = True
    for a, b, c in itertools.product(ORDER, repeat=3):
        # ド・モルガン
        ok &= k_not(k_and(a, b)) == k_or(k_not(a), k_not(b))
        ok &= k_not(k_or(a, b)) == k_and(k_not(a), k_not(b))
        # 結合則
        ok &= k_and(k_and(a, b), c) == k_and(a, k_and(b, c))
        ok &= k_or(k_or(a, b), c) == k_or(a, k_or(b, c))
        # 吸収則
        ok &= k_and(a, k_or(a, b)) == a
        ok &= k_or(a, k_and(a, b)) == a
    for a in ORDER:
        ok &= k_and(a, a) == a and k_or(a, a) == a  # 冪等
        ok &= k_not(k_not(a)) == a                  # 二重否定
    return ok

if __name__ == '__main__':
    table(k_not, 'NOT')
    table(k_and, 'AND (min)')
    table(k_or, 'OR (max)')
    print('laws (De Morgan / assoc / absorption / idempotent / double-neg):', check_laws())
    blk = [ZERO, ONE, BOTH, ONE]
    print('total([0, 1, 0=1, 1]) =', total(blk))
