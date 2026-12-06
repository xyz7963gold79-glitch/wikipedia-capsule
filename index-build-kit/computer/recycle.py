# -*- coding: utf-8 -*-
"""リサイクル計算：終わったリソースへ、同じ計算の続きを立て続けに流し込む。

代表の発案（2026-12-06）：
  「同じ計算の続きを、終了したリソースに立て続けに流し込みます」

従来の配分は plan.json で言語ごとに担当リソースを固定していたため、
早く終わったリソースは手持ち無沙汰になり、重い言語を抱えたリソースは
詰まったままだった。リサイクル計算では配分を固定せず、司令塔が持つ
共有の仕事キューから、空いたワーカーが次の仕事を1つずつ受け取る。

仕事の単位（チケット）＝「1言語 × 次の1段階」を、時間予算で区切れる
大きさで出す。再建造のように長い段階は、予算が尽きた所で切り上げ、
途中状態を「継ぎ手包み（handoff bundle）」にしてキューへ戻す。
次に受け取ったワーカーは、どのリソースであっても包みを開けて
続きから再開できる。

引き継ぎが機械に依存しない根拠（2026-12-06 点検）:
  world_build.py の途中状態は langs/ 内の3ファイルだけにある。
    <db>.zdot.tmp          完成済みブロックまでの出力
    <db>.buildstate.json   pos／articles_done／total_bytes／blocks_meta／
                           stream_off（blocks_meta の cert は内容の
                           SHA-256、stream_off はダンプ展開流の位置）
    <db>.titles.tmp        題名（1行1件、行数 == articles_done）
  再開の判定は「tmp の大きさ == pos」「題名の行数 == articles_done」
  というファイルだけの照合で、建造した機械の情報は含まれない。
  完成時に埋め込まれる条件ドット（建造時刻・ディスク容量・環境変数）は
  最終化の時にだけ書かれ、照合はファイルのハッシュではなく中身の証明
  （記事数／本文バイト数／Merkleルート）で決めるため、A が作りかけた
  ブロックを B が引き継いで完成させても、証明は一致する。
  ダンプその物は db＋日付＋バイト数で同一性が特定でき、どのリソース
  でも同じ物を再取得できる。

ゲート: 本格稼働（work）は従来どおり frwiki の照合一致まで閉じる。
        点検（--test-db で1言語だけ通す）は computer.py の test と
        同じくゲートの外で認める。

使い方:
  python3 recycle.py status
  python3 recycle.py next   --worker <名前>          次のチケットを1つ占有して表示
  python3 recycle.py work   --worker <名前> [--slice-min N] [--loop-min N]
                                                     空くたびに次を受け取り続ける
  python3 recycle.py work   --worker <名前> --test-db <db> [--slice-min N]
                                                     点検：1言語だけゲートの外で回す
  python3 recycle.py handoff export <db> [--worker <名前>]
  python3 recycle.py handoff import <db> --from <包みの置き場所>

前提: env -u PYTHONNOUSERSITE
      PYTHONPATH=/home/hatch/.local/lib/python3.12/site-packages
"""
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))  # world-capsule-app/（parallel_driver）

import computer  # noqa: E402  司令塔の部品（状態・係・占有）を再利用する
import parallel_driver  # noqa: E402

HANDOFF_NAME = "handoff"          # yard/<db>/handoff/ に包みを置く
BUNDLE_FILES = ("zdot.part", "buildstate.json", "titles.tmp",
                "manifest.json")


def log(msg):
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}", flush=True)


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


# ---------------- 途中状態の点検 ----------------

