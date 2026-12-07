# -*- coding: utf-8 -*-
"""キャッシュ消去係の自動テスト。

砂場（使い捨ての疑似ホーム）を作り、その中でだけ消去を行います。
一番大事な確認は「消してはいけない物が消えない事」です:
- 利用者の文書（your_files）の中身と、その中にある __pycache__ すら消えない
- 記憶ファイル（memory）が消えない
- 台帳・鍵らしいファイルが消えない
- シンボリックリンクの対象はたどらない（リンク先の中身が消えない）
- 上限を超えた対象は、設定の誤りを疑って消さない
- 乾いた実行（dry-run）では何も消えない
- 新しいキャッシュ（実行中の道具の物かもしれない）は残る
"""
import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

RESULTS = []


def record(name, ok, detail=""):
    RESULTS.append((name, ok, detail))
    print(("合格" if ok else "不合格") + ": " + name + ((" ― " + detail) if detail else ""))


def write_file(path, data=b"x" * 1024, age_hours=0):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    if age_hours:
        old = time.time() - age_hours * 3600
        os.utime(path, (old, old))


def set_dir_age(path, age_hours):
    old = time.time() - age_hours * 3600
    os.utime(path, (old, old))


def main():
    sandbox = tempfile.mkdtemp(prefix="cache-clean-test-")
    home = os.path.join(sandbox, "home")
    os.makedirs(home)
    os.environ["HOME"] = home

    import cache_clean as cc

    # --- 砂場の用意 ---
    # 消えて良いキャッシュ
    write_file(os.path.join(home, ".cache", "pip", "pkg", "a.bin"))
    write_file(os.path.join(home, ".cache", "pip", "pkg", "b.bin"))
    pyc_old = os.path.join(home, "workspace", "proj", "__pycache__")
    write_file(os.path.join(pyc_old, "mod.cpython-312.pyc"), age_hours=3)
    set_dir_age(pyc_old, 3)
    # 新しいキャッシュ（1時間以内）は残るはず
    pyc_new = os.path.join(home, "workspace", "live", "__pycache__")
    write_file(os.path.join(pyc_new, "now.cpython-312.pyc"))
    # 消してはいけない物
    doc = os.path.join(home, "workspace", "your_files", "大事な文書.txt")
    write_file(doc, data="消えてはいけない".encode("utf-8"))
    pyc_in_protected = os.path.join(home, "workspace", "your_files", "__pycache__")
    write_file(os.path.join(pyc_in_protected, "x.pyc"), age_hours=3)
    set_dir_age(pyc_in_protected, 3)
    memory_file = os.path.join(home, "memory", "2026-12-07.md")
    write_file(memory_file, data="記憶".encode("utf-8"))
    ledger = os.path.join(home, "workspace", "proj", "台帳.json")
    write_file(ledger, data=b"{}")
    keyfile = os.path.join(home, "workspace", "proj", "route-keys", "k.key")
    write_file(keyfile, data=b"dummy")
    # リンク先（保護したい実体）と、それを指すシンボリックリンク
    real_dir = os.path.join(sandbox, "real-cache")
    write_file(os.path.join(real_dir, "実体.bin"))
    link_path = os.path.join(home, ".cache", "linked")
    os.makedirs(os.path.join(home, ".cache"), exist_ok=True)
    os.symlink(real_dir, link_path)
    # 古い一時ファイルと新しい一時ファイル
    tmp_root = os.path.join(sandbox, "tmp")
    old_tmp = os.path.join(tmp_root, "old.tmp")
    new_tmp = os.path.join(tmp_root, "new.tmp")
    write_file(old_tmp, age_hours=24 * 8)
    write_file(new_tmp)

    config = {
        "targets": [
            {"id": "pip-cache", "kind": "tree", "path": "~/.cache/pip",
             "max_bytes": 10 * 1024 * 1024},
            {"id": "ws-pycache", "kind": "named_dirs", "root": "~/workspace",
             "names": ["__pycache__"], "min_age_hours": 1,
             "max_bytes": 10 * 1024 * 1024},
            {"id": "tmp-old", "kind": "old_files", "root": tmp_root,
             "min_age_hours": 168, "max_bytes": 10 * 1024 * 1024},
        ]
    }
    log_path = os.path.join(sandbox, "cleanup_log.jsonl")

    # --- 1. dry-run では何も消えない ---
    rec = cc.do_clean(config, dry_run=True, log_path=log_path)
    record("dry-runでは何も消えない",
           os.path.exists(os.path.join(home, ".cache", "pip", "pkg", "a.bin"))
           and os.path.exists(os.path.join(pyc_old, "mod.cpython-312.pyc"))
           and not os.path.exists(log_path),
           "見積り %d バイト" % rec["total_bytes_freed"])

    # --- 2. 本番の消去 ---
    rec = cc.do_clean(config, dry_run=False, log_path=log_path)
    record("pipキャッシュが消える",
           not os.path.exists(os.path.join(home, ".cache", "pip")))
    record("古い __pycache__ が消える", not os.path.exists(pyc_old))
    record("新しい __pycache__ は残る",
           os.path.exists(os.path.join(pyc_new, "now.cpython-312.pyc")))
    record("利用者の文書が残る", os.path.exists(doc))
    record("保護対象の中の __pycache__ も残る",
           os.path.exists(os.path.join(pyc_in_protected, "x.pyc")))
    record("記憶ファイルが残る", os.path.exists(memory_file))
    record("台帳が残る", os.path.exists(ledger))
    record("鍵ファイルが残る", os.path.exists(keyfile))
    record("古い一時ファイルだけ消える",
           not os.path.exists(old_tmp) and os.path.exists(new_tmp))
    record("消去の記録が残る",
           os.path.exists(log_path)
           and json.loads(open(log_path, encoding="utf-8").readline())["total_bytes_freed"] > 0)

    # --- 3. シンボリックリンクの対象は丸ごと飛ばす ---
    config_link = {"targets": [
        {"id": "linked", "kind": "tree", "path": "~/.cache/linked",
         "max_bytes": 10 * 1024 * 1024}]}
    rec = cc.do_clean(config_link, dry_run=False, log_path=log_path)
    record("シンボリックリンクの対象は消さない",
           os.path.exists(os.path.join(real_dir, "実体.bin"))
           and any(a["type"] == "target_is_symlink" for a in rec["anomalies"]))

    # --- 4. 上限を超えた対象は消さない ---
    big = os.path.join(home, ".cache", "big")
    write_file(os.path.join(big, "big.bin"), data=b"y" * 4096)
    config_big = {"targets": [
        {"id": "big", "kind": "tree", "path": "~/.cache/big", "max_bytes": 100}]}
    rec = cc.do_clean(config_big, dry_run=False, log_path=log_path)
    record("上限を超えた対象は消さない",
           os.path.exists(os.path.join(big, "big.bin"))
           and any(a["type"] == "target_too_big" for a in rec["anomalies"]))

    # --- 5. 保護対象の中の対象は異常として止まる ---
    config_bad = {"targets": [
        {"id": "bad", "kind": "tree", "path": "~/workspace/your_files",
         "max_bytes": 10 * 1024 * 1024}]}
    rec = cc.do_clean(config_bad, dry_run=False, log_path=log_path)
    record("保護対象そのものを対象にできない",
           os.path.exists(doc)
           and any(a["type"] == "target_in_protected" for a in rec["anomalies"]))
    chk = cc.do_check(config_bad, "(test)")
    record("設定の点検でも重なりを検出する", len(chk["problems"]) >= 1)

    # --- 5b. ホーム直下を丸ごと消す対象は作れない ---
    config_home = {"targets": [
        {"id": "home", "kind": "tree", "path": "~",
         "max_bytes": 10 * 1024 * 1024}]}
    rec = cc.do_clean(config_home, dry_run=True, log_path=log_path)
    record("ホーム直下を丸ごと消す対象は異常になる",
           any(a["type"] == "target_too_broad" for a in rec["anomalies"])
           and os.path.exists(doc))

    # --- 6. 記録の集計 ---
    rep = cc.do_report(log_path)
    record("記録の集計が返る", rep["count"] >= 3 and rep["total_bytes_freed"] > 0,
           "記録 %d 件／累計 %d バイト" % (rep["count"], rep["total_bytes_freed"]))

    shutil.rmtree(sandbox, ignore_errors=True)
    failed = [r for r in RESULTS if not r[1]]
    print("")
    print("テスト結果: %d/%d 合格" % (len(RESULTS) - len(failed), len(RESULTS)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
