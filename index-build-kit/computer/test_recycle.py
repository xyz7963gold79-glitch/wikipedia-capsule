# -*- coding: utf-8 -*-
"""リサイクル計算の引き継ぎ確認テスト。

合成ダンプ（40,000記事＝3ブロック）を使い、次の流れを実物で確かめる。

  1. 基準建造：キットCで中断なしに建造し、Merkleルートを控える
  2. ワーカーA：キットAで建造を始め、ブロック1完了の直後に止める
  3. 継ぎ手包み：A の途中状態を recycle.export_handoff で包む
  4. ワーカーB：別のキットBへ包みを開け（import_handoff）、同じ
     ダンプ（バイト数で同一性を確認）から続きを建造して完走する
  5. 照合：B の完成品の記事数と Merkle ルートが基準と一致する事
  6. キューの単体確認：続きのある再建造が最優先で選ばれる事、
     包みの二重開けが拒否される事

使い方: env -u PYTHONNOUSERSITE \
  PYTHONPATH=/home/hatch/.local/lib/python3.12/site-packages \
  python3 test_recycle.py
"""
import bz2
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
KIT_SRC = os.path.join(APP, "remote-kit")
SANDBOX = "/tmp/recycle-test"
DB = "testwiki"
N_ARTICLES = 40000
BLOCK = 16384

sys.path.insert(0, HERE)
import recycle  # noqa: E402

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}: {name} {detail}", flush=True)


def pyenv():
    env = dict(os.environ)
    env.pop("PYTHONNOUSERSITE", None)
    env["PYTHONPATH"] = "/home/hatch/.local/lib/python3.12/site-packages"
    return env


def make_dump(path):
    words = ("the capsule train carries knowledge to every star "
             "and the children read the pages with bright eyes ")
    with bz2.open(path, "wt", encoding="utf-8") as f:
        f.write('<mediawiki xmlns="http://www.mediawiki.org/xml/'
                'export-0.11/">')
        for i in range(1, N_ARTICLES + 1):
            text = (f"Article {i} of the recycle handover test. "
                    + words * 30 + f" End of article {i}.")
            f.write(f"<page><title>Recycle Page {i:05d}</title><ns>0</ns>"
                    f"<revision><text xml:space=\"preserve\">{text}</text>"
                    f"</revision></page>")
        f.write("</mediawiki>")


def make_kit(name):
    kit = os.path.join(SANDBOX, name)
    os.makedirs(os.path.join(kit, "langs"))
    for fn in ("zdot.py", "world_build.py", "build_index_remote.py",
               "remote_build_one.py", "remote_records.json"):
        shutil.copyfile(os.path.join(KIT_SRC, fn), os.path.join(kit, fn))
    shutil.copyfile(os.path.join(HERE, "common", "chunk_build_one.py"),
                    os.path.join(kit, "chunk_build_one.py"))
    return kit


def run_build(kit, dump, timeout=None):
    return subprocess.call(
        [sys.executable, os.path.join(kit, "world_build.py"), DB, dump],
        cwd=kit, env=pyenv(), timeout=timeout,
        stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)


