# zengine ― Z方程式の変換アーキテクチャエンジン

Z方程式【{(0~∞)×Χ}≦∞】=Ζ を、多重多層圧縮処理技術工学（情報処理工学の一分野であり、数学ではない。2026-12-17、著者・岡崎幸雄の確定）の枠組みで、「データが層を通る時に形を変える変換」の仕組みとして実装したPythonライブラリ。無償提供（CC BY 4.0）。

設計の土台は「多重多層圧縮処理技術工学としての再解釈 ― Z方程式を中心に」。定式との対応と設計の詳細は [docs/設計.md](docs/設計.md) にある。本ライブラリは、式が技術を証明するものでも、技術が式を実証するものでもない。

## 仕組み

- 変換は、順序を持った「層」の列として組み立てる。各層は往路と復路の対を持ち、可逆である事が採用の条件。
- 層のカタログ：四値符号化層（kuutaru.codec の定義に拠る）、適応圧縮層（同 codec）、暗号化層（kuutaru.crypto の AES-256-GCM）。自作の暗号・独自の圧縮は作らない。
- 変換には文脈（Context：出典・条件・制限）を添える。文脈は封印マニフェストへ記録され、書き換えは照合で落ちる。
- 結果は「パッケージ（ドット）」という単位に束ねる：封印マニフェスト＋変換後のバイト列。復元は封印の照合を通った時だけ行い、復元した全体が元の全体と一致する事（Ζ=(0~∞)）を全体ハッシュで確かめる。
- パッケージの直列化バイト列は、次の変換の入力（入れ子）にも、kuutaru.Vault への出典・証明つき格納にも使える。

## 使い方

```python
from zengine import (ZEngine, Context, QuaternaryLayer,
                     CompressLayer, EncryptLayer)
from kuutaru import crypto

key = crypto.generate_key()
engine = ZEngine(
    layers=[QuaternaryLayer(), CompressLayer(), EncryptLayer(key)],
    context=Context(source="手元の文書",
                    conditions={"用途": "保管"},
                    restrictions=["軍事目的の利用は不可"]),
)

pkg = engine.transform(b"hello")     # 変換（封印つき）
blob = pkg.to_bytes()                # ドット（直列化）
back = engine.untransform(pkg)       # 復元 -> b"hello"

inner = engine.transform(b"hello")   # 入れ子
outer = engine.wrap(inner)
assert engine.untransform(engine.unwrap(outer)) == b"hello"
```

kuutaru が import できない環境では、隣の `kuutaru-python/src` を自動で探す。それ以外では `pip install` した kuutaru を使う。

## テスト

```text
python3 run_tests.py
```

自動テスト10件：全層を通した往復の一致（可逆性）、層の単体と組み合わせ、封印の改変検出、入れ子、Vault との連携など。作成環境（このVM）で全件合格を実走確認した。実機での確認は未実施。

既存システム（クウタル・メガクラウド／kuutaru／十諦論・十識エンジン／ハルカ／ブルーウィング8）との互換性点検は `python3 compat_check.py`（6件、同じく全件合格を実走確認）。

## 正直な線引き

- 四値層はシンボルを1バイトずつに展開するため、出力は入力の4倍に膨らむ。量を減らす層ではない。減るのは適応圧縮が効いた分だけであり、データ依存。
- 暗号化層は流れ全体を一括処理する。大きなデータの逐次処理は kuutaru.Vault の領分であり、組み合わせる形が本筋（未実装の逐次変換は申し送り）。
- 封印は SHA-256 に基づく破損・改変の検出であり、電子署名ではない。
- 依存は Python 標準ライブラリと kuutaru。暗号化を使う時だけ cryptography が必要。

## 関連

- Z方程式（Z式）― 定義と記号の意味：https://github.com/xyz7963gold79-glitch/wikipedia-capsule/tree/main/z-formula
- クウタル技術Pythonライブラリ「kuutaru」：https://github.com/xyz7963gold79-glitch/wikipedia-capsule/tree/main/kuutaru-python
- クウタル技術（DOI 10.5281/zenodo.24908604）／クウタル・メガクラウド v0.4.0（DOI 10.5281/zenodo.25222059）

## 作成について

本ライブラリは、AI（Muse）の支援により作成した。内容の主張と最終的な責任は著者（岡崎幸雄）にある。
