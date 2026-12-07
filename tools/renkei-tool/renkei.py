# -*- coding: utf-8 -*-
"""連携係（renkei-tool）v0.1.0

AIエージェントのためのソフトウェア連携ソフトウェア。
自社のコマンドライン道具を登録し、登録された形で呼び、
複数の道具を順に流す連鎖（ワークフロー）を実行する。
前の手順の結果はプレースホルダで次の手順へ渡せる。

操作はすべてAIエージェントが行う前提。全ての命令は --json で
機械可読なJSONを返す。成功 {"ok": true, "command": ..., "result": ...}、
失敗 {"ok": false, "error": {"code", "message", "next"}}。

終了コード: 0=成功 / 1=道具・連鎖の実行の失敗 / 2=連携係その物の異常・指定の誤り
台帳（renkei.json）が壊れていたら .broken-日時 へ自動退避して空から始める。
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime

VERSION = "0.1.0"
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_LEDGER = os.path.join(HERE, "renkei.json")
SUMMARY_CHARS = 500
HISTORY_KEEP = 300

PLACEHOLDER_RE = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")


class RenkeiError(Exception):
    def __init__(self, code, message, nxt, exit_code=2):
        super().__init__(message)
        self.code = code
        self.message = message
        self.next = nxt
        self.exit_code = exit_code


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def empty_ledger():
    return {"tools": {}, "workflows": {}, "history": [], "seq": 0}


def load_ledger(path):
    """台帳を読む。壊れていたら退避して空の台帳と警告を返す。"""
    warning = None
    if not os.path.exists(path):
        return empty_ledger(), warning
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or "tools" not in data:
            raise ValueError("台帳の形が違います")
        data.setdefault("workflows", {})
        data.setdefault("history", [])
        data.setdefault("seq", 0)
        return data, warning
    except Exception as e:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        broken = path + ".broken-" + stamp
        try:
            os.rename(path, broken)
        except OSError:
            broken = None
        warning = ("台帳が壊れていたため退避しました（%s）。空の台帳から始めます。元の異常: %s"
                   % (broken, e))
        return empty_ledger(), warning


def save_ledger(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def summarize(text):
    if text is None:
        return ""
    text = str(text)
    if len(text) > SUMMARY_CHARS:
        return text[:SUMMARY_CHARS] + "…"
    return text


def parse_json_maybe(text):
    if text is None:
        return None
    try:
        return json.loads(text)
    except Exception:
        return None


# ---------------- 道具の実行 ----------------

def run_tool(tool, extra_args, stdin_text=None):
    """登録された道具を1回実行し、結果の辞書を返す（例外は投げない）。"""
    argv = list(tool["command"]) + list(extra_args or [])
    started = time.time()
    try:
        io_kwargs = {"input": stdin_text} if stdin_text is not None else {"stdin": subprocess.DEVNULL}
        proc = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            cwd=tool.get("cwd") or None,
            env={**os.environ, **(tool.get("env") or {})},
            timeout=tool.get("timeout", 120),
            **io_kwargs,
        )
        elapsed = round(time.time() - started, 3)
        stdout = proc.stdout or ""
        parsed = parse_json_maybe(stdout) if tool.get("output") == "json" else None
        return {
            "tool": tool["name"],
            "argv": argv,
            "exit_code": proc.returncode,
            "timed_out": False,
            "elapsed_sec": elapsed,
            "stdout": stdout,
            "stderr": proc.stderr or "",
            "json": parsed,
        }
    except subprocess.TimeoutExpired:
        return {
            "tool": tool["name"],
            "argv": argv,
            "exit_code": None,
            "timed_out": True,
            "elapsed_sec": round(time.time() - started, 3),
            "stdout": "",
            "stderr": "",
            "json": None,
        }
    except FileNotFoundError:
        raise RenkeiError(
            "TOOL_COMMAND_NOT_FOUND",
            "道具 %s のコマンドが見つかりません: %s" % (tool["name"], argv[0] if argv else ""),
            "道具の登録内容（command）を確認し、実行ファイルの場所を直してください。",
        )
    except OSError as e:
        raise RenkeiError(
            "TOOL_LAUNCH_FAILED",
            "道具 %s を起動できませんでした: %s" % (tool["name"], e),
            "道具の登録内容と、道具側の状態を確認してください。",
        )


def record_history(ledger, kind, target, status, detail):
    ledger["seq"] = int(ledger.get("seq", 0)) + 1
    entry = {
        "id": "H-%04d" % ledger["seq"],
        "at": now_str(),
        "kind": kind,
        "target": target,
        "status": status,
        "detail": detail,
    }
    ledger["history"].append(entry)
    ledger["history"] = ledger["history"][-HISTORY_KEEP:]
    return entry


# ---------------- プレースホルダ ----------------

def traverse(value, path):
    """ドット区切りの経路でJSON値を辿る。辿れなければ None と失敗を返す。"""
    cur = value
    for part in path:
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return None, False
    return cur, True


def stringify(value):
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def resolve_token(token, ctx, where):
    """プレースホルダの中身（input.x / prev.json.a.b / steps.s1.stdout 等）を解決する。"""
    parts = token.split(".")
    head = parts[0]
    if head == "input":
        if len(parts) < 2:
            raise RenkeiError("PLACEHOLDER_NOT_FOUND",
                              "%s: {{input}} にはキーの指定が要ります" % where,
                              "連鎖の定義で {{input.キー}} の形に直してください。", exit_code=1)
        value, ok = traverse(ctx.get("input") or {}, parts[1:])
        if not ok:
            raise RenkeiError("PLACEHOLDER_NOT_FOUND",
                              "%s: 入力に %s がありません" % (where, ".".join(parts[1:])),
                              "run の --input にそのキーを含めてください。", exit_code=1)
        return value
    if head == "prev":
        if ctx.get("prev") is None:
            raise RenkeiError("PLACEHOLDER_NOT_FOUND",
                              "%s: 直前の手順がありません" % where,
                              "連鎖の最初の手順では prev は使えません。", exit_code=1)
        base = ctx["prev"]
        rest = parts[1:]
    elif head == "steps":
        if len(parts) < 2 or parts[1] not in ctx.get("steps", {}):
            raise RenkeiError("PLACEHOLDER_NOT_FOUND",
                              "%s: 手順 %s の結果がありません" % (where, parts[1] if len(parts) > 1 else ""),
                              "先に実行される手順の id を指定してください。", exit_code=1)
        base = ctx["steps"][parts[1]]
        rest = parts[2:]
    else:
        raise RenkeiError("PLACEHOLDER_NOT_FOUND",
                          "%s: 未知のプレースホルダです: %s" % (where, token),
                          "input / prev / steps のいずれかで始まる形に直してください。", exit_code=1)
    if not rest:
        return base.get("stdout", "")
    field = rest[0]
    if field == "stdout":
        return base.get("stdout", "")
    if field == "exit_code":
        return base.get("exit_code")
    if field == "json":
        if base.get("json") is None:
            raise RenkeiError("PLACEHOLDER_NOT_FOUND",
                              "%s: 手順の出力がJSONとして読めていないため %s を取り出せません"
                              % (where, token),
                              "相手の道具の出力形式（登録の output）と、実際の出力を確認してください。",
                              exit_code=1)
        value, ok = traverse(base["json"], rest[1:])
        if not ok:
            raise RenkeiError("PLACEHOLDER_NOT_FOUND",
                              "%s: JSONの中に %s がありません" % (where, ".".join(rest[1:])),
                              "相手の道具の出力の形を確認してください。", exit_code=1)
        return value
    raise RenkeiError("PLACEHOLDER_NOT_FOUND",
                      "%s: 未知のフィールドです: %s" % (where, token),
                      "stdout / json / exit_code のいずれかを指定してください。", exit_code=1)


def resolve_value(value, ctx, where):
    """文字列の中のプレースホルダを解決する。文字列でない値はそのまま返す。"""
    if not isinstance(value, str):
        return value
    matches = list(PLACEHOLDER_RE.finditer(value))
    if not matches:
        return value
    if len(matches) == 1 and matches[0].span() == (0, len(value)):
        return stringify(resolve_token(matches[0].group(1), ctx, where))
    out = []
    last = 0
    for m in matches:
        out.append(value[last:m.start()])
        out.append(stringify(resolve_token(m.group(1), ctx, where)))
        last = m.end()
    out.append(value[last:])
    return "".join(out)


# ---------------- 命令 ----------------

def cmd_register(args, ledger):
    if args.name in ledger["tools"] and not args.force:
        raise RenkeiError("TOOL_ALREADY_REGISTERED",
                          "道具 %s は既に登録されています" % args.name,
                          "上書きする場合は --force を付けてください。")
    try:
        command = json.loads(args.command_spec)
    except Exception:
        raise RenkeiError("BAD_COMMAND_SPEC",
                          "--command はJSON配列で指定してください",
                          "例: --command '[\"python3\", \"/path/to/tool.py\"]'")
    if not isinstance(command, list) or not command or not all(isinstance(c, str) for c in command):
        raise RenkeiError("BAD_COMMAND_SPEC",
                          "--command は文字列の配列（1件以上）で指定してください",
                          "例: --command '[\"python3\", \"/path/to/tool.py\"]'")
    tool = {
        "name": args.name,
        "title": args.title or args.name,
        "command": command,
        "cwd": args.cwd,
        "output": args.output,
        "timeout": args.timeout,
        "description": args.description or "",
        "registered_at": now_str(),
    }
    ledger["tools"][args.name] = tool
    return {"tool": tool}


def cmd_unregister(args, ledger):
    if args.name not in ledger["tools"]:
        raise RenkeiError("TOOL_NOT_REGISTERED",
                          "道具 %s は登録されていません" % args.name,
                          "tools 命令で登録済みの一覧を確認してください。")
    del ledger["tools"][args.name]
    return {"removed": args.name}


def cmd_tools(args, ledger):
    tools = [ledger["tools"][k] for k in sorted(ledger["tools"])]
    return {"tools": tools, "count": len(tools)}


def cmd_show_tool(args, ledger):
    tool = ledger["tools"].get(args.name)
    if tool is None:
        raise RenkeiError("TOOL_NOT_REGISTERED",
                          "道具 %s は登録されていません" % args.name,
                          "tools 命令で登録済みの一覧を確認してください。")
    return {"tool": tool}


def public_run_result(r):
    return {
        "tool": r["tool"],
        "argv": r["argv"],
        "exit_code": r["exit_code"],
        "timed_out": r["timed_out"],
        "elapsed_sec": r["elapsed_sec"],
        "stdout": r["stdout"],
        "stderr": r["stderr"],
        "json": r["json"],
    }


def cmd_call(args, ledger, ledger_path):
    tool = ledger["tools"].get(args.name)
    if tool is None:
        raise RenkeiError("TOOL_NOT_REGISTERED",
                          "道具 %s は登録されていません" % args.name,
                          "register 命令で登録するか、tools 命令で一覧を確認してください。")
    extra = []
    if args.args_json:
        try:
            extra = json.loads(args.args_json)
        except Exception:
            raise RenkeiError("BAD_ARGS_SPEC", "--args はJSON配列で指定してください",
                              "例: --args '[\"check\", \"--json\"]'")
        if not isinstance(extra, list):
            raise RenkeiError("BAD_ARGS_SPEC", "--args はJSON配列で指定してください",
                              "例: --args '[\"check\", \"--json\"]'")
    if getattr(args, "rest", None):
        extra = extra + [str(x) for x in args.rest]
    stdin_text = None
    if args.stdin is not None:
        stdin_text = args.stdin
    elif args.stdin_file:
        with open(args.stdin_file, encoding="utf-8") as f:
            stdin_text = f.read()
    r = run_tool(tool, extra, stdin_text)
    if r["timed_out"]:
        record_history(ledger, "call", args.name, "failed",
                       {"reason": "TOOL_TIMEOUT", "timeout": tool.get("timeout", 120)})
        save_ledger(ledger_path, ledger)
        raise RenkeiError("TOOL_TIMEOUT",
                          "道具 %s が制限時間（%s秒）を超えたため終了させました"
                          % (args.name, tool.get("timeout", 120)),
                          "道具側の状態を確認するか、登録の timeout を見直してください。",
                          exit_code=1)
    ok = (r["exit_code"] == 0)
    record_history(ledger, "call", args.name, "ok" if ok else "failed",
                   {"exit_code": r["exit_code"], "elapsed_sec": r["elapsed_sec"],
                    "stdout_summary": summarize(r["stdout"])})
    save_ledger(ledger_path, ledger)
    result = public_run_result(r)
    if not ok:
        err = RenkeiError("TOOL_FAILED",
                          "道具 %s が失敗しました（終了コード %s）" % (args.name, r["exit_code"]),
                          "道具側の出力（stderr）を確認してください。", exit_code=1)
        err.partial = result
        raise err
    return result


def cmd_define(args, ledger):
    raw = None
    if args.file:
        with open(args.file, encoding="utf-8") as f:
            raw = f.read()
    elif args.def_json:
        raw = args.def_json
    else:
        raise RenkeiError("BAD_WORKFLOW_SPEC", "連鎖の定義は --file か --def で渡してください",
                          "定義JSONの形は使い方マニュアルを見てください。")
    try:
        spec = json.loads(raw)
    except Exception as e:
        raise RenkeiError("BAD_WORKFLOW_SPEC", "連鎖の定義がJSONとして読めません: %s" % e,
                          "定義ファイルのJSONの形を確認してください。")
    name = spec.get("name")
    steps = spec.get("steps")
    if not name or not isinstance(steps, list) or not steps:
        raise RenkeiError("BAD_WORKFLOW_SPEC", "定義には name と steps（1件以上）が要ります",
                          "定義JSONの形は使い方マニュアルを見てください。")
    seen_ids = set()
    for i, s in enumerate(steps):
        if not isinstance(s, dict) or "tool" not in s:
            raise RenkeiError("BAD_WORKFLOW_SPEC",
                              "手順 %d に tool の指定がありません" % (i + 1),
                              "各手順には id と tool が要ります。")
        sid = s.get("id") or ("step%d" % (i + 1))
        if sid in seen_ids:
            raise RenkeiError("BAD_WORKFLOW_SPEC", "手順の id が重なっています: %s" % sid,
                              "手順ごとに違う id を付けてください。")
        seen_ids.add(sid)
        s.setdefault("id", sid)
        s.setdefault("args", [])
        s.setdefault("expect", "zero")
        s.setdefault("allow_fail", False)
    wf = {
        "name": name,
        "title": spec.get("title") or name,
        "description": spec.get("description") or "",
        "steps": steps,
        "defined_at": now_str(),
    }
    ledger["workflows"][name] = wf
    return {"workflow": wf}


def cmd_workflows(args, ledger):
    wfs = [ledger["workflows"][k] for k in sorted(ledger["workflows"])]
    return {"workflows": wfs, "count": len(wfs)}


def cmd_run(args, ledger, ledger_path):
    wf = ledger["workflows"].get(args.name)
    if wf is None:
        raise RenkeiError("WORKFLOW_NOT_FOUND",
                          "連鎖 %s は定義されていません" % args.name,
                          "workflows 命令で定義済みの一覧を確認してください。")
    inputs = {}
    if args.input_json:
        try:
            inputs = json.loads(args.input_json)
        except Exception:
            raise RenkeiError("BAD_ARGS_SPEC", "--input はJSONオブジェクトで指定してください",
                              "例: --input '{\"task_id\": \"D-0001\"}'")
        if not isinstance(inputs, dict):
            raise RenkeiError("BAD_ARGS_SPEC", "--input はJSONオブジェクトで指定してください",
                              "例: --input '{\"task_id\": \"D-0001\"}'")
    ctx = {"input": inputs, "prev": None, "steps": {}}
    step_results = []
    stopped = None
    for i, step in enumerate(wf["steps"]):
        where = "連鎖 %s の手順 %d（%s）" % (args.name, i + 1, step["id"])
        tool = ledger["tools"].get(step["tool"])
        if tool is None:
            stopped = {"step_index": i + 1, "step_id": step["id"], "tool": step["tool"],
                       "code": "TOOL_NOT_REGISTERED",
                       "message": "道具 %s は登録されていません" % step["tool"]}
            break
        try:
            resolved_args = [resolve_value(a, ctx, where) for a in step.get("args", [])]
            resolved_stdin = resolve_value(step["stdin"], ctx, where) if step.get("stdin") is not None else None
        except RenkeiError as e:
            stopped = {"step_index": i + 1, "step_id": step["id"], "tool": step["tool"],
                       "code": e.code, "message": e.message}
            break
        r = run_tool(tool, resolved_args, resolved_stdin)
        entry = public_run_result(r)
        entry["step_id"] = step["id"]
        entry["step_index"] = i + 1
        step_results.append(entry)
        ctx["steps"][step["id"]] = r
        ctx["prev"] = r
        failed = r["timed_out"] or (step.get("expect", "zero") == "zero" and r["exit_code"] != 0)
        if failed:
            if step.get("allow_fail"):
                entry["allowed_failure"] = True
                continue
            code = "TOOL_TIMEOUT" if r["timed_out"] else "CHAIN_STOPPED"
            stopped = {"step_index": i + 1, "step_id": step["id"], "tool": step["tool"],
                       "code": code,
                       "exit_code": r["exit_code"],
                       "stderr_summary": summarize(r["stderr"]),
                       "message": ("道具 %s が時間切れになりました" % step["tool"]) if r["timed_out"]
                                  else ("道具 %s が失敗しました（終了コード %s）" % (step["tool"], r["exit_code"]))}
            break
    if stopped is not None:
        record_history(ledger, "chain", args.name, "stopped",
                       {"stopped_at": stopped, "steps_done": len(step_results)})
        save_ledger(ledger_path, ledger)
        err = RenkeiError(stopped["code"],
                          "連鎖 %s は手順 %d（%s）で止まりました: %s"
                          % (args.name, stopped["step_index"], stopped["step_id"], stopped["message"]),
                          "止まった道具側の状態を確認してから、連鎖を再実行してください。",
                          exit_code=1)
        err.partial = {"workflow": args.name, "steps": step_results, "stopped": stopped}
        raise err
    record_history(ledger, "chain", args.name, "ok",
                   {"steps": len(step_results),
                    "last_stdout_summary": summarize(step_results[-1]["stdout"]) if step_results else ""})
    save_ledger(ledger_path, ledger)
    return {"workflow": args.name, "steps": step_results,
            "final": step_results[-1] if step_results else None}


def cmd_history(args, ledger):
    items = ledger["history"][-args.limit:] if args.limit else ledger["history"]
    return {"history": list(reversed(items)), "count": len(ledger["history"])}


def cmd_status(args, ledger):
    last = ledger["history"][-1] if ledger["history"] else None
    fails = sum(1 for h in ledger["history"] if h["status"] != "ok")
    return {
        "version": VERSION,
        "tools": sorted(ledger["tools"].keys()),
        "tools_count": len(ledger["tools"]),
        "workflows": sorted(ledger["workflows"].keys()),
        "workflows_count": len(ledger["workflows"]),
        "history_count": len(ledger["history"]),
        "history_not_ok": fails,
        "last_history": last,
    }


# ---------------- 入口 ----------------

def build_parser():
    p = argparse.ArgumentParser(description="連携係（連携ソフトウェア）v" + VERSION)
    p.add_argument("--ledger", default=DEFAULT_LEDGER, help="台帳ファイルの場所")
    sub = p.add_subparsers(dest="command")

    def add_json(sp):
        sp.add_argument("--json", action="store_true", help="機械可読なJSONで返す")

    sp = sub.add_parser("register", help="道具を登録する")
    sp.add_argument("--name", required=True)
    sp.add_argument("--title")
    sp.add_argument("--command", dest="command_spec", required=True, help="呼び出しの土台（JSON配列）")
    sp.add_argument("--cwd")
    sp.add_argument("--output", choices=["json", "text"], default="text")
    sp.add_argument("--timeout", type=int, default=120)
    sp.add_argument("--description")
    sp.add_argument("--force", action="store_true")
    add_json(sp)

    sp = sub.add_parser("unregister", help="道具の登録を外す")
    sp.add_argument("--name", required=True)
    add_json(sp)

    sp = sub.add_parser("tools", help="登録済みの道具の一覧")
    add_json(sp)

    sp = sub.add_parser("show-tool", help="道具1件の登録内容")
    sp.add_argument("--name", required=True)
    add_json(sp)

    sp = sub.add_parser("call", help="道具を1つ呼ぶ")
    sp.add_argument("name")
    sp.add_argument("--args", dest="args_json", help="追加引数（JSON配列）")
    sp.add_argument("--stdin", help="標準入力へ渡す文字列")
    sp.add_argument("--stdin-file", help="標準入力へ渡すファイル")
    add_json(sp)

    sp = sub.add_parser("define", help="連鎖を定義する")
    sp.add_argument("--file", help="定義JSONのファイル")
    sp.add_argument("--def", dest="def_json", help="定義JSONその物")
    add_json(sp)

    sp = sub.add_parser("workflows", help="定義済みの連鎖の一覧")
    add_json(sp)

    sp = sub.add_parser("run", help="連鎖を実行する")
    sp.add_argument("name")
    sp.add_argument("--input", dest="input_json", help="入力（JSONオブジェクト）")
    add_json(sp)

    sp = sub.add_parser("history", help="実行履歴の一覧")
    sp.add_argument("--limit", type=int, default=20)
    add_json(sp)

    sp = sub.add_parser("status", help="登録簿・連鎖・履歴の要約")
    add_json(sp)

    return p


def emit(args, payload, is_error=False):
    use_json = getattr(args, "json", False)
    if use_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        if is_error:
            e = payload["error"]
            print("エラー [%s] %s" % (e["code"], e["message"]))
            print("次の手: %s" % e["next"])
            if "partial" in payload:
                print(json.dumps(payload["partial"], ensure_ascii=False, indent=2))
        else:
            print(json.dumps(payload["result"], ensure_ascii=False, indent=2))


def main(argv=None):
    parser = build_parser()
    if argv is None:
        argv = sys.argv[1:]
    rest = []
    if "--" in argv:
        idx = argv.index("--")
        rest = argv[idx + 1:]
        argv = argv[:idx]
    args = parser.parse_args(argv)
    args.rest = rest
    if not args.command:
        parser.print_help()
        return 2
    ledger_path = args.ledger
    ledger, warning = load_ledger(ledger_path)
    try:
        if args.command == "register":
            result = cmd_register(args, ledger)
            save_ledger(ledger_path, ledger)
        elif args.command == "unregister":
            result = cmd_unregister(args, ledger)
            save_ledger(ledger_path, ledger)
        elif args.command == "tools":
            result = cmd_tools(args, ledger)
        elif args.command == "show-tool":
            result = cmd_show_tool(args, ledger)
        elif args.command == "call":
            result = cmd_call(args, ledger, ledger_path)
        elif args.command == "define":
            result = cmd_define(args, ledger)
            save_ledger(ledger_path, ledger)
        elif args.command == "workflows":
            result = cmd_workflows(args, ledger)
        elif args.command == "run":
            result = cmd_run(args, ledger, ledger_path)
        elif args.command == "history":
            result = cmd_history(args, ledger)
        elif args.command == "status":
            result = cmd_status(args, ledger)
        else:
            parser.print_help()
            return 2
    except RenkeiError as e:
        payload = {"ok": False, "command": args.command,
                   "error": {"code": e.code, "message": e.message, "next": e.next}}
        if getattr(e, "partial", None) is not None:
            payload["partial"] = e.partial
        if warning:
            payload["warning"] = warning
        emit(args, payload, is_error=True)
        return e.exit_code
    payload = {"ok": True, "command": args.command, "result": result}
    if warning:
        payload["warning"] = warning
    emit(args, payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
