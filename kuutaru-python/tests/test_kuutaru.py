# -*- coding: utf-8 -*-
"""kuutaru ライブラリの自動テスト。

実行: python3 run_tests.py （このフォルダの1つ上）または
      python3 -m pytest tests/ でも流れる形にしてある。
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from kuutaru import (  # noqa: E402
    CryptoError, Fleet, IntegrityError, NotFoundError, Vault, codec, crypto,
)


def _tmp():
    return tempfile.mkdtemp(prefix="kuutaru-test-")


def test_roundtrip_kinds():
    v = Vault(_tmp())
    cases = {
        "text": "雨はどうして降るのですか。空気が上空で冷えると雲ができます。".encode() * 50,
        "binary": bytes(range(256)) * 40,
        "empty": b"",
        "one": b"x",
        "random": os.urandom(300_000),
    }
    for name, data in cases.items():
        v.put(name, data, source=f"test:{name}")
        got, report = v.get(name)
        assert got == data, name
        assert report["verified"] is True
        assert report["source"] == f"test:{name}"


def test_compression_shrinks_repetitive():
    v = Vault(_tmp(), compress=True)
    data = ("知識は出典とともに残す。".encode() * 20000)  # 約500KB、反復が多い
    r = v.put("rep", data, source="test")
    assert r["stored_payload_bytes"] < r["size"] // 5, r
    assert v.get_data("rep") == data


def test_no_compress_flag_roundtrip():
    v = Vault(_tmp(), compress=False)
    data = os.urandom(100_000)
    r = v.put("raw", data)
    assert r["stored_payload_bytes"] == r["size"]
    assert v.get_data("raw") == data


def test_encryption_roundtrip_and_wrong_key():
    key = crypto.generate_key()
    base = _tmp()
    v = Vault(base, key=key)
    data = "秘密の教科書の内容。".encode() * 100
    v.put("secret", data, source="test")
    assert v.get_data("secret") == data
    # 鍵なしでは verify はできる（照合は格納バイト列に対して行うため）
    v_no = Vault(base)
    ver = v_no.verify("secret")
    assert ver["all_replicas_ok"] is True
    # 鍵なしの get は拒否、違う鍵も拒否
    for bad in (v_no, Vault(base, key=crypto.generate_key())):
        try:
            bad.get_data("secret")
            raise AssertionError("should have raised")
        except IntegrityError:
            pass
    cert = v.prove("secret")
    assert cert["encryption"]["algorithm"] == "AES-256-GCM"
    assert "key_hint" not in str(cert.get("encryption"))


def test_tamper_detection_and_failover():
    base = _tmp()
    v = Vault(base, n_nodes=3, replication=2)
    data = os.urandom(200_000)
    v.put("victim", data, source="test")
    cert = v.prove("victim")
    # 1つの複製を壊す -> 照合で名指しされ、取り出しは健全な複製で成功
    entry = cert["capsules"][0]
    node0 = entry["nodes"][0]
    path = os.path.join(base, "nodes", node0, "capsules",
                        entry["capsule_id"] + ".kcp")
    with open(path, "r+b") as f:
        f.seek(100)
        b = f.read(1)
        f.seek(100)
        f.write(bytes([b[0] ^ 0xFF]))
    ver = v.verify("victim")
    assert ver["all_replicas_ok"] is False
    assert v.get_data("victim") == data
    # 全複製を壊す -> 正直に失敗（1回目と違う位置を壊す）
    for nid in entry["nodes"]:
        p = os.path.join(base, "nodes", nid, "capsules",
                         entry["capsule_id"] + ".kcp")
        with open(p, "r+b") as f:
            f.seek(5000)
            bb = f.read(1)
            f.seek(5000)
            f.write(bytes([bb[0] ^ 0xFF]))
    try:
        v.get_data("victim")
        raise AssertionError("should have raised")
    except IntegrityError:
        pass


def test_prove_and_list():
    v = Vault(_tmp())
    v.put("a", b"hello" * 1000, source="出典A")
    v.put("b", b"world" * 1000, source="出典B")
    cert = v.prove("a")
    assert cert["certificate"] == "kuutaru-proof/1"
    assert cert["source"] == "出典A"
    assert cert["verification"]["all_replicas_ok"] is True
    names = {x["name"] for x in v.list()}
    assert names == {"a", "b"}
    try:
        v.get_data("missing")
        raise AssertionError("should have raised")
    except NotFoundError:
        pass


def test_fleet_domains():
    f = Fleet(_tmp(), domains=["理科", "国語", "社会"])
    f.put("天気", "雲と雨の話。".encode() * 100, source="test", domain="理科")
    data, report = f.get("天気")
    assert report["domain"] == "理科"
    assert data.startswith("雲と雨の話。".encode())
    # 領域なしの put は名前で決定的に振り分けられ、領域なしの get で拾える
    f.put("自動振分", os.urandom(50_000), source="test")
    got, rep2 = f.get("自動振分")
    assert len(got) == 50_000
    assert rep2["domain"] in ("理科", "国語", "社会")
    assert f.route("自動振分") == rep2["domain"]
    items = f.list()
    assert {i["name"] for i in items} == {"天気", "自動振分"}
    cert = f.prove("天気")
    assert cert["domain"] == "理科"


def test_codec_z_token():
    block = b"abcd" * 100
    tok = codec.z_token(block, codec.symbol_count_of(len(block)))
    assert codec.check_z(block, tok)
    assert not codec.check_z(block + b"e", tok)
    comp, did = codec.compress_block("あ".encode() * 10000)
    assert did and len(comp) < 30000
    assert codec.decompress_block(comp) == "あ".encode() * 10000
    raw, did2 = codec.compress_block(os.urandom(4096))
    assert did2 is False  # ランダムデータでは圧縮形にしない


def test_key_text_roundtrip():
    k = crypto.generate_key()
    assert crypto.key_from_text(crypto.key_to_text(k)) == k
    try:
        crypto.key_from_text("not-base64!!")
        raise AssertionError("should have raised")
    except CryptoError:
        pass


def _capsule_files(base):
    out = []
    nodes_dir = os.path.join(base, "nodes")
    if not os.path.isdir(nodes_dir):
        return out
    for nid in sorted(os.listdir(nodes_dir)):
        d = os.path.join(nodes_dir, nid, "capsules")
        if os.path.isdir(d):
            for fn in os.listdir(d):
                if fn.endswith(".kcp"):
                    out.append(os.path.join(d, fn))
    return out


def test_streaming_roundtrip():
    v = Vault(_tmp())
    # 約5MiB（カプセル境界をまたぐ）。反復テキスト＋ランダムの混在
    data = ("知識は出典とともに残す。".encode() * 30000) + os.urandom(4_500_000)
    sizes = [1, 1000, 65536, 3, 1 << 20, 77777]

    def chunks():
        pos, i = 0, 0
        while pos < len(data):
            n = sizes[i % len(sizes)]
            yield data[pos:pos + n]
            pos += n
            i += 1

    r = v.put_stream("big", chunks(), source="test-stream")
    assert r["size"] == len(data)
    assert r["capsules"] >= 2
    assert v.get_data("big") == data
    assert b"".join(v.get_stream("big")) == data
    # 空の逐次格納
    r0 = v.put_stream("empty-stream", iter([]))
    assert r0["size"] == 0 and r0["capsules"] == 0
    assert v.get_data("empty-stream") == b""


def test_streaming_encrypted():
    key = crypto.generate_key()
    v = Vault(_tmp(), key=key)
    data = os.urandom(300_000) + "秘密の文章。".encode() * 1000
    v.put_stream("s-secret", [data[i:i + 9999]
                               for i in range(0, len(data), 9999)],
                 source="test")
    assert b"".join(v.get_stream("s-secret")) == data
    assert v.get_data("s-secret") == data


def test_get_stream_tamper_raises():
    base = _tmp()
    v = Vault(base, n_nodes=3, replication=2)
    data = os.urandom(100_000)
    v.put("victim2", data, source="test")
    cert = v.prove("victim2")
    entry = cert["capsules"][0]
    for nid in entry["nodes"]:
        p = os.path.join(base, "nodes", nid, "capsules",
                         entry["capsule_id"] + ".kcp")
        with open(p, "r+b") as f:
            f.seek(3000)
            bb = f.read(1)
            f.seek(3000)
            f.write(bytes([bb[0] ^ 0xFF]))
    try:
        b"".join(v.get_stream("victim2"))
        raise AssertionError("should have raised")
    except IntegrityError:
        pass


def test_delete():
    base = _tmp()
    v = Vault(base)  # 既定: 複製2
    v.put("keep", b"keep" * 1000, source="test")
    v.put("gone", os.urandom(100_000), source="test")
    cert = v.prove("gone")
    n_caps = len(cert["capsules"])
    rep = v.delete("gone")
    assert rep["capsules"] == n_caps
    assert rep["replicas_removed"] == 2 * n_caps
    assert rep["replicas_missing"] == 0
    # 実体も消えている
    for c in cert["capsules"]:
        for nid in c["nodes"]:
            p = os.path.join(base, "nodes", nid, "capsules",
                             c["capsule_id"] + ".kcp")
            assert not os.path.exists(p), p
    for fn in (v.get_data, v.verify, v.prove):
        try:
            fn("gone")
            raise AssertionError("should have raised")
        except NotFoundError:
            pass
    assert v.get_data("keep") == b"keep" * 1000
    assert {x["name"] for x in v.list()} == {"keep"}
    try:
        v.delete("gone")
        raise AssertionError("should have raised")
    except NotFoundError:
        pass


def test_reput_cleans_orphans():
    base = _tmp()
    v = Vault(base)
    v.put("doc", b"A" * 50_000, source="v1")
    old_ids = {c["capsule_id"] for c in v.prove("doc")["capsules"]}
    assert old_ids
    v.put("doc", os.urandom(80_000), source="v2")
    # 古いカプセルはノード上に残っていない
    remaining = {os.path.basename(p)[:-4] for p in _capsule_files(base)}
    assert not (old_ids & remaining), (old_ids, remaining)
    assert v.get_data("doc") != b"A" * 50_000
    assert len(v.get_data("doc")) == 80_000
    # 掃除する物はもう無い
    assert v.collect_garbage()["removed"] == 0


def test_collect_garbage():
    base = _tmp()
    v = Vault(base)
    v.put("real", b"data" * 5000, source="test")
    # 迷子のカプセルファイルを1つ紛れ込ませる
    stray = os.path.join(base, "nodes", "node-01", "capsules",
                         "ab" * 16 + ".kcp")
    with open(stray, "wb") as f:
        f.write(b"stray")
    rep = v.collect_garbage()
    assert rep["removed"] == 1
    assert not os.path.exists(stray)
    assert v.get_data("real") == b"data" * 5000
    assert v.collect_garbage()["removed"] == 0


def test_probe_multisample():
    # 先頭8KiBがランダム・後半が反復テキスト: v0.1の先頭見本では
    # 「効かない」と誤判定していた形。v0.2の多点見本では圧縮形になる
    block = os.urandom(8192) + ("雲と雨の話。".encode() * 4000)
    block = block[:65536]
    comp, did = codec.compress_block(block)
    assert did and len(comp) < len(block)
    assert codec.decompress_block(comp) == block
    # ほぼ全体がランダム（先頭に小さなテキスト）: 圧縮形にしない
    block2 = ("雲。".encode() * 100) + os.urandom(64000)
    block2 = block2[:65536]
    _raw, did2 = codec.compress_block(block2)
    assert did2 is False


def test_key_file_roundtrip():
    key = crypto.generate_key()
    path = os.path.join(_tmp(), "key.json")
    info = crypto.save_key_file(path, key, "合言葉テスト")
    assert info["key_hint"] == crypto.key_hint(key)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    # 鍵その物が平文（Base64表記・16進表記）で書かれていない
    assert crypto.key_to_text(key) not in text
    assert key.hex() not in text
    assert crypto.load_key_file(path, "合言葉テスト") == key
    try:
        crypto.load_key_file(path, "違う合言葉")
        raise AssertionError("should have raised")
    except CryptoError:
        pass
    # 鍵ファイルから Vault を開く定型
    base = _tmp()
    v = Vault(base, key=key)
    v.put("kf", "鍵ファイル経由。".encode() * 100, source="test")
    v2 = Vault.with_key_file(base, path, "合言葉テスト")
    assert v2.get_data("kf") == "鍵ファイル経由。".encode() * 100


def test_key_from_env():
    key = crypto.generate_key()
    os.environ["KUUTARU_TEST_KEY"] = crypto.key_to_text(key)
    try:
        assert crypto.key_from_env("KUUTARU_TEST_KEY") == key
    finally:
        del os.environ["KUUTARU_TEST_KEY"]
    try:
        crypto.key_from_env("KUUTARU_TEST_KEY")
        raise AssertionError("should have raised")
    except CryptoError:
        pass


def test_fleet_delete():
    f = Fleet(_tmp(), domains=["理科", "国語"])
    f.put("消す物", b"x" * 5000, source="test", domain="理科")
    rep = f.delete("消す物")
    assert rep["domain"] == "理科"
    try:
        f.get_data("消す物")
        raise AssertionError("should have raised")
    except NotFoundError:
        pass


ALL = [v for k, v in sorted(globals().items()) if k.startswith("test_")]


def main():
    failed = 0
    for t in ALL:
        try:
            t()
            print(f"ok - {t.__name__}")
        except Exception as e:
            failed += 1
            print(f"FAIL - {t.__name__}: {type(e).__name__}: {e}")
    print(f"{len(ALL) - failed}/{len(ALL)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
