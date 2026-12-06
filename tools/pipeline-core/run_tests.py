#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ais_pipeline.py のテスト。全件合格で終了コード0。"""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ais_pipeline import (Budget, Pipeline, content_proof, run_chunked,
                          verify_proof)

FAILED = []


def check(name, cond):
    print(("ok  " if cond else "NG  ") + name)
    if not cond:
        FAILED.append(name)


def main():
    tmp = tempfile.mkdtemp()
    state = os.path.join(tmp, "state.json")

    # --- Pipeline ---
    p = Pipeline(state, ["受付", "処理", "照合"])
    check("add は新規で True", p.add("a", {"title": "仕事A"}) is True)
    check("add は冪等（2回目は False）", p.add("a") is False)
    p.add("b")
    check("ready は最初の段階を出す", set(p.ready("受付")) == {"a", "b"})
    check("claim は空きなら取れる", p.claim("a", "受付", "係1", ttl=60) is True)
    check("占有中は他の担当が取れない", p.claim("a", "受付", "係2") is False)
    check("占有中の仕事は ready に出ない", p.ready("受付") == ["b"])
    check("advance で次の段階へ", p.advance("a", "受付", worker="係1") is True)
    check("段階が進んだ", p.entry("a")["stage"] == "処理")
    check("履歴が残る", len(p.entry("a")["history"]) == 1)
    check("違う段階の advance は不可", p.advance("a", "受付") is False)
    p.advance("a", "処理")
    p.advance("a", "照合")
    check("最後の段階を終えると done", p.entry("a")["stage"] == "done")

    # 占有の期限切れ→引き継ぎ
    p2 = Pipeline(state, ["受付", "処理", "照合"])
    p2.claim("b", "受付", "係1", ttl=0)  # 期限0＝即期限切れ
    time.sleep(0.01)
    check("期限切れの占有は引き継げる", p2.claim("b", "受付", "係2") is True)

    # 失敗は1件だけ
    p2.fail("b", "材料が足りない")
    check("fail で failed になる", p2.entry("b")["stage"] == "failed")
    check("retry で最初の段階へ戻る", p2.retry("b") is True
          and p2.entry("b")["stage"] == "受付")
    s = p2.summary()
    check("summary の件数", s.get("done") == 1 and s.get("受付") == 1)

    # 状態ファイルが壊れていない（再読み込みできる）
    p3 = Pipeline(state, ["受付", "処理", "照合"])
    check("状態ファイルの再読み込み", set(p3.ids()) == {"a", "b"})

    # --- 内容証明 ---
    f1 = os.path.join(tmp, "x.txt")
    f2 = os.path.join(tmp, "y.txt")
    with open(f1, "w", encoding="utf-8") as f:
        f.write("こんにちは")
    with open(f2, "wb") as f:
        f.write(b"\x00\x01\x02" * 100)
    proof = content_proof([f1, f2])
    check("証明の件数", proof["count"] == 2)
    ok, diffs = verify_proof([f1, f2], proof)
    check("同じ中身は一致", ok and diffs == [])
    with open(f2, "ab") as f:
        f.write(b"z")
    ok, diffs = verify_proof([f1, f2], proof)
    check("中身が変われば不一致", not ok and len(diffs) >= 1)
    ok, diffs = verify_proof([f1], proof)
    check("件数が変われば不一致", not ok)

    # --- 時間予算 ---
    b = Budget(seconds=0)
    check("予算0は即期限切れ", b.expired() is True)
    done, failed, rest = run_chunked([1, 2, 3], lambda x: None, Budget(seconds=0))
    check("予算切れでは全て残る", done == [] and rest == [1, 2, 3])
    seen = []
    done, failed, rest = run_chunked([1, 2, 3], seen.append, Budget(minutes=5))
    check("予算内では全部処理", done == [1, 2, 3] and rest == [] and seen == [1, 2, 3])

    def boom(x):
        if x == 2:
            raise ValueError("x")

    done, failed, rest = run_chunked([1, 2, 3], boom, Budget(minutes=5))
    check("1件の失敗は分けて続ける", done == [1, 3] and failed == [2])

    print()
    if FAILED:
        print(f"失敗 {len(FAILED)} 件: {FAILED}")
        return 1
    print("全件合格")
    return 0


if __name__ == "__main__":
    sys.exit(main())
