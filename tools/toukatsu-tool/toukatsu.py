#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
統括係（toukatsu-tool）v0.1.0

AISのソフトウェア群全体を一か所で見る「司令塔」の道具です。
既存の部品（ソフトウェアパソコンの部品台帳、ソフトウェアLAN、
ブースターのキュー、索引パイプラインの状態、ais-opsの各係の台帳、
期限係・進行係の台帳、照合係の結果）を、作りは変えずに読み取り、
状態の一覧・異常の集約・短い報告を出します。

操作の入口として、ブースター本体ワーカーの開始・停止だけを、
既存の標準手順（booster-tool/標準手順.md）のコマンドそのままで
行います。新しい方式は作りません。

使い方:
  python3 toukatsu.py status            全体状況の一覧
  python3 toukatsu.py check             異常と要確認の集約
  python3 toukatsu.py report [--out f]  短い報告（Markdown）
  python3 toukatsu.py watch             見張り1回分（reports/ へ保存）
  python3 toukatsu.py op start-worker local-2   ワーカー開始（標準手順）
  python3 toukatsu.py op stop-worker local-2    ワーカー停止（標準手順）

終了コード: 0=異常なし / 1=要確認あり / 2=異常あり
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "toukatsu.json")
WORKSPACE = os.path.dirname(HERE)
VERSION = "0.1.0"

# ---------------------------------------------------------------- config

DEFAULT_CONFIG = {
    "name": "統括係（全体管理コントロール）",
    "version": VERSION,
    "created": "2026-12-07",
    "author_idea": "岡崎幸雄",
    "note": "読み取り中心。実物ファイルは変更しない。例外はブースター本体ワーカーの開始・停止（標準手順のコマンド実行）と、自フォルダ内の reports/ への記録だけ。",
    "stale_minutes": 30,
    "computer_dir": "world-capsule-app/computer",
    "heartbeats": [
        {"id": "local-1", "name": "本体監督（local-1）",
         "file": "world-capsule-app/computer/rollout_status.json",
         "log": "world-capsule-app/computer/rollout.log"},
    ],
    "booster_status_file": "world-capsule-app/computer/booster_status.json",
    "booster_log_pattern": "world-capsule-app/computer/booster-{worker}.log",
    "pipeline_state": "world-capsule-app/computer/pipeline_state.json",
    "pipeline_final_stages": ["collected", "indexed", "verified", "done"],
    "ledgers": [
        {"id": "ai-pc-manifest", "name": "ソフトウェアパソコン部品台帳",
         "file": "ai-pc/manifest.json", "kind": "manifest"},
        {"id": "ai-lan-nodes", "name": "ソフトウェアLAN台帳",
         "file": "ai-lan/nodes.json", "kind": "nodes"},
        {"id": "update-versions", "name": "アップデート係の台帳",
         "file": "update-tool/versions.json", "kind": "versions"},
        {"id": "progress-jobs", "name": "進行係の台帳",
         "file": "progress-tool/jobs.json", "kind": "jobs"},
        {"id": "deadline-ledger", "name": "期限係の台帳",
         "file": "deadline-tool/deadlines.json", "kind": "deadlines"},
        {"id": "booster-ledger", "name": "ブースター台帳",
         "file": "booster-tool/booster.json", "kind": "plain"},
    ],
    "shogo_ledger": "shogo-tool/shogo.json",
    "booster_api": {
        "url": "https://booster-queue-api.xyz7963gold79.workers.dev",
        "key_file": "~/.booster-queue/key.txt",
        "timeout_seconds": 10,
    },
}


def load_config():
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, encoding="utf-8") as f:
                cfg = json.load(f)
            merged = dict(DEFAULT_CONFIG)
            merged.update(cfg)
            return merged
        except Exception:
            pass
    return dict(DEFAULT_CONFIG)


def save_default_config():
    if not os.path.exists(CONFIG_PATH):
        tmp = CONFIG_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(DEFAULT_CONFIG, f, ensure_ascii=False, indent=1)
        os.replace(tmp, CONFIG_PATH)


