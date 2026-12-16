# -*- coding: utf-8 -*-
"""Z変換エンジン（zengine）の自動テスト。

実行: python3 run_tests.py （このフォルダの1つ上）。

中核の確認は「可逆性」: 変換の往路と復路が一致し、復元した全体が
元の全体と一致する事（Ζ=(0~∞)）。封印の照合、入れ子、Vault との
つなぎも確かめる。
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from zengine import (  # noqa: E402  （zengine の初期化が kuutaru の置き場所を案内する）
    CompressLayer, Context, EncryptLayer, FormatError, QuaternaryLayer,
    SealError, ZEngine, ZEngineError, ZPackage,
)
from kuutaru import Vault, crypto  # noqa: E402

KEY = crypto.generate_key()

CASES = {
    "empty": b"",
    "one": b"x",
    "text": "雨はどうして降るのですか。空気が上空で冷えると雲ができます。".encode() * 50,
    "binary": bytes(range(256)) * 40,
    "random": os.urandom(200_000),
    "mixed": (b"abc" * 30_000) + os.urandom(70_000) + (b"z" * 90_000),
}


def _full_engine():
    return ZEngine(
        layers=[QuaternaryLayer(), CompressLayer(), EncryptLayer(KEY)],
        context=Context(source="test", conditions={"stage": "unit"},
                        restrictions=["軍事目的の利用は不可"]),
    )


def _expect(exc, fn):
    try:
        fn()
    except exc:
        return
    raise AssertionError(f"{exc.__name__} が投げられませんでした")


def test_roundtrip_full_stack():
    """全層を通した往復の一致（Ζ=(0~∞)）。"""
    eng = _full_engine()
    for name, data in CASES.items():
        pkg = eng.transform(data)
        back = eng.untransform(pkg)
        assert back == data, f"roundtrip mismatch: {name}"
        # 直列化（ドット）を経ても同じ。
        pkg2 = ZPackage.from_bytes(pkg.to_bytes())
        assert eng.untransform(pkg2) == data, f"serialized mismatch: {name}"


def test_roundtrip_each_layer_and_orders():
    """層の単体と、並び順を変えた組み合わせでも往復が一致する。"""
    stacks = [
        [],
        [QuaternaryLayer()],
        [CompressLayer()],
        [EncryptLayer(KEY)],
        [CompressLayer(), QuaternaryLayer()],
        [EncryptLayer(KEY), CompressLayer()],
        [QuaternaryLayer(), QuaternaryLayer()],
    ]
    for layers in stacks:
        eng = ZEngine(layers=layers)
        for name, data in CASES.items():
            assert eng.untransform(eng.transform(data)) == data, \
                f"stack {[l.name for l in layers]} case {name}"


def test_quaternary_layer_shape():
    """四値層: 出力は入力の4倍、シンボルは 0..3 のみ、復路で戻る。"""
    layer = QuaternaryLayer()
    data = bytes(range(256))
    enc = layer.forward(data)
    assert len(enc) == len(data) * 4
    assert max(enc) <= 3
    assert layer.inverse(enc) == data
    _expect(ZEngineError, lambda: layer.inverse(b"\x04\x00\x00\x00"))
    _expect(ZEngineError, lambda: layer.inverse(b"\x00\x00"))


def test_compress_layer_multiblock():
    """圧縮層: 複数ブロック（64KiB超）・圧縮の効く部分と効かない
    部分の混在でも往復が一致する。"""
    layer = CompressLayer()
    for name, data in CASES.items():
        assert layer.inverse(layer.forward(data)) == data, name
    small = layer.forward(b"a" * 1000)
    assert len(small) < 1000  # 効くデータは小さくなる
    rnd = os.urandom(1000)
    framed = layer.forward(rnd)
    assert layer.inverse(framed) == rnd  # 効かないデータはそのまま通る


def test_seal_tamper_detection():
    """封印: ペイロード改変・マニフェスト改変は照合で落ちる。"""
    eng = _full_engine()
    pkg = eng.transform(b"hello z-engine" * 100)
    # ペイロードを1バイト書き換える。
    bad = bytearray(pkg.payload)
    bad[0] ^= 0xFF
    _expect(SealError, lambda: eng.untransform(ZPackage(pkg.manifest, bytes(bad))))
    # マニフェストの記録（入力ハッシュ）を書き換える。
    import copy
    m2 = copy.deepcopy(pkg.manifest)
    m2["input"]["sha256"] = "0" * 64
    _expect(SealError, lambda: eng.untransform(ZPackage(m2, pkg.payload)))
    # 文脈（条件）を書き換える。
    m3 = copy.deepcopy(pkg.manifest)
    m3["context"]["conditions"]["stage"] = "forged"
    _expect(SealError, lambda: eng.untransform(ZPackage(m3, pkg.payload)))


def test_layer_mismatch_and_wrong_key():
    """層構成の違うエンジンでは解けない。鍵が違えば復号で落ちる。"""
    eng = _full_engine()
    pkg = eng.transform(b"data" * 100)
    other = ZEngine(layers=[CompressLayer()])
    _expect(ZEngineError, lambda: other.untransform(pkg))
    eng_enc = ZEngine(layers=[EncryptLayer(KEY)])
    pkg2 = eng_enc.transform(b"secret" * 10)
    wrong = ZEngine(layers=[EncryptLayer(crypto.generate_key())])
    _expect(Exception, lambda: wrong.untransform(pkg2))


def test_nesting():
    """入れ子 M(1), M(2): 段を重ねても、逆にたどれば元に戻る。"""
    eng = _full_engine()
    data = CASES["text"]
    p1 = eng.transform(data)          # M(1)
    p2 = eng.wrap(p1)                 # M(2)
    p3 = eng.wrap(p2)                 # M(3)
    assert eng.unwrap(p3).to_bytes() == p2.to_bytes()
    assert eng.unwrap(p2).to_bytes() == p1.to_bytes()
    assert eng.untransform(p1) == data


def test_context_recorded():
    """文脈Χ（出典・条件・制限）がマニフェストへ記録される。"""
    eng = _full_engine()
    pkg = eng.transform(b"abc")
    ctx = pkg.manifest["context"]
    assert ctx["source"] == "test"
    assert ctx["conditions"] == {"stage": "unit"}
    assert ctx["restrictions"] == ["軍事目的の利用は不可"]
    assert [l["name"] for l in pkg.manifest["layers"]] == \
        ["quaternary", "compress", "encrypt"]
    assert pkg.manifest["layers"][2]["key_hint"] == crypto.key_hint(KEY)
    assert pkg.seal == pkg.manifest["seal"]


def test_package_format_errors():
    _expect(FormatError, lambda: ZPackage.from_bytes(b"short"))
    _expect(FormatError, lambda: ZPackage.from_bytes(b"XXXX\x01\x00\x00\x00\x00"))


def test_vault_integration():
    """ドットを kuutaru.Vault へ出典・証明つきで格納し、戻せる。"""
    eng = _full_engine()
    data = CASES["mixed"]
    pkg = eng.transform(data)
    vault = Vault(tempfile.mkdtemp(prefix="zengine-test-"))
    receipt = pkg.store_in_vault(vault, "zpkg-1")
    assert receipt["name"] == "zpkg-1"
    loaded, report = ZPackage.load_from_vault(vault, "zpkg-1")
    assert report["verified"] is True
    assert eng.untransform(loaded) == data
    cert = vault.prove("zpkg-1")
    assert cert["verification"]["all_replicas_ok"] is True


def main():
    tests = [(k, v) for k, v in sorted(globals().items())
             if k.startswith("test_") and callable(v)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"ok   {name}")
        except Exception as e:  # noqa: BLE001
            failed += 1
            print(f"FAIL {name}: {type(e).__name__}: {e}")
    print(f"{len(tests) - failed}/{len(tests)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
