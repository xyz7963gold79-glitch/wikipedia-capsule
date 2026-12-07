#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""セキュリティブロック係（security-block-tool）v0.1.0

AISのセキュリティブロック（設計： ~/workspace/your_files/
AIS・セキュリティブロック設計メモ.md）の実施形。
セキュリティ部「まもり」の道具として、守る物4点――
(1) アカウントと鍵の期限、(2) 公開物の改ざん、(3) お金まわりの分離、
(4) 代表個人を守る窓口の線引き――を一括で点検し、
異常の時は「ブロック」（止める・記録する・知らせる）を実行する。

点検の内容：
- 期限：セキュリティ係の見張り表（security-tool/watchlist.json）と
  鍵と接続の台帳（key-ledger/keys.json）を統合して確認する。
- 公開物：公開ページを取得し、本文のSHA-256を基準値と照合する
  （目印チェックだけの既存係より強い照合）。初回は基準値を記録する。
- 仮キー：演算管理係（fleet-ops-tool）の check と連携し、異常と注意を
  取り込む。期限を過ぎても有効な仮キーは、設定により自動で
  無効化（ブロック）する。
- お金まわり：会計ファイル（現金／ポイント）の改ざん検出
  （承認済みハッシュとの照合。未承認の変更は注意、凍結中の変更は異常）と、
  現金会計とポイント会計の分離の構造点検。
- 窓口：公開ページに個人の連絡先らしい文字列（メールアドレス・
  電話番号）が露出していないかと、指定の窓口表示があるかを確認する。

ブロックの種類：
- vkey：仮キーの無効化（演算管理係経由。即時に効く）
- page：公開ページのブロック記録（公開・更新の停止指示として残す）
- freeze：会計ファイルの凍結マーカー（他ツールが書き込み前に確認する）

鉄則：鍵・トークン・パスワードの値その物は扱わない・記録しない。
扱うのは期限の日付、公開ページの本文、ファイルのハッシュ、状態だけ。
外部へは公開ページの取得（GET）しかしない。

終了コード：0=異常なし / 1=異常あり（または操作の失敗） / 2=道具の異常
全ての命令は --json で機械可読なJSONを返す。
成功 {"ok": true, "command": ..., "result": ...}／
失敗 {"ok": false, "error": {"code", "message", "next"}}
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import date, datetime

VERSION = "0.1.0"
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.join(HERE, "security_block.json")

OK = "正常"
WARN = "注意"
NG = "異常"
BLOCKED = "ブロック中"

WARN_DAYS = 14
NG_DAYS = 3

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def is_example_address(addr):
    """入力例などで使われる例示ドメイン（RFC 2606）は連絡先とみなさない。"""
    domain = addr.rsplit("@", 1)[-1].lower()
    return (domain in ("example.com", "example.org", "example.net")
            or domain.endswith((".example", ".test", ".invalid")))
PHONE_RE = re.compile(r"0\d{1,4}-\d{1,4}-\d{4}|\b0\d{9,10}\b")


# ---------- 小物 ----------

def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def load_json(path, default):
    if not path or not os.path.exists(path):
        return default
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def expand(p):
    return os.path.expanduser(p) if p else p


class Reporter:
    """点検結果の集積。alerts へ残す対象も集める。"""

    def __init__(self):
        self.items = []   # {section, status, type, detail}
        self.alerts = []  # 異常・注意のうち記録に残す物

    def add(self, section, status, typ, detail, record=True):
        self.items.append({"section": section, "status": status,
                           "type": typ, "detail": detail})
        if record and status in (NG, WARN, BLOCKED):
            self.alerts.append({"ts": now_str(), "section": section,
                                 "level": status, "type": typ,
                                 "detail": detail})

    def counts(self):
        c = {OK: 0, WARN: 0, NG: 0, BLOCKED: 0}
        for it in self.items:
            c[it["status"]] = c.get(it["status"], 0) + 1
        return c

    def overall(self):
        c = self.counts()
        if c.get(NG):
            return NG
        if c.get(WARN):
            return WARN
        return OK


# ---------- 期限 ----------