def ws(rel):
    return os.path.join(WORKSPACE, rel)


def now():
    return datetime.now()


def parse_ts(s):
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(s)[:19], fmt)
        except Exception:
            continue
    return None


def pid_alive(pid):
    try:
        pid = int(pid)
    except Exception:
        return None
    if pid <= 0:
        return None
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except Exception:
        return None


def read_json_file(path):
    """(data, error) を返す。壊れていても例外は出さない。"""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f), None
    except FileNotFoundError:
        return None, "ファイルがありません"
    except json.JSONDecodeError as e:
        return None, "JSONとして読めません（%s）" % e
    except Exception as e:
        return None, "読み取り失敗（%s）" % e


# ---------------------------------------------------------------- probes

class Finding:
    def __init__(self, level, source, text):
        self.level = level  # 異常 / 要確認 / 情報
        self.source = source
        self.text = text

    def line(self):
        return "[%s] %s: %s" % (self.level, self.source, self.text)


def probe_heartbeat(cfg, hb, pipeline_pending):
    """心拍1件を調べる。(表示行, findings)"""
    path = ws(hb["file"])
    data, err = read_json_file(path)
    if err:
        return ("%s: 台帳エラー（%s）" % (hb["name"], err),
                [Finding("異常", hb["name"], "心拍ファイルが読めません: %s" % err)])
    updated = parse_ts(data.get("updated", ""))
    freshest = updated
    log_rel = hb.get("log")
    if log_rel and os.path.exists(ws(log_rel)):
        mtime = datetime.fromtimestamp(os.path.getmtime(ws(log_rel)))
        if freshest is None or mtime > freshest:
            freshest = mtime
    alive = pid_alive(data.get("pid"))
    phase = data.get("phase", "")
    stale_min = cfg.get("stale_minutes", 30)
    age_min = None
    if freshest:
        age_min = (now() - freshest).total_seconds() / 60.0
    findings = []
    status_word = "稼働中"
    if alive is False:
        status_word = "停止"
        if pipeline_pending:
            findings.append(Finding("異常", hb["name"],
                "プロセスが止まっています（pid %s は存在しません）。未完の仕事が残っています" % data.get("pid")))
        else:
            findings.append(Finding("情報", hb["name"],
                "プロセスは止まっていますが、未完の仕事はありません（休止）"))
    elif age_min is not None and age_min > stale_min:
        status_word = "無応答の疑い"
        if pipeline_pending:
            findings.append(Finding("要確認", hb["name"],
                "心拍が %.0f 分前から更新されていません（目安 %d 分）" % (age_min, stale_min)))
        else:
            findings.append(Finding("情報", hb["name"],
                "心拍は %.0f 分前で止まっていますが、未完の仕事はありません" % age_min))
    line = "%s: %s（phase=%s, cycle=%s, 最終更新 %s）" % (
        hb["name"], status_word, phase, data.get("cycle", "?"),
        data.get("updated", "不明"))
    return line, findings


