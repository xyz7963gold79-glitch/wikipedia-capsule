# -*- coding: utf-8 -*-
"""セーフティネット係（safetynet-tool）v0.1.0

タスク（子プロセス）を監督付きで実行し、CPU時間とメモリ使用量を
/proc から監視する道具。閾値を超えたら自動で一時停止（SIGSTOP）
し、イベントを記録して、必要なら Webhook へ通知する。
再開（resume）・停止（stop）・状態確認（status）ができる。

参加AI（Gemini・Groq）との改良受注の候補6「セーフティネット」の
最小実装。Groq の仕様案は「CPU・メモリ上限を動的に監視し、閾値
超過で自動一時停止・ロールバックする API／ライブラリ」だった。
本実装の正直な範囲:
- 一時停止と停止（キル）は実装した。再開もできる。
- 「ロールバック」は、作業内容その物の巻き戻しは対象外。一時停止
  して人の判断を待つ所までを担う（チェックポイントからの復元は
  スナップショット係等の担当で、本道具とは連携点だけ用意する）。
- 監視は Linux の /proc 前提。対象は子プロセスと同じセッションの
  プロセス全部（子孫プロセスを含む）の合計。
- 予算係・演算管理係との自動連携（閾値の自動設定）は未実装。
  閾値は起動時に引数で渡す。

鍵や秘密情報は扱わない。通知先 Webhook の URL は設定として
状態ファイルに残る（値は秘密情報ではない前提）。
"""

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import time
import urllib.request
from datetime import datetime

VERSION = "0.1.0"
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_RUNS = os.path.join(HERE, "runs")
CLK_TCK = os.sysconf("SC_CLK_TCK")
NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class SafetyError(Exception):
    def __init__(self, code, message, next_step=""):
        super().__init__(message)
        self.code = code
        self.message = message
        self.next = next_step

    def to_dict(self):
        return {"code": self.code, "message": self.message, "next": self.next}


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


# ---------------- 場所と状態ファイル ----------------

def check_name(name):
    if not name or not NAME_RE.match(name):
        raise SafetyError("bad_name", f"名前が不正です: {name!r}",
                          "英数字・ハイフン・アンダースコアで64文字以内にしてください")
    return name


def run_dir(runs_dir, name):
    check_name(name)
    return os.path.join(runs_dir, name)


def _path(runs_dir, name, fname):
    return os.path.join(run_dir(runs_dir, name), fname)


def state_path(runs_dir, name):
    return _path(runs_dir, name, "state.json")


def events_path(runs_dir, name):
    return _path(runs_dir, name, "events.jsonl")


def control_path(runs_dir, name):
    return _path(runs_dir, name, "control.json")


def config_path(runs_dir, name):
    return _path(runs_dir, name, "config.json")


