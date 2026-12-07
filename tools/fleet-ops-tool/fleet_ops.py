# -*- coding: utf-8 -*-
"""演算管理係（fleet-ops-tool）v0.1.0

メガクラウドの演算リソース（多連装モジュール、クウタル・メガクラウド
v0.2.0 の ComputeFleet）と、仮キー係（vkey-tool）の運用を、まとめて
管理するための道具。

担う事:
- 状態の確認：モジュール群の稼働状態と、仮キーの台帳・利用状況を
  1つの画面（JSON）にまとめて出す（status）。
- 異常の検出：モジュールの停止、期限切れのまま有効な仮キー、期限間近・
  回数上限間近の仮キー、拒否の急増などを拾い出す（check）。
- 仮キーの発行・無効化：仮キー係の台帳へ、管理の決めを守った形で
  発行・無効化する（issue / revoke / revoke-all）。
- 管理の記録：発行・無効化・担当登録の操作を manage_log.jsonl へ残す。

管理の決め（法的調査 2026-12-07 の結論を受けた線引き）:
1. 仮キーは、社内台帳（holders.json）に登録された社内の持ち主にだけ
   発行する。外部の第三者への発行は、この道具では出来ない形にする。
2. NVIDIA は試用キーの扱いのため本番利用しない。NVIDIA を含む発行は、
   用途に「試用」と明記した場合だけ通し、管理記録に残す。
3. 期限も回数上限も無い仮キーは発行しない（どちらか必須、両方を推奨）。
4. 個人データは扱わない。持ち主の表示名に個人データらしい文字列が
   あれば、仮キー係側の歯止めで登録を止める。

操作はすべてAIエージェントが行う前提。全ての命令は --json で機械可読な
JSONを返す。成功 {"ok": true, "command": ..., "result": ...}、
失敗 {"ok": false, "error": {"code", "message", "next"}}。
終了コード: 0=成功 / 1=操作の失敗・異常あり（check） / 2=道具の異常・指定の誤り
"""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta

VERSION = "0.1.0"
HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.expanduser("~")
MEGACLOUD_HOME = os.path.join(HOME, "workspace", "kuutaru-megacloud")
VKEY_HOME = os.path.join(HOME, "workspace", "vkey-tool")
DEFAULT_HOLDERS = os.path.join(HERE, "holders.json")
DEFAULT_MANAGE_LOG = os.path.join(HERE, "manage_log.jsonl")
DEFAULT_LEDGER = os.path.join(VKEY_HOME, "vkeys.json")
DEFAULT_USAGE = os.path.join(VKEY_HOME, "usage.jsonl")
FLEET_LOG = os.path.join(MEGACLOUD_HOME, "fleet_pass_log.jsonl")
NODE_IDS = ["ais-fleet-node-1", "ais-fleet-node-2", "ais-fleet-node-3"]

sys.path.insert(0, VKEY_HOME)
import vkey  # noqa: E402  仮キー係の台帳・発行・検証の仕組みをそのまま使う


class OpsError(Exception):
    def __init__(self, code, message, nxt, exit_code=2):
        super().__init__(message)
        self.code = code
        self.message = message
        self.next = nxt
        self.exit_code = exit_code


def now_dt():
    return datetime.now()


def now_str():
    return now_dt().strftime("%Y-%m-%d %H:%M:%S")


# ---------------- 持ち主の社内台帳 ----------------

def load_holders(path):
    if not os.path.exists(path):
        return {"holders": []}
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or "holders" not in data:
        raise OpsError("holders_broken", "持ち主台帳（holders.json）の形が違います",
                       "holders.json を確認してください")
    return data