def probe_booster_workers(cfg, pipeline_pending):
    """booster_status.json の各ワーカー心拍。"""
    path = ws(cfg["booster_status_file"])
    data, err = read_json_file(path)
    lines, findings = [], []
    if err:
        findings.append(Finding("異常", "ブースターワーカー",
                                "心拍ファイルが読めません: %s" % err))
        return lines, findings
    stale_min = cfg.get("stale_minutes", 30)
    for worker in sorted(data.keys()):
        w = data[worker] or {}
        log_rel = cfg["booster_log_pattern"].format(worker=worker)
        hb = {"id": worker, "name": "ワーカー %s" % worker,
              "file": cfg["booster_status_file"], "log": log_rel}
        updated = parse_ts(w.get("updated", ""))
        freshest = updated
        if os.path.exists(ws(log_rel)):
            mtime = datetime.fromtimestamp(os.path.getmtime(ws(log_rel)))
            if freshest is None or mtime > freshest:
                freshest = mtime
        alive = pid_alive(w.get("pid"))
        age_min = None
        if freshest:
            age_min = (now() - freshest).total_seconds() / 60.0
        if alive is False:
            if pipeline_pending:
                findings.append(Finding("異常", hb["name"],
                    "プロセスが止まっています（pid %s は存在しません）。未完の仕事が残っています" % w.get("pid")))
                word = "停止"
            else:
                findings.append(Finding("情報", hb["name"],
                    "プロセスは止まっていますが、未完の仕事はありません（休止）"))
                word = "休止"
        elif age_min is not None and age_min > stale_min and pipeline_pending:
            findings.append(Finding("要確認", hb["name"],
                "心拍が %.0f 分前から更新されていません" % age_min))
            word = "無応答の疑い"
        else:
            word = "稼働中" if alive else "状態不明"
        lines.append("%s: %s（phase=%s, cycle=%s, 最終更新 %s）" % (
            hb["name"], word, w.get("phase", ""), w.get("cycle", "?"),
            w.get("updated", "不明")))
    return lines, findings


def probe_pipeline(cfg):
    """索引パイプラインの状態。(表示行, findings, 未完があるか)"""
    path = ws(cfg["pipeline_state"])
    data, err = read_json_file(path)
    if err:
        return ("索引パイプライン: 台帳エラー（%s）" % err,
                [Finding("異常", "索引パイプライン",
                         "状態ファイルが読めません: %s" % err)], True)
    finals = set(cfg.get("pipeline_final_stages", []))
    counts = {}
    pending = []
    for lang, v in data.items():
        if not isinstance(v, dict):
            continue
        st = v.get("stage", "?")
        counts[st] = counts.get(st, 0) + 1
        if finals and st not in finals:
            pending.append(lang)
    summary = "、".join("%s %d" % (k, counts[k]) for k in sorted(counts))
    line = "索引パイプライン: 全 %d 言語（%s）" % (len(data), summary)
    findings = []
    if pending:
        findings.append(Finding("情報", "索引パイプライン",
            "未完の言語が %d 件あります（例: %s）" % (len(pending), ", ".join(pending[:5]))))
    return line, findings, bool(pending)


def probe_manifest(cfg, entry):
    """部品台帳：部品の実在確認。"""
    path = ws(entry["file"])
    data, err = read_json_file(path)
    if err:
        return ("%s: 台帳エラー（%s）" % (entry["name"], err),
                [Finding("異常", entry["name"], "台帳が読めません: %s" % err)])
    comps = data.get("components", [])
    missing = []
    for c in comps:
        rel = c.get("path", "")
        if rel and not os.path.exists(ws(rel)):
            missing.append("%s（%s）" % (c.get("id", "?"), rel))
    findings = []
    if missing:
        findings.append(Finding("要確認", entry["name"],
            "台帳にあるのに実物が無い部品が %d 件あります: %s" % (len(missing), "; ".join(missing[:5]))))
    return ("%s: 部品 %d 件、実物なし %d 件" % (entry["name"], len(comps), len(missing)),
            findings)