def main():
    if os.path.exists(SANDBOX):
        shutil.rmtree(SANDBOX)
    os.makedirs(SANDBOX)
    dump = os.path.join(SANDBOX, f"{DB}-20261101-pages-articles.xml.bz2")
    print("合成ダンプを作成中…", flush=True)
    make_dump(dump)
    dump_bytes = os.path.getsize(dump)
    print(f"ダンプ: {dump_bytes:,} バイト / {N_ARTICLES:,} 記事", flush=True)

    # ---- 1. 基準建造（キットC、中断なし） ----
    kit_c = make_kit("kitC")
    t0 = time.time()
    rc = run_build(kit_c, dump)
    ref = json.load(open(os.path.join(kit_c, "langs", DB + ".json")))
    check("基準建造が完走", rc == 0 and ref["articles"] == N_ARTICLES,
          f"（{time.time() - t0:.1f} 秒, merkle={ref['merkle'][:16]}…）")

    # ---- 2. ワーカーA：ブロック1の直後で止める ----
    kit_a = make_kit("kitA")
    proc = subprocess.Popen(
        [sys.executable, os.path.join(kit_a, "world_build.py"), DB, dump],
        cwd=kit_a, env=pyenv(), stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True)
    saw_block1 = False
    for line in proc.stdout:
        if "ブロック 1 完了" in line:
            saw_block1 = True
            break
    proc.terminate()
    proc.wait()
    check("ワーカーAがブロック1完了後に停止", saw_block1)
    status, info = recycle.partial_info(os.path.join(kit_a, "langs"), DB)
    check("Aの途中状態が引き継ぎ可能", status == "ok",
          f"（記事 {info.get('articles_done')} 件まで）")
    if status != "ok" or info.get("articles_done") != BLOCK:
        check("引き継ぎ本試験", False, "前提が崩れたため中止")
        return 1

    # ---- 3. 継ぎ手包みに詰める ----
    bundle = os.path.join(SANDBOX, "bundle")
    man = recycle.export_handoff(
        os.path.join(kit_a, "langs"), DB, bundle, worker="worker-A",
        dump_info={"date": "20261101", "bytes": dump_bytes,
                   "name": os.path.basename(dump)})
    check("継ぎ手包みを作成", man["articles_done"] == BLOCK
          and os.path.exists(os.path.join(bundle, "manifest.json")))

    # ---- 4. ワーカーB：別のキットへ開けて完走 ----
    kit_b = make_kit("kitB")
    dump_b = os.path.join(kit_b, os.path.basename(dump))
    shutil.copyfile(dump, dump_b)  # 再取得した同一ダンプのつもり
    check("Bのダンプが包みの記録と同一",
          os.path.getsize(dump_b) == man["dump"]["bytes"])
    man_b = recycle.import_handoff(bundle, os.path.join(kit_b, "langs"), DB)
    check("包みをBへ開けた", man_b["articles_done"] == BLOCK)
    try:
        recycle.import_handoff(bundle, os.path.join(kit_b, "langs"), DB)
        check("二重開けの拒否", False, "例外が出なかった")
    except ValueError:
        check("二重開けの拒否", True)
    t0 = time.time()
    rc = run_build(kit_b, dump_b)
    got = json.load(open(os.path.join(kit_b, "langs", DB + ".json"))) \
        if rc == 0 else {}
    check("ワーカーBが続きから完走", rc == 0
          and got.get("articles") == N_ARTICLES,
          f"（{time.time() - t0:.1f} 秒）")

    # ---- 5. 中身の証明が基準と一致する事 ----
    check("記事数・本文・Merkle が基準と一致",
          got.get("articles") == ref["articles"]
          and got.get("body_bytes") == ref["body_bytes"]
          and got.get("merkle") == ref["merkle"],
          f"（merkle={got.get('merkle', '')[:16]}…）")

    # ---- 6. キューの優先順位（単体） ----
    fake = {
        "aaawiki": {"stage": "fetched", "history": []},   # 再建造（新規）
        "bbbwiki": {"stage": "rebuilt", "history": []},   # 照合が次
        "cccwiki": {"stage": "queued", "history": []},    # 取得が次
    }
    orig = recycle.yard_partial
    try:
        recycle.yard_partial = lambda db: ("none", False)
        t = recycle.next_ticket(fake)
        check("通常は照合（verify）が先", t["db"] == "bbbwiki"
              and t["stage"] == "verify", f"→ {t}")
        recycle.yard_partial = lambda db: \
            ("ok", True) if db == "aaawiki" else ("none", False)
        t = recycle.next_ticket(fake)
        check("続きのある再建造が最優先", t["db"] == "aaawiki"
              and t["stage"] == "rebuild" and t["continuation"],
              f"→ {t}")
    finally:
        recycle.yard_partial = orig

    failed = [r for r in RESULTS if not r[1]]
    print(f"\n== 結果: {len(RESULTS) - len(failed)}/{len(RESULTS)} 合格 ==")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
