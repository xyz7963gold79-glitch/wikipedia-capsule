# -*- coding: utf-8 -*-
"""時間予算つき建造ランナー（Lightning AI / CircleCI / Codespaces / Colab 共通）。

remote_build_one.py と同じ流れ（取得 → ZDOT再建造 → 証明照合 → 本体照合 →
索引構築）を、セッションやジョブの時間上限に合わせて区切れる形にした物。

world_build.py はブロック（16,384記事）ごとに buildstate を保存するため、
途中で止めても次回の実行で続きから建造できる。このランナーは予算が
尽きたら終了コード 75 で抜け、呼び出し側が再実行すれば続きが進む。

置き場所: 建造キット（zdot.py / world_build.py / build_index_remote.py /
remote_build_one.py / remote_records.json）と同じフォルダに置いて使う。

使い方: python3 chunk_build_one.py <dbname> [--budget-min N]
終了コード: 0=成功（または成功済み） / 3=照合不一致 / 4=本体の照合不一致 /
            2=取得・建造の失敗 / 75=予算切れで未完（再実行で続き）
"""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import remote_build_one as rbo  # noqa: E402

FINALIZE_RESERVE_SEC = 120  # 照合・本体取得・索引に残す見込み（予算判定用）


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def build_complete(db):
    """world_build.py が最後まで走り切ったか。
    完成時は langs/<db>.json（建造記録）が書かれ、buildstate が消える。"""
    rec = os.path.join(rbo.LANGS, db + ".json")
    state = os.path.join(rbo.LANGS, db + ".buildstate.json")
    return os.path.exists(rec) and not os.path.exists(state)


def main():
    db = sys.argv[1]
    budget = None
    if "--budget-min" in sys.argv:
        budget = float(sys.argv[sys.argv.index("--budget-min") + 1]) * 60
    t0 = time.time()

    def left():
        return None if budget is None else budget - (time.time() - t0)

    records = json.load(open(os.path.join(HERE, "remote_records.json")))
    rec = records[db]
    os.makedirs(rbo.LANGS, exist_ok=True)
    os.makedirs(rbo.WORK, exist_ok=True)
    os.makedirs(rbo.OUT, exist_ok=True)

    result_path = os.path.join(rbo.OUT, f"result-{db}.json")
    if os.path.exists(result_path):
        prev = json.load(open(result_path))
        if prev.get("status") == "ok":
            log(f"{db}: 成功済み（result あり）。何もしない")
            return 0

    zdot = os.path.join(rbo.LANGS, db + ".zdot")
    if not (os.path.exists(zdot) and build_complete(db)):
        dump, date = rbo.fetch_dump(db, rec)
        if not dump:
            rbo.write_result(db, "error", stage="fetch")
            return 2
        log(f"ZDOT 再建造（{date}）")
        timeout = None
        if budget is not None:
            timeout = max(60, int(left() - FINALIZE_RESERVE_SEC))
        try:
            rc = subprocess.call(
                [sys.executable, os.path.join(HERE, "world_build.py"),
                 db, dump], timeout=timeout)
        except subprocess.TimeoutExpired:
            log(f"{db}: 予算切れ。buildstate から次回再開できる")
            return 75
        if rc != 0:
            rbo.write_result(db, "error", stage="build", rc=rc)
            return 2
        os.remove(dump)
    else:
        log(f"{db}: ZDOT は建造済み。照合から再開")

    ok, checks = rbo.verify_zdot(db, rec)
    if not ok:
        rbo.write_result(db, "nomatch", checks)
        return 3
    log("ZDOT 照合一致")
    if not rbo.fetch_body(db, rec):
        rbo.write_result(db, "body-mismatch", checks)
        return 4
    man = {"db": db, "articles": rec["articles"],
           "body_bytes_extracted": rec["body_bytes"],
           "body_sha256": rec["manifest_body_sha256"],
           "xz_bytes": rec["xz_bytes"]}
    with open(os.path.join(rbo.LANGS, db + ".body.xz.manifest.json"),
              "w") as f:
        json.dump(man, f, ensure_ascii=False, indent=1)
    import build_index_remote
    build_index_remote.build(db)
    rbo.write_result(db, "ok", checks, articles=rec["articles"],
                     seconds=round(time.time() - t0, 1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
