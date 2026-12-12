#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ログ読み係（logyomi-tool）v0.1.0 の自動テスト。
テスト用の置き場は test-run/ の中にだけ作る（正本とは混ぜない）。

  python3 run_tests.py
"""

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import logyomi as lg  # noqa: E402

TEST_DIR = os.path.join(HERE, "test-run")
results = []


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s ― %s" % ("PASS" if cond else "FAIL", name, evidence))


def write(name, text):
    path = os.path.join(TEST_DIR, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def run_cli(*argv):
    return subprocess.run(
        [sys.executable, os.path.join(HERE, "logyomi.py")] + list(argv),
        capture_output=True, text=True)


def analyze_file(path, min_level="warn"):
    entries, total, unparsed = lg.parse_log(path)
    return lg.build_result(path, entries, total, unparsed, min_level)


def main():
    os.makedirs(TEST_DIR, exist_ok=True)

    # --- 時刻の解釈 ---
    dt, shown, _ = lg.parse_timestamp_at("2026-12-13 06:00:01 INFO x")
    check("時刻 ISO（空白区切り）", dt is not None and dt.hour == 6
          and shown == "2026-12-13 06:00:01", str(dt))
    dt, shown, _ = lg.parse_timestamp_at("2026-12-13T06:00:01.123+09:00 x")
    check("時刻 ISO（T・ミリ秒・TZ）", dt is not None and dt.minute == 0,
          str(dt))
    dt, shown, _ = lg.parse_timestamp_at("13/Dec/2026:06:15:30 +0900 [error]")
    check("時刻 Apache形式", dt is not None and dt.month == 12
          and dt.day == 13, str(dt))
    dt, shown, _ = lg.parse_timestamp_at("Dec 13 06:15:30 host app: msg",
                                         current_year=2026)
    check("時刻 syslog形式", dt is not None and dt.year == 2026
          and dt.hour == 6, str(dt))
    dt = lg.epoch_to_dt(1797037200)
    check("時刻 エポック秒", dt is not None, str(dt))
    check("時刻 エポック範囲外はNone", lg.epoch_to_dt(123) is None, "123")

    # --- レベルの判定 ---
    check("レベル正規化 WARNING→WARN",
          lg.normalize_level("WARNING") == "WARN", "WARNING")
    check("レベル正規化 FATAL→ERROR",
          lg.normalize_level("FATAL") == "ERROR", "FATAL")
    check("レベル検出 level=error",
          lg.detect_level("level=error msg") == "ERROR", "level=")
    check("レベル検出 [WARN]",
          lg.detect_level("[WARN] disk low") == "WARN", "[WARN]")

    # --- 例外型の検出 ---
    check("例外型 ValueError",
          lg.detect_exception_type("ValueError: invalid literal") == "ValueError",
          "ValueError")
    check("例外型 ドットつき",
          lg.detect_exception_type("java.lang.NullPointerException: x")
          == "java.lang.NullPointerException", "NPE")
    check("例外型 なし", lg.detect_exception_type("ただの文章です") is None,
          "なし")

    # --- テキストログの読み ---
    p = write("t1.log",
              "2026-12-13 06:00:01 INFO 起動しました\n"
              "2026-12-13 06:01:00 ERROR 接続に失敗しました: node 12\n"
              "2026-12-13 06:02:00 ERROR 接続に失敗しました: node 34\n"
              "2026-12-13 06:03:00 WARN 遅延しています\n")
    r = analyze_file(p)
    check("テキスト 件数", r["summary"]["total_lines"] == 4
          and r["summary"]["entries"] == 4, str(r["summary"]))
    check("テキスト エラー件数", r["summary"]["findings"]["errors"] == 2,
          str(r["summary"]["findings"]))
    g = [x for x in r["groups"] if x["level"] == "ERROR"]
    check("テキスト 束ね（数字を伏せて同一視）",
          len(g) == 1 and g[0]["count"] == 2, str(g))
    check("テキスト 出典の行番号", g and g[0]["lines"][0]["line"] == 2
          and g[0]["last"]["line"] == 3, str(g[0]["lines"]) if g else "なし")
    check("テキスト 最初と最後", g and g[0]["first"]["time"].endswith("06:01:00")
          and g[0]["last"]["time"].endswith("06:02:00"), str(g[0]) if g else "")

    # --- JSON行の読み ---
    p = write("t2.jsonl",
              '{"timestamp": "2026-12-13T06:00:01+09:00", "level": "error", '
              '"message": "upstream 10.0.0.5 returned 502", "logger": "proxy"}\n'
              '{"timestamp": "2026-12-13T06:01:01+09:00", "level": "error", '
              '"message": "upstream 10.0.0.9 returned 502", "logger": "proxy"}\n'
              '{"ts": 1797037261, "severity": "warning", "msg": "slow"}\n')
    r = analyze_file(p)
    check("JSON行 件数", r["summary"]["entries"] == 3, str(r["summary"]))
    g = [x for x in r["groups"] if x["level"] == "ERROR"]
    check("JSON行 束ね（IPを伏せて同一視）",
          len(g) == 1 and g[0]["count"] == 2, str(g))
    check("JSON行 エポック秒のtsも読む",
          r["summary"]["counts"]["WARN"] == 1, str(r["summary"]["counts"]))

    # --- Python logging＋トレースバック ---
    p = write("t3.log",
              "2026-12-13 06:00:05,301 ERROR worker: 処理に失敗しました\n"
              "Traceback (most recent call last):\n"
              "  File \"worker.py\", line 42, in run\n"
              "    value = int(row[\"count\"])\n"
              "ValueError: invalid literal for int() with base 10: 'abc'\n"
              "2026-12-13 06:00:09,002 INFO worker: 次へ進みました\n"
              "2026-12-13 06:00:12,450 ERROR worker: 処理に失敗しました\n"
              "Traceback (most recent call last):\n"
              "  File \"worker.py\", line 42, in run\n"
              "    value = int(row[\"count\"])\n"
              "ValueError: invalid literal for int() with base 10: 'xyz'\n")
    entries, total, unparsed = lg.parse_log(p)
    check("トレースバック 項目数（継続行は項目にしない）",
          len(entries) == 3, f"entries={len(entries)} total={total}")
    r = lg.build_result(p, entries, total, unparsed)
    g = r["groups"]
    check("トレースバック 例外で束ねる",
          len(g) == 1 and g[0]["count"] == 2
          and g[0]["exception_type"] == "ValueError", str(g))

    # --- syslog形式 ---
    p = write("t4.log",
              "Dec 13 06:15:30 host sshd[123]: Accepted password for user\n"
              "Dec 13 06:16:01 host sshd[123]: error: maximum authentication "
              "attempts exceeded\n")
    entries, total, unparsed = lg.parse_log(p)
    check("syslog 時刻が拾える",
          entries and entries[0].dt is not None and entries[0].dt.hour == 6,
          str(entries[0].dt) if entries else "なし")

    # --- Apache error log 形式 ---
    p = write("t5.log",
              "[Sun Dec 13 06:15:30.123456 2026] [core:error] [pid 123] "
              "File does not exist: /var/www/favicon.ico\n")
    entries, total, unparsed = lg.parse_log(p)
    check("Apache 時刻とレベル",
          entries and entries[0].dt is not None
          and entries[0].level == "ERROR",
          f"dt={entries[0].dt} lv={entries[0].level}" if entries else "なし")

    # --- 個人情報ガード ---
    p = write("t6.log",
              "2026-12-13 06:00:01 ERROR 送信に失敗しました user@example.com 宛\n"
              "2026-12-13 06:01:01 ERROR 送信に失敗しました user@example.com 宛\n"
              "2026-12-13 06:02:01 ERROR 電話 090-1234-5678 へ連絡できません\n")
    r = analyze_file(p)
    pub = json.dumps(r, ensure_ascii=False)
    check("ガード 内容が出力に無い",
          "user@example.com" not in pub and "090-1234-5678" not in pub,
          "メール・電話番号が報告書に含まれていない")
    check("ガード 件数だけ示す",
          r["summary"]["guarded_lines"] == 3
          and all(g["guarded"] for g in r["groups"]),
          str(r["summary"]))
    md = lg.render_markdown(r)
    check("ガード Markdownにも内容が無い",
          "user@example.com" not in md and "090-1234-5678" not in md, "md")

    # --- min-level の切り替え ---
    p = write("t7.log",
              "2026-12-13 06:00:01 WARN 注意です\n"
              "2026-12-13 06:01:01 INFO 通常です\n")
    r_all = analyze_file(p, "warn")
    r_err = analyze_file(p, "error")
    check("min-level warn は警告を含む",
          r_all["summary"]["findings"]["warnings"] == 1, str(r_all["summary"]))
    check("min-level error は警告を含まない",
          r_err["summary"]["findings"]["warnings"] == 0
          and r_err["groups"] == [], str(r_err["summary"]))

    # --- 時系列の並び ---
    p = write("t8.log",
              "2026-12-13 06:05:00 ERROR 後れて記録された失敗 B\n"
              "2026-12-13 06:01:00 ERROR 先に起きた失敗 A\n")
    r = analyze_file(p)
    check("時系列 時刻順に並ぶ",
          r["timeline"][0]["time"].endswith("06:01:00")
          and r["groups"][0]["signature"].endswith("A"), str(r["timeline"]))

    # --- 頻度 ---
    p = write("t9.log",
              "2026-12-13 06:00:00 ERROR 同じ失敗です\n"
              "2026-12-13 07:00:00 ERROR 同じ失敗です\n"
              "2026-12-13 08:00:00 ERROR 同じ失敗です\n")
    r = analyze_file(p)
    g = r["groups"][0] if r["groups"] else {}
    check("頻度 3件/2時間=1.5",
          g.get("per_hour") == 1.5, str(g.get("per_hour")))

    # --- 空ファイル・壊れた行 ---
    p = write("t10.log", "")
    r = analyze_file(p)
    check("空ファイル", r["summary"]["total_lines"] == 0
          and r["groups"] == [], str(r["summary"]))
    p = write("t11.log",
              "\x00\x01 バイナリ混じりの行です\n"
              "時刻もレベルも無い文章の行です\n"
              "2026-12-13 06:00:01 INFO 正常な行です\n")
    entries, total, unparsed = lg.parse_log(p)
    check("壊れた行でも止まらない", total == 3 and len(entries) == 3,
          f"total={total} entries={len(entries)}")

    # --- CLI ---
    p = write("t12.log", "2026-12-13 06:00:01 INFO 問題なし\n")
    cp = run_cli("read", p)
    check("CLI エラーなしは終了コード0", cp.returncode == 0,
          f"rc={cp.returncode}")
    p = write("t13.log", "2026-12-13 06:00:01 ERROR 失敗しました\n")
    cp = run_cli("read", p)
    check("CLI エラーありは終了コード1", cp.returncode == 1,
          f"rc={cp.returncode}")
    cp = run_cli("read", os.path.join(TEST_DIR, "ありません.log"))
    check("CLI ファイルなしは終了コード2", cp.returncode == 2,
          f"rc={cp.returncode}")
    outp = os.path.join(TEST_DIR, "report.json")
    cp = run_cli("read", p, "--json", "--out", outp)
    ok = cp.returncode == 1 and os.path.isfile(outp)
    if ok:
        with open(outp, encoding="utf-8") as f:
            d = json.load(f)
        ok = d["tool"] == "logyomi" and d["summary"]["findings"]["errors"] == 1
    check("CLI --json --out でJSONファイル", ok, outp)

    # --- 読み取り専用（対象ファイルを変更しない） ---
    import hashlib
    p = write("t14.log", "2026-12-13 06:00:01 ERROR 失敗しました\n")
    with open(p, "rb") as f:
        before = hashlib.sha256(f.read()).hexdigest()
    run_cli("read", p)
    with open(p, "rb") as f:
        after = hashlib.sha256(f.read()).hexdigest()
    check("読み取り専用 対象のハッシュ不変", before == after, before[:12])

    # --- 同梱サンプルの確認 ---
    for name, want_groups in (("demo-app.log", 3), ("demo-python.log", 1),
                              ("demo-server.jsonl", 2)):
        sp = os.path.join(HERE, "samples", name)
        r = analyze_file(sp)
        check(f"サンプル {name}", len(r["groups"]) == want_groups,
              f"groups={len(r['groups'])}")

    n_pass = sum(1 for _, ok in results if ok)
    print("----")
    print("合計 %d 件中 %d 件合格" % (len(results), n_pass))
    return 0 if n_pass == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
