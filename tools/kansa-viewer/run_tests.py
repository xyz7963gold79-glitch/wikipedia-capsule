#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
中央監査ビューア（kansa-tool）の自動テスト。

実行: python3 run_tests.py
全件合格で終了コード0、失敗があれば1を返す。
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kansa  # noqa: E402

SAMPLES = os.path.join(HERE, "samples")
RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name +
          (f" ― {detail}" if detail and not cond else ""))


def load_sample(name):
    with open(os.path.join(SAMPLES, name), encoding="utf-8") as f:
        return json.load(f)


def build_from(files, tmp):
    paths = []
    for name in files:
        src = os.path.join(SAMPLES, name)
        dst = os.path.join(tmp, name)
        if name.endswith(".jsonl"):
            shutil.copyfile(src, dst)
        else:
            shutil.copyfile(src, dst)
        paths.append(dst)
    return kansa.build_timeline(paths)


def events_of(timeline, kind=None, tool=None):
    out = timeline["events"]
    if kind:
        out = [e for e in out if e["kind"] == kind]
    if tool:
        out = [e for e in out if e["tool_id"] == tool]
    return out


def test_parse_time():
    dt, s = kansa.parse_time("2026-12-12T11:25:34+00:00")
    check("時刻: ISO+UTC", dt is not None and s.startswith("2026-12-12T11:25:34"))
    dt2, _ = kansa.parse_time("2026-12-12T20:00:00Z")
    check("時刻: Z表記", dt2 is not None and dt2.hour == 20)
    dt3, _ = kansa.parse_time("2026-12-12 09:00:00")
    from datetime import datetime as _dt
    local_off = _dt.now().astimezone().utcoffset().total_seconds()
    check("時刻: タイムゾーン無しは実行した機械の現地時刻",
          dt3 is not None and dt3.utcoffset().total_seconds() == local_off)
    dt4, _ = kansa.parse_time("2026-12-02")
    check("時刻: 日付だけ", dt4 is not None and dt4.day == 2)
    dt5, _ = kansa.parse_time("2026/12/02 10:11:12")
    check("時刻: スラッシュ区切り", dt5 is not None and dt5.hour == 10)
    dt6, _ = kansa.parse_time(0)
    check("時刻: エポック秒", dt6 is not None and dt6.year == 1970)
    dt7, raw = kansa.parse_time("いつか")
    check("時刻: 解釈できない値はNoneで原文を残す", dt7 is None and raw == "いつか")
    # 異なるタイムゾーン同士の前後関係（20:00+09:00 は 11:00 UTC）
    a, _ = kansa.parse_time("2026-12-12T20:00:00+09:00")
    b, _ = kansa.parse_time("2026-12-12T11:25:34+00:00")
    check("時刻: タイムゾーンをまたいだ比較", a < b)


def test_tsunagi_vault(tmp):
    tl = build_from(["sample_tsunagi_vault.json"], tmp)
    evs = events_of(tl, kind="snapshot")
    check("つなぎ保管庫: スナップショットが1件の行になる", len(evs) == 1)
    ev = evs[0]
    check("つなぎ保管庫: 出典（ファイルと位置）が残る",
          ev["source_file"].endswith("sample_tsunagi_vault.json")
          and ev["source_locator"] == "snapshots[0]")
    check("つなぎ保管庫: 件数が詳細に入る", "記録 3件" in ev["detail"])
    check("つなぎ保管庫: エラー無しは異常でない", ev["anomaly"] is False)


def test_tsunagi_check(tmp):
    tl = build_from(["sample_check_report.json"], tmp)
    check("照合: 実施の行がある", len(events_of(tl, kind="check")) == 1)
    ch = events_of(tl, kind="record_changed")
    mi = events_of(tl, kind="record_missing")
    ad = events_of(tl, kind="record_added")
    mm = events_of(tl, kind="mirror_mismatch")
    check("照合: 変更・消失・追加が各1件", len(ch) == 1 and len(mi) == 1 and len(ad) == 1)
    check("照合: 変更と消失は食い違いの異常",
          ch[0]["anomaly"] and ch[0]["anomaly_kind"] == "mismatch"
          and mi[0]["anomaly_kind"] == "mismatch")
    check("照合: 追加は異常でない", ad[0]["anomaly"] is False)
    check("照合: 写しの食い違いだけが異常（一致は対象外）", len(mm) == 1)
    check("照合: 相手は出典ラベルから取る",
          ch[0]["partner"] == "ソフトウェアパソコン台帳")


