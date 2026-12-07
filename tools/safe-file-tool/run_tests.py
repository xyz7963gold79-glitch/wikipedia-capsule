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
        "version": "0.1.0",
        "actor": "test-agent",
        "roots": [root],
        "state_dir": os.path.join(base, "state"),
        "allow_direct_write": False,
        "log_reads": True,
        "max_preview_bytes": 65536,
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

    failed = [r for r in RESULTS if not r[1]]
    print("----")
    print("合計 %d 件 / 合格 %d 件 / 不合格 %d 件"
          % (len(RESULTS), len(RESULTS) - len(failed), len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