def write_json_atomic(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def append_event(runs_dir, name, event):
    event = dict(event)
    event.setdefault("at", now_str())
    with open(events_path(runs_dir, name), "a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")
    return event


def read_events(runs_dir, name):
    out = []
    try:
        with open(events_path(runs_dir, name), encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    out.append(json.loads(line))
    except OSError:
        pass
    return out


def get_status(runs_dir, name):
    st = read_json(state_path(runs_dir, name))
    if st is None:
        raise SafetyError("no_such_run", f"実行が見つかりません: {name}",
                          "list で実行名を確認してください")
    return st


# ---------------- /proc の読み取り ----------------

def read_proc(pid):
    """プロセス1件の (state, session, cpu_ticks, rss_kb) を返す。"""
    try:
        with open(f"/proc/{pid}/stat", "rb") as f:
            raw = f.read().decode("utf-8", "replace")
        rest = raw[raw.rindex(")") + 2:].split()
        state = rest[0]
        session = int(rest[3])
        ticks = int(rest[11]) + int(rest[12])
    except (OSError, ValueError, IndexError):
        return None
    rss_kb = 0
    try:
        with open(f"/proc/{pid}/status", encoding="utf-8") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    rss_kb = int(line.split()[1])
                    break
    except (OSError, ValueError, IndexError):
        rss_kb = 0
    return {"state": state, "session": session, "ticks": ticks, "rss_kb": rss_kb}


def aggregate(session):
    """同じセッションの全プロセスの CPU ticks と RSS の合計。"""
    ticks = 0
    rss_kb = 0
    count = 0
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        info = read_proc(int(entry))
        if info and info["session"] == session:
            ticks += info["ticks"]
            rss_kb += info["rss_kb"]
            count += 1
    return {"ticks": ticks, "rss_kb": rss_kb, "processes": count}


# ---------------- 通知 ----------------

def send_webhook(url, payload):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


# ---------------- 監督者（子プロセスとして動く本体） ----------------

def supervise(cfg):
    runs_dir = cfg["runs_dir"]
    name = cfg["name"]
    rdir = run_dir(runs_dir, name)
    os.makedirs(rdir, exist_ok=True)
    log_path = os.path.join(rdir, "output.log")
    poll = float(cfg.get("poll") or 0.25)
    cpu_limit = cfg.get("cpu_seconds")
    mem_limit = cfg.get("mem_mb")
    on_breach = cfg.get("on_breach") or "pause"
    max_pauses = int(cfg.get("max_pauses") if cfg.get("max_pauses") is not None else 3)
    webhook = cfg.get("webhook")

    logf = open(log_path, "ab")
    child = subprocess.Popen(cfg["argv"], stdout=logf, stderr=subprocess.STDOUT,
                             start_new_session=True, cwd=cfg.get("cwd") or None)
    pgid = child.pid  # start_new_session なのでセッションリーダー＝子自身
    base_ticks = aggregate(pgid)["ticks"]
    pauses = 0
    paused = False
    last_control_ts = 0.0
    state = {
        "name": name,
        "version": VERSION,
        "child_pid": child.pid,
        "supervisor_pid": os.getpid(),
        "state": "running",
        "started_at": now_str(),
        "updated_at": now_str(),
        "argv": cfg["argv"],
        "limits": {"cpu_seconds": cpu_limit, "mem_mb": mem_limit,
                   "on_breach": on_breach, "max_pauses": max_pauses},
        "cpu_seconds_used": 0.0,
        "mem_mb": 0.0,
        "pauses": 0,
        "exit_code": None,
        "last_breach": None,
    }
    write_json_atomic(state_path(runs_dir, name), state)
    append_event(runs_dir, name, {"event": "started", "child_pid": child.pid,
                                  "argv": cfg["argv"]})

    def save():
        state["updated_at"] = now_str()
        write_json_atomic(state_path(runs_dir, name), state)

    def notify(event, extra):
        if webhook:
            payload = {"event": event, "name": name}
            payload.update(extra)
            send_webhook(webhook, payload)

    final = None
    while True:
        # 制御ファイル（resume / stop）
        ctl = read_json(control_path(runs_dir, name))
        if ctl and float(ctl.get("ts", 0)) > last_control_ts:
            last_control_ts = float(ctl.get("ts", 0))
            action = ctl.get("action")
            if action == "resume" and paused:
                try:
                    os.killpg(pgid, signal.SIGCONT)
                except (ProcessLookupError, PermissionError):
                    pass
                base_ticks = aggregate(pgid)["ticks"]
                paused = False
                state["state"] = "running"
                append_event(runs_dir, name, {"event": "resumed"})
                notify("safetynet_resumed", {})
            elif action == "stop":
                try:
                    os.killpg(pgid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
                append_event(runs_dir, name, {"event": "stopped_by_request"})
                final = "killed"
        rc = child.poll()
        agg = aggregate(pgid)
        state["cpu_seconds_used"] = round(max(0, agg["ticks"] - base_ticks) / CLK_TCK, 3)
        state["mem_mb"] = round(agg["rss_kb"] / 1024.0, 2)
        if rc is not None:
            state["exit_code"] = rc
            if final is None:
                final = "exited"
            state["state"] = final
            append_event(runs_dir, name,
                         {"event": final, "exit_code": rc,
                          "cpu_seconds_used": state["cpu_seconds_used"],
                          "mem_mb": state["mem_mb"]})
            if final == "killed":
                notify("safetynet_killed", {"exit_code": rc})
            save()
            break
        if not paused:
            breach = None
            if cpu_limit is not None and state["cpu_seconds_used"] > float(cpu_limit):
                breach = "cpu"
            elif mem_limit is not None and state["mem_mb"] > float(mem_limit):
                breach = "memory"
            if breach:
                pauses += 1
                state["pauses"] = pauses
                state["last_breach"] = {"kind": breach, "at": now_str(),
                                         "cpu_seconds_used": state["cpu_seconds_used"],
                                         "mem_mb": state["mem_mb"]}
                append_event(runs_dir, name,
                             {"event": "breach", "kind": breach,
                              "cpu_seconds_used": state["cpu_seconds_used"],
                              "mem_mb": state["mem_mb"], "pauses": pauses})
                notify("safetynet_breach",
                       {"kind": breach,
                        "cpu_seconds_used": state["cpu_seconds_used"],
                        "mem_mb": state["mem_mb"], "pauses": pauses})
                if on_breach == "kill" or pauses > max_pauses:
                    try:
                        os.killpg(pgid, signal.SIGKILL)
                    except (ProcessLookupError, PermissionError):
                        pass
                    append_event(runs_dir, name,
                                 {"event": "killed", "reason": "breach",
                                  "kind": breach, "pauses": pauses})
                    final = "killed"
                else:
                    try:
                        os.killpg(pgid, signal.SIGSTOP)
                    except (ProcessLookupError, PermissionError):
                        pass
                    paused = True
                    state["state"] = "paused"
                    append_event(runs_dir, name,
                                 {"event": "paused", "kind": breach,
                                  "pauses": pauses})
                    notify("safetynet_paused", {"kind": breach, "pauses": pauses})
        save()
        time.sleep(poll)
    logf.close()
    return 0


# ---------------- 公開API（ライブラリとしての顔） ----------------

def start_run(runs_dir, name, argv, cpu_seconds=None, mem_mb=None,
              poll=0.25, on_breach="pause", max_pauses=3, webhook=None):
    check_name(name)
    if not argv:
        raise SafetyError("no_command", "実行するコマンドが指定されていません",
                          "-- の後にコマンドを指定してください")
    rdir = run_dir(runs_dir, name)
    os.makedirs(rdir, exist_ok=True)
    old = read_json(state_path(runs_dir, name))
    if old and old.get("state") in ("running", "paused"):
        raise SafetyError("already_running", f"その名前の実行はまだ動いています: {name}",
                          "stop で止めるか、別の名前を使ってください")
    cfg = {"runs_dir": runs_dir, "name": name, "argv": list(argv),
           "cpu_seconds": cpu_seconds, "mem_mb": mem_mb, "poll": poll,
           "on_breach": on_breach, "max_pauses": max_pauses,
           "webhook": webhook, "cwd": os.getcwd()}
    write_json_atomic(config_path(runs_dir, name), cfg)
    log_path = os.path.join(rdir, "supervisor.log")
    logf = open(log_path, "ab")
    subprocess.Popen([sys.executable, os.path.abspath(__file__),
                      "_supervise", "--config", config_path(runs_dir, name)],
                     stdout=logf, stderr=subprocess.STDOUT,
                     start_new_session=True)
    # 監督者が状態ファイルを書くまで少し待つ
    for _ in range(50):
        st = read_json(state_path(runs_dir, name))
        if st and st.get("supervisor_pid"):
            return st
        time.sleep(0.1)
    return read_json(state_path(runs_dir, name)) or {"name": name, "state": "starting"}


def resume_run(runs_dir, name):
    st = get_status(runs_dir, name)
    if st.get("state") != "paused":
        raise SafetyError("not_paused", f"一時停止中ではありません: {name}（現在: {st.get('state')}）",
                          "status で状態を確認してください")
    write_json_atomic(control_path(runs_dir, name),
                      {"action": "resume", "ts": time.time()})
    return st


def stop_run(runs_dir, name):
    st = get_status(runs_dir, name)
    if st.get("state") in ("exited", "killed"):
        return st
    write_json_atomic(control_path(runs_dir, name),
                      {"action": "stop", "ts": time.time()})
    # 監督者がいない場合に備え、直接の停止も試みる
    sup = st.get("supervisor_pid")
    alive = False
    if sup:
        try:
            os.kill(int(sup), 0)
            alive = True
        except (OSError, ValueError):
            alive = False
    if not alive and st.get("child_pid"):
        try:
            os.killpg(int(st["child_pid"]), signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            pass
    return st


def list_runs(runs_dir):
    out = []
    if os.path.isdir(runs_dir):
        for entry in sorted(os.listdir(runs_dir)):
            st = read_json(state_path(runs_dir, entry))
            if st:
                out.append(st)
    return out


# ---------------- CLI ----------------

def emit(args, command, payload, human_lines):
    if getattr(args, "json", False):
        body = {"ok": True, "command": command}
        body.update(payload)
        print(json.dumps(body, ensure_ascii=False, indent=2))
    else:
        for line in human_lines:
            print(line)


def fail(err):
    print(json.dumps({"ok": False, "error": err.to_dict()}, ensure_ascii=False, indent=2))
    return 1


def cmd_run(args):
    argv = list(args.argv or [])
    if argv and argv[0] == "--":
        argv = argv[1:]
    st = start_run(args.runs_dir, args.name, argv,
                   cpu_seconds=args.cpu_seconds, mem_mb=args.mem_mb,
                   poll=args.poll, on_breach=args.on_breach,
                   max_pauses=args.max_pauses, webhook=args.webhook)
    emit(args, "run", {"run": st},
         [f"開始しました: {args.name}（状態: {st.get('state')}）",
          f"子プロセスPID: {st.get('child_pid')}"])
    return 0


def cmd_status(args):
    st = get_status(args.runs_dir, args.name)
    emit(args, "status", {"run": st},
         [f"{st['name']}: {st['state']}（CPU {st['cpu_seconds_used']} 秒 / "
          f"メモリ {st['mem_mb']} MB / 一時停止 {st['pauses']} 回）"])
    return 0


def cmd_list(args):
    runs = list_runs(args.runs_dir)
    emit(args, "list", {"runs": runs},
         [f"{r['name']}: {r['state']}" for r in runs] or ["実行はまだありません"])
    return 0


def cmd_resume(args):
    resume_run(args.runs_dir, args.name)
    emit(args, "resume", {"name": args.name, "requested": "resume"},
         [f"再開を指示しました: {args.name}"])
    return 0


def cmd_stop(args):
    stop_run(args.runs_dir, args.name)
    emit(args, "stop", {"name": args.name, "requested": "stop"},
         [f"停止を指示しました: {args.name}"])
    return 0


def cmd_events(args):
    evs = read_events(args.runs_dir, args.name)
    emit(args, "events", {"name": args.name, "events": evs},
         [f"{e.get('at')} {e.get('event')}" for e in evs] or ["イベントはまだありません"])
    return 0


def cmd_supervise(args):
    cfg = read_json(args.config)
    if cfg is None:
        raise SafetyError("bad_config", "監督者の設定が読めません", "--config を確認してください")
    return supervise(cfg)


def build_parser():
    p = argparse.ArgumentParser(prog="safetynet.py",
                                description="セーフティネット係：タスクのCPU・メモリを監視し、閾値超過で自動一時停止する")
    p.add_argument("--json", action="store_true", help="JSONで返す")
    sub = p.add_subparsers(dest="command", required=True)

    def common(sp):
        sp.add_argument("--runs-dir", default=DEFAULT_RUNS, help="実行の記録フォルダ")

    sp = sub.add_parser("run", help="監督付きでコマンドを実行する")
    common(sp)
    sp.add_argument("--name", required=True, help="実行の名前")
    sp.add_argument("--cpu-seconds", type=float, default=None, help="CPU時間の上限（秒）")
    sp.add_argument("--mem-mb", type=float, default=None, help="メモリの上限（MB）")
    sp.add_argument("--poll", type=float, default=0.25, help="監視の間隔（秒）")
    sp.add_argument("--on-breach", choices=["pause", "kill"], default="pause",
                    help="閾値超過時の動作（既定 pause）")
    sp.add_argument("--max-pauses", type=int, default=3,
                    help="一時停止の上限回数（超えたら次は停止する）")
    sp.add_argument("--webhook", default=None, help="通知先Webhook URL（任意）")
    sp.add_argument("argv", nargs=argparse.REMAINDER, help="-- の後に実行コマンド")
    sp.set_defaults(func=cmd_run)

    for cmd, fn, help_text in [
            ("status", cmd_status, "実行の状態を見る"),
            ("resume", cmd_resume, "一時停止中の実行を再開する"),
            ("stop", cmd_stop, "実行を停止する"),
            ("events", cmd_events, "イベントの記録を見る")]:
        sp = sub.add_parser(cmd, help=help_text)
        common(sp)
        sp.add_argument("--name", required=True)
        sp.set_defaults(func=fn)

    sp = sub.add_parser("list", help="実行の一覧")
    common(sp)
    sp.set_defaults(func=cmd_list)

    sp = sub.add_parser("_supervise", help=argparse.SUPPRESS)
    sp.add_argument("--config", required=True)
    sp.set_defaults(func=cmd_supervise)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except SafetyError as e:
        return fail(e)


if __name__ == "__main__":
    sys.exit(main())
