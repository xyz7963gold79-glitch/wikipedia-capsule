#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""セキュリティブロック係の自動テスト。

実データには触らない。全部品（見張り表・鍵台帳・仮キー台帳・会計
ファイル・公開ページ）を一時フォルダとローカルのHTTPサーバで
用意し、異常をわざと作って検出とブロックを確認する。
"""

import json
import os
import subprocess
import sys
import tempfile
import threading
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "security_block.py")
FLEET_OPS = os.path.expanduser("~/workspace/fleet-ops-tool/fleet_ops.py")

RESULTS = []


def record(name, cond, extra=""):
    RESULTS.append((name, bool(cond), extra))
    print(f"{'合格' if cond else '不合格'}: {name} {extra if not cond else ''}")


# ---------- ローカルHTTPサーバ（公開ページの代わり） ----------

PAGES = {"/page": "テストページ お問い合わせ窓口はこちら"}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGES.get(self.path)
        if body is None:
            self.send_response(404)
            self.end_headers()
            return
        data = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


# ---------- 土台づくり ----------

def write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        if isinstance(obj, str):
            f.write(obj)
        else:
            json.dump(obj, f, ensure_ascii=False, indent=2)


def make_env(port):
    """一時フォルダに全部品を用意し、設定ファイルのパスを返す。"""
    d = tempfile.mkdtemp(prefix="secblock-test-")
    today = date.today()
    write(os.path.join(d, "watchlist.json"), {"items": [
        {"name": "期限切れの項目", "due": (today - timedelta(days=1)).isoformat(),
         "kind": "トークン期限", "note": ""},
        {"name": "余裕のある項目", "due": (today + timedelta(days=60)).isoformat(),
         "kind": "契約更新", "note": ""}], "pages": []})
    write(os.path.join(d, "keys.json"), {"version": 1, "entries": [
        {"name": "鍵台帳だけの期限切れ", "kind": "APIトークン",
         "expires": (today - timedelta(days=2)).isoformat(),
         "status": "利用中", "watchlist_ref": ""},
        {"name": "重複するはずの項目", "kind": "トークン",
         "expires": (today + timedelta(days=90)).isoformat(),
         "status": "利用中", "watchlist_ref": "余裕のある項目"}]})
    write(os.path.join(d, "vkeys.json"), {"keys": {
        "VK-9001": {"id": "VK-9001", "hint": "aisvk_99", "holder": "テスト持ち主",
                    "hash": "x" * 64, "providers": ["fake"], "models": [],
                    "created_at": "2026-01-01 00:00:00",
                    "expires_at": "2020-01-01 00:00:00",
                    "max_calls": 100, "calls": 0, "status": "active",
                    "revoked_at": None},
        "VK-9002": {"id": "VK-9002", "hint": "aisvk_98", "holder": "テスト持ち主",
                    "hash": "y" * 64, "providers": ["fake"], "models": [],
                    "created_at": "2026-01-01 00:00:00",
                    "expires_at": "2999-01-01 00:00:00",
                    "max_calls": 100, "calls": 0, "status": "active",
                    "revoked_at": None}}})
    write(os.path.join(d, "usage.jsonl"), "")
    write(os.path.join(d, "holders.json"), {"holders": []})
    write(os.path.join(d, "manage_log.jsonl"), "")
    write(os.path.join(d, "cash.json"),
          {"accounting": "現金", "entries": [{"amount": 100}]})
    cfg = {
        "watchlist": os.path.join(d, "watchlist.json"),
        "key_ledger": os.path.join(d, "keys.json"),
        "fleet_ops": {"script": FLEET_OPS,
                      "ledger": os.path.join(d, "vkeys.json"),
                      "usage": os.path.join(d, "usage.jsonl"),
                      "holders": os.path.join(d, "holders.json"),
                      "log": os.path.join(d, "manage_log.jsonl"),
                      "skip_fleet": True},
        "pages": [{"name": "テストページ",
                   "url": f"http://127.0.0.1:{port}/page",
                   "marker": "テストページ",
                   "window_marker": "お問い合わせ"}],
        "money_files": [{"path": os.path.join(d, "cash.json"),
                         "kind": "cash", "label": "現金台帳テスト"}],
        "auto_block": {"expired_key_revoke": True},
    }
    cfg_path = os.path.join(d, "config.json")
    write(cfg_path, cfg)
    return d, cfg_path


def run_tool(cfg_path, *argv):
    p = subprocess.run([sys.executable, TOOL, "--config", cfg_path] + list(argv),
                       capture_output=True, text=True, timeout=300)
    out = None
    try:
        out = json.loads(p.stdout)
    except Exception:
        pass
    return p.returncode, out


def items_of(out):
    return out["result"]["items"] if out else []


def find(items, typ):
    return [i for i in items if i["type"] == typ]


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        d, cfg = make_env(port)
        cash_path = os.path.join(d, "cash.json")
        vkeys_path = os.path.join(d, "vkeys.json")

        # 1回目：基準値の記録＋期限切れ検出＋仮キーの自動ブロック
        rc, out = run_tool(cfg, "check", "--json")
        items = items_of(out)
        record("期限切れ（見張り表）が異常になる",
               len(find(items, "deadline")) >= 1 and
               any(i["status"] == "異常" for i in find(items, "deadline")))
        record("鍵台帳だけの期限切れも検出する",
               any("鍵台帳だけの期限切れ" in i["detail"]
                   for i in find(items, "deadline")))
        record("重複する項目は二重に数えない",
               not any("重複するはずの項目" in i["detail"]
                       for i in find(items, "deadline")))
        record("公開ページは初回に基準値を保存する",
               len(find(items, "page_baseline")) == 1)
        record("仮キーの期限切れ有効を検出する",
               len(find(items, "key_expired_but_active")) == 1)
        ledger = json.load(open(vkeys_path, encoding="utf-8"))
        record("期限切れの仮キーが自動で無効化（ブロック）される",
               ledger["keys"]["VK-9001"]["status"] == "revoked")
        record("正常な仮キーは無効化されない",
               ledger["keys"]["VK-9002"]["status"] == "active")
        record("異常があれば終了コード1", rc == 1)
        blocks = json.load(open(os.path.join(d, "blocks.json"), encoding="utf-8"))
        record("ブロックが記録される",
               any(b.get("key_id") == "VK-9001" for b in blocks.get("vkeys", [])))
        alerts_path = os.path.join(d, "alerts.jsonl")
        record("知らせが alerts.jsonl に残る",
               os.path.exists(alerts_path) and
               len(open(alerts_path, encoding="utf-8").readlines()) >= 3)

        # 2回目：ページ改ざんと会計ファイルの未承認変更
        PAGES["/page"] = "書き換えられたページ お問い合わせ窓口はこちら"
        write(cash_path, {"accounting": "現金",
                          "entries": [{"amount": 999}]})
        rc, out = run_tool(cfg, "check", "--json")
        items = items_of(out)
        record("公開ページの改ざん（ハッシュ不一致）を検出する",
               len(find(items, "page_changed")) == 1)
        record("会計ファイルの未承認変更を注意として検出する",
               len(find(items, "money_changed_unacked")) == 1)

        # ack で承認 → 次は正常に戻る（ページは ack --page）
        run_tool(cfg, "ack")
        run_tool(cfg, "ack", "--page", "テストページ")
        rc, out = run_tool(cfg, "check", "--json")
        items = items_of(out)
        record("ack の後は会計ファイルが照合OKに戻る",
               len(find(items, "money_hash_ok")) == 1)
        record("ack --page の後はページが照合OKに戻る",
               len(find(items, "page_hash_ok")) == 1)

        # 窓口：個人の連絡先の露出と窓口表示の欠落
        PAGES["/page"] = "連絡先は taro-yamada@personal.ne.jp まで"
        run_tool(cfg, "ack", "--page", "テストページ")  # ハッシュは承認し、窓口だけを見る
        rc, out = run_tool(cfg, "check", "--json")
        items = items_of(out)
        record("個人のメールアドレスの露出を異常として検出する",
               len(find(items, "personal_contact_exposed")) == 1)
        record("メールアドレスの値は記録に残さない（伏せる）",
               "taro-yamada@personal.ne.jp" not in json.dumps(out, ensure_ascii=False))
        record("窓口表示が無いと注意になる",
               len(find(items, "window_marker_missing")) == 1)
        PAGES["/page"] = "テストページ お問い合わせ窓口はこちら"
        run_tool(cfg, "ack", "--page", "テストページ")

        # 手動ブロック：ページ
        run_tool(cfg, "block", "page", "--name", "テストページ",
                 "--reason", "テスト")
        rc, out = run_tool(cfg, "check", "--json")
        record("ページの手動ブロックが点検に出る",
               len(find(items_of(out), "page_blocked")) == 1)
        run_tool(cfg, "unblock", "page", "--name", "テストページ")
        rc, out = run_tool(cfg, "check", "--json")
        record("ページのブロック解除が効く",
               len(find(items_of(out), "page_blocked")) == 0)

        # 手動ブロック：仮キー
        rc, out = run_tool(cfg, "block", "vkey", "--id", "VK-9002",
                           "--reason", "テスト")
        ledger = json.load(open(vkeys_path, encoding="utf-8"))
        record("仮キーの手動ブロック（無効化）が効く",
               rc == 0 and ledger["keys"]["VK-9002"]["status"] == "revoked")

        # 凍結ブロック
        run_tool(cfg, "block", "freeze", "--file", cash_path,
                 "--reason", "テスト")
        record("凍結マーカーが作られる",
               os.path.exists(cash_path + ".FROZEN"))
        write(cash_path, {"accounting": "現金",
                          "entries": [{"amount": 555}]})
        rc, out = run_tool(cfg, "check", "--json")
        items = items_of(out)
        record("凍結中の変更は異常になる",
               len(find(items, "money_changed_while_frozen")) == 1)
        run_tool(cfg, "unblock", "freeze", "--file", cash_path)
        record("凍結の解除でマーカーが消える",
               not os.path.exists(cash_path + ".FROZEN"))

        # 分離の構造点検：同じファイルを両区分に登録
        d2, cfg2 = make_env(port)
        cfg_obj = json.load(open(cfg2, encoding="utf-8"))
        cfg_obj["money_files"].append(
            {"path": cfg_obj["money_files"][0]["path"], "kind": "point",
             "label": "混在テスト"})
        write(cfg2, cfg_obj)
        rc, out = run_tool(cfg2, "check", "--json")
        record("現金／ポイント両方への登録を異常として検出する",
               len(find(items_of(out), "account_mixed_registration")) == 1)

        # 分離の構造点検：会計区分の表示の不一致
        d3, cfg3 = make_env(port)
        write(os.path.join(d3, "cash.json"),
              {"accounting": "ポイント", "entries": []})
        rc, out = run_tool(cfg3, "check", "--json")
        record("会計区分の表示の不一致を異常として検出する",
               len(find(items_of(out), "account_label_mismatch")) == 1)

        # status が返る
        rc, out = run_tool(cfg, "status", "--json")
        record("status が最終点検と知らせ件数を返す",
               rc == 0 and out and out["result"]["alerts_total"] >= 3)
    finally:
        server.shutdown()

    n_ok = sum(1 for _, ok, _ in RESULTS if ok)
    print(f"--- テスト結果：{n_ok}/{len(RESULTS)} 合格 ---")
    return 0 if n_ok == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