def probe_simple_ledger(cfg, entry):
    path = ws(entry["file"])
    data, err = read_json_file(path)
    if err:
        return ("%s: 台帳エラー（%s）" % (entry["name"], err),
                [Finding("異常", entry["name"], "台帳が読めません: %s" % err)])
    kind = entry.get("kind")
    findings = []
    today = now().date()
    if kind == "nodes":
        n = len(data.get("nodes", []))
        return ("%s: ノード %d 件" % (entry["name"], n), findings)
    if kind == "versions":
        n = len(data.get("targets", []))
        return ("%s: 対象 %d 件" % (entry["name"], n), findings)
    if kind == "jobs":
        jobs = data.get("jobs", [])
        active = [j for j in jobs if j.get("status") in ("進行中", "未着手", "保留")]
        overdue = []
        for j in active:
            due = parse_ts(j.get("due", ""))
            if due and due.date() < today:
                overdue.append("%s（期限 %s）" % (j.get("title", j.get("id", "?")), j.get("due")))
        if overdue:
            findings.append(Finding("要確認", entry["name"],
                "期限を過ぎた進行中の仕事が %d 件あります: %s" % (len(overdue), "; ".join(overdue[:5]))))
        return ("%s: 仕事 %d 件（進行中など %d 件、期限超過 %d 件）" % (
            entry["name"], len(jobs), len(active), len(overdue)), findings)
    if kind == "deadlines":
        items = data.get("deadlines", [])
        near, over = [], []
        for d in items:
            if d.get("status") in ("完了", "終了"):
                continue
            due = parse_ts(d.get("due", ""))
            if not due:
                continue
            warn = int(d.get("warn_days", 7) or 7)
            if due.date() < today:
                over.append("%s（期限 %s）" % (d.get("name", "?"), d.get("due")))
            elif due.date() <= today + timedelta(days=warn):
                near.append("%s（期限 %s）" % (d.get("name", "?"), d.get("due")))
        if over:
            findings.append(Finding("異常", entry["name"],
                "期限を過ぎた物が %d 件あります: %s" % (len(over), "; ".join(over[:5]))))
        if near:
            findings.append(Finding("要確認", entry["name"],
                "期限の近い物が %d 件あります: %s" % (len(near), "; ".join(near[:5]))))
        return ("%s: 期限 %d 件（超過 %d 件、間近 %d 件）" % (
            entry["name"], len(items), len(over), len(near)), findings)
    return ("%s: 読み取りOK" % entry["name"], findings)


def probe_shogo(cfg):
    """照合係の直近結果を取り込む。"""
    path = ws(cfg["shogo_ledger"])
    data, err = read_json_file(path)
    if err:
        return ("照合係: 台帳なし（%s）" % err,
                [Finding("情報", "照合係", "照合係の台帳がまだありません: %s" % err)])
    targets = data.get("targets", [])
    lines = []
    findings = []
    if not targets:
        findings.append(Finding("情報", "照合係", "照合の対象がまだ登録されていません"))
        return ("照合係: 対象 0 件", findings)
    total_diff = 0
    for t in targets:
        name = t.get("name") or t.get("root", "?")
        last = t.get("last_check") or {}
        diffs = last.get("diffs") or last.get("summary") or {}
        n = 0
        if isinstance(diffs, dict):
            n = sum(v for v in diffs.values() if isinstance(v, int))
        elif isinstance(last.get("diff_count"), int):
            n = last["diff_count"]
        total_diff += n
        lines.append("照合係 対象「%s」: 前回照合の食い違い %d 件（%s）" % (
            name, n, last.get("at", "日時不明")))
        if n > 0:
            kinds = "、".join("%s %d" % (k, v) for k, v in diffs.items()
                               if isinstance(v, int) and v > 0) if isinstance(diffs, dict) else ""
            findings.append(Finding("異常", "照合係",
                "対象「%s」で台帳と実物の食い違いが %d 件あります（%s）" % (name, n, kinds)))
    return ("\n".join(lines), findings)


def probe_booster_api(cfg):
    """ブースターAPIキューの状態。鍵の値は表示も保存もしない。"""
    api = cfg.get("booster_api", {})
    url = (api.get("url") or "").rstrip("/") + "/status"
    key_path = os.path.expanduser(api.get("key_file", ""))
    try:
        with open(key_path, encoding="utf-8") as f:
            key = f.read().strip()
    except Exception as e:
        return ("ブースターAPIキュー: 鍵ファイルが読めません",
                [Finding("要確認", "ブースターAPIキュー", "鍵ファイルの読み取りに失敗しました: %s" % e)])
    req = urllib.request.Request(url, method="GET")
    req.add_header("X-Booster-Key", key)
    req.add_header("User-Agent", "booster-toukatsu/1.0")
    try:
        with urllib.request.urlopen(req, timeout=api.get("timeout_seconds", 10)) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        return ("ブースターAPIキュー: 到達できませんでした",
                [Finding("要確認", "ブースターAPIキュー", "状態取得に失敗しました: %s" % e)])
    counts = body.get("counts") or body.get("status") or body
    if isinstance(counts, dict):
        summary = "、".join("%s %s" % (k, v) for k, v in sorted(counts.items())
                             if isinstance(v, (int, str)))
    else:
        summary = str(counts)
    return ("ブースターAPIキュー: %s" % summary, [])


