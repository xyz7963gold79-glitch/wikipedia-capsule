# -*- coding: utf-8 -*-
"""タイムラインゲート係の自動テスト（ネットワークなしで回ります）。

python3 run_tests.py で実行。全件合格なら終了コード 0。
"""
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gate as G  # noqa: E402

JST = ZoneInfo("Asia/Tokyo")
RESULTS = []


def t(name, cond, extra=""):
    RESULTS.append((name, bool(cond)))
    print(("○" if cond else "×"), name, extra)


def make_gate(**kw):
    g = {
        "id": "test-001",
        "name": "テストの門",
        "place": "minerva/plaza/fountain",
        "place_aliases": ["噴水広場"],
        "windows": [{"type": "once",
                     "start": "2026-12-13T12:00:00+09:00",
                     "end": "2026-12-13T13:00:00+09:00"}],
        "passphrase_sha256": G.hash_passphrase("ひみつ"),
        "require_items": ["星の切符"],
        "max_passes": None,
        "enabled": True,
        "note": "",
    }
    g.update(kw)
    return g


def main():
    at_in = datetime(2026, 12, 13, 12, 30, tzinfo=JST)
    at_out = datetime(2026, 12, 13, 14, 0, tzinfo=JST)

    # 1. 条件が全てそろえば開く
    r = G.judge(make_gate(), "minerva/plaza/fountain", at_in, "ひみつ", ["星の切符"])
    t("条件がそろえば開く", r["open"])

    # 2. 場所の別名でも開く
    r = G.judge(make_gate(), "噴水広場", at_in, "ひみつ", ["星の切符"])
    t("場所の別名で開く", r["open"])

    # 3. 時間の範囲外では開かない
    r = G.judge(make_gate(), "噴水広場", at_out, "ひみつ", ["星の切符"])
    t("時間の範囲外では開かない", not r["open"]
      and any(x["check"] == "window" and not x["ok"] for x in r["reasons"]))

    # 4. 場所が違えば開かない
    r = G.judge(make_gate(), "minerva/station", at_in, "ひみつ", ["星の切符"])
    t("場所違いでは開かない", not r["open"]
      and any(x["check"] == "place" and not x["ok"] for x in r["reasons"]))

    # 5. 合言葉が違えば開かない
    r = G.judge(make_gate(), "噴水広場", at_in, "まちがい", ["星の切符"])
    t("合言葉違いでは開かない", not r["open"]
      and any(x["check"] == "passphrase" and not x["ok"] for x in r["reasons"]))

    # 6. 持ち物が足りなければ開かない
    r = G.judge(make_gate(), "噴水広場", at_in, "ひみつ", [])
    t("持ち物不足では開かない", not r["open"]
      and any(x["check"] == "items" and not x["ok"] for x in r["reasons"]))

    # 7. 無効化されたゲートは開かない
    r = G.judge(make_gate(enabled=False), "噴水広場", at_in, "ひみつ", ["星の切符"])
    t("無効のゲートは開かない", not r["open"])

    # 8. 毎週の窓：2026-12-12 は土曜日（weekday=5）
    g = make_gate(windows=[{"type": "weekly", "weekdays": [5],
                            "start": "12:00", "end": "13:00", "tz": "Asia/Tokyo"}],
                  passphrase_sha256=None, require_items=[])
    sat_in = datetime(2026, 12, 12, 12, 30, tzinfo=JST)
    sun_in = datetime(2026, 12, 13, 12, 30, tzinfo=JST)
    t("毎週の窓：曜日と時刻が合えば開く", G.judge(g, "噴水広場", sat_in)["open"])
    t("毎週の窓：曜日が違えば開かない", not G.judge(g, "噴水広場", sun_in)["open"])

    # 9. 毎日の窓と日をまたぐ窓
    g = make_gate(windows=[{"type": "daily", "start": "23:00", "end": "01:00",
                            "tz": "Asia/Tokyo"}],
                  passphrase_sha256=None, require_items=[])
    late = datetime(2026, 12, 13, 23, 30, tzinfo=JST)
    after_mid = datetime(2026, 12, 14, 0, 30, tzinfo=JST)
    noon = datetime(2026, 12, 13, 12, 0, tzinfo=JST)
    t("日をまたぐ窓：開始後", G.judge(g, "噴水広場", late)["open"])
    t("日をまたぐ窓：深夜0時台", G.judge(g, "噴水広場", after_mid)["open"])
    t("日をまたぐ窓：昼は開かない", not G.judge(g, "噴水広場", noon)["open"])

    # 10. 次に開く時刻（タイムライン）が取れる
    nxt = G.next_opening(make_gate(), datetime(2026, 12, 12, 9, 0, tzinfo=JST))
    t("タイムライン：次の窓が取れる",
      nxt is not None and nxt[0] == datetime(2026, 12, 13, 12, 0, tzinfo=JST))

    # 11. 記録が残り、通過回数の上限が効く
    with tempfile.TemporaryDirectory() as tmp:
        data = {"version": 1, "gates": [make_gate(max_passes=1)]}
        G.save_gates(tmp, data)
        g = G.find_gate(G.load_gates(tmp), "test-001")
        r1 = G.judge(g, "噴水広場", at_in, "ひみつ", ["星の切符"],
                     pass_count=G.count_passes(tmp, "test-001"))
        G.record(tmp, "test-001", "噴水広場", at_in, r1)
        t("記録：1回目の通過が記録される",
          G.count_passes(tmp, "test-001") == 1 and os.path.exists(G.passes_path(tmp)))
        r2 = G.judge(g, "噴水広場", at_in, "ひみつ", ["星の切符"],
                     pass_count=G.count_passes(tmp, "test-001"))
        t("上限：通過回数の上限で閉じる", not r2["open"]
          and any(x["check"] == "max_passes" and not x["ok"] for x in r2["reasons"]))

    # 12. CLI の一巡（add → check → timeline → log）
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, TIMELINE_GATE_DIR=tmp)

        def cli(*argv):
            return subprocess.run([sys.executable, os.path.join(HERE, "gate.py"), *argv],
                                  capture_output=True, text=True, env=env)

        rc = cli("add", "--id", "cli-001", "--name", "CLIの門",
                 "--place", "minerva/hall", "--once",
                 "2026-12-13T12:00:00+09:00,2026-12-13T13:00:00+09:00",
                 "--passphrase", "あいことば", "--item", "星の切符")
        t("CLI：登録できる", rc.returncode == 0, rc.stdout.strip())
        # 台帳に合言葉の平文が残っていない事
        raw = open(os.path.join(tmp, "gates.json"), encoding="utf-8").read()
        t("CLI：台帳に合言葉の平文が無い", "あいことば" not in raw)
        rc = cli("check", "--gate", "cli-001", "--place", "minerva/hall",
                 "--at", "2026-12-13T12:30:00+09:00",
                 "--passphrase", "あいことば", "--item", "星の切符")
        t("CLI：条件がそろえば開く（終了コード0）", rc.returncode == 0, rc.stdout.strip())
        rc = cli("check", "--gate", "cli-001", "--place", "minerva/hall",
                 "--at", "2026-12-13T15:00:00+09:00",
                 "--passphrase", "あいことば", "--item", "星の切符")
        t("CLI：範囲外では開かない（終了コード3）", rc.returncode == 3)
        rc = cli("timeline", "--at", "2026-12-12T09:00:00+09:00")
        t("CLI：タイムラインが表示される", rc.returncode == 0 and "cli-001" in rc.stdout)
        rc = cli("log")
        log_lines = [ln for ln in open(os.path.join(tmp, "passes.jsonl"),
                                        encoding="utf-8") if ln.strip()]
        t("CLI：判定の記録が2件残る", rc.returncode == 0 and len(log_lines) == 2,
          "記録 %d 件" % len(log_lines))

    ng = [n for n, ok in RESULTS if not ok]
    print("---")
    print("全 %d 件中 %d 件合格" % (len(RESULTS), len(RESULTS) - len(ng)))
    if ng:
        print("不合格：%s" % "、".join(ng))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