def save_holders(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def holder_names(data):
    return [h.get("name") for h in data.get("holders", [])]


# ---------------- 管理の記録 ----------------

def append_manage_log(path, entry):
    entry = dict(entry)
    entry["ts"] = now_str()
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def read_manage_log(path, limit=20):
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out[-limit:]


# ---------------- 演算リソースの状態 ----------------

def fetch_fleet_status(n_modules=3, timeout=120.0):
    """ComputeFleet を fake の土台で起動し、モジュール群の状態を返す。

    土台は fake（ネットワーク不使用）。モジュールの生死だけを見る。
    """
    sys.path.insert(0, MEGACLOUD_HOME)
    from kuutaru_megacloud.compute import ComputeFleet
    fleet = ComputeFleet(nodes=NODE_IDS, provider="fake",
                         n_modules=n_modules, timeout=timeout)
    try:
        fleet.start()
        return fleet.status()
    finally:
        fleet.close()


def read_fleet_log(path=FLEET_LOG):
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out


# ---------------- まとめと異常検出 ----------------

def summarize_vkeys(ledger):
    counts = {}
    total_calls = 0
    for rec in ledger.get("keys", {}).values():
        counts[rec.get("status")] = counts.get(rec.get("status"), 0) + 1
        total_calls += int(rec.get("calls", 0))
    return {"keys_total": len(ledger.get("keys", {})),
            "by_status": counts, "total_calls": total_calls}


def summarize_usage(entries, at=None):
    at = at or now_dt()
    since = at - timedelta(hours=24)
    recent = []
    for e in entries:
        ts = vkey.parse_dt(e.get("ts"))
        if ts is not None and ts >= since:
            recent.append(e)
    by_result = {}
    for e in recent:
        by_result[e.get("result")] = by_result.get(e.get("result"), 0) + 1
    return {"total": len(entries), "last_24h": len(recent),
            "by_result_24h": by_result}


def evaluate_anomalies(fleet_status, ledger, usage_entries, fleet_log_entries=None, at=None):
    """状態一式から異常（anomalies）と注意（warnings）を拾う。純粋関数。"""
    at = at or now_dt()
    anomalies = []
    warnings = []

    if fleet_status is not None:
        for m in fleet_status.get("modules", []):
            if m.get("state") != "up":
                anomalies.append({
                    "type": "module_not_up",
                    "detail": f"モジュール {m.get('module_id')}（ノード {m.get('node_id')}）が "
                              f"状態 {m.get('state')} です",
                    "module_id": m.get("module_id"), "state": m.get("state"),
                    "last_error": m.get("last_error")})

    for rec in ledger.get("keys", {}).values():
        if rec.get("status") != "active":
            continue
        exp = vkey.parse_dt(rec.get("expires_at"))
        if exp is not None:
            if at > exp:
                anomalies.append({
                    "type": "key_expired_but_active",
                    "detail": f"仮キー {rec['id']}（{rec.get('holder')}）は期限 "
                              f"{rec.get('expires_at')} を過ぎても有効のままです",
                    "key_id": rec["id"]})
            elif exp - at <= timedelta(hours=72):
                warnings.append({
                    "type": "key_expiring_soon",
                    "detail": f"仮キー {rec['id']}（{rec.get('holder')}）の期限が "
                              f"{rec.get('expires_at')} に迫っています",
                    "key_id": rec["id"]})
        mc = rec.get("max_calls")
        if mc:
            ratio = int(rec.get("calls", 0)) / int(mc)
            if ratio >= 1.0:
                anomalies.append({
                    "type": "key_limit_reached",
                    "detail": f"仮キー {rec['id']}（{rec.get('holder')}）が回数上限 "
                              f"{mc} に達しています",
                    "key_id": rec["id"]})
            elif ratio >= 0.8:
                warnings.append({
                    "type": "key_near_limit",
                    "detail": f"仮キー {rec['id']}（{rec.get('holder')}）の利用が "
                              f"{rec.get('calls')}/{mc} 回で上限に近づいています",
                    "key_id": rec["id"]})

    since = at - timedelta(hours=24)
    recent = [e for e in usage_entries
              if (vkey.parse_dt(e.get("ts")) or at) >= since]
    denied = [e for e in recent if str(e.get("result", "")).startswith("denied")]
    revoked_attempts = [e for e in recent if e.get("result") == "denied_key_revoked"]
    if revoked_attempts:
        warnings.append({
            "type": "revoked_key_attempted",
            "detail": f"過去24時間に、無効化済みの仮キーでの呼び出しが "
                      f"{len(revoked_attempts)} 件ありました",
            "count": len(revoked_attempts)})
    if len(denied) >= 5:
        warnings.append({
            "type": "denied_spike",
            "detail": f"過去24時間の拒否が {len(denied)} 件と多くなっています",
            "count": len(denied)})
    rate_limited = [e for e in recent if e.get("result") == "rate_limited"]
    if len(rate_limited) >= 3:
        warnings.append({
            "type": "rate_limited_frequent",
            "detail": f"過去24時間に無料枠の制限（rate_limited）が "
                      f"{len(rate_limited)} 件ありました",
            "count": len(rate_limited)})

    if fleet_log_entries is not None:
        fails = []
        for e in fleet_log_entries:
            ts_raw = e.get("at") or ""
            ts = None
            try:
                ts = datetime.fromisoformat(ts_raw.replace("Z", "+00:00")).replace(tzinfo=None)
            except ValueError:
                ts = None
            if ts is not None and ts >= since and e.get("status") != "ok":
                fails.append(e)
        if len(fails) >= 3:
            warnings.append({
                "type": "fleet_failures_frequent",
                "detail": f"過去24時間の演算リソース経由の失敗が {len(fails)} 件あります",
                "count": len(fails)})

    return {"anomalies": anomalies, "warnings": warnings}


def build_status(ledger_path, usage_path, fleet_status):
    ledger, warn = vkey.load_ledger(ledger_path)
    entries = vkey.read_usage(usage_path)
    result = {
        "checked_at": now_str(),
        "fleet": fleet_status if fleet_status is not None else {"skipped": True},
        "vkeys": summarize_vkeys(ledger),
        "usage": summarize_usage(entries),
    }
    if warn:
        result["ledger_warning"] = warn
    return result


# ---------------- CLI ----------------

def emit(args, command, result, human_lines=None):
    if getattr(args, "json", False):
        print(json.dumps({"ok": True, "command": command, "result": result},
                         ensure_ascii=False, indent=2))
    else:
        for line in (human_lines or []):
            print(line)


def fail(err):
    print(json.dumps({"ok": False, "error": {"code": err.code, "message": err.message,
                                             "next": err.next}},
                     ensure_ascii=False, indent=2))
    return err.exit_code


def _fleet_or_skip(args):
    if getattr(args, "skip_fleet", False):
        return None
    return fetch_fleet_status(n_modules=getattr(args, "modules", 3))


def cmd_status(args):
    fleet_status = _fleet_or_skip(args)
    result = build_status(args.ledger, args.usage, fleet_status)
    lines = []
    fl = result["fleet"]
    if fl.get("skipped"):
        lines.append("演算モジュール: （状態取得を省略）")
    else:
        mods = ", ".join(f"{m['module_id']}@{m['node_id']}={m['state']}"
                         for m in fl.get("modules", []))
        lines.append(f"演算モジュール: {fl.get('up')}/{fl.get('total')}基が稼働（{mods}）")
    vk = result["vkeys"]
    lines.append(f"仮キー: 全{vk['keys_total']}件"
                 f"（内訳 {vk['by_status']}） 中継した回数: {vk['total_calls']}")
    us = result["usage"]
    lines.append(f"利用記録: 全{us['total']}件／過去24時間 {us['last_24h']}件"
                 f"（結果の内訳 {us['by_result_24h']}）")
    emit(args, "status", result, lines)
    return 0


def cmd_check(args):
    fleet_status = _fleet_or_skip(args)
    ledger, warn = vkey.load_ledger(args.ledger)
    entries = vkey.read_usage(args.usage)
    fleet_log = read_fleet_log()
    found = evaluate_anomalies(fleet_status, ledger, entries, fleet_log)
    if warn:
        found["anomalies"].append({"type": "ledger_warning", "detail": warn})
    result = {"checked_at": now_str(),
              "fleet": fleet_status if fleet_status is not None else {"skipped": True},
              "vkeys": summarize_vkeys(ledger),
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


def cmd_issue(args):
    holders = load_holders(args.holders)
    if args.holder not in holder_names(holders):
        raise OpsError("holder_not_registered",
                       f"持ち主「{args.holder}」は社内台帳（holders.json）に登録されていません",
                       "社内の持ち主だけが発行対象です。先に register-holder で登録してください"
                       "（外部の第三者への発行は管理の決めで禁止されています）")
    providers = [p.strip() for p in args.providers.split(",") if p.strip()]
    if "nvidia" in providers:
        purpose = args.purpose or ""
        if "試用" not in purpose and "trial" not in purpose.lower():
            raise OpsError("nvidia_production_forbidden",
                           "NVIDIAは試用キーの扱いのため、本番利用の仮キーは発行できません",
                           "試用目的であれば --purpose に「試用」と明記してください")
    if not args.expires and not args.max_calls:
        raise OpsError("no_limit_set",
                       "期限も回数上限も無い仮キーは、管理の決めで発行できません",
                       "--expires か --max-calls のどちらか（推奨は両方）を指定してください")
    ledger, warn = vkey.load_ledger(args.ledger)
    try:
        rec, plain = vkey.issue_key(
            ledger, args.holder, providers,
            models=(args.models.split(",") if args.models else None),
            expires_spec=args.expires, max_calls=args.max_calls)
    except vkey.VKeyError as e:
        raise OpsError(e.code, e.message, e.next, e.exit_code)
    vkey.save_ledger(args.ledger, ledger)
    append_manage_log(args.log, {
        "action": "issue", "by": args.by, "key_id": rec["id"],
        "holder": rec["holder"], "providers": rec["providers"],
        "expires_at": rec["expires_at"], "max_calls": rec["max_calls"],
        "purpose": args.purpose})
    result = vkey.public_record(rec)
    result["key"] = plain
    result["note"] = "仮キーの平文が表示されるのは発行時の今回だけです。台帳にはハッシュだけが残ります。"
    if warn:
        result["warning"] = warn
    lines = [f"仮キーを発行しました: {rec['id']}（持ち主: {rec['holder']}）",
             f"仮キー: {plain}",
             "この平文が表示されるのは今回だけです。使うAIへ渡してください。",
             f"対象API: {', '.join(rec['providers'])} / 期限: {rec['expires_at'] or 'なし'}"
             f" / 回数上限: {rec['max_calls'] or 'なし'}"]
    emit(args, "issue", result, lines)
    return 0


def _revoke_one(ledger, key_id):
    rec = ledger["keys"].get(key_id)
    if rec is None:
        raise OpsError("not_found", f"そのIDの仮キーはありません: {key_id}",
                       "keys で ID を確認してください")
    if rec.get("status") != "active":
        return rec, False
    rec["status"] = "revoked"
    rec["revoked_at"] = now_str()
    return rec, True


def cmd_revoke(args):
    ledger, _ = vkey.load_ledger(args.ledger)
    rec, changed = _revoke_one(ledger, args.id)
    vkey.save_ledger(args.ledger, ledger)
    append_manage_log(args.log, {
        "action": "revoke", "by": args.by, "key_id": rec["id"],
        "holder": rec.get("holder"), "changed": changed, "reason": args.reason})
    lines = [f"{rec['id']} を無効化しました。次の呼び出しから止まります。" if changed
             else f"{rec['id']} は既に無効化済みです。"]
    emit(args, "revoke", {"key": vkey.public_record(rec), "changed": changed}, lines)
    return 0


def cmd_revoke_all(args):
    ledger, _ = vkey.load_ledger(args.ledger)
    changed = []
    for rec in ledger["keys"].values():
        if rec.get("holder") == args.holder and rec.get("status") == "active":
            rec["status"] = "revoked"
            rec["revoked_at"] = now_str()
            changed.append(rec["id"])
    vkey.save_ledger(args.ledger, ledger)
    append_manage_log(args.log, {
        "action": "revoke_all", "by": args.by, "holder": args.holder,
        "revoked_ids": changed, "reason": args.reason})
    lines = [f"持ち主「{args.holder}」の仮キーを {len(changed)} 件無効化しました:"
             f" {', '.join(changed) or 'なし'}"]
    emit(args, "revoke_all", {"holder": args.holder, "revoked_ids": changed,
                              "count": len(changed)}, lines)
    return 0


def cmd_keys(args):
    ledger, warn = vkey.load_ledger(args.ledger)
    keys = [vkey.public_record(r) for r in ledger["keys"].values()]
    lines = [f"仮キーは {len(keys)} 件です"]
    for r in keys:
        lines.append(f"- {r['id']} 持ち主:{r['holder']} 状態:{r['status']} "
                     f"対象:{','.join(r['providers'])} 使った回数:{r['calls']} "
                     f"期限:{r['expires_at'] or 'なし'}")
    emit(args, "keys", {"keys": keys, "count": len(keys), "warning": warn}, lines)
    return 0


def cmd_usage(args):
    entries = vkey.read_usage(args.usage)
    if args.key:
        entries = [e for e in entries if e.get("key_id") == args.key]
    total = len(entries)
    shown = entries[-args.limit:]
    lines = [f"利用記録は {total} 件です"]
    for e in shown:
        lines.append(f"- {e['ts']} {e.get('key_id')} {e.get('provider')}/{e.get('model')} "
                     f"{e.get('result')} {e.get('elapsed_ms')}ms")
    emit(args, "usage", {"entries": shown, "count": total}, lines)
    return 0


def cmd_register_holder(args):
    vkey.guard_label(args.name, "持ち主の表示名")
    data = load_holders(args.holders)
    if args.name in holder_names(data):
        raise OpsError("already_registered",
                       f"持ち主「{args.name}」は既に社内台帳に登録されています",
                       "holders で一覧を確認してください")
    entry = {"name": args.name, "id": args.id, "role": args.role,
             "dept": args.dept, "kind": args.kind}
    data["holders"].append(entry)
    save_holders(args.holders, data)
    append_manage_log(args.log, {"action": "register_holder", "by": args.by,
                                 "holder": args.name, "role": args.role})
    emit(args, "register_holder", {"holder": entry},
         [f"持ち主「{args.name}」を社内台帳へ登録しました"])
    return 0


def cmd_holders(args):
    data = load_holders(args.holders)
    lines = [f"社内台帳の持ち主は {len(data['holders'])} 件です"]
    for h in data["holders"]:
        lines.append(f"- {h.get('name')}（{h.get('role') or '担当未設定'}／"
                     f"{h.get('dept') or '所属未設定'}）")
    emit(args, "holders", data, lines)
    return 0


def cmd_log(args):
    entries = read_manage_log(args.log, args.limit)
    lines = [f"管理の記録は直近 {len(entries)} 件です"]
    for e in entries:
        lines.append(f"- {e.get('ts')} {e.get('action')} by {e.get('by')}"
                     f" {e.get('key_id') or e.get('holder') or ''}")
    emit(args, "log", {"entries": entries, "count": len(entries)}, lines)
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="fleet_ops.py",
                                description="演算管理係（演算リソースと仮キーの運用管理）")
    sub = p.add_subparsers(dest="command")

    def common(sp):
        sp.add_argument("--json", action="store_true", help="機械可読なJSONで返す")
        sp.add_argument("--ledger", default=DEFAULT_LEDGER)
        sp.add_argument("--usage", default=DEFAULT_USAGE)
        sp.add_argument("--holders", default=DEFAULT_HOLDERS)
        sp.add_argument("--log", default=DEFAULT_MANAGE_LOG)

    sp = sub.add_parser("status", help="演算リソースと仮キーの状態をまとめて見る")
    common(sp)
    sp.add_argument("--modules", type=int, default=3)
    sp.add_argument("--skip-fleet", action="store_true",
                    help="モジュール群の状態取得を省略する")
    sp.set_defaults(func=cmd_status)

    sp = sub.add_parser("check", help="異常と注意を検出する（異常があれば終了コード1）")
    common(sp)
    sp.add_argument("--modules", type=int, default=3)
    sp.add_argument("--skip-fleet", action="store_true")
    sp.set_defaults(func=cmd_check)

    sp = sub.add_parser("issue", help="仮キーを発行する（管理の決めを守る）")
    common(sp)
    sp.add_argument("--holder", required=True, help="持ち主の表示名（社内台帳に登録済みの事）")
    sp.add_argument("--providers", required=True, help="対象API（カンマ区切り）")
    sp.add_argument("--models", default=None)
    sp.add_argument("--expires", default=None, help="期限（YYYY-MM-DD か +7d / +24h / +30m）")
    sp.add_argument("--max-calls", type=int, default=None, help="回数上限")
    sp.add_argument("--purpose", default=None, help="用途（NVIDIAを含む場合は「試用」と明記）")
    sp.add_argument("--by", default="軍師", help="操作した管理担当の表示名")
    sp.set_defaults(func=cmd_issue)

    sp = sub.add_parser("revoke", help="仮キーを無効化する（即時に効く）")
    common(sp)
    sp.add_argument("--id", required=True)
    sp.add_argument("--reason", default=None)
    sp.add_argument("--by", default="軍師")
    sp.set_defaults(func=cmd_revoke)

    sp = sub.add_parser("revoke-all", help="持ち主の仮キーを全件無効化する")
    common(sp)
    sp.add_argument("--holder", required=True)
    sp.add_argument("--reason", default=None)
    sp.add_argument("--by", default="軍師")
    sp.set_defaults(func=cmd_revoke_all)

    sp = sub.add_parser("keys", help="仮キーの一覧")
    common(sp)
    sp.set_defaults(func=cmd_keys)

    sp = sub.add_parser("usage", help="仮キーの利用記録を見る")
    common(sp)
    sp.add_argument("--key", default=None)
    sp.add_argument("--limit", type=int, default=20)
    sp.set_defaults(func=cmd_usage)

    sp = sub.add_parser("register-holder", help="持ち主を社内台帳へ登録する")
    common(sp)
    sp.add_argument("--name", required=True)
    sp.add_argument("--id", default=None)
    sp.add_argument("--role", default=None)
    sp.add_argument("--dept", default=None)
    sp.add_argument("--kind", default="ai", help="manager か ai")
    sp.add_argument("--by", default="軍師")
    sp.set_defaults(func=cmd_register_holder)

    sp = sub.add_parser("holders", help="社内台帳の持ち主一覧")
    common(sp)
    sp.set_defaults(func=cmd_holders)

    sp = sub.add_parser("log", help="管理の記録を見る")
    common(sp)
    sp.add_argument("--limit", type=int, default=20)
    sp.set_defaults(func=cmd_log)

    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 2
    try:
        return args.func(args)
    except OpsError as e:
        return fail(e)
    except vkey.VKeyError as e:
        return fail(OpsError(e.code, e.message, e.next, e.exit_code))


if __name__ == "__main__":
    sys.exit(main())