# ---------------------------------------------------------------- collect

def collect(cfg):
    """全体を調べ、(表示行リスト, findings) を返す。"""
    lines = []
    findings = []
    pipe_line, pipe_findings, pending = probe_pipeline(cfg)
    lines.append(pipe_line)
    findings.extend(pipe_findings)
    for hb in cfg.get("heartbeats", []):
        line, f = probe_heartbeat(cfg, hb, pending)
        lines.append(line)
        findings.extend(f)
    blines, bf = probe_booster_workers(cfg, pending)
    lines.extend(blines)
    findings.extend(bf)
    for entry in cfg.get("ledgers", []):
        if entry.get("kind") == "manifest":
            line, f = probe_manifest(cfg, entry)
        else:
            line, f = probe_simple_ledger(cfg, entry)
        lines.append(line)
        findings.extend(f)
    sline, sf = probe_shogo(cfg)
    lines.extend(sline.split("\n"))
    findings.extend(sf)
    aline, af = probe_booster_api(cfg)
    lines.append(aline)
    findings.extend(af)
    return lines, findings


def exit_code_for(findings):
    levels = {f.level for f in findings}
    if "異常" in levels:
        return 2
    if "要確認" in levels:
        return 1
    return 0


def render_report(cfg, lines, findings):
    ts = now().strftime("%Y-%m-%d %H:%M:%S")
    order = {"異常": 0, "要確認": 1, "情報": 2}
    findings = sorted(findings, key=lambda f: order.get(f.level, 3))
    out = []
    out.append("# 統括係 全体報告（%s）" % ts)
    out.append("")
    bad = [f for f in findings if f.level == "異常"]
    warn = [f for f in findings if f.level == "要確認"]
    if bad:
        out.append("## 異常（%d 件）" % len(bad))
        for f in bad:
            out.append("- %s: %s" % (f.source, f.text))
        out.append("")
    if warn:
        out.append("## 要確認（%d 件）" % len(warn))
        for f in warn:
            out.append("- %s: %s" % (f.source, f.text))
        out.append("")
    if not bad and not warn:
        out.append("異常・要確認はありません。")
        out.append("")
    out.append("## 全体状況")
    for ln in lines:
        out.append("- %s" % ln)
    info = [f for f in findings if f.level == "情報"]
    if info:
        out.append("")
        out.append("## 情報")
        for f in info:
            out.append("- %s: %s" % (f.source, f.text))
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- ops

WORKER_RE = re.compile(r"^local-([2-9][0-9]*)$")


def computer_dir(cfg):
    override = os.environ.get("TOUKATSU_COMPUTER_DIR")
    if override:
        return override
    return ws(cfg["computer_dir"])


def find_supervisor_pids(worker):
    """booster_supervisor.py --worker <name> のプロセスを探す。"""
    pids = []
    proc = "/proc"
    if not os.path.isdir(proc):
        return pids
    for name in os.listdir(proc):
        if not name.isdigit():
            continue
        try:
            with open(os.path.join(proc, name, "cmdline"), "rb") as f:
                parts = f.read().decode("utf-8", "replace").split("\x00")
        except Exception:
            continue
        if "booster_supervisor.py" in " ".join(parts):
            for i, p in enumerate(parts):
                if p == "--worker" and i + 1 < len(parts) and parts[i + 1] == worker:
                    pids.append(int(name))
    return pids