def check_deadlines(cfg, rep, today):
    sec = "期限"
    seen_names = set()
    entries = []
    wl_path = expand(cfg.get("watchlist", ""))
    wl = load_json(wl_path, {"items": []})
    for it in wl.get("items", []):
        entries.append({"name": it.get("name", ""), "due": it.get("due", ""),
                        "note": it.get("note", ""), "src": "見張り表"})
        seen_names.add(it.get("name", ""))
    kl_path = expand(cfg.get("key_ledger", ""))
    kl = load_json(kl_path, {"entries": []})
    for e in kl.get("entries", []):
        if not e.get("expires"):
            continue
        if e.get("watchlist_ref") and e["watchlist_ref"] in seen_names:
            continue  # 見張り表と重なる物は1回だけ数える
        if e.get("status") and e["status"] not in ("利用中",):
            continue
        entries.append({"name": e.get("name", ""), "due": e["expires"],
                        "note": e.get("expires_note", ""), "src": "鍵台帳"})
        seen_names.add(e.get("name", ""))
    if not entries:
        rep.add(sec, WARN, "no_deadline_entries",
                "期限の点検対象がありません（見張り表・鍵台帳が読めません）")
        return
    for it in entries:
        try:
            due = datetime.strptime(it["due"], "%Y-%m-%d").date()
        except (ValueError, TypeError):
            rep.add(sec, NG, "bad_due_date",
                    f"{it['name']}：期限の日付が読めません（{it['due']}）")
            continue
        left = (due - today).days
        if left < 0:
            status, reason = NG, f"期限切れ（{it['due']}、{-left}日超過）"
        elif left <= NG_DAYS:
            status, reason = NG, f"期限まで残り{left}日（{it['due']}）"
        elif left <= WARN_DAYS:
            status, reason = WARN, f"期限まで残り{left}日（{it['due']}）"
        else:
            status, reason = OK, f"期限まで残り{left}日（{it['due']}）"
        if it["note"]:
            reason += f"／{it['note']}"
        rep.add(sec, status, "deadline",
                f"{it['name']}：{reason}（{it['src']}）", record=(status != OK))


# ---------- 公開ページ（ハッシュ照合＋窓口） ----------