def test_trialkey_ledger(tmp):
    tl = build_from(["sample_trialkeys.json"], tmp)
    issued = events_of(tl, kind="key_issued")
    revoked = events_of(tl, kind="key_revoked")
    check("キー台帳: 発行2件・無効化1件", len(issued) == 2 and len(revoked) == 1)
    check("キー台帳: 無効化は異常（revoked）",
          revoked[0]["anomaly"] and revoked[0]["anomaly_kind"] == "revoked")
    blob = json.dumps(tl, ensure_ascii=False)
    check("キー台帳: 照合用ハッシュは表示物に入らない",
          "0000000000000000000000000000000000000000000000000000000000000000" not in blob
          and "1111111111111111111111111111111111111111111111111111111111111111" not in blob)
    check("キー台帳: 相手は持ち主から取る",
          {e["partner"] for e in issued} == {"相手先A", "相手先B"})


def test_trialkey_expired(tmp):
    led = load_sample("sample_trialkeys.json")
    rec = led["keys"]["TK-0001"]
    rec["expires_at"] = "2020-01-01T00:00:00+09:00"  # 過去の期限・状態は有効のまま
    p = os.path.join(tmp, "expired.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(led, f, ensure_ascii=False)
    tl = kansa.build_timeline([p])
    exp = events_of(tl, kind="key_expired")
    check("キー台帳: 期限を過ぎた有効キーは期限切れの異常になる",
          len(exp) == 1 and exp[0]["anomaly_kind"] == "expired")


def test_trialkey_usage(tmp):
    tl = build_from(["sample_trialkeys.json", "sample_trial_usage.jsonl"], tmp)
    ok = events_of(tl, kind="key_verified")
    ng = events_of(tl, kind="key_failed")
    check("利用記録: 照合ok2件・失敗2件", len(ok) == 2 and len(ng) == 2)
    check("利用記録: 失敗は異常（failure）で結果コードが詳細に残る",
          all(e["anomaly"] and e["anomaly_kind"] == "failure" for e in ng)
          and any("limit_exceeded" in e["detail"] for e in ng))
    check("利用記録: 台帳と組み合わせて相手が引ける",
          {e["partner"] for e in ng} == {"相手先A", "相手先B"})
    check("利用記録: 出典に行の位置が残る",
          all(e["source_locator"].startswith("利用記録[") for e in ok + ng))


def test_kioku(tmp):
    tl = build_from(["sample_memory.json"], tmp)
    mem = events_of(tl, kind="memory")
    check("記憶係: 記憶2件", len(mem) == 2)
    fact = [e for e in mem if e["kind_label"] == "記憶（事実）"]
    check("記憶係: 種別が種類ラベルに入る", len(fact) == 1)
    guarded = [e for e in mem if e["guarded"]]
    check("記憶係: ガード済みは本文を出さない",
          len(guarded) == 1 and "someone@example.com" not in
          json.dumps(tl, ensure_ascii=False))
    tomb = events_of(tl, kind="memory_forgotten")
    check("記憶係: 墓碑が削除の行になり相手も残る",
          len(tomb) == 1 and tomb[0]["partner"] == "相手先B")


def test_summary(tmp):
    tl = build_from(["sample_checkpoints.json", "sample_streams.json"], tmp)
    cp = events_of(tl, kind="summary_checkpoint")
    st = events_of(tl, kind="summary_stream")
    check("要約係: チェックポイント1件", len(cp) == 1 and "決定 2件" in cp[0]["detail"])
    check("要約係: ストリームは開始と更新で2件", len(st) == 2)


def test_guard_generic(tmp):
    p = os.path.join(tmp, "generic.jsonl")
    with open(p, "w", encoding="utf-8") as f:
        f.write(json.dumps({"timestamp": "2026-12-12T05:00:00+09:00",
                            "message": "連絡は 090-1234-5678 まで",
                            "holder": "相手先C"}, ensure_ascii=False) + "\n")
        f.write(json.dumps({"time": "2026-12-12 06:00:00",
                            "text": "通常の記録", "subject": "相手先C"},
                           ensure_ascii=False) + "\n")
    tl = kansa.build_timeline([p])
    evs = tl["events"]
    check("一般形式: 項目名の揺れ（timestamp/time・holder/subject）を吸収",
          len(evs) == 2 and all(e["partner"] == "相手先C" for e in evs))
    check("一般形式: 電話番号を含む行は非表示になり番号が漏れない",
          evs[0]["guarded"] and "090-1234-5678" not in
          json.dumps(tl, ensure_ascii=False))
    check("一般形式: 通常の行は表示される", evs[1]["title"] == "通常の記録")


def test_readonly(tmp):
    targets = [os.path.join(SAMPLES, n) for n in
               ["sample_tsunagi_vault.json", "sample_trialkeys.json",
                "sample_memory.json", "sample_trial_usage.jsonl"]]

    def digest(path):
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()

    before = {t: digest(t) for t in targets}
    kansa.build_timeline(targets)
    after = {t: digest(t) for t in targets}
    check("読み取り専用: 統合しても元の台帳・ログは変わらない", before == after)


def test_filters(tmp):
    tl = build_from(["sample_tsunagi_vault.json", "sample_check_report.json",
                     "sample_trialkeys.json", "sample_trial_usage.jsonl",
                     "sample_memory.json"], tmp)
    evs = tl["events"]
    by_partner = kansa.filter_events(evs, partner="相手先A")
    check("絞り込み: 相手", len(by_partner) == 6
          and all(e["partner"] == "相手先A" for e in by_partner))
    by_tool = kansa.filter_events(evs, tool="tsunagi")
    check("絞り込み: 道具", len(by_tool) == 6
          and all(e["tool_id"] == "tsunagi" for e in by_tool))
    by_kind = kansa.filter_events(evs, kind="key_issued")
    check("絞り込み: 種類", len(by_kind) == 2)
    by_anomaly_kind = kansa.filter_events(evs, kind="mismatch")
    check("絞り込み: 異常の種類でも引ける", len(by_anomaly_kind) == 3)
    anomalies = kansa.filter_events(evs, anomaly=True)
    check("絞り込み: 異常だけ", len(anomalies) == 6
          and all(e["anomaly"] for e in anomalies))
    ranged = kansa.filter_events(evs, since="2026-12-12T02:00:00+09:00",
                                 until="2026-12-12T03:30:00+09:00")
    check("絞り込み: 期間", len(ranged) == 3)


def test_search(tmp):
    tl = build_from(["sample_memory.json", "sample_trialkeys.json"], tmp)
    hits, guarded = kansa.search_events(tl["events"], ["試供"])
    check("検索: 一致が取れる", len(hits) == 1)
    hits2, _ = kansa.search_events(tl["events"], ["someone@example.com"])
    check("検索: ガード済みの本文は検索で漏れない", len(hits2) == 0 and guarded == 1)


def test_stats(tmp):
    tl = build_from(["sample_check_report.json", "sample_trialkeys.json",
                     "sample_trial_usage.jsonl"], tmp)
    st = kansa.compute_stats(tl)
    check("集計: 異常は種類別に数える",
          st["anomalies"] == {"mismatch": 3, "revoked": 1, "failure": 2})
    check("集計: 合計件数", st["total"] == len(tl["events"]) and st["total"] == 12)


def test_broken_and_unknown(tmp):
    bad = os.path.join(tmp, "broken.json")
    with open(bad, "w", encoding="utf-8") as f:
        f.write("{これは壊れたJSON")
    num = os.path.join(tmp, "number.json")
    with open(num, "w", encoding="utf-8") as f:
        f.write("42")
    tl = kansa.build_timeline([bad, num])
    reasons = {os.path.basename(s["file"]): s["reason"] for s in tl["skipped"]}
    check("壊れたファイル: 落ちずに理由つきで飛ばす",
          "broken.json" in reasons and "number.json" in reasons
          and tl["events"] == [])


def test_directory_scan(tmp):
    d = os.path.join(tmp, "scan")
    os.makedirs(d)
    for n in ["sample_tsunagi_vault.json", "sample_memory.json"]:
        shutil.copyfile(os.path.join(SAMPLES, n), os.path.join(d, n))
    out = os.path.join(d, "kansa-timeline.json")
    tl1 = kansa.build_timeline([d], out)
    kansa.save_timeline(tl1, out)
    tl2 = kansa.build_timeline([d], out)
    check("フォルダ走査: 混在フォルダから統合できる", len(tl1["events"]) == 4)
    check("フォルダ走査: 書き出した統合ファイル自体は再取り込みしない",
          len(tl2["events"]) == 4)


def test_sorting(tmp):
    tl = build_from(["sample_checkpoints.json", "sample_trialkeys.json",
                     "sample_tsunagi_vault.json"], tmp)
    stamps = [e["ts"] for e in tl["events"]]
    parsed = [kansa.parse_time(s)[0] for s in stamps]
    check("並び: 異なる形式・タイムゾーンでも時系列順になる",
          parsed == sorted(parsed))


def test_cli(tmp):
    env = dict(os.environ)
    out = os.path.join(tmp, "cli-timeline.json")
    r = subprocess.run([sys.executable, os.path.join(HERE, "kansa.py"),
                        "build", SAMPLES, "--out", out],
                       capture_output=True, text=True, env=env)
    check("CLI: buildが成功する", r.returncode == 0 and os.path.exists(out),
          r.stderr[:200])
    r = subprocess.run([sys.executable, os.path.join(HERE, "kansa.py"),
                        "list", "--timeline", out, "--partner", "相手先A"],
                       capture_output=True, text=True, env=env)
    check("CLI: listで相手の絞り込みができる",
          r.returncode == 0 and "相手先A" in r.stdout)
    r = subprocess.run([sys.executable, os.path.join(HERE, "kansa.py"),
                        "search", "試用キー", "--timeline", out],
                       capture_output=True, text=True, env=env)
    check("CLI: searchが一致を返す", r.returncode == 0 and "件が一致" in r.stdout)
    r = subprocess.run([sys.executable, os.path.join(HERE, "kansa.py"),
                        "stats", "--timeline", out],
                       capture_output=True, text=True, env=env)
    check("CLI: statsに異常の集計が出る",
          r.returncode == 0 and "異常の兆候" in r.stdout)
    r = subprocess.run([sys.executable, os.path.join(HERE, "kansa.py"),
                        "list", "--sources",
                        os.path.join(SAMPLES, "sample_memory.json")],
                       capture_output=True, text=True, env=env, cwd=tmp)
    check("CLI: --sourcesでその場の統合もできる",
          r.returncode == 0 and "記憶" in r.stdout)


def main():
    tmp = tempfile.mkdtemp(prefix="kansa-test-")
    try:
        test_parse_time()
        test_tsunagi_vault(tmp)
        test_tsunagi_check(tmp)
        test_trialkey_ledger(tmp)
        test_trialkey_expired(tmp)
        test_trialkey_usage(tmp)
        test_kioku(tmp)
        test_summary(tmp)
        test_guard_generic(tmp)
        test_readonly(tmp)
        test_filters(tmp)
        test_search(tmp)
        test_stats(tmp)
        test_broken_and_unknown(tmp)
        test_directory_scan(tmp)
        test_sorting(tmp)
        test_cli(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    failed = [r for r in RESULTS if not r[1]]
    print(f"\n{len(RESULTS) - len(failed)}/{len(RESULTS)} 件合格")
    if failed:
        for name, _ok, detail in failed:
            print("FAILED:", name, detail)
        return 1
    print("全件合格")
    return 0


if __name__ == "__main__":
    sys.exit(main())