def op_start_worker(cfg, worker):
    if worker == "local-1":
        print("local-1 は本体監督（rollout_supervisor.py）の担当です。統括係からは開始しません。")
        return 2
    if not WORKER_RE.match(worker):
        print("ワーカー名は local-2 以降の形で指定してください（例: local-2）。")
        return 2
    if find_supervisor_pids(worker):
        print("%s の監督は既に動いています。" % worker)
        return 0
    cdir = computer_dir(cfg)
    script = os.path.join(cdir, "booster_supervisor.py")
    if not os.path.exists(script):
        print("監督スクリプトが見つかりません: %s" % script)
        return 2
    out_path = os.path.join(cdir, "booster_supervisor_%s.out" % worker)
    with open(out_path, "ab") as out:
        subprocess.Popen(
            [sys.executable, "booster_supervisor.py", "--worker", worker],
            cwd=cdir, stdout=out, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL, start_new_session=True)
    time.sleep(1)
    pids = find_supervisor_pids(worker)
    if pids:
        print("%s の監督を開始しました（pid %s）。標準手順どおりの開始です。" % (worker, pids[0]))
        return 0
    print("%s の監督を開始しました（確認は次の status で行ってください）。" % worker)
    return 0


def op_stop_worker(cfg, worker):
    if worker == "local-1":
        print("local-1 は本体監督です。統括係からは停止しません。")
        return 2
    if not WORKER_RE.match(worker):
        print("ワーカー名は local-2 以降の形で指定してください（例: local-2）。")
        return 2
    pids = find_supervisor_pids(worker)
    if not pids:
        print("%s の監督は動いていません。" % worker)
        return 0
    import signal
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except Exception as e:
            print("pid %s の停止に失敗しました: %s" % (pid, e))
            return 2
    print("%s の監督（pid %s）を停止しました。標準手順どおりの停止です。" % (
        worker, ", ".join(str(p) for p in pids)))
    return 0


# ---------------------------------------------------------------- main

def main(argv):
    save_default_config()
    cfg = load_config()
    if len(argv) < 2:
        print(__doc__)
        return 0
    cmd = argv[1]
    if cmd == "status":
        lines, findings = collect(cfg)
        for ln in lines:
            print(ln)
        code = exit_code_for(findings)
        if findings:
            print("---")
            for f in findings:
                print(f.line())
        return code
    if cmd == "check":
        _, findings = collect(cfg)
        if not findings:
            print("異常・要確認・情報のいずれもありません。")
        for f in findings:
            print(f.line())
        return exit_code_for(findings)
    if cmd == "report":
        lines, findings = collect(cfg)
        text = render_report(cfg, lines, findings)
        out = None
        if "--out" in argv:
            out = argv[argv.index("--out") + 1]
        if out:
            with open(out, "w", encoding="utf-8") as f:
                f.write(text)
            print("報告を書きました: %s" % out)
        else:
            sys.stdout.write(text)
        return exit_code_for(findings)
    if cmd == "watch":
        lines, findings = collect(cfg)
        text = render_report(cfg, lines, findings)
        rdir = os.path.join(HERE, "reports")
        os.makedirs(rdir, exist_ok=True)
        stamp = now().strftime("%Y%m%d-%H%M%S")
        path = os.path.join(rdir, "watch-%s.md" % stamp)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        with open(os.path.join(rdir, "latest.md"), "w", encoding="utf-8") as f:
            f.write(text)
        snap = {
            "at": now().strftime("%Y-%m-%d %H:%M:%S"),
            "exit_code": exit_code_for(findings),
            "lines": lines,
            "findings": [{"level": f.level, "source": f.source, "text": f.text}
                         for f in findings],
        }
        with open(os.path.join(rdir, "latest.json"), "w", encoding="utf-8") as f:
            json.dump(snap, f, ensure_ascii=False, indent=1)
        print("見張りを記録しました: %s（終了コード %d）" % (path, snap["exit_code"]))
        return snap["exit_code"]
    if cmd == "op" and len(argv) >= 4:
        if argv[2] == "start-worker":
            return op_start_worker(cfg, argv[3])
        if argv[2] == "stop-worker":
            return op_stop_worker(cfg, argv[3])
    print("使い方が分かりません。status / check / report / watch / op を指定してください。")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