def fetch_page(url):
    req = urllib.request.Request(
        url, headers={"User-Agent": "AIS-security-block/1.0 (+watchdog; read-only)"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, resp.read(), None
    except urllib.error.HTTPError as e:
        return e.code, None, f"HTTP {e.code}"
    except Exception as e:
        return None, None, f"{type(e).__name__}: {e}"


def check_pages(cfg, rep, state, blocks, today):
    pages_state = state.setdefault("pages", {})
    blocked_names = {b["name"] for b in blocks.get("pages", []) if b.get("active")}
    for pg in cfg.get("pages", []):
        name = pg.get("name", "(名前なし)")
        url = pg.get("url", "")
        if name in blocked_names:
            rep.add("公開物", BLOCKED, "page_blocked",
                    f"{name}：ブロック中です（公開・更新は停止の指示）")
            continue
        code, body, err = fetch_page(url)
        if err is not None or code != 200 or body is None:
            rep.add("公開物", NG, "page_unreachable",
                    f"{name}：到達できません（{err if err else 'HTTP ' + str(code)}）")
            continue
        digest = sha256_bytes(body)
        prev = pages_state.get(url)
        text = body.decode("utf-8", errors="replace")
        if prev is None:
            pages_state[url] = {"name": name, "sha256": digest,
                                "first_seen": today.isoformat(),
                                "last_checked": today.isoformat(),
                                "last_status": OK}
            rep.add("公開物", OK, "page_baseline",
                    f"{name}：初回のため現状を基準値として保存しました", record=False)
        elif prev.get("sha256") != digest:
            rep.add("公開物", NG, "page_changed",
                    f"{name}：本文のハッシュが基準値と違います"
                    f"（改ざん・差し替えの疑い。前回確認 {prev.get('last_checked')}）")
            prev["last_checked"] = today.isoformat()
            prev["last_status"] = NG
        else:
            rep.add("公開物", OK, "page_hash_ok",
                    f"{name}：ハッシュ照合OK", record=False)
            prev["last_checked"] = today.isoformat()
            prev["last_status"] = OK
        # 目印（あれば）
        marker = pg.get("marker", "")
        if marker and marker not in text:
            rep.add("公開物", NG, "marker_missing",
                    f"{name}：目印「{marker}」が見つかりません")
        # 窓口の線引き：個人の連絡先の露出
        # 許可リスト（公式の連絡先など）に含まれる文字列は除外する
        allow = pg.get("allow_contacts", [])
        email_hits = [m for m in EMAIL_RE.findall(text)
                      if not any(a in m for a in allow)
                      and not is_example_address(m)]
        found = [f"メールアドレスらしい文字列（{m[:3]}***）" for m in email_hits]
        if PHONE_RE.search(text):
            found.append("電話番号らしい文字列")
        if found:
            rep.add("窓口", NG, "personal_contact_exposed",
                    f"{name}：個人の連絡先らしい文字列があります"
                    f"（{', '.join(sorted(set(found)))}）。"
                    f"窓口は指定の窓口に一本化する決めです")
        # 指定の窓口表示の確認
        wm = pg.get("window_marker", "")
        if wm and wm not in text:
            rep.add("窓口", WARN, "window_marker_missing",
                    f"{name}：窓口の表示「{wm}」が見つかりません")


# ---------- 仮キー（演算管理係との連携） ----------

def run_fleet_ops(cfg, *extra):
    fo = cfg.get("fleet_ops", {})
    script = expand(fo.get("script", ""))
    if not script or not os.path.exists(script):
        return None, "演算管理係の本体が見つかりません"
    cmd = [sys.executable, script] + list(extra)
    for key, opt in (("ledger", "--ledger"), ("usage", "--usage"),
                     ("holders", "--holders"), ("log", "--log")):
        if fo.get(key):
            cmd += [opt, expand(fo[key])]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=300,
                           cwd=os.path.dirname(script))
        return json.loads(p.stdout), None
    except Exception as e:
        return None, f"{type(e).__name__}: {e}"


def check_vkeys(cfg, rep, blocks, do_block):
    fo = cfg.get("fleet_ops", {})
    extra = ["check", "--json"]
    if fo.get("skip_fleet", True):
        extra.append("--skip-fleet")
    data, err = run_fleet_ops(cfg, *extra)
    if data is None:
        rep.add("仮キー", WARN, "fleet_ops_unavailable",
                f"演算管理係の点検が使えませんでした（{err}）")
        return
    result = data.get("result", {})
    for a in result.get("anomalies", []):
        rep.add("仮キー", NG, a.get("type", "anomaly"), a.get("detail", ""))
    for w in result.get("warnings", []):
        rep.add("仮キー", WARN, w.get("type", "warning"), w.get("detail", ""))
    if not result.get("anomalies") and not result.get("warnings"):
        rep.add("仮キー", OK, "vkey_ok", "仮キーの異常・注意はありません",
                record=False)
    # 自動ブロック：期限切れのまま有効な仮キーは無効化する
    auto = cfg.get("auto_block", {})
    if do_block and auto.get("expired_key_revoke"):
        for a in result.get("anomalies", []):
            if a.get("type") == "key_expired_but_active" and a.get("key_id"):
                out, err2 = run_fleet_ops(
                    cfg, "revoke", "--json", "--id", a["key_id"],
                    "--reason", "セキュリティブロック：期限切れのまま有効だったため自動で無効化",
                    "--by", "まもり（セキュリティブロック係）")
                if out and out.get("ok"):
                    blocks.setdefault("vkeys", []).append(
                        {"key_id": a["key_id"], "active": True,
                         "at": now_str(), "by": "auto",
                         "reason": "期限切れのまま有効"})
                    rep.add("仮キー", BLOCKED, "key_auto_revoked",
                            f"仮キー {a['key_id']} を自動で無効化しました"
                            f"（期限切れのまま有効だったため）")
                else:
                    rep.add("仮キー", NG, "key_revoke_failed",
                            f"仮キー {a['key_id']} の自動無効化に失敗しました"
                            f"（{err2 or '演算管理係が拒否'}）")


# ---------- お金まわり ----------

def find_accounting_labels(obj, path=""):
    """JSONの中の「会計区分」らしい項目の値を集める。"""
    hits = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("accounting", "会計区分", "account_type") and isinstance(v, str):
                hits.append((path + "/" + k, v))
            else:
                hits += find_accounting_labels(v, path + "/" + k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            hits += find_accounting_labels(v, f"{path}[{i}]")
    return hits


def check_money(cfg, rep, state):
    money_state = state.setdefault("money", {})
    files = cfg.get("money_files", [])
    by_path = {}
    for f in files:
        by_path.setdefault(expand(f.get("path", "")), set()).add(f.get("kind", ""))
    for path, kinds in by_path.items():
        if len(kinds) > 1:
            rep.add("お金", NG, "account_mixed_registration",
                    f"{path}：現金会計とポイント会計の両方に登録されています"
                    f"（分離の決めに反します）")
    for f in files:
        path = expand(f.get("path", ""))
        kind = f.get("kind", "")
        label = f.get("label", path)
        optional = bool(f.get("optional"))
        if not os.path.exists(path):
            if optional:
                rep.add("お金", OK, "money_not_started",
                        f"{label}：まだ作られていません（任意の台帳）",
                        record=False)
            else:
                rep.add("お金", NG, "money_file_missing",
                        f"{label}：会計ファイルが見つかりません（{path}）")
            continue
        frozen = os.path.exists(path + ".FROZEN")
        digest = sha256_file(path)
        prev = money_state.get(path)
        if prev is None:
            money_state[path] = {"sha256": digest, "acked_at": now_str(),
                                 "label": label}
            rep.add("お金", OK, "money_baseline",
                    f"{label}：初回のため現状を承認済み基準として保存しました",
                    record=False)
        elif prev.get("sha256") != digest:
            if frozen:
                rep.add("お金", NG, "money_changed_while_frozen",
                        f"{label}：凍結中に内容が変わっています"
                        f"（改ざんの疑い）")
            else:
                rep.add("お金", WARN, "money_changed_unacked",
                        f"{label}：承認済み基準と違う内容です"
                        f"（正当な更新なら ack で承認を記録してください）")
        else:
            rep.add("お金", OK, "money_hash_ok",
                    f"{label}：ハッシュ照合OK", record=False)
        if frozen:
            rep.add("お金", BLOCKED, "money_frozen",
                    f"{label}：凍結中です（書き込み停止の指示）")
        # 分離の構造点検：会計区分の表示が登録と一致するか
        if path.endswith(".json"):
            data = load_json(path, None)
            if data is not None:
                expect = {"cash": ("現金", "cash"), "point": ("ポイント", "point")}
                exp = expect.get(kind, ())
                for where, val in find_accounting_labels(data):
                    if exp and val not in exp:
                        rep.add("お金", NG, "account_label_mismatch",
                                f"{label}：{where} の会計区分が「{val}」で、"
                                f"この台帳の区分（{kind}）と一致しません")


# ---------- 本体 ----------

def load_config(path):
    cfg = load_json(path, None)
    if cfg is None:
        raise SystemExit(f"設定ファイルが読めません: {path}")
    base = os.path.dirname(os.path.abspath(path))
    cfg["_base"] = base
    cfg.setdefault("_state_path", os.path.join(base, "state.json"))
    cfg.setdefault("_alerts_path", os.path.join(base, "alerts.jsonl"))
    cfg.setdefault("_blocks_path", os.path.join(base, "blocks.json"))
    return cfg


def cmd_check(args):
    cfg = load_config(args.config)
    state = load_json(cfg["_state_path"], {})
    blocks = load_json(cfg["_blocks_path"], {"pages": [], "vkeys": []})
    rep = Reporter()
    today = date.today()
    check_deadlines(cfg, rep, today)
    check_pages(cfg, rep, state, blocks, today)
    check_vkeys(cfg, rep, blocks, do_block=not args.no_block)
    check_money(cfg, rep, state)
    save_json(cfg["_state_path"], state)
    save_json(cfg["_blocks_path"], blocks)
    if rep.alerts:
        with open(cfg["_alerts_path"], "a", encoding="utf-8") as f:
            for a in rep.alerts:
                f.write(json.dumps(a, ensure_ascii=False) + "\n")
    state["last_check"] = {"at": now_str(), "overall": rep.overall(),
                           "counts": rep.counts()}
    save_json(cfg["_state_path"], state)
    result = {"checked_at": now_str(), "overall": rep.overall(),
              "counts": rep.counts(), "items": rep.items}
    if args.json:
        print(json.dumps({"ok": rep.overall() != NG, "command": "check",
                          "result": result}, ensure_ascii=False, indent=2))
    else:
        print(f"=== セキュリティブロック係チェック（{result['checked_at']}） ===")
        cur = None
        for it in rep.items:
            if it["section"] != cur:
                cur = it["section"]
                print(f"--- {cur} ---")
            print(f"[{it['status']}] {it['detail']}")
        c = rep.counts()
        print("--- 総合判定 ---")
        print(f"総合判定：{rep.overall()}（正常 {c.get(OK,0)}件／注意 "
              f"{c.get(WARN,0)}件／異常 {c.get(NG,0)}件／ブロック "
              f"{c.get(BLOCKED,0)}件）")
    return 1 if rep.overall() == NG else 0


def cmd_status(args):
    cfg = load_config(args.config)
    state = load_json(cfg["_state_path"], {})
    blocks = load_json(cfg["_blocks_path"], {"pages": [], "vkeys": []})
    alerts = []
    if os.path.exists(cfg["_alerts_path"]):
        with open(cfg["_alerts_path"], encoding="utf-8") as f:
            alerts = [json.loads(l) for l in f if l.strip()]
    result = {"last_check": state.get("last_check"),
              "active_blocks": {
                  "pages": [b for b in blocks.get("pages", []) if b.get("active")],
                  "vkeys": [b for b in blocks.get("vkeys", []) if b.get("active")]},
              "recent_alerts": alerts[-10:],
              "alerts_total": len(alerts)}
    if args.json:
        print(json.dumps({"ok": True, "command": "status", "result": result},
                         ensure_ascii=False, indent=2))
    else:
        lc = result["last_check"] or {}
        print(f"最終点検：{lc.get('at', '（まだ）')}／総合判定：{lc.get('overall', '―')}")
        print(f"知らせの記録：全{result['alerts_total']}件")
        for a in result["recent_alerts"]:
            print(f"- {a['ts']} [{a['level']}] {a['section']}：{a['detail']}")
        ab = result["active_blocks"]
        print(f"ブロック中：ページ {len(ab['pages'])}件／仮キー {len(ab['vkeys'])}件")
        for b in ab["pages"]:
            print(f"- ページ {b['name']}（{b.get('at')}、{b.get('reason', '')}）")
        for b in ab["vkeys"]:
            print(f"- 仮キー {b['key_id']}（{b.get('at')}、{b.get('reason', '')}）")
    return 0


def cmd_block(args):
    cfg = load_config(args.config)
    blocks = load_json(cfg["_blocks_path"], {"pages": [], "vkeys": []})
    if args.target == "vkey":
        out, err = run_fleet_ops(cfg, "revoke", "--json", "--id", args.id,
                                 "--reason", args.reason or "セキュリティブロック",
                                 "--by", "まもり（セキュリティブロック係）")
        if not out or not out.get("ok"):
            print(json.dumps({"ok": False, "error": {
                "code": "revoke_failed",
                "message": f"仮キー {args.id} の無効化に失敗しました（{err or '演算管理係が拒否'}）",
                "next": "演算管理係の状態を確認してください"}},
                ensure_ascii=False))
            return 1
        blocks.setdefault("vkeys", []).append(
            {"key_id": args.id, "active": True, "at": now_str(),
             "by": "manual", "reason": args.reason or ""})
        save_json(cfg["_blocks_path"], blocks)
        print(json.dumps({"ok": True, "command": "block",
                          "result": {"blocked": "vkey", "key_id": args.id}},
                         ensure_ascii=False))
        return 0
    if args.target == "page":
        blocks.setdefault("pages", []).append(
            {"name": args.name, "active": True, "at": now_str(),
             "by": "manual", "reason": args.reason or ""})
        save_json(cfg["_blocks_path"], blocks)
        print(json.dumps({"ok": True, "command": "block",
                          "result": {"blocked": "page", "name": args.name}},
                         ensure_ascii=False))
        return 0
    if args.target == "freeze":
        path = expand(args.file)
        if not os.path.exists(path):
            print(json.dumps({"ok": False, "error": {
                "code": "file_missing", "message": f"ファイルがありません: {path}",
                "next": "パスの指定を確認してください"}}, ensure_ascii=False))
            return 1
        with open(path + ".FROZEN", "w", encoding="utf-8") as f:
            f.write(json.dumps({"frozen_at": now_str(),
                                "reason": args.reason or "",
                                "by": "まもり（セキュリティブロック係）"},
                               ensure_ascii=False, indent=2))
        print(json.dumps({"ok": True, "command": "block",
                          "result": {"blocked": "freeze", "file": path}},
                         ensure_ascii=False))
        return 0
    return 2


def cmd_unblock(args):
    cfg = load_config(args.config)
    blocks = load_json(cfg["_blocks_path"], {"pages": [], "vkeys": []})
    if args.target == "page":
        n = 0
        for b in blocks.get("pages", []):
            if b.get("name") == args.name and b.get("active"):
                b["active"] = False
                b["unblocked_at"] = now_str()
                n += 1
        save_json(cfg["_blocks_path"], blocks)
        print(json.dumps({"ok": True, "command": "unblock",
                          "result": {"unblocked": "page", "name": args.name,
                                     "count": n}}, ensure_ascii=False))
        return 0
    if args.target == "freeze":
        path = expand(args.file)
        marker = path + ".FROZEN"
        if os.path.exists(marker):
            os.remove(marker)
            print(json.dumps({"ok": True, "command": "unblock",
                              "result": {"unblocked": "freeze", "file": path}},
                             ensure_ascii=False))
            return 0
        print(json.dumps({"ok": False, "error": {
            "code": "not_frozen", "message": f"凍結されていません: {path}",
            "next": "status で状態を確認してください"}}, ensure_ascii=False))
        return 1
    # 仮キーのブロック解除はしない（無効化したキーは再発行で置き換える決め）
    print(json.dumps({"ok": False, "error": {
        "code": "not_supported",
        "message": "仮キーの無効化は取り消せません。必要な場合は新しい仮キーを発行してください",
        "next": "演算管理係の issue を使ってください"}}, ensure_ascii=False))
    return 1


def cmd_ack(args):
    cfg = load_config(args.config)
    state = load_json(cfg["_state_path"], {})
    done = []
    if args.page:
        # 公開ページの正当な更新を、新しい基準値として承認する
        pages_state = state.setdefault("pages", {})
        for pg in cfg.get("pages", []):
            if pg.get("name") != args.page:
                continue
            code, body, err = fetch_page(pg.get("url", ""))
            if err is not None or code != 200 or body is None:
                print(json.dumps({"ok": False, "error": {
                    "code": "page_unreachable",
                    "message": f"ページに到達できません（{err if err else code}）",
                    "next": "ページの状態を確認してください"}},
                    ensure_ascii=False))
                return 1
            pages_state[pg["url"]] = {
                "name": pg["name"], "sha256": sha256_bytes(body),
                "first_seen": (pages_state.get(pg["url"]) or {}).get(
                    "first_seen", date.today().isoformat()),
                "last_checked": date.today().isoformat(), "last_status": OK}
            done.append(pg["name"])
        save_json(cfg["_state_path"], state)
        print(json.dumps({"ok": True, "command": "ack",
                          "result": {"acknowledged_pages": done}},
                         ensure_ascii=False))
        return 0
    money_state = state.setdefault("money", {})
    for f in cfg.get("money_files", []):
        path = expand(f.get("path", ""))
        if args.file and os.path.abspath(path) != os.path.abspath(expand(args.file)):
            continue
        if os.path.exists(path):
            money_state[path] = {"sha256": sha256_file(path),
                                 "acked_at": now_str(),
                                 "label": f.get("label", path)}
            done.append(path)
    save_json(cfg["_state_path"], state)
    print(json.dumps({"ok": True, "command": "ack",
                      "result": {"acknowledged": done}}, ensure_ascii=False))
    return 0


def main():
    ap = argparse.ArgumentParser(description="セキュリティブロック係")
    ap.add_argument("--config", default=DEFAULT_CONFIG)
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("check", help="一括点検（異常があれば終了コード1）")
    p.add_argument("--json", action="store_true")
    p.add_argument("--no-block", action="store_true",
                   help="自動ブロックを実行しない")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("status", help="最終点検・知らせ・ブロックの状態")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("block", help="ブロックを実行する")
    p.add_argument("target", choices=["vkey", "page", "freeze"])
    p.add_argument("--id", help="仮キーのID（vkeyの時）")
    p.add_argument("--name", help="ページ名（pageの時）")
    p.add_argument("--file", help="会計ファイルのパス（freezeの時）")
    p.add_argument("--reason", default="")
    p.set_defaults(func=cmd_block)

    p = sub.add_parser("unblock", help="ブロックを解除する（page／freezeのみ）")
    p.add_argument("target", choices=["vkey", "page", "freeze"])
    p.add_argument("--name", help="ページ名（pageの時）")
    p.add_argument("--file", help="会計ファイルのパス（freezeの時）")
    p.set_defaults(func=cmd_unblock)

    p = sub.add_parser("ack", help="変更を承認済みとして記録する（会計ファイル／公開ページ）")
    p.add_argument("--file", help="対象を1ファイルに絞る")
    p.add_argument("--page", help="公開ページ名（現在の内容を新しい基準値にする）")
    p.set_defaults(func=cmd_ack)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
