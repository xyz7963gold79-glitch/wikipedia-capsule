#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""絶対認証システム（zettai-auth-tool）の自動テスト。

通常の動作確認に加えて、攻撃の模擬（署名の偽造、改ざん、リプレイ、
失効済み鍵の使用、スパム的な大量送信、証明なしアクセス、台帳の改ざん）
を含む。すべて一時フォルダの中で行い、実データには触れない。
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location(
    "zettai", os.path.join(HERE, "zettai.py"))
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
ZettaiGate = mod.ZettaiGate

PASSED = 0
FAILED = 0
FAILURES = []


def t(name, cond, extra=""):
    global PASSED, FAILED
    if cond:
        PASSED += 1
        print("  ok: %s" % name)
    else:
        FAILED += 1
        FAILURES.append(name + (" " + extra if extra else ""))
        print("  NG: %s %s" % (name, extra))


def fresh(config=None):
    d = tempfile.mkdtemp(prefix="zettai-test-")
    return ZettaiGate(d, config=config), d


def main():
    # ---- 基本：発行と通過 ----
    g, d = fresh()
    kid, secret = g.issue_key("テスト用")
    t("鍵の発行（IDと値が返る）", kid.startswith("ZA-") and secret.startswith("aisza_"))
    with open(g.keys_path, encoding="utf-8") as f:
        ledger_text = f.read()
    t("台帳に鍵の値その物が残らない", secret not in ledger_text)
    t("台帳に鍵のハッシュはある", mod.sha256_hex(secret) in ledger_text)
    req = ZettaiGate.make_request(kid, secret, "ais-api/title")
    r = g.check(req)
    t("正しいお願いは通る", r["allow"] and r["reason"] == "ok", str(r))

    # 本文つき
    req = ZettaiGate.make_request(kid, secret, "ais-api/title", body="本文abc")
    r = g.check(req, body="本文abc")
    t("本文つきのお願いは通る", r["allow"], str(r))
    req = ZettaiGate.make_request(kid, secret, "ais-api/title", body="本文abc")
    r = g.check(req, body="別の本文")
    t("本文が違うお願いは拒否（body_mismatch）",
      not r["allow"] and r["reason"] == "body_mismatch", str(r))
    shutil.rmtree(d)

    # ---- 攻撃模擬：偽造と改ざん ----
    g, d = fresh()
    kid, secret = g.issue_key("攻撃模擬用")
    req = ZettaiGate.make_request(kid, "aisza_" + "0" * 40, "ais-api/title")
    r = g.check(req)
    t("偽の鍵で署名したお願いは拒否（bad_signature）",
      not r["allow"] and r["reason"] == "bad_signature", str(r))
    req = ZettaiGate.make_request(kid, secret, "ais-api/title")
    req["resource"] = "ais-api/admin"
    r = g.check(req)
    t("署名後に宛先を書き換えたお願いは拒否（bad_signature）",
      not r["allow"] and r["reason"] == "bad_signature", str(r))
    req = ZettaiGate.make_request(kid, secret, "ais-api/title")
    req["sig"] = "f" * 64
    r = g.check(req)
    t("署名を差し替えたお願いは拒否（bad_signature）",
      not r["allow"] and r["reason"] == "bad_signature", str(r))
    shutil.rmtree(d)

    # ---- 攻撃模擬：リプレイ ----
    g, d = fresh()
    kid, secret = g.issue_key("リプレイ用")
    req = ZettaiGate.make_request(kid, secret, "ais-api/title")
    r1 = g.check(req)
    r2 = g.check(req)
    t("1回目のお願いは通る", r1["allow"], str(r1))
    t("同じお願いの使い回しは拒否（replay）",
      not r2["allow"] and r2["reason"] == "replay", str(r2))
    # ノンスだけ使い回し（新しい署名でも）
    nonce = req["nonce"]
    req2 = ZettaiGate.make_request(kid, secret, "ais-api/title", nonce=nonce)
    r3 = g.check(req2)
    t("ノンスの使い回しは新しい署名でも拒否（replay）",
      not r3["allow"] and r3["reason"] == "replay", str(r3))
    shutil.rmtree(d)

    # ---- 時刻の窓 ----
    g, d = fresh()
    kid, secret = g.issue_key("時刻用")
    old = int(time.time()) - 3600
    req = ZettaiGate.make_request(kid, secret, "ais-api/title", ts=old)
    r = g.check(req)
    t("古い時刻のお願いは拒否（stale_timestamp）",
      not r["allow"] and r["reason"] == "stale_timestamp", str(r))
    future = int(time.time()) + 3600
    req = ZettaiGate.make_request(kid, secret, "ais-api/title", ts=future)
    r = g.check(req)
    t("未来の時刻のお願いは拒否（stale_timestamp）",
      not r["allow"] and r["reason"] == "stale_timestamp", str(r))
    shutil.rmtree(d)

    # ---- 失効・カット（即時反映） ----
    g, d = fresh()
    kid, secret = g.issue_key("失効用")
    g.revoke(kid)
    req = ZettaiGate.make_request(kid, secret, "ais-api/title")
    r = g.check(req)
    t("失効した鍵のお願いは拒否（revoked_key）",
      not r["allow"] and r["reason"] == "revoked_key", str(r))
    kid2, secret2 = g.issue_key("カット用")
    g.cut(kid2)
    req = ZettaiGate.make_request(kid2, secret2, "ais-api/title")
    r = g.check(req)
    t("カットした鍵のお願いは拒否（revoked_key）",
      not r["allow"] and r["reason"] == "revoked_key", str(r))
    kid3, secret3 = g.issue_key("全カット用")
    g.cut_all()
    req = ZettaiGate.make_request(kid3, secret3, "ais-api/title")
    r = g.check(req)
    t("全カット後はすべての鍵が拒否（revoked_key）",
      not r["allow"] and r["reason"] == "revoked_key", str(r))
    shutil.rmtree(d)

    # ---- 証明なし・形式不正・未知の鍵 ----
    g, d = fresh()
    r = g.check({})
    t("証明なしアクセスは拒否（no_proof）",
      not r["allow"] and r["reason"] == "no_proof", str(r))
    r = g.check(None)
    t("お願いが空なら拒否（no_proof）",
      not r["allow"] and r["reason"] == "no_proof", str(r))
    r = g.check({"key_id": "ZA-9999"})
    t("項目不足は拒否（bad_format）",
      not r["allow"] and r["reason"] == "bad_format", str(r))
    req = ZettaiGate.make_request("ZA-9999", "aisza_" + "1" * 40, "x")
    r = g.check(req)
    t("未知の鍵は拒否（unknown_key）",
      not r["allow"] and r["reason"] == "unknown_key", str(r))
    shutil.rmtree(d)

    # ---- スパム模擬：頻度の制限 ----
    g, d = fresh(config={"rate_limit_per_minute": 5})
    kid, secret = g.issue_key("頻度用")
    results = []
    for _ in range(7):
        req = ZettaiGate.make_request(kid, secret, "ais-api/title")
        results.append(g.check(req)["reason"])
    t("上限までは通る", results[:5] == ["ok"] * 5, str(results))
    t("上限を超えたら拒否（rate_limited）",
      results[5] == "rate_limited" and results[6] == "rate_limited",
      str(results))
    shutil.rmtree(d)

    # ---- スパム模擬：偽造の洪水と巡回の検出 ----
    g, d = fresh()
    kid, secret = g.issue_key("洪水用")
    for _ in range(6):
        req = ZettaiGate.make_request(kid, "aisza_" + "9" * 40, "ais-api/title")
        g.check(req)
    p = g.patrol()
    t("巡回が偽造の集中を注意として拾う",
      any("bad_signature" in a for a in p["alerts"]), str(p["alerts"]))
    t("巡回の集計（拒否件数）", p["denies"] == 6, str(p["denies"]))
    shutil.rmtree(d)

    # ---- 監査台帳：チェーンと改ざん検出 ----
    g, d = fresh()
    kid, secret = g.issue_key("台帳用")
    req = ZettaiGate.make_request(kid, secret, "ais-api/title")
    g.check(req)
    ok, broken = g.verify_chain()
    t("監査台帳のチェーンは正常", ok and broken is None)
    # 台帳を書き換える（改ざんの模擬）
    with open(g.audit_path, encoding="utf-8") as f:
        lines = f.readlines()
    rec = json.loads(lines[0])
    rec["detail"] = "書き換えられた記録"
    lines[0] = json.dumps(rec, ensure_ascii=False) + "\n"
    with open(g.audit_path, "w", encoding="utf-8") as f:
        f.writelines(lines)
    ok, broken = g.verify_chain()
    t("台帳の改ざんはチェーン照合で検出できる", not ok and broken == 0)
    p = g.patrol()
    t("巡回がチェーン異常を注意として拾う",
      any("チェーン異常" in a for a in p["alerts"]), str(p["alerts"]))
    shutil.rmtree(d)

    # ---- ラベルの個人データ止め ----
    g, d = fresh()
    try:
        g.issue_key("someone@example.com")
        t("メールアドレスらしいラベルは登録を止める", False)
    except ValueError:
        t("メールアドレスらしいラベルは登録を止める", True)
    shutil.rmtree(d)

    # ---- 鍵ファイルの権限 ----
    g, d = fresh()
    g.issue_key("権限用")
    mode = os.stat(g.secrets_path).st_mode & 0o777
    t("鍵の保管ファイルは権限0600", mode == 0o600, oct(mode))
    shutil.rmtree(d)

    # ---- CLIの一巡 ----
    d = tempfile.mkdtemp(prefix="zettai-cli-")
    cli = [sys.executable, os.path.join(HERE, "zettai.py"), "--data", d]
    client_file = os.path.join(d, "client.json")
    out = subprocess.run(cli + ["issue-key", "--label", "CLI用",
                                "--client-file", client_file],
                         capture_output=True, text=True)
    t("CLI：鍵の発行", out.returncode == 0 and "ZA-" in out.stdout,
      out.stdout + out.stderr)
    out = subprocess.run(cli + ["prove", "--client", client_file,
                                "--resource", "ais-api/title"],
                         capture_output=True, text=True)
    req_json = out.stdout.strip()
    t("CLI：署名つきのお願いを作る", out.returncode == 0 and "sig" in req_json,
      out.stdout + out.stderr)
    out = subprocess.run(cli + ["check", "--request", req_json],
                         capture_output=True, text=True)
    t("CLI：門を通る（終了コード0）", out.returncode == 0, out.stdout)
    out = subprocess.run(cli + ["check", "--request", req_json],
                         capture_output=True, text=True)
    t("CLI：使い回しは拒否（終了コード1）",
      out.returncode == 1 and "replay" in out.stdout, out.stdout)
    kid = json.load(open(client_file))["key_id"]
    out = subprocess.run(cli + ["revoke", "--id", kid],
                         capture_output=True, text=True)
    t("CLI：失効", out.returncode == 0, out.stdout + out.stderr)
    out = subprocess.run(cli + ["prove", "--client", client_file,
                                "--resource", "ais-api/title"],
                         capture_output=True, text=True)
    out = subprocess.run(cli + ["check", "--request", out.stdout.strip()],
                         capture_output=True, text=True)
    t("CLI：失効後のお願いは拒否",
      out.returncode == 1 and "revoked_key" in out.stdout, out.stdout)
    out = subprocess.run(cli + ["chain"], capture_output=True, text=True)
    t("CLI：チェーン照合は正常", out.returncode == 0 and "正常" in out.stdout,
      out.stdout)
    out = subprocess.run(cli + ["patrol"], capture_output=True, text=True)
    t("CLI：巡回が動く", out.returncode == 0 and "監査台帳" in out.stdout,
      out.stdout + out.stderr)
    shutil.rmtree(d)

    # ---- 仕様書の検証ベクトル（第三者実装との一致確認用） ----
    vec_secret = "aisza_0123456789abcdef0123456789abcdef01234567"
    req = ZettaiGate.make_request("ZA-0001", vec_secret, "ais-api/title",
                                  body="", ts=1765584000,
                                  nonce="00112233445566778899aabbccddeeff")
    t("検証ベクトル1：署名が仕様書の値と一致する",
      req["sig"] == "195c452a9d55571735e5c2a64857dd49444247f86bbbb8d5b555eacbc1a8274f",
      req["sig"])
    t("検証ベクトル2：本文ハッシュが仕様書の値と一致する",
      mod.sha256_hex("AIS") == "208a2a3f8f27e7463ab4cedc4d3376541c86deeb571cc741543b06f02829fc3c")
    b0 = {"seq": 0, "ts": "2026-12-13T13:30:00+09:00", "event": "key_issue",
          "key_id": "ZA-0001", "detail": "label=検証用", "prev": mod.GENESIS}
    h0 = ZettaiGate.record_hash(mod.GENESIS, b0)
    t("検証ベクトル3：台帳レコードのハッシュが仕様書の値と一致する",
      h0 == "44c7e2798b80416c957fb75890ce1a7bca3c1d7a2c284b5886d46c84f14ce6a8", h0)

    print("")
    print("合計：%d 件中 %d 件合格／%d 件不合格"
          % (PASSED + FAILED, PASSED, FAILED))
    if FAILURES:
        print("不合格：")
        for f in FAILURES:
            print("  - %s" % f)
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