def partial_info(langs_dir, db):
    """langs/ 内の途中状態を点検する。

    戻り値: (状態, 情報dict)
      状態 = "none"       途中状態は無い
             "ok"         引き継ぎ可能（ファイル照合が一致）
             "broken"     ファイルはあるが照合が合わない（引き継げない）
    """
    tmp = os.path.join(langs_dir, db + ".zdot.tmp")
    state = os.path.join(langs_dir, db + ".buildstate.json")
    titles = os.path.join(langs_dir, db + ".titles.tmp")
    if not (os.path.exists(tmp) and os.path.exists(state)
            and os.path.exists(titles)):
        return "none", {}
    try:
        st = json.load(open(state, encoding="utf-8"))
        if os.path.getsize(tmp) != st["pos"]:
            return "broken", {"reason": "zdot.tmp の大きさが pos と違う",
                              **st}
        with open(titles, "rb") as f:
            n = f.read().count(b"\n")
        if n != st["articles_done"]:
            return "broken", {"reason": "題名の行数が articles_done と違う",
                              **st}
        return "ok", st
    except Exception as ex:
        return "broken", {"reason": f"buildstate が読めない: {ex}"}


# ---------------- 継ぎ手包み ----------------

def export_handoff(langs_dir, db, out_dir, worker=None, dump_info=None):
    """途中状態を継ぎ手包みにして out_dir へ出す。

    包みの中身: zdot.part（.zdot.tmp の写し）／buildstate.json／
    titles.tmp／manifest.json（引き継ぎに必要な素性）。
    戻り値: manifest dict。途中状態が無い・壊れている場合は例外。
    """
    status, info = partial_info(langs_dir, db)
    if status != "ok":
        raise ValueError(f"{db}: 引き継げる途中状態が無い（{status}）"
                         f" {info.get('reason', '')}")
    os.makedirs(out_dir, exist_ok=True)
    shutil.copyfile(os.path.join(langs_dir, db + ".zdot.tmp"),
                    os.path.join(out_dir, "zdot.part"))
    shutil.copyfile(os.path.join(langs_dir, db + ".buildstate.json"),
                    os.path.join(out_dir, "buildstate.json"))
    shutil.copyfile(os.path.join(langs_dir, db + ".titles.tmp"),
                    os.path.join(out_dir, "titles.tmp"))
    manifest = {
        "format": "recycle-handoff/1",
        "db": db,
        "articles_done": info["articles_done"],
        "blocks_done": len(info["blocks_meta"]),
        "pos": info["pos"],
        "total_bytes": info["total_bytes"],
        "stream_off": info.get("stream_off"),
        "dump": dump_info,          # {"date":..., "bytes":..., "name":...}
        "exported_by": worker,
        "exported_at": now(),
    }
    with open(os.path.join(out_dir, "manifest.json"), "w",
              encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    return manifest


def import_handoff(bundle_dir, langs_dir, db):
    """継ぎ手包みを langs_dir へ開け、続きから建造できる状態にする。

    包みのファイル照合（pos／題名行数）を開けた先でも確かめる。
    既に完成している言語・別の途中状態がある場所へは上書きしない。
    戻り値: manifest dict。
    """
    man_path = os.path.join(bundle_dir, "manifest.json")
    if not os.path.exists(man_path):
        raise ValueError(f"{bundle_dir}: manifest.json が無い")
    man = json.load(open(man_path, encoding="utf-8"))
    if man.get("db") != db:
        raise ValueError(f"包みは {man.get('db')} 用で、{db} ではない")
    if os.path.exists(os.path.join(langs_dir, db + ".json")):
        raise ValueError(f"{db}: 既に完成している（包みは不要）")
    status, _ = partial_info(langs_dir, db)
    if status != "none":
        raise ValueError(f"{db}: 開け先に別の途中状態がある（{status}）")
    os.makedirs(langs_dir, exist_ok=True)
    shutil.copyfile(os.path.join(bundle_dir, "zdot.part"),
                    os.path.join(langs_dir, db + ".zdot.tmp"))
    shutil.copyfile(os.path.join(bundle_dir, "buildstate.json"),
                    os.path.join(langs_dir, db + ".buildstate.json"))
    shutil.copyfile(os.path.join(bundle_dir, "titles.tmp"),
                    os.path.join(langs_dir, db + ".titles.tmp"))
    status, info = partial_info(langs_dir, db)
    if status != "ok":
        raise ValueError(f"{db}: 開けた後の照合が合わない {info}")
    if info["articles_done"] != man["articles_done"]:
        raise ValueError(f"{db}: 包みの記事数と状態が食い違う")
    return man


def yard_handoff_dir(db):
    return os.path.join(computer.YARD, db, HANDOFF_NAME)


def yard_partial(db):
    """司令塔の作業場にある途中状態／包みの有無を返す。"""
    wd = os.path.join(computer.YARD, db)
    langs = os.path.join(wd, "langs")
    st_langs, _ = partial_info(langs, db) if os.path.isdir(langs) \
        else ("none", {})
    bundle = os.path.exists(os.path.join(wd, HANDOFF_NAME, "manifest.json"))
    return st_langs, bundle


def export_yard_handoff(db, worker=None):
    """作業場の途中状態を作業場の handoff/ へ包む（状態にも記録）。"""
    wd = computer.workdir(db)
    st = computer.load_state()
    e = st.get(db, {})
    dump = e.get("dump")
    dump_info = None
    if dump and os.path.exists(dump):
        dump_info = {"date": e.get("dump_date"),
                     "bytes": os.path.getsize(dump),
                     "name": os.path.basename(dump)}
    man = export_handoff(os.path.join(wd, "langs"), db,
                         yard_handoff_dir(db), worker=worker,
                         dump_info=dump_info)
    computer.set_entry(st, db, handoff=man)
    computer.push_history(st, db, "handoff-export", worker or "-",
                          f"包みを用意（記事 {man['articles_done']:,} 件まで）")
    computer.save_state(st)
    log(f"{db}: 継ぎ手包みを用意（完了ブロック {man['blocks_done']} / "
        f"記事 {man['articles_done']:,} 件）")
    return man


def import_yard_handoff(db, bundle_dir):
    wd = computer.workdir(db)
    man = import_handoff(bundle_dir, os.path.join(wd, "langs"), db)
    log(f"{db}: 継ぎ手包みを開けた（記事 {man['articles_done']:,} 件から"
        f"続き）")
    return man


# ---------------- 共有の仕事キュー ----------------

# 次の段階の優先順位（小さいほど先）。
# 再建造の「続き」が最優先＝沈んだ計算量を無駄にしない。
def _ticket_rank(db, stage, continuation):
    if stage == "rebuild" and continuation:
        return 0
    return {"verify": 1, "index": 2, "rebuild": 3, "fetch": 4}[stage]


def next_ticket(st, only=None):
    """キューから次のチケットを1つ選ぶ（占有はしない）。

    戻り値: {"db", "stage", "continuation"} または None。
    continuation は再建造の続き（途中状態か包みがある）かどうか。
    """
    best = None
    for db in sorted(st):
        if only and db not in only:
            continue
        e = st[db]
        if not isinstance(e, dict):
            continue
        stage = computer.NEXT.get(e.get("stage"))
        if not stage or not computer.claimable(st, db, stage):
            continue
        continuation = False
        if stage == "rebuild":
            p, b = yard_partial(db)
            continuation = (p == "ok") or b
        rank = (_ticket_rank(db, stage, continuation), db)
        if best is None or rank < best[0]:
            best = (rank, {"db": db, "stage": stage,
                           "continuation": continuation})
    return best[1] if best else None


def claim_ticket(st, ticket, worker):
    db, stage = ticket["db"], ticket["stage"]
    st[db]["claim"] = {"stage": stage, "worker": worker,
                       "ts": time.time(), "via": "recycle"}
    computer.save_state(st)


def run_ticket(ticket, worker, slice_min=None):
    """チケットを1枚分だけ進める。再建造が予算切れで未完なら、
    継ぎ手包みを作ってキューへ戻す（続きは次のワーカーが受け取る）。"""
    db, stage = ticket["db"], ticket["stage"]
    st = computer.load_state()
    if stage == "rebuild":
        result = computer.run_stage_on(st, db, stage, worker,
                                       budget_min=slice_min)
    else:
        result = computer.run_stage_on(st, db, stage, worker)
    if stage == "rebuild" and result == "incomplete":
        try:
            export_yard_handoff(db, worker)
        except ValueError as ex:
            log(f"{db}: 包みは作らなかった（{ex}）")
    return result


# ---------------- 命令 ----------------

def cmd_status():
    st = computer.load_state()
    cont = []
    for db in sorted(st):
        if isinstance(st[db], dict) and st[db].get("stage") == "fetched":
            p, b = yard_partial(db)
            if p == "ok" or b:
                cont.append(db)
    opened, why = parallel_driver.gate_open()
    print("== リサイクル計算 ==")
    print(f"ゲート（frwiki）: {'開' if opened else '閉'} — {why}")
    print(f"再建造の続き待ち: {len(cont)} 件"
          + (f"（{', '.join(cont[:10])}）" if cont else ""))
    t = next_ticket(st)
    print(f"次のチケット: {t if t else 'なし'}")


def cmd_next(worker):
    st = computer.init_state()
    t = next_ticket(st)
    if not t:
        print("チケットは無い（全て占有中か、仕事が尽きた）")
        return
    claim_ticket(st, t, worker)
    print(json.dumps(t, ensure_ascii=False))


def cmd_work(worker, slice_min=None, loop_min=None, only=None,
             test_db=None):
    if test_db:
        only = [test_db]
    else:
        opened, why = parallel_driver.gate_open()
        if not opened:
            log(f"ゲートが閉じているため本格稼働しない: {why}")
            return
    deadline = time.time() + loop_min * 60 if loop_min else None
    n = 0
    stalled = {}  # db -> 前回の未完時に完了していた記事数（進まない場合の検出）
    while True:
        st = computer.init_state()
        t = next_ticket(st, only=only)
        if not t:
            log("キューが空になった")
            break
        claim_ticket(st, t, worker)
        log(f"チケット: {t['db']} / {t['stage']}"
            f"{'（続き）' if t['continuation'] else ''}")
        r = run_ticket(t, worker, slice_min=slice_min)
        n += 1
        log(f"{t['db']}: {t['stage']} → {r}")
        if r == "incomplete":
            _, info = partial_info(
                os.path.join(computer.YARD, t["db"], "langs"), t["db"])
            done = info.get("articles_done", 0)
            if stalled.get(t["db"]) == done:
                log(f"{t['db']}: 予算内では1ブロックも進まないため、"
                    f"このワーカーでは打ち切る（スライス予算を大きくする事）")
                break
            stalled[t["db"]] = done
        if test_db:
            break
        if deadline and time.time() >= deadline:
            log(f"ループ予算 {loop_min} 分を使い切った（{n} 枚処理）")
            break
    log(f"リサイクル計算 終了: {n} 枚のチケットを処理")


def main():
    args = sys.argv[1:]
    if not args:
        cmd_status()
        return
    cmd = args[0]
    rest = args[1:]

    def opt(name, default=None):
        return rest[rest.index(name) + 1] if name in rest else default

    if cmd == "status":
        cmd_status()
    elif cmd == "next":
        cmd_next(opt("--worker", "recycle-1"))
    elif cmd == "work":
        slice_min = opt("--slice-min")
        loop_min = opt("--loop-min")
        cmd_work(opt("--worker", "recycle-1"),
                 slice_min=float(slice_min) if slice_min else None,
                 loop_min=float(loop_min) if loop_min else None,
                 test_db=opt("--test-db"))
    elif cmd == "handoff":
        sub = rest[0]
        db = rest[1]
        if sub == "export":
            export_yard_handoff(db, opt("--worker"))
        elif sub == "import":
            import_yard_handoff(db, opt("--from"))
        else:
            print(f"知らない下位命令: {sub}（export / import）")
    else:
        print(f"知らない命令: {cmd}")


if __name__ == "__main__":
    main()
