# -*- coding: utf-8 -*-
"""既存システムとの互換性点検（実走確認）。

実行: python3 compat_check.py

代表の決め（2026-12-17）により、変換アーキテクチャエンジン
（zengine）は既存システムとの整合を必須とする。ここでは、つなぎ目
（記録と出典の形式、カプセル形式、エンジンの呼び出し方）が揃って
いるかを、実物を動かして確かめる。

対象: クウタル・メガクラウド／kuutaruライブラリ／十諦論・十識
エンジン／ハルカ／ブルーウィング8。
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "src"))
sys.path.insert(0, os.path.expanduser("~/workspace/kuutaru-python/src"))
sys.path.insert(0, os.path.expanduser("~/workspace/kuutaru-megacloud"))
sys.path.insert(0, os.path.expanduser("~/workspace/jutai-large"))

from zengine import (  # noqa: E402
    CompressLayer, Context, EncryptLayer, QuaternaryLayer, ZEngine, ZPackage,
)
from kuutaru import Vault, capsule as k_capsule, codec as k_codec, crypto  # noqa: E402
from kuutaru_megacloud import MegaCloud  # noqa: E402
from kuutaru_megacloud import codec as mc_codec  # noqa: E402

RESULTS = []


def check(name, fn):
    try:
        detail = fn()
        RESULTS.append((name, True, detail or ""))
        print(f"ok   {name} {detail or ''}")
    except Exception as e:  # noqa: BLE001
        RESULTS.append((name, False, f"{type(e).__name__}: {e}"))
        print(f"FAIL {name}: {type(e).__name__}: {e}")


def _engine():
    return ZEngine(
        layers=[QuaternaryLayer(), CompressLayer(),
                EncryptLayer(crypto.generate_key())],
        context=Context(source="compat-check", conditions={"check": "2026-12-17"}),
    )


# ---------- 1. 符号化の定義の一致（kuutaru ⇔ メガクラウド） ----------

def c_codec_definitions():
    assert k_codec.SYMBOLS_PER_BLOCK == mc_codec.SYMBOLS_PER_BLOCK == 262144
    for data in (b"", b"a", bytes(range(256)) * 10, os.urandom(1000)):
        n = k_codec.symbol_count_of(len(data))
        assert n == mc_codec.symbol_count_of(len(data))
        assert k_codec.z_token(data, n) == mc_codec.z_token(data, n)
        assert mc_codec.check_z(data, k_codec.z_token(data, n))
    return "（Zトークン・シンボル数・ブロック境界が同一定義）"


# ---------- 2. kuutaru Vault（カプセル形式 KCP2）との整合 ----------

def c_vault_capsule_format():
    eng = _engine()
    pkg = eng.transform(b"capsule format check" * 100)
    vault = Vault(tempfile.mkdtemp(prefix="zengine-compat-"))
    pkg.store_in_vault(vault, "pkg")
    # ノードに置かれた実カプセルを kuutaru.capsule で直接照合する。
    seen = 0
    for node in vault.nodes:
        for cid in node.list_ids():
            blob = node.get(cid)
            ok, _, root, nb, bad = k_capsule.verify_capsule(blob)
            assert ok, f"capsule {cid} verify failed (bad={bad})"
            seen += 1
    assert seen >= 1
    cert = vault.prove("pkg")
    assert cert["certificate"] == "kuutaru-proof/1"
    assert cert["verification"]["all_replicas_ok"] is True
    return f"（実カプセル{seen}件を形式照合、証明書 kuutaru-proof/1）"


# ---------- 3. クウタル・メガクラウドとの整合 ----------

def c_megacloud_roundtrip():
    eng = _engine()
    data = "メガクラウドとの往復確認。出典つきで格納し、検証つきで取り出す。".encode() * 30
    pkg = eng.transform(data)
    mc = MegaCloud(tempfile.mkdtemp(prefix="zengine-compat-mc-"))
    receipt = mc.put("zpkg", pkg.to_bytes(), source="zengine compat-check")
    assert receipt["name"] == "zpkg"
    blob, report = mc.get("zpkg")
    assert report["verified"] is True
    assert blob == pkg.to_bytes()
    assert eng.untransform(ZPackage.from_bytes(blob)) == data
    cert = mc.prove("zpkg")
    assert cert["verification"]["all_replicas_ok"] is True
    # 逆方向: メガクラウドに生で格納したデータも、zengine を通して戻る。
    raw = os.urandom(50_000)
    mc.put("raw", raw, source="megacloud raw")
    got, _ = mc.get("raw")
    assert eng.untransform(eng.transform(got)) == raw
    return "（双方向のデータ往復と証明が一致）"


# ---------- 4. 十諦論・十識エンジンとの整合 ----------

def c_jutai_interop():
    from jutai_engine import JutaiEngine
    from jutai_engine.jushiki import build_reaction_frame, build_trace
    stages = JutaiEngine.stages()
    assert stages  # 段の対応表（メタデータ）が返る
    log = {"question": "雨はどうして降るのですか",
           "topic": "雨", "stage": "三諦", "answer": "空気の動きによるものです"}
    trace = build_trace(log, excerpt_limit=200)
    assert len(trace) == 10  # 十識エンジンのトレースは十層
    frame = build_reaction_frame(log, question=log["question"],
                                 answer=log["answer"])
    # ハルカの受け口が結果へ添える形（JSON）で、zengine を通して戻る。
    payload = json.dumps({"jushiki": {"layers": trace}, "reaction": frame},
                         ensure_ascii=False).encode("utf-8")
    eng = _engine()
    assert eng.untransform(eng.transform(payload)) == payload
    return "（十層トレースと反応の枠組みをJSONのまま往復）"


# ---------- 5. ハルカとの整合 ----------

def c_haruka_interop():
    path = os.path.expanduser("~/workspace/capsule-ai/haruka-textbook.json")
    with open(path, encoding="utf-8") as f:
        book = json.load(f)
    text = json.dumps(book, ensure_ascii=False)[:20000].encode("utf-8")
    eng = _engine()
    assert eng.untransform(eng.transform(text)) == text
    # ハルカの結果辞書の形（answer/source/jushiki を含むJSON）でも往復する。
    result = {"status": "found", "source": "textbook",
              "answer": "天気は空気の動きで変わります。",
              "source_text": "気圧の高いところから低いところへ空気が動きます。"}
    payload = json.dumps(result, ensure_ascii=False).encode("utf-8")
    assert eng.untransform(eng.transform(payload)) == payload
    return "（内蔵教科書と結果辞書の形が往復）"


# ---------- 6. ブルーウィング8との整合 ----------

def c_bluewing8_seam():
    # BW8はブラウザ側の仕組みで、つなぎ目は UTF-8 の JSON と文書。
    # zengine のマニフェストが標準JSONとして読み書きできる事を確かめる。
    eng = _engine()
    pkg = eng.transform(b"bw8 seam")
    raw = json.dumps(pkg.manifest, ensure_ascii=False).encode("utf-8")
    back = json.loads(raw.decode("utf-8"))
    assert back["format"] == "z-engine-package/1"
    assert back["context"]["source"] == "compat-check"
    assert back["seal"] == pkg.manifest["seal"]
    return "（マニフェストはUTF-8 JSON。BW8との接点は公開文書とJSONの層）"


def main():
    check("符号化の定義（kuutaru ⇔ メガクラウド）", c_codec_definitions)
    check("kuutaru Vault のカプセル形式", c_vault_capsule_format)
    check("クウタル・メガクラウドとの往復", c_megacloud_roundtrip)
    check("十諦論・十識エンジンとの受け渡し", c_jutai_interop)
    check("ハルカの材料・結果形式との受け渡し", c_haruka_interop)
    check("ブルーウィング8とのつなぎ目", c_bluewing8_seam)
    passed = sum(1 for _, ok, _ in RESULTS if ok)
    print(f"{passed}/{len(RESULTS)} passed")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
