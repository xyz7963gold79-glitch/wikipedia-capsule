#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
段取り係 v0.1.0 の自動テスト。
一時フォルダに道具を写して行い、正本の台帳は一切触りません。
  python3 run_tests.py
"""
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "dandori.py")
results = []


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s - %s" % ("PASS" if cond else "FAIL", name, evidence))


def main():
    tmp = tempfile.mkdtemp(prefix="dandori-test-")
    tool_dir = os.path.join(tmp, "dandori-tool")
    os.makedirs(tool_dir)
    with open(SRC, encoding="utf-8") as f:
        code = f.read()
    script = os.path.join(tool_dir, "dandori.py")
    with open(script, "w", encoding="utf-8") as f:
        f.write(code)
    ledger = os.path.join(tool_dir, "dandori.json")

    def run(*argv):
        p = subprocess.run([sys.executable, script] + list(argv),
                           capture_output=True, text=True)
        out = None
        try:
            out = json.loads(p.stdout)
        except Exception:
            pass
        return p.returncode, out, p.stdout

    def day(offset):
        return (datetime.now() + timedelta(days=offset)).strftime("%Y-%m-%d")

    # 1. 登録と一覧
    rc, out, _ = run("add", "--title", "テスト仕事A", "--due", day(5),
                     "--owner", "下請け", "--done-when", "確認できる事",
                     "--source", "テスト指示", "--json")
    check("登録できる", rc == 0 and out and out["ok"] and out["result"]["task"]["id"] == "D-0001",
          "rc=%s out=%s" % (rc, out and out["result"]["task"]["id"]))
    rc, out, _ = run("list", "--json")
    check("一覧に1件出る", rc == 0 and out["result"]["count"] == 1,
          "count=%s" % (out and out["result"]["count"]))

    # 2. 日付の形式違いは機械可読エラー
    rc, out, _ = run("add", "--title", "悪い日付", "--due", "2026/12/31", "--json")
    check("日付違いはINVALID_DATEで止まる", rc == 2 and out and not out["ok"]
          and out["error"]["code"] == "INVALID_DATE" and "next" in out["error"],
          "rc=%s code=%s" % (rc, out and out["error"]["code"]))

    # 3. 個人データらしい文字列は止める
    rc, out, _ = run("add", "--title", "連絡は test@example.com まで", "--json")
    check("メールアドレス入りはPERSONAL_DATA_REJECTED", rc == 2 and out
          and out["error"]["code"] == "PERSONAL_DATA_REJECTED",
          "code=%s" % (out and out["error"]["code"]))

    # 4. 更新と履歴
    rc, out, _ = run("update", "D-0001", "--status", "doing", "--note", "着手した", "--json")
    check("更新できる", rc == 0 and out["result"]["task"]["status"] == "doing",
          "status=%s" % (out and out["result"]["task"]["status"]))
    rc, out, _ = run("show", "D-0001", "--json")
    kinds = [h["kind"] for h in out["result"]["history"]]
    check("履歴に登録・更新・メモが残る", "created" in kinds and "update" in kinds and "note" in kinds,
          "kinds=%s" % kinds)

    # 5. 無い仕事は TASK_NOT_FOUND
    rc, out, _ = run("show", "D-9999", "--json")
    check("無い仕事はTASK_NOT_FOUND", rc == 2 and out["error"]["code"] == "TASK_NOT_FOUND",
          "code=%s" % (out and out["error"]["code"]))

    # 6. 型の登録と spawn
    rc, out, _ = run("rule", "add", "--name", "公開の常設ルール",
                     "--trigger", "成果物が完成した時",
                     "--steps", "GitHub公開,Zenodo DOI登録,完了報告", "--json")
    check("型を登録できる", rc == 0 and out["result"]["rule"]["id"] == "R-0001",
          "rule=%s" % (out and out["result"]["rule"]["id"]))
    rc, out, _ = run("spawn", "--rule", "R-0001", "--title", "道具Xの公開", "--json")
    steps = out["result"]["steps"] if out else []
    check("spawnで親＋手順3件が出来る", rc == 0 and len(steps) == 3
          and all(s["parent_id"] == out["result"]["bundle"]["id"] for s in steps),
          "steps=%d" % len(steps))
    bundle_id = out["result"]["bundle"]["id"]
    step_ids = [s["id"] for s in steps]

    # 7. 完了の記録と二重完了の検出
    rc, out, _ = run("done", step_ids[0], "--note", "公開ページで確認した", "--json")
    check("完了に日時が付く", rc == 0 and out["result"]["task"]["completed_at"],
          "completed_at=%s" % (out and out["result"]["task"]["completed_at"]))
    rc, out, _ = run("done", step_ids[0], "--json")
    check("二重完了はTASK_ALREADY_DONE", rc == 2 and out["error"]["code"] == "TASK_ALREADY_DONE",
          "code=%s" % (out and out["error"]["code"]))

    # 8. 朝の点検：期限超過・期限間近・型の抜け
    # 一式を「5日前に作られた」状態にして、古い一式の抜け検出を確かめる
    with open(ledger, encoding="utf-8") as f:
        data = json.load(f)
    old5 = (datetime.now() - timedelta(days=5)).strftime("%Y-%m-%d %H:%M:%S")
    for t in data["tasks"]:
        if t["id"] == bundle_id:
            t["created_at"] = old5
    with open(ledger, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    run("add", "--title", "期限切れ仕事", "--due", day(-2), "--json")
    run("add", "--title", "明日期限の仕事", "--due", day(1), "--json")
    rc, out, _ = run("check", "--json")
    r = out["result"]
    check("点検で期限超過が1件出る", len(r["overdue"]) == 1 and r["overdue"][0]["days_overdue"] == 2,
          "overdue=%s" % r["overdue"])
    check("点検で期限間近が出る", any(s["title"] == "明日期限の仕事" for s in r["due_soon"]),
          "due_soon=%s" % [s["title"] for s in r["due_soon"]])
    check("点検で型の抜け（未完了手順のある一式）が出る",
          any(g["bundle_id"] == bundle_id for g in r["rule_gaps"]),
          "gaps=%s" % r["rule_gaps"])
    check("要確認ありは終了コード1", rc == 1, "rc=%s" % rc)

    # 9. 親だけ完了させると「親完了・手順残り」の抜けになる
    run("done", bundle_id, "--json")
    rc, out, _ = run("check", "--json")
    kinds = [g["kind"] for g in out["result"]["rule_gaps"]]
    check("親完了・手順残りが抜けとして出る", "parent_done_steps_open" in kinds,
          "kinds=%s" % kinds)
    # 手順を全部終えると抜けが消える
    for sid in step_ids[1:]:
        run("done", sid, "--json")
    rc, out, _ = run("check", "--json")
    check("手順を全部終えると抜けが消える",
          not any(g["bundle_id"] == bundle_id for g in out["result"]["rule_gaps"]),
          "gaps=%s" % out["result"]["rule_gaps"])

    # 10. 止まったままの検出（台帳を直接書き換えて古くする）
    rc, out, _ = run("add", "--title", "放置される仕事", "--json")
    stale_id = out["result"]["task"]["id"]
    with open(ledger, encoding="utf-8") as f:
        data = json.load(f)
    old = (datetime.now() - timedelta(days=10)).strftime("%Y-%m-%d %H:%M:%S")
    for t in data["tasks"]:
        if t["id"] == stale_id:
            t["created_at"] = old
            t["updated_at"] = old
    with open(ledger, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    rc, out, _ = run("check", "--stall-days", "3", "--json")
    stalled = [s for s in out["result"]["stalled"] if s["id"] == stale_id]
    check("止まったままが放置日数つきで出る", len(stalled) == 1 and stalled[0]["days_idle"] >= 10,
          "stalled=%s" % stalled)

    # 11. 取消と、閉じた仕事の変更拒否
    rc, out, _ = run("cancel", stale_id, "--note", "不要になった", "--json")
    check("取消できる", rc == 0 and out["result"]["task"]["status"] == "cancelled",
          "status=%s" % (out and out["result"]["task"]["status"]))
    rc, out, _ = run("update", stale_id, "--status", "doing", "--json")
    check("閉じた仕事の変更はTASK_CLOSED", rc == 2 and out["error"]["code"] == "TASK_CLOSED",
          "code=%s" % (out and out["error"]["code"]))

    # 12. 報告に放置の可視化が含まれる
    rc, out, raw = run("report")
    check("報告に未完了と完了の記録が出る", rc == 0 and "未完了の放置の状況" in raw and "直近の完了" in raw,
          "report head ok")

    # 13. 壊れた台帳の自動退避
    with open(ledger, "w", encoding="utf-8") as f:
        f.write("{これは壊れた台帳")
    rc, out, _ = run("status", "--json")
    brokens = [n for n in os.listdir(tool_dir) if ".broken-" in n]
    check("壊れた台帳は退避して空から始まる", rc == 0 and out["ok"]
          and out["result"]["warning"] and out["result"]["warning"]["code"] == "LEDGER_BROKEN_RECOVERED"
          and len(brokens) == 1,
          "brokens=%s" % brokens)

    # 14. 人間向け表示も動く
    p = subprocess.run([sys.executable, script, "add", "--title", "表示テスト"],
                       capture_output=True, text=True)
    check("人間向け表示で登録できる", p.returncode == 0 and "D-" in p.stdout,
          "stdout=%s" % p.stdout.strip()[:60])

    failed = [n for n, ok in results if not ok]
    print("")
    print("合計 %d 件／合格 %d 件／失敗 %d 件" % (len(results), len(results) - len(failed), len(failed)))
    if failed:
        print("失敗：%s" % "、".join(failed))
        return 1
    print("全件合格")
    return 0


if __name__ == "__main__":
    sys.exit(main())
