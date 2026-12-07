# -*- coding: utf-8 -*-
"""端末管理係（device-control-tool）v0.2.0 ― 軍師側の管理コンソール

端末（Pixel 8a／TCLタブレット／Galaxy A23）の管理・コントロールを、
軍師側（この機械）から行うためのコマンドラインの道具です。

仕組み:
  指示は device-control-api（Cloudflare Workers＋D1、booster-queue-api
  と同じ作法＝鍵ヘッダ X-Booster-Key）のキューに入ります。端末側の
  受け手（device_control.py）が動いている間、端末が指示を claim して
  実行し、結果を返します。端末が止まっている間の指示は queued のまま
  残り、端末が次に起きた時に自動で拾われます。

出来る事:
  devices  端末の一覧（登録済みの3台と、最終応答の時刻）
  send     指示を1件入れる（ping／fleet_start／fleet_stop／
           fleet_status／compute／link_status／link_install／
           engine_install／engine_status）
  modules  DB内蔵モジュールの目録を見る
  status   キュー全体の状態（件数・端末ごとの最終応答・未完了の指示）
  results  結果を見る（detail を含む）
  wait     指示の結果が返るまで待つ（動作確認用）
  check    異常と注意を検出する（異常があれば終了コード1）

正直な線引き:
  端末の電源が切れている・Termux が完全に止まっている場合は、軍師側
  から端末を起こす事は出来ません。check の「応答なし」は、その可能性
  を知らせる注意であり、故障の断定ではありません。

鍵の扱い:
  鍵は環境変数 DEVICE_CONTROL_KEY、または ~/.booster-queue/key.txt
  （booster-queue-api と同じ保管ファイル、パーミッション600）から読み
  ます。鍵の値は表示・記録しません。

操作はすべてAIエージェントが行う前提。全ての命令は --json で機械可読な
JSONを返します。成功 {"ok": true, "command": ..., "result": ...}、
失敗 {"ok": false, "error": {"code", "message", "next"}}。
終了コード: 0=成功 / 1=異常あり（check）・結果待ちの時間切れ（wait） /
2=道具の異常・指定の誤り・通信の失敗。
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone

VERSION = "0.2.0"
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_API_URL = "https://device-control-api.xyz7963gold79.workers.dev"
KEY_FILE = os.path.expanduser("~/.booster-queue/key.txt")
DEVICES_PATH = os.path.join(HERE, "devices.json")
JST = timezone(timedelta(hours=9))
KINDS = ("ping", "fleet_start", "fleet_stop", "fleet_status", "compute",
         "link_status", "link_install", "engine_install", "engine_status")
CLAIM_TTL_SEC = 600


class ConsoleError(Exception):
    def __init__(self, code, message, nxt, exit_code=2):
        super().__init__(message)
        self.code = code
        self.message = message
        self.next = nxt
        self.exit_code = exit_code


def fmt_ts(epoch):
    if not epoch:
        return "なし"
    return datetime.fromtimestamp(int(epoch), JST).strftime("%Y-%m-%d %H:%M:%S")


def load_devices():
    if not os.path.exists(DEVICES_PATH):
        return []
    with open(DEVICES_PATH, encoding="utf-8") as f:
        data = json.load(f)
    return data.get("devices", [])


def resolve_key():
    key = os.environ.get("DEVICE_CONTROL_KEY", "").strip()
    if key:
        return key
    try:
        with open(KEY_FILE, encoding="utf-8") as f:
            key = f.read().strip()
    except OSError:
        key = ""
    if not key:
        raise ConsoleError(
            "key_missing",
            "API の鍵が見つかりません（環境変数 DEVICE_CONTROL_KEY、"
            "または ~/.booster-queue/key.txt）",
            "鍵の保管ファイルを確認してください（値は表示しません）")
    return key


class Api:
    def __init__(self, base_url, key):
        self.base = base_url.rstrip("/")
        self.key = key

    def request(self, method, path, body=None, params=None):
        url = self.base + path
        if params:
            qs = "&".join(f"{k}={urllib.request.quote(str(v))}"
                          for k, v in params.items() if v is not None)
            if qs:
                url += "?" + qs
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "application/json; charset=utf-8")
        req.add_header("X-Booster-Key", self.key)
        req.add_header("User-Agent", "booster-worker/1.0")
        raw = None
        last_exc = None
        # 接続が途中で切れる事があるため、接続レベルの失敗だけ最大3回試す
        # （HTTPの応答が返った場合は試し直さない）。
        try:
            for _attempt in range(3):
                try:
                    with urllib.request.urlopen(req, timeout=30) as resp:
                        raw = resp.read().decode("utf-8")
                    break
                except urllib.error.HTTPError:
                    raise
                except Exception as e:
                    last_exc = e
                    time.sleep(2)
        except urllib.error.HTTPError as e:
            try:
                payload = json.loads(e.read().decode("utf-8", "replace"))
            except Exception:
                payload = {}
            raise ConsoleError(
                "api_http_error",
                f"API がエラーを返しました（HTTP {e.code}）: "
                f"{payload.get('error', '詳細なし')}",
                "指示の内容と API の状態を確認してください")
        if raw is None:
            raise ConsoleError(
                "api_unreachable",
                f"API へ届きませんでした: {last_exc}",
                "回線と API の URL を確認してください")
        if not raw.strip():
            return {}
        return json.loads(raw)

    def post(self, path, body):
        return self.request("POST", path, body=body)

    def get(self, path, params=None):
        return self.request("GET", path, params=params)


def emit(args, command, result, human_lines=None):
    if getattr(args, "json", False):
        print(json.dumps({"ok": True, "command": command, "result": result},
                         ensure_ascii=False, indent=2))
    else:
        for line in (human_lines or []):
            print(line)


def fail(err):
    print(json.dumps({"ok": False, "error": {"code": err.code,
                                             "message": err.message,
                                             "next": err.next}},
                     ensure_ascii=False, indent=2))
    return err.exit_code


def make_api(args):
    url = args.api_url or os.environ.get("DEVICE_CONTROL_URL") or DEFAULT_API_URL
    return Api(url, resolve_key())


# ---------------- 各コマンド ----------------

def cmd_devices(args):
    api = make_api(args)
    devices = load_devices()
    status = api.get("/status")
    last_seen = status.get("last_seen", {})
    out = []
    lines = []
    for d in devices:
        seen = last_seen.get(d["device"])
        entry = dict(d)
        entry["last_result_at"] = fmt_ts(seen.get("last_received_at")) if seen else "なし"
        entry["results_total"] = seen.get("results") if seen else 0
        out.append(entry)
        lines.append(f"- {d['device']}（{d.get('name', '')}／ノード "
                     f"{d.get('node_id', '')}）最終応答: {entry['last_result_at']}"
                     f"／結果の累計: {entry['results_total']}件")
    emit(args, "devices", {"devices": out}, lines)
    return 0


def cmd_send(args):
    api = make_api(args)
    if args.kind not in KINDS:
        raise ConsoleError("unknown_kind",
                           f"知らない指示の種類です: {args.kind}",
                           f"種類は {', '.join(KINDS)} のいずれかです")
    payload = {}
    if args.kind == "engine_install":
        if getattr(args, "module_name", None):
            payload["name"] = args.module_name
        if getattr(args, "module_version", None):
            payload["version"] = args.module_version
    if args.kind == "compute":
        if not args.question:
            raise ConsoleError("question_required",
                               "compute には --question が必要です",
                               "質問・課題を指定してください")
        payload = {"question": args.question,
                   "capsule": bool(args.capsule), "goun": bool(args.goun)}
        if args.job_id:
            payload["job_id"] = args.job_id
    stamp = datetime.now(JST).strftime("%Y%m%d-%H%M%S")
    cmd_id = f"cmd-{stamp}-{args.kind}-{uuid.uuid4().hex[:6]}"
    body = {"cmd_id": cmd_id, "target": args.device, "kind": args.kind,
            "payload": payload}
    try:
        api.post("/commands", body)
    except ConsoleError as e:
        # 接続の試し直しの結果、自分の指示が二重に届いて 409 になった場合は
        # 「既に入っている」＝成功として扱う（cmd_id は今回だけの物）。
        if "command_already_exists" not in e.message:
            raise
    result = {"cmd_id": cmd_id, "target": args.device, "kind": args.kind,
              "payload": payload, "queued": True}
    lines = [f"指示を入れました: {cmd_id}",
             f"宛先: {args.device}／種類: {args.kind}",
             "端末が次に見回りした時に実行されます"
             "（端末が止まっている間はキューの中で待ちます）"]
    emit(args, "send", result, lines)
    return 0


def cmd_modules(args):
    api = make_api(args)
    resp = api.get("/modules")
    modules = resp.get("modules", [])
    lines = [f"DB内蔵モジュールは {len(modules)} 件です"]
    for m in modules:
        lines.append(
            f"- {m.get('name')} v{m.get('version')}"
            f"{'（最新）' if m.get('latest') else ''}: "
            f"{m.get('size_bytes')} バイト／分割 {m.get('chunk_count')} 件／"
            f"SHA-256 {str(m.get('sha256'))[:16]}…")
    emit(args, "modules", {"modules": modules}, lines)
    return 0


def cmd_status(args):
    api = make_api(args)
    status = api.get("/status")
    lines = [f"指示の状態: 待ち {status['counts'].get('queued', 0)}件／"
             f"実行中 {status['counts'].get('claimed', 0)}件／"
             f"完了 {status['counts'].get('done', 0)}件"]
    for worker, seen in sorted(status.get("last_seen", {}).items()):
        lines.append(f"- {worker}: 最終応答 {fmt_ts(seen.get('last_received_at'))}"
                     f"（結果の累計 {seen.get('results')}件）")
    for p in status.get("pending", []):
        lines.append(f"- 未完了: {p['target']} 宛て {p['kind']} が {p['n']}件"
                     f"（最古は {fmt_ts(p.get('oldest_at'))} から）")
    emit(args, "status", status, lines)
    return 0


def cmd_results(args):
    api = make_api(args)
    resp = api.get("/results", params={"cmd_id": args.cmd,
                                       "target": args.device,
                                       "limit": args.limit})
    results = resp.get("results", [])
    lines = [f"結果は {len(results)} 件です"]
    for r in results:
        lines.append(f"- {fmt_ts(r.get('received_at'))} {r['cmd_id']} "
                     f"{r.get('target')} {r.get('kind')} → {r.get('status')}"
                     f"（{r.get('worker')}）")
    emit(args, "results", {"results": results, "count": len(results)}, lines)
    return 0


def cmd_wait(args):
    api = make_api(args)
    deadline = time.time() + args.timeout
    while True:
        resp = api.get("/results", params={"cmd_id": args.cmd, "limit": 1})
        results = resp.get("results", [])
        if results:
            r = results[0]
            lines = [f"結果が返りました: {args.cmd} → {r.get('status')}",
                     f"実行: {r.get('worker')}／受信: {fmt_ts(r.get('received_at'))}"]
            emit(args, "wait", {"cmd_id": args.cmd, "result": r,
                                "arrived": True}, lines)
            return 0
        if time.time() >= deadline:
            result = {"cmd_id": args.cmd, "arrived": False,
                      "note": "時間内に結果は返りませんでした。端末が止まって"
                              "いる間は指示はキューの中で待ちます"}
            emit(args, "wait", result,
                 [f"結果はまだ返っていません: {args.cmd}",
                  "端末が止まっている間は、指示はキューの中で待ちます"])
            return 1
        time.sleep(args.interval)


def evaluate_check(status, devices, at_epoch=None, silence_hours=24):
    """状態一式から異常（anomalies）と注意（warnings）を拾う。純粋関数。"""
    at_epoch = at_epoch or int(time.time())
    anomalies = []
    warnings = []
    last_seen = status.get("last_seen", {})
    for d in devices:
        name = d["device"]
        seen = last_seen.get(name)
        if not seen:
            warnings.append({
                "type": "device_never_responded",
                "detail": f"{name}（{d.get('name', '')}）からは、まだ結果が"
                          f"1件も返っていません",
                "device": name})
        elif at_epoch - int(seen.get("last_received_at") or 0) > silence_hours * 3600:
            warnings.append({
                "type": "device_silent",
                "detail": f"{name}（{d.get('name', '')}）の最終応答が "
                          f"{fmt_ts(seen.get('last_received_at'))} で、"
                          f"{silence_hours}時間を超えています。端末の電源・"
                          f"Termux が止まっている可能性があります"
                          f"（軍師側からは起こせません）",
                "device": name})
    for p in status.get("pending", []):
        oldest = int(p.get("oldest_at") or at_epoch)
        waited = at_epoch - oldest
        if waited > CLAIM_TTL_SEC and p["n"] > 0:
            # claimed のまま TTL を大きく超えた指示は、受け手が落ちた疑い。
            # queued のままの物は「端末待ち」として注意に留める。
            warnings.append({
                "type": "command_waiting_long",
                "detail": f"{p['target']} 宛て {p['kind']} が {p['n']}件、"
                          f"最古の物は {fmt_ts(oldest)} から待っています",
                "device": p["target"], "kind": p["kind"]})
    recent = status.get("recent_results", [])
    ng_recent = [r for r in recent
                 if r.get("status") == "ng"
                 and at_epoch - int(r.get("received_at") or 0) <= 24 * 3600]
    if len(ng_recent) >= 3:
        warnings.append({
            "type": "ng_results_frequent",
            "detail": f"過去24時間に失敗（ng）の結果が {len(ng_recent)} 件"
                      f"あります",
            "count": len(ng_recent)})
    return {"anomalies": anomalies, "warnings": warnings}


def cmd_check(args):
    api = make_api(args)
    status = api.get("/status")
    devices = load_devices()
    found = evaluate_check(status, devices, silence_hours=args.silence_hours)
    result = {"checked_at": datetime.now(JST).strftime("%Y-%m-%d %H:%M:%S"),
              "counts": status.get("counts"),
              "anomalies": found["anomalies"], "warnings": found["warnings"]}
    lines = [f"異常: {len(found['anomalies'])}件／注意: {len(found['warnings'])}件"]
    for a in found["anomalies"]:
        lines.append(f"- 異常 {a['type']}: {a['detail']}")
    for w in found["warnings"]:
        lines.append(f"- 注意 {w['type']}: {w['detail']}")
    if not found["anomalies"] and not found["warnings"]:
        lines.append("異常も注意もありません")
    emit(args, "check", result, lines)
    return 1 if found["anomalies"] else 0


# ---------------- CLI ----------------

def build_parser():
    p = argparse.ArgumentParser(
        prog="device_console.py",
        description="端末管理係（軍師側の管理コンソール）")
    sub = p.add_subparsers(dest="command")

    def common(sp):
        sp.add_argument("--json", action="store_true", help="機械可読なJSONで返す")
        sp.add_argument("--api-url", default=None,
                        help="device-control-api のURL（既定は本番）")

    sp = sub.add_parser("devices", help="端末の一覧と最終応答")
    common(sp)
    sp.set_defaults(func=cmd_devices)

    sp = sub.add_parser("send", help="指示を1件入れる")
    common(sp)
    sp.add_argument("--device", required=True, help="宛先の端末（pixel8a / tablet / a23）")
    sp.add_argument("--kind", required=True,
                    help="ping / fleet_start / fleet_stop / fleet_status / compute")
    sp.add_argument("--question", default=None, help="compute の質問・課題")
    sp.add_argument("--module-name", default=None,
                    help="engine_install のモジュール名（略すと既定）")
    sp.add_argument("--module-version", default=None,
                    help="engine_install の版（略すと最新）")
    sp.add_argument("--capsule", action="store_true", help="compute でカプセル引きを使う")
    sp.add_argument("--goun", action="store_true", help="compute で五蘊の段を使う")
    sp.add_argument("--job-id", default=None, help="compute の仕事ID（略すと指示ID）")
    sp.set_defaults(func=cmd_send)

    sp = sub.add_parser("status", help="キュー全体の状態")
    common(sp)
    sp.set_defaults(func=cmd_status)

    sp = sub.add_parser("modules", help="DB内蔵モジュールの目録")
    common(sp)
    sp.set_defaults(func=cmd_modules)

    sp = sub.add_parser("results", help="結果を見る")
    common(sp)
    sp.add_argument("--device", default=None)
    sp.add_argument("--cmd", default=None)
    sp.add_argument("--limit", type=int, default=20)
    sp.set_defaults(func=cmd_results)

    sp = sub.add_parser("wait", help="指示の結果が返るまで待つ")
    common(sp)
    sp.add_argument("--cmd", required=True)
    sp.add_argument("--timeout", type=int, default=300)
    sp.add_argument("--interval", type=int, default=5)
    sp.set_defaults(func=cmd_wait)

    sp = sub.add_parser("check", help="異常と注意を検出する（異常があれば終了コード1）")
    common(sp)
    sp.add_argument("--silence-hours", type=int, default=24,
                    help="この時間を超えて応答が無い端末を注意にする（既定24時間）")
    sp.set_defaults(func=cmd_check)

    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 2
    try:
        return args.func(args)
    except ConsoleError as e:
        return fail(e)


if __name__ == "__main__":
    sys.exit(main())
