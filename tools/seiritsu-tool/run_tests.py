#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
成立点認証（販売版）v0.1.0 の自動テスト。
テスト用データは test-run/data にだけ作る（実データとは混ぜない）。

  python3 run_tests.py
"""

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "seiritsu.py")
DATA = os.path.join(HERE, "test-run", "data")

results = []


def run_cli(*args):
    proc = subprocess.run(
        [sys.executable, SCRIPT, "--data", DATA] + list(args),
        capture_output=True, text=True)
    return proc.returncode, proc.stdout.strip(), proc.stderr.strip()


def issue(ttl=60, label="test"):
    code, out, err = run_cli("issue", "--ttl", str(ttl), "--label", label)
    assert code == 0, "issue failed: %s %s" % (out, err)
    return json.loads(out)


def check(name, cond, evidence):
    results.append((name, bool(cond), evidence))
    print("%s %s ― %s" % ("PASS" if cond else "FAIL", name, evidence))


def main():
    if os.path.exists(DATA):
        shutil.rmtree(DATA)
    os.makedirs(DATA, exist_ok=True)

    # 1. 正常系：発行→検証が成立する
    t1 = issue()
    code, out, _ = run_cli("verify", t1["token"])
    check("正常系（発行→検証が成立）",
          code == 0 and out.startswith("成立"),
          "exit=%d, 出力「%s」" % (code, out))

    # 2. 再利用：同じ証明の2回目は不成立
    code, out, _ = run_cli("verify", t1["token"])
    check("再利用の検出（リプレイ防止）",
          code == 1 and "不成立" in out and "使用済み" in out,
          "exit=%d, 出力「%s」" % (code, out))

    # 3. 期限切れ：ttl=1秒で発行し、期限を過ぎてから検証すると不成立
    t2 = issue(ttl=1, label="expiry")
    time.sleep(1.6)
    code, out, _ = run_cli("verify", t2["token"])
    check("期限切れの遮断",
          code == 1 and "不成立" in out and "有効期限" in out,
          "exit=%d, 出力「%s」" % (code, out))

    # 4. 改ざん：証明の内容（ナンバー）を変えると不成立
    t3 = issue(label="tamper")
    payload = json.loads(base64.urlsafe_b64decode(t3["token"].encode()).decode())
    payload["proof"]["number"] = payload["proof"]["number"] + 100
    forged = base64.urlsafe_b64encode(
        json.dumps(payload, sort_keys=True, ensure_ascii=False,
                   separators=(",", ":")).encode()).decode()
    code, out, _ = run_cli("verify", forged)
    check("証明の改ざん検出",
          code == 1 and "不成立" in out and "署名" in out,
          "exit=%d, 出力「%s」" % (code, out))

    # 5. 検証時間の実測（20回）
    times = []
    for _ in range(20):
        t = issue(label="timing")
        code, out, _ = run_cli("verify", t["token"])
        assert code == 0, out
        m = re.search(r"検証 ([0-9.]+) ミリ秒", out)
        times.append(float(m.group(1)))
    avg = sum(times) / len(times)
    check("検証時間の実測（20回）", True,
          "平均 %.3f ミリ秒 / 最大 %.3f ミリ秒 / 最小 %.3f ミリ秒"
          % (avg, max(times), min(times)))

    # 6. 台帳の改ざん検出：過去レコードを書き換えるとチェーン照合で検出
    code, out, _ = run_cli("chain")
    ok_before = (code == 0 and "正常" in out)
    ledger = os.path.join(DATA, "ledger.jsonl")
    with open(ledger, encoding="utf-8") as f:
        lines = f.readlines()
    rec = json.loads(lines[0])
    rec["detail"] = rec["detail"] + "X"  # 過去レコードを1文字書き換える
    lines[0] = json.dumps(rec, ensure_ascii=False) + "\n"
    with open(ledger, "w", encoding="utf-8") as f:
        f.writelines(lines)
    code2, out2, _ = run_cli("chain")
    check("台帳の改ざん検出",
          ok_before and code2 == 1 and "異常" in out2,
          "改ざん前 exit=%d / 改ざん後 exit=%d, 出力「%s」"
          % (code, code2, out2.replace("\n", " / ")))

    print()
    failed = [r for r in results if not r[1]]
    print("合計 %d 件中 %d 件 PASS" % (len(results), len(results) - len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
