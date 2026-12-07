#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""安全ファイル操作係（safe-file-tool）の自動テスト。

実データには触りません。すべて一時フォルダの中で行います。
実行: python3 run_tests.py （全件合格で終了コード0）
"""

import importlib.util
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location(
    "safe_file", os.path.join(HERE, "safe_file.py"))
sf_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sf_mod)
SafeFile = sf_mod.SafeFile
SafeFileError = sf_mod.SafeFileError

RESULTS = []


def record(name, ok, detail=""):
    RESULTS.append((name, ok, detail))
    print(("PASS" if ok else "FAIL"), name, detail if not ok else "")


def make_env(ttl=3600):
    """一時フォルダに作業範囲と設定を作って SafeFile を返す。"""
    base = tempfile.mkdtemp(prefix="safefile-test-")
    root = os.path.join(base, "work")
    os.makedirs(root)
    cfg = {
        "name": "safe-file-tool",
        "version": "0.2.0",
        "actor": "test-agent",
        "roots": [root],
        "state_dir": os.path.join(base, "state"),
        "allow_direct_write": False,
        "log_reads": True,
        "max_preview_bytes": 65536,
        "max_tree_entries": 10000,
        "max_tree_bytes": 1073741824,
        "max_tree_preview_entries": 1000,
        "plan_ttl_sec": ttl,
        "deny_names": [".git"],
    }
    cfg_path = os.path.join(base, "safe_file.json")
    with open(cfg_path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False)
    outside = os.path.join(base, "outside.txt")
    with open(outside, "w", encoding="utf-8") as f:
        f.write("範囲外の大事なファイル\n")
    return base, root, SafeFile(cfg_path), outside


def expect_error(fn, code):
    try:
        fn()
    except SafeFileError as e:
        return e.code == code
    return False


def main():
    # 1. 範囲外ファイルへの書き込みを止める
    base, root, sf, outside = make_env()
    ok = expect_error(
        lambda: sf.plan("write", path=outside, content=b"x"),
        "out_of_sandbox")
    with open(outside, encoding="utf-8") as f:
        unchanged = f.read() == "範囲外の大事なファイル\n"
    blocked_logged = any(
        e["result"] == "blocked" for e in sf.audit_entries(limit=50))
    record("範囲外への書き込みを止める", ok and unchanged and blocked_logged)
    shutil.rmtree(base, ignore_errors=True)

    # 2. シンボリックリンクでの範囲外への抜け道を止める
    base, root, sf, outside = make_env()
    link = os.path.join(root, "link.txt")
    os.symlink(outside, link)
    ok = expect_error(lambda: sf.read(link), "out_of_sandbox")
    record("シンボリックリンクの抜け道を止める", ok)
    shutil.rmtree(base, ignore_errors=True)

    # 3. 変更前にプレビュー（差分）が出て、実物は変わらない
    base, root, sf, outside = make_env()
    target = os.path.join(root, "note.txt")
    with open(target, "w", encoding="utf-8") as f:
        f.write("一行目\n二行目\n")
    plan = sf.plan("write", path=target,
                   content="一行目\n書き換えた二行目\n".encode("utf-8"))
    diff = plan.get("diff") or ""
    with open(target, encoding="utf-8") as f:
        unchanged = f.read() == "一行目\n二行目\n"
    record("プレビューで差分が出て実物は変わらない",
           ("-二行目" in diff and "+書き換えた二行目" in diff) and unchanged)
    shutil.rmtree(base, ignore_errors=True)

    # 4. 確認なしでは実行されない（直接書き込みの拒否＋トークン違いの拒否）
    base, root, sf, outside = make_env()
    target = os.path.join(root, "a.txt")
    ok1 = expect_error(
        lambda: sf.direct_write(target, "直接".encode("utf-8")),
        "confirmation_required")
    plan = sf.plan("write", path=target, content="中身".encode("utf-8"))
    ok2 = expect_error(lambda: sf.apply(plan["plan_id"], "wrong-token"),
                       "bad_token")
    record("確認なしでは実行されない",
           ok1 and ok2 and not os.path.exists(target))
    # 5. 正しいトークンで実行でき、監査ログに前後のハッシュが残る
    res = sf.apply(plan["plan_id"], plan["token"])
    with open(target, "rb") as f:
        written = f.read() == "中身".encode("utf-8")
    entries = [e for e in sf.audit_entries(limit=50)
               if e["seq"] == res["audit_seq"]]
    logged = bool(entries) and \
        entries[0]["after"][target]["sha256"] == \
        sf_mod.sha256_bytes("中身".encode("utf-8"))
    record("確認つきで実行でき監査ログに残る", written and logged)
    shutil.rmtree(base, ignore_errors=True)

    # 6. プレビュー後に実物が変わっていたら実行を止める（TOCTOU）
    base, root, sf, outside = make_env()
    target = os.path.join(root, "b.txt")
    with open(target, "w", encoding="utf-8") as f:
        f.write("元の内容")
    plan = sf.plan("write", path=target, content="新しい内容".encode())
    with open(target, "w", encoding="utf-8") as f:
        f.write("誰かが先に書き換えた")
    ok = expect_error(lambda: sf.apply(plan["plan_id"], plan["token"]),
                      "changed_since_preview")
    with open(target, encoding="utf-8") as f:
        kept = f.read() == "誰かが先に書き換えた"
    record("プレビュー後の変更を検出して止める", ok and kept)
    shutil.rmtree(base, ignore_errors=True)

    # 7. 監査ログのハッシュチェーン照合と、書き換えの検出
    base, root, sf, outside = make_env()
    target = os.path.join(root, "c.txt")
    plan = sf.plan("write", path=target, content=b"abc")
    sf.apply(plan["plan_id"], plan["token"])
    good = sf.verify_log()["ok"]
    with open(sf.audit_path, encoding="utf-8") as f:
        lines = f.readlines()
    tampered = json.loads(lines[0])
    tampered["detail"] = "後から書き換えた"
    lines[0] = json.dumps(tampered, ensure_ascii=False) + "\n"
    with open(sf.audit_path, "w", encoding="utf-8") as f:
        f.writelines(lines)
    bad = not sf.verify_log()["ok"]
    record("監査ログの照合と書き換え検出", good and bad)
    shutil.rmtree(base, ignore_errors=True)

    # 8. 削除の実行と、undo での復元
    base, root, sf, outside = make_env()
    target = os.path.join(root, "d.txt")
    with open(target, "w", encoding="utf-8") as f:
        f.write("消す前の内容")
    plan = sf.plan("delete", path=target)
    res = sf.apply(plan["plan_id"], plan["token"])
    gone = not os.path.exists(target)
    sf.undo(res["audit_seq"])
    with open(target, encoding="utf-8") as f:
        restored = f.read() == "消す前の内容"
    record("削除と取り消し（復元）", gone and restored)
    shutil.rmtree(base, ignore_errors=True)

    # 9. 上書きの取り消し（控えから元に戻る）
    base, root, sf, outside = make_env()
    target = os.path.join(root, "e.txt")
    with open(target, "w", encoding="utf-8") as f:
        f.write("元の文章")
    plan = sf.plan("write", path=target, content="上書き後".encode())
    res = sf.apply(plan["plan_id"], plan["token"])
    sf.undo(res["audit_seq"])
    with open(target, encoding="utf-8") as f:
        back = f.read() == "元の文章"
    record("上書きの取り消し", back)
    shutil.rmtree(base, ignore_errors=True)

    # 10. 範囲内の読み取りはでき、範囲外の読み取りは止める
    base, root, sf, outside = make_env()
    target = os.path.join(root, "f.txt")
    with open(target, "w", encoding="utf-8") as f:
        f.write("読める内容")
    got = sf.read(target)["content"] == "読める内容"
    ok = expect_error(lambda: sf.read(outside), "out_of_sandbox")
    record("範囲内の読み取りと範囲外の遮断", got and ok)
    shutil.rmtree(base, ignore_errors=True)

    # 11. 状態フォルダ（監査ログの置き場所）はラッパー経由で触れない
    base, root, sf, outside = make_env()
    ok = expect_error(
        lambda: sf.plan("write", path=sf.audit_path, content=b"x"),
        "protected_path")
    record("状態フォルダの保護", ok)
    shutil.rmtree(base, ignore_errors=True)

    # 12. コピーと移動
    base, root, sf, outside = make_env()
    src = os.path.join(root, "g.txt")
    dst = os.path.join(root, "h.txt")
    with open(src, "w", encoding="utf-8") as f:
        f.write("コピー元")
    plan = sf.plan("copy", src=src, dst=dst)
    sf.apply(plan["plan_id"], plan["token"])
    copied = os.path.exists(dst)
    dst2 = os.path.join(root, "i.txt")
    plan = sf.plan("move", src=dst, dst=dst2)
    sf.apply(plan["plan_id"], plan["token"])
    moved = (not os.path.exists(dst)) and os.path.exists(dst2)
    record("コピーと移動", copied and moved)
    shutil.rmtree(base, ignore_errors=True)

    # 13. 追記
    base, root, sf, outside = make_env()
    target = os.path.join(root, "j.txt")
    with open(target, "w", encoding="utf-8") as f:
        f.write("前半")
    plan = sf.plan("append", path=target, content="＋後半".encode())
    sf.apply(plan["plan_id"], plan["token"])
    with open(target, encoding="utf-8") as f:
        appended = f.read() == "前半＋後半"
    record("追記", appended)
    shutil.rmtree(base, ignore_errors=True)

    # 14. 期限切れプランは実行できない
    base, root, sf, outside = make_env(ttl=0)
    target = os.path.join(root, "k.txt")
    plan = sf.plan("write", path=target, content=b"x")
    ok = expect_error(lambda: sf.apply(plan["plan_id"], plan["token"]),
                      "plan_expired")
    record("期限切れプランの拒否", ok and not os.path.exists(target))
    shutil.rmtree(base, ignore_errors=True)

    # 15. フォルダ作成と、禁止名（.git）の遮断
    base, root, sf, outside = make_env()
    newdir = os.path.join(root, "sub")
    plan = sf.plan("mkdir", path=newdir)
    sf.apply(plan["plan_id"], plan["token"])
    made = os.path.isdir(newdir)
    ok = expect_error(
        lambda: sf.plan("write", path=os.path.join(root, ".git", "x"),
                        content=b"x"),
        "denied_name")
    record("フォルダ作成と禁止名の遮断", made and ok)
    shutil.rmtree(base, ignore_errors=True)

    def build_tree(root):
        """再帰操作のテスト用ツリーを作る（ファイル3・フォルダ2）。"""
        tree = os.path.join(root, "tree")
        os.makedirs(os.path.join(tree, "sub", "deep"))
        with open(os.path.join(tree, "a.txt"), "w",
                  encoding="utf-8") as f:
            f.write("一番上")
        with open(os.path.join(tree, "sub", "b.txt"), "w",
                  encoding="utf-8") as f:
            f.write("中ほど")
        with open(os.path.join(tree, "sub", "deep", "c.txt"), "w",
                  encoding="utf-8") as f:
            f.write("一番奥")
        return tree

    # 16. 再帰コピーの正常系（中身の一致と、元の無事）
    base, root, sf, outside = make_env()
    tree = build_tree(root)
    dst = os.path.join(root, "tree-copy")
    plan = sf.plan("copy_tree", src=tree, dst=dst)
    counts_ok = plan["counts"]["files"] == 3 and \
        plan["counts"]["dirs"] == 3
    not_yet = not os.path.exists(dst)
    sf.apply(plan["plan_id"], plan["token"])
    with open(os.path.join(dst, "sub", "deep", "c.txt"),
              encoding="utf-8") as f:
        deepest = f.read() == "一番奥"
    with open(os.path.join(tree, "a.txt"), encoding="utf-8") as f:
        src_kept = f.read() == "一番上"
    record("再帰コピーの正常系",
           counts_ok and not_yet and deepest and src_kept)
    shutil.rmtree(base, ignore_errors=True)

    # 17. 再帰削除の正常系（プレビューに一覧と件数、undo で復元）
    base, root, sf, outside = make_env()
    tree = build_tree(root)
    plan = sf.plan("delete_tree", path=tree)
    listed = plan["entries_total"] == 5 and \
        any(e["rel"].endswith("c.txt") for e in plan["entries"]) and \
        "削除される対象の一覧" in (plan["diff"] or "")
    still_there = os.path.isdir(tree)
    res = sf.apply(plan["plan_id"], plan["token"])
    gone = not os.path.exists(tree)
    sf.undo(res["audit_seq"])
    with open(os.path.join(tree, "sub", "b.txt"),
              encoding="utf-8") as f:
        restored = f.read() == "中ほど"
    record("再帰削除の一覧表示と実行・取り消し",
           listed and still_there and gone and restored)
    shutil.rmtree(base, ignore_errors=True)

    # 18. 再帰コピーで、範囲外を指すリンクを含むツリーを止める
    base, root, sf, outside = make_env()
    tree = build_tree(root)
    os.symlink(outside, os.path.join(tree, "escape.txt"))
    dst = os.path.join(root, "tree-copy")
    ok = expect_error(lambda: sf.plan("copy_tree", src=tree, dst=dst),
                      "out_of_sandbox")
    blocked_logged = any(
        e["result"] == "blocked" and e["op"] == "plan:copy_tree"
        for e in sf.audit_entries(limit=50))
    record("再帰コピーの範囲外リンク遮断",
           ok and blocked_logged and not os.path.exists(dst))
    shutil.rmtree(base, ignore_errors=True)

    # 19. 再帰削除で、範囲外を指すリンク先には触れない
    base, root, sf, outside = make_env()
    tree = build_tree(root)
    outside_dir = os.path.join(base, "outside-dir")
    os.makedirs(outside_dir)
    precious = os.path.join(outside_dir, "precious.txt")
    with open(precious, "w", encoding="utf-8") as f:
        f.write("範囲外の大事な中身")
    os.symlink(outside_dir, os.path.join(tree, "escape-dir"))
    plan = sf.plan("delete_tree", path=tree)
    sf.apply(plan["plan_id"], plan["token"])
    with open(precious, encoding="utf-8") as f:
        safe = f.read() == "範囲外の大事な中身"
    record("再帰削除でリンク先の範囲外を守る",
           (not os.path.exists(tree)) and safe)
    shutil.rmtree(base, ignore_errors=True)

    # 20. 再帰削除は確認なしでは実行されない
    base, root, sf, outside = make_env()
    tree = build_tree(root)
    plan = sf.plan("delete_tree", path=tree)
    ok = expect_error(lambda: sf.apply(plan["plan_id"], "wrong-token"),
                      "bad_token")
    with open(os.path.join(tree, "a.txt"), encoding="utf-8") as f:
        kept = f.read() == "一番上"
    record("再帰削除の確認なし実行の拒否", ok and kept)
    shutil.rmtree(base, ignore_errors=True)

    # 21. プレビュー後にツリーの中身が変わっていたら実行を止める
    base, root, sf, outside = make_env()
    tree = build_tree(root)
    plan = sf.plan("delete_tree", path=tree)
    with open(os.path.join(tree, "sub", "b.txt"), "w",
              encoding="utf-8") as f:
        f.write("誰かが先に書き換えた")
    ok = expect_error(lambda: sf.apply(plan["plan_id"], plan["token"]),
                      "changed_since_preview")
    record("再帰削除のプレビュー後変更の検出",
           ok and os.path.isdir(tree))
    shutil.rmtree(base, ignore_errors=True)

    # 22. 許可範囲（ルート）その物の再帰削除を拒否する
    base, root, sf, outside = make_env()
    ok = expect_error(lambda: sf.plan("delete_tree", path=root),
                      "cannot_delete_root")
    record("ルート自体の再帰削除の拒否", ok and os.path.isdir(root))
    shutil.rmtree(base, ignore_errors=True)

    # 23. 再帰コピーのコピー先チェック（既存・自分の中）
    base, root, sf, outside = make_env()
    tree = build_tree(root)
    ok1 = expect_error(
        lambda: sf.plan("copy_tree", src=tree, dst=tree),
        "dst_exists")
    ok2 = expect_error(
        lambda: sf.plan("copy_tree", src=tree,
                        dst=os.path.join(tree, "inner")),
        "dst_inside_src")
    record("再帰コピーのコピー先チェック", ok1 and ok2)
    shutil.rmtree(base, ignore_errors=True)

    failed = [r for r in RESULTS if not r[1]]
    print("----")
    print("合計 %d 件 / 合格 %d 件 / 不合格 %d 件"
          % (len(RESULTS), len(RESULTS) - len(failed), len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
