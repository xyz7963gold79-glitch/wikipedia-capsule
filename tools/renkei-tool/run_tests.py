# -*- coding: utf-8 -*-
"""連携係（renkei-tool）の自動テスト。

一時フォルダに小さな道具（成功する物・文章を出す物・失敗する物・遅い物・
印を残す物）を作り、登録・呼び出し・連鎖・失敗時の停止・履歴・
壊れた台帳の退避までを確認する。実在の道具には触らない。
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
RENKEI = os.path.join(HERE, "renkei.py")
PY = sys.executable

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("合格" if cond else "不合格") + ": " + name + ((" -- " + str(detail)) if (detail and not cond) else ""))


def run_renkei(ledger, *argv):
    proc = subprocess.run([PY, RENKEI, "--ledger", ledger] + list(argv),
                          capture_output=True, text=True, timeout=60)
    out = None
    try:
        out = json.loads(proc.stdout)
    except Exception:
        pass
    return proc.returncode, out, proc.stdout, proc.stderr


FAKE_TOOLS = {
    "echo_json.py": (
        "import sys, json\n"
        "data = sys.stdin.read()\n"
        "print(json.dumps({'args': sys.argv[1:], 'stdin': data, 'value': 42}))\n"
    ),
    "text_tool.py": (
        "print('文章の出力です')\n"
    ),
    "fail_tool.py": (
        "import sys\n"
        "print('失敗の理由です', file=sys.stderr)\n"
        "sys.exit(3)\n"
    ),
    "slow_tool.py": (
        "import time\n"
        "time.sleep(10)\n"
        "print('終わり')\n"
    ),
    "marker_tool.py": (
        "import sys\n"
        "with open(sys.argv[1], 'w', encoding='utf-8') as f:\n"
        "    f.write('ran')\n"
        "print('印を付けました')\n"
    ),
}


def main():
    tmp = tempfile.mkdtemp(prefix="renkei-test-")
    ledger = os.path.join(tmp, "renkei.json")
    tools_dir = os.path.join(tmp, "tools")
    os.makedirs(tools_dir)
    paths = {}
    for fname, src in FAKE_TOOLS.items():
        p = os.path.join(tools_dir, fname)
        with open(p, "w", encoding="utf-8") as f:
            f.write(src)
        paths[fname] = p

    def reg(name, fname, output, timeout=120):
        return run_renkei(ledger, "register", "--name", name,
                          "--command", json.dumps([PY, paths[fname]]),
                          "--output", output, "--timeout", str(timeout), "--json")

    # 1. 登録と一覧
    rc, out, _, _ = reg("echo", "echo_json.py", "json")
    check("登録ができる", rc == 0 and out and out["ok"], out)
    rc, out, _, _ = reg("echo", "echo_json.py", "json")
    check("二重登録はエラー（TOOL_ALREADY_REGISTERED）",
          rc == 2 and out and out["error"]["code"] == "TOOL_ALREADY_REGISTERED", out)
    reg("texty", "text_tool.py", "text")
    reg("failer", "fail_tool.py", "text")
    reg("slow", "slow_tool.py", "text", timeout=1)
    reg("marker", "marker_tool.py", "text")
    rc, out, _, _ = run_renkei(ledger, "tools", "--json")
    check("道具の一覧に5件ある", rc == 0 and out["result"]["count"] == 5, out)
    rc, out, _, _ = run_renkei(ledger, "show-tool", "--name", "echo", "--json")
    check("道具1件の表示", rc == 0 and out["result"]["tool"]["output"] == "json", out)

    # 2. 単独呼び出し（JSON）
    rc, out, _, _ = run_renkei(ledger, "call", "echo", "--args", '["hello"]', "--json")
    check("JSON道具の呼び出し",
          rc == 0 and out["ok"] and out["result"]["json"]["args"] == ["hello"], out)
    # 3. 単独呼び出し（文章）
    rc, out, _, _ = run_renkei(ledger, "call", "texty", "--json")
    check("文章道具の呼び出し",
          rc == 0 and "文章の出力です" in out["result"]["stdout"] and out["result"]["json"] is None, out)
    # 4. 未登録の道具
    rc, out, _, _ = run_renkei(ledger, "call", "nope", "--json")
    check("未登録の道具はエラー（TOOL_NOT_REGISTERED）",
          rc == 2 and out["error"]["code"] == "TOOL_NOT_REGISTERED" and "next" in out["error"], out)
    # 5. 失敗する道具
    rc, out, _, _ = run_renkei(ledger, "call", "failer", "--json")
    check("失敗する道具は終了コード1とTOOL_FAILED",
          rc == 1 and out["error"]["code"] == "TOOL_FAILED" and out["partial"]["exit_code"] == 3, out)
    # 6. 時間切れ
    rc, out, _, _ = run_renkei(ledger, "call", "slow", "--json")
    check("時間切れはTOOL_TIMEOUT", rc == 1 and out["error"]["code"] == "TOOL_TIMEOUT", out)

    # 7. 連鎖：プレースホルダ（input / prev.json / steps）
    wf = {
        "name": "pass-test", "title": "受け渡しの確認",
        "steps": [
            {"id": "s1", "tool": "echo", "args": ["{{input.word}}"]},
            {"id": "s2", "tool": "echo",
             "args": ["{{prev.json.args.0}}", "{{steps.s1.json.value}}"]},
        ],
    }
    rc, out, _, _ = run_renkei(ledger, "define", "--def", json.dumps(wf), "--json")
    check("連鎖の定義ができる", rc == 0 and out["ok"], out)
    rc, out, _, _ = run_renkei(ledger, "run", "pass-test", "--input", '{"word": "つなぎ"}', "--json")
    ok = (rc == 0 and out["ok"]
          and out["result"]["steps"][1]["json"]["args"] == ["つなぎ", "42"])
    check("連鎖で前の結果が次へ渡る", ok, out)

    # 8. 連鎖：失敗で止まり、後の手順は動かない
    marker = os.path.join(tmp, "marker.txt")
    wf2 = {
        "name": "stop-test", "title": "停止の確認",
        "steps": [
            {"id": "a", "tool": "echo", "args": ["x"]},
            {"id": "b", "tool": "failer", "args": []},
            {"id": "c", "tool": "marker", "args": [marker]},
        ],
    }
    run_renkei(ledger, "define", "--def", json.dumps(wf2), "--json")
    rc, out, _, _ = run_renkei(ledger, "run", "stop-test", "--json")
    check("連鎖は失敗した手順で止まる",
          rc == 1 and out["error"]["code"] == "CHAIN_STOPPED"
          and out["partial"]["stopped"]["step_index"] == 2
          and out["partial"]["stopped"]["step_id"] == "b", out)
    check("止まった後の手順は実行されない", not os.path.exists(marker))

    # 9. 連鎖：allow_fail は止まらずに進む
    wf3 = {
        "name": "allow-test", "title": "失敗を許す確認",
        "steps": [
            {"id": "a", "tool": "failer", "args": [], "allow_fail": True},
            {"id": "c", "tool": "marker", "args": [marker]},
        ],
    }
    run_renkei(ledger, "define", "--def", json.dumps(wf3), "--json")
    rc, out, _, _ = run_renkei(ledger, "run", "allow-test", "--json")
    check("allow_fail の手順が失敗しても連鎖は完走する",
          rc == 0 and out["ok"] and os.path.exists(marker), out)

    # 10. 連鎖：存在しないプレースホルダで止まる
    wf4 = {
        "name": "ph-test", "title": "プレースホルダの確認",
        "steps": [{"id": "a", "tool": "echo", "args": ["{{input.nothing}}"]}],
    }
    run_renkei(ledger, "define", "--def", json.dumps(wf4), "--json")
    rc, out, _, _ = run_renkei(ledger, "run", "ph-test", "--json")
    check("存在しないプレースホルダは PLACEHOLDER_NOT_FOUND で止まる",
          rc == 1 and out["partial"]["stopped"]["code"] == "PLACEHOLDER_NOT_FOUND", out)

    # 11. 未定義の連鎖
    rc, out, _, _ = run_renkei(ledger, "run", "no-such", "--json")
    check("未定義の連鎖は WORKFLOW_NOT_FOUND",
          rc == 2 and out["error"]["code"] == "WORKFLOW_NOT_FOUND", out)

    # 12. 定義の誤り
    rc, out, _, _ = run_renkei(ledger, "define", "--def", '{"name": "x"}', "--json")
    check("手順のない定義は BAD_WORKFLOW_SPEC",
          rc == 2 and out["error"]["code"] == "BAD_WORKFLOW_SPEC", out)

    # 13. 履歴
    rc, out, _, _ = run_renkei(ledger, "history", "--limit", "50", "--json")
    kinds = {(h["kind"], h["status"]) for h in out["result"]["history"]}
    check("履歴に call と chain の記録が残る",
          rc == 0 and ("call", "ok") in kinds and ("call", "failed") in kinds
          and ("chain", "ok") in kinds and ("chain", "stopped") in kinds, kinds)

    # 14. 登録解除
    rc, out, _, _ = run_renkei(ledger, "unregister", "--name", "texty", "--json")
    rc2, out2, _, _ = run_renkei(ledger, "call", "texty", "--json")
    check("登録解除後は呼べない",
          rc == 0 and rc2 == 2 and out2["error"]["code"] == "TOOL_NOT_REGISTERED", out2)

    # 15. 状態の要約
    rc, out, _, _ = run_renkei(ledger, "status", "--json")
    check("status が要約を返す",
          rc == 0 and out["result"]["tools_count"] == 4 and out["result"]["workflows_count"] == 4, out)

    # 16. 壊れた台帳の自動退避
    bad = os.path.join(tmp, "bad.json")
    with open(bad, "w", encoding="utf-8") as f:
        f.write("{これは壊れた台帳")
    rc, out, _, _ = run_renkei(bad, "status", "--json")
    brokens = [x for x in os.listdir(tmp) if x.startswith("bad.json.broken-")]
    check("壊れた台帳は退避され、警告つきで空から始まる",
          rc == 0 and out["ok"] and "warning" in out and len(brokens) == 1, out)

    passed = sum(1 for _, ok, _ in RESULTS if ok)
    print("")
    print("テスト結果: %d/%d 合格" % (passed, len(RESULTS)))
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
