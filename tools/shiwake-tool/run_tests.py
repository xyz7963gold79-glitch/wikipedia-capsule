#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""仕訳係（shiwake-tool）の自動テスト。

実データには触りません。材料はすべて一時フォルダの中で作ります。
（実際の索引ファイルでの検証は、別途の実例確認で行います。）
実行: python3 run_tests.py （全件合格で終了コード0）
"""

import importlib.util
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location(
    "shiwake", os.path.join(HERE, "shiwake.py"))
sw_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sw_mod)
Shiwake = sw_mod.Shiwake
ShiwakeError = sw_mod.ShiwakeError

RESULTS = []


def record(name, ok, detail=""):
    RESULTS.append((name, ok, detail))
    print(("PASS" if ok else "FAIL"), name, detail if not ok else "")


def make_sqlite_like(path, extra_bytes=200000):
    """SQLiteの署名を持つバイナリファイルを作る。"""
    with open(path, "wb") as f:
        f.write(b"SQLite format 3\x00")
        f.write(b"\x00" * extra_bytes)


def make_png_like(path):
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(b"\x00" * 128)


def main():
    tmp = tempfile.mkdtemp(prefix="shiwake-test-")
    engine = Shiwake()

    # 1. 小さいテキストの verify はブースターキューへ
    r = engine.route({"job_id": "t1", "kind": "verify",
                      "materials": [{"text": "照合する文章"}]})
    record("小さいテキストのverifyはブースターキュー",
           r["decision"]["destination"] == "booster-queue",
           json.dumps(r, ensure_ascii=False))

    # 2. 大きいsqliteバイナリの完全性チェックは、この機械の並行処理へ
    #    （2026-12-09の実例：ブースターへ運べない仕事の再現）
    db = os.path.join(tmp, "sample_index.sqlite")
    make_sqlite_like(db)
    r = engine.route({"job_id": "t2", "kind": "verify",
                      "requires": ["open-binary"],
                      "materials": [{"path": db}]})
    rejected_ids = [x["destination"] for x in r["rejected"]]
    record("sqliteバイナリのverifyはこの機械の並行処理",
           r["decision"]["destination"] == "local-parallel",
           json.dumps(r, ensure_ascii=False))
    record("sqliteバイナリでブースターは見送り（理由つき）",
           "booster-queue" in rejected_ids
           and any("バイナリ" in reason
                   for x in r["rejected"] if x["destination"] == "booster-queue"
                   for reason in x["reasons"]),
           json.dumps(r["rejected"], ensure_ascii=False))
    m = r["classification"]["materials"][0]
    record("sqliteの仕訳（バイナリ・形式sqlite）",
           m["kind"] == "binary" and m["format"] == "sqlite",
           json.dumps(m, ensure_ascii=False))

    # 3. 文章作成は下請けへ
    r = engine.route({"job_id": "t3", "kind": "writing",
                      "materials": [{"text": "下書きの材料"}]})
    record("文章作成は下請け",
           r["decision"]["destination"] == "subcontractor",
           json.dumps(r, ensure_ascii=False))

    # 4. 実機が必要な仕事は実験代行へ
    r = engine.route({"job_id": "t4", "kind": "compute",
                      "requires": ["real-device"],
                      "materials": [{"text": "確認手順"}]})
    record("実機が必要な仕事は実験代行",
           r["decision"]["destination"] == "device-farm",
           json.dumps(r, ensure_ascii=False))

    # 5. どの処理先にも無い能力は、入れる前に止める
    r = engine.route({"job_id": "t5", "kind": "teleport",
                      "materials": [{"text": "x"}]})
    record("対応先の無い仕事は停止（理由つき）",
           r["stopped"] is True and r["decision"] is None
           and len(r["rejected"]) == len(engine.destinations),
           json.dumps(r, ensure_ascii=False))

    # 6. 小さいバイナリ（PNG）でもブースターへは行かない
    png = os.path.join(tmp, "img.png")
    make_png_like(png)
    r = engine.route({"job_id": "t6", "kind": "verify",
                      "requires": ["open-binary"],
                      "materials": [{"path": png}]})
    record("小さいバイナリでもブースターへは行かない",
           r["decision"]["destination"] == "local-parallel",
           json.dumps(r, ensure_ascii=False))

    # 7. 上限を超える大きいテキストの index はブースターへ行かない
    big_text = os.path.join(tmp, "big.txt")
    with open(big_text, "w", encoding="utf-8") as f:
        f.write("あ" * 40000)  # UTF-8で120000バイト、上限65536を超える
    r = engine.route({"job_id": "t7", "kind": "index",
                      "materials": [{"path": big_text}]})
    booster_reasons = [reason for x in r["rejected"]
                       if x["destination"] == "booster-queue"
                       for reason in x["reasons"]]
    record("上限超えのテキストindexはブースターへ行かない",
           r["decision"]["destination"] == "local-parallel"
           and any("上限" in s for s in booster_reasons),
           json.dumps(r, ensure_ascii=False))

    # 8. 大きいファイルは large-file の能力が自動で加わる
    big_bin = os.path.join(tmp, "big.bin")
    with open(big_bin, "wb") as f:
        f.write(b"\x00" * (engine.large_file_bytes + 1))
    r = engine.route({"job_id": "t8", "kind": "compute",
                      "materials": [{"path": big_bin}]})
    record("大きいファイルはlarge-fileが自動で加わる",
           "large-file" in r["classification"]["required_capabilities"]
           and r["decision"]["destination"] == "local-parallel",
           json.dumps(r["classification"], ensure_ascii=False))

    # 9. テキスト材料のバイト数はUTF-8で数える
    r = engine.route({"job_id": "t9", "kind": "summary",
                      "materials": [{"text": "あいう"}]})
    record("テキスト材料のバイト数はUTF-8換算",
           r["classification"]["materials"][0]["bytes"] == 9
           and r["decision"]["destination"] == "subcontractor",
           json.dumps(r["classification"], ensure_ascii=False))

    # 10. 存在しないファイルは誤りとして止める
    try:
        engine.route({"job_id": "t10", "kind": "verify",
                      "materials": [{"path": os.path.join(tmp, "none.sqlite")}]})
        record("存在しない材料は誤りになる", False, "例外が出なかった")
    except ShiwakeError:
        record("存在しない材料は誤りになる", True)

    # 11. 出力の形（decision／classification／rejected を持つ）
    r = engine.route({"job_id": "t11", "kind": "verify",
                      "materials": [{"text": "x"}]})
    record("出力の形がそろっている",
           all(k in r for k in ("ok", "classification", "decision", "rejected"))
           and r["ok"] is True and r["stopped"] is False,
           json.dumps(r, ensure_ascii=False))

    # 12. 設定で能力表を変えられる（ブースターの上限を広げると振り分けが変わる）
    cfg = json.loads(json.dumps(sw_mod.DEFAULT_CONFIG))
    cfg["destinations"][0]["max_total_bytes"] = 10 ** 9
    engine2 = Shiwake(cfg)
    r = engine2.route({"job_id": "t12", "kind": "index",
                       "materials": [{"path": big_text}]})
    record("設定でブースターの上限を変えられる",
           r["decision"]["destination"] == "booster-queue",
           json.dumps(r, ensure_ascii=False))

    failed = [n for n, ok, _ in RESULTS if not ok]
    print("---")
    print("合計 %d 件中 %d 件合格" % (len(RESULTS), len(RESULTS) - len(failed)))
    if failed:
        print("不合格:", "、".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
