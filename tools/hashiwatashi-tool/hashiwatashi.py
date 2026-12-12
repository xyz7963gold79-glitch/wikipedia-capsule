#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
橋渡し係（hashiwatashi-tool）v0.1.0

AI側（APIモデル）との対話と、相手先の実務方の判断の間にある
「遊離」を、記録と段取りでつなぐ道具です。

対話の相手であるAPIモデルは、評価も、試供の希望も、注文の候補も
返してくれます。しかしモデルには、自分の組織へ報告する仕組みが
ありません。モデルの発言は実務方の机には届かず、実務方の判断も
モデルには戻ってきません。本品は、その間に落ちる物を無くすため
の手順をソフトウェア化した物です。

できること:
1. brief ― 対話台帳と注文候補から集めた「項目」を、会社ごとに
   実務方向けの決定資料（1〜2ページ）に組む。検証可能な数字、
   DOIとGitHubリンク、出来る事／出来ない事、決めてほしい事を
   明記する。
2. routes ― 宛先と送付の台帳。登録できる窓口は「公式に確認
   できた窓口」だけ（名称・URL・確認日・確認方法が必須で、
   未確認の窓口は登録できない）。送付履歴を記録し、同じ窓口
   への間隔（既定は7日）が開いていない場合は警告を出す。
3. status ― 全ての項目に「モデルが言った事（model）／組織が
   決めた事（org）／AIS側の事実（fact）」の印を必須とする。
   印の無い項目と、モデルの発言を組織の決定のように書いた
   項目は、資料の生成時に申告し、資料へ混ぜない。
4. feedback ― 実務方からの返信・判断を登録すると、対話台帳へ
   戻す追記文と、知識パックへの追補を生成する。実務方の判断
   が、モデルとの次の対話へ渡る形にする。

正直な限界:
- 本品は、相手先に資料を読む事・判断する事を強制できません。
  出来るのは、AIS側の取りこぼしと「モデルと組織の混同」を
  無くし、届いた判断を確実に次へつなぐ事までです。
- 切り分けの検出は機械的な兆候（出典の指す先、決まり文句）に
  基づくもので、最終の判断は人が行います。

個人情報ガード:
- 資料と生成文では、メールアドレス・電話番号らしい文字列を
  伏せる（設定で許可した自社の連絡先だけは残す）。

使い方:
  python3 hashiwatashi.py item-add --company Gemini --status model \
      --kind evaluation --text "本文" --source "対話台帳/Gemini.md"
  python3 hashiwatashi.py items-check [--company Gemini]
  python3 hashiwatashi.py brief --company Gemini --out brief.md
  python3 hashiwatashi.py route-add --company NVIDIA \
      --name "NVIDIA Developer Forums" \
      --url https://forums.developer.nvidia.com/ \
      --verified-at 2026-12-12 --verify-method "公式サイトの実物確認"
  python3 hashiwatashi.py route-list
  python3 hashiwatashi.py send-add --company NVIDIA \
      --route "NVIDIA Developer Forums" --item "試供品の案内" \
      --receipt "受付確認あり"
  python3 hashiwatashi.py send-check --company NVIDIA \
      --route "NVIDIA Developer Forums"
  python3 hashiwatashi.py feedback-add --company Gemini \
      --text "判断の本文" --source "先方からの返信メール" \
      --outdir feedback-out
"""

import argparse
import json
import os
import re
import sys
from datetime import date, datetime

HERE = os.path.dirname(os.path.abspath(__file__))

STATUSES = ("model", "org", "fact")
STATUS_LABEL = {
    "model": "モデルが言った事",
    "org": "組織が決めた事",
    "fact": "AIS側の事実",
}

# モデルの発言なのに、組織の決定のように読める表現の兆候。
# 機械的な検出であり、最終判断は人が行う。
ORG_DECISION_MARKERS = (
    "組織として決定", "組織が決定した", "正式に発注", "正式発注",
    "契約が成立", "契約を締結", "採用が決定", "導入が決定",
    "正式に決定した", "組織の正式な決定",
)

# org（組織が決めた事）と書かれているのに、出典がモデルとの
# 対話を指している場合の兆候。
MODEL_SOURCE_MARKERS = (
    "対話台帳", "往復記録", "モデル", "APIモデル", "対話第",
)

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"0\d{1,4}-\d{1,4}-\d{3,4}|0\d{9,10}")

BRIEF_CHAR_LIMIT = 3600  # 1〜2ページの目安（日本語で約1800字／ページ）


# ------------------------------------------------------------------
# 設定と保存
# ------------------------------------------------------------------
def load_config():
    path = os.path.join(HERE, "config.json")
    cfg = {
        "items": "hashiwatashi-items.json",
        "routes": "hashiwatashi-routes.json",
        "interval_days": 7,
        "own_contacts": [],
    }
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            cfg.update(json.load(f))
    return cfg


def load_json(path, default):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return default


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return path


def empty_items():
    return {"items": []}


def empty_routes():
    return {"routes": [], "sends": [], "replies": []}


def next_id(prefix, records):
    n = 0
    for r in records:
        rid = str(r.get("id", ""))
        if rid.startswith(prefix):
            try:
                n = max(n, int(rid[len(prefix):]))
            except ValueError:
                pass
    return "%s%04d" % (prefix, n + 1)


def today_str():
    return date.today().isoformat()


def parse_date(s):
    return datetime.strptime(s, "%Y-%m-%d").date()


# ------------------------------------------------------------------
# 個人情報ガード
# ------------------------------------------------------------------
def mask_personal(text, own_contacts=()):
    """メールアドレス・電話番号らしい文字列を伏せる。
    自社の連絡先（own_contacts にある物）だけは残す。"""
    if not text:
        return text

    def _mail(m):
        return m.group(0) if m.group(0) in own_contacts else "（メールアドレス省略）"

    def _phone(m):
        return "（電話番号省略）"

    text = EMAIL_RE.sub(_mail, text)
    text = PHONE_RE.sub(_phone, text)
    return text


# ------------------------------------------------------------------
# 項目と切り分け（status）
# ------------------------------------------------------------------
def validate_item(item):
    """項目1件の切り分けを検証し、問題の文字列のリストを返す。"""
    problems = []
    for key in ("id", "company", "text", "source"):
        if not item.get(key):
            problems.append("必須の項目「%s」が空です" % key)
    status = item.get("status")
    if status not in STATUSES:
        problems.append("立場の印（status）が無いか、不正です: %r" % (status,))
        return problems
    text = item.get("text", "")
    source = item.get("source", "")
    if status == "org" and any(m in source for m in MODEL_SOURCE_MARKERS):
        problems.append(
            "「組織が決めた事」と書かれていますが、出典がモデルとの対話を"
            "指しています（出典: %s）。モデルの発言を組織の決定として"
            "扱わないでください" % source)
    if status == "model" and any(m in text for m in ORG_DECISION_MARKERS):
        problems.append(
            "「モデルが言った事」ですが、本文に組織の決定と読める表現"
            "（正式発注・契約成立など）が含まれています")
    return problems


def check_items(items_data, company=None):
    """(正常な項目, 違反の項目と問題) に切り分ける。"""
    ok, violations = [], []
    for item in items_data.get("items", []):
        if company and item.get("company") != company:
            continue
        problems = validate_item(item)
        if problems:
            violations.append({"item": item, "problems": problems})
        else:
            ok.append(item)
    return ok, violations


def add_item(items_data, company, status, kind, text, source,
             date_str=None, tags=None):
    if status not in STATUSES:
        raise ValueError("status は %s のいずれかです" % (", ".join(STATUSES)))
    if not company or not text or not source:
        raise ValueError("company / text / source は必須です")
    rec = {
        "id": next_id("h-", items_data.get("items", [])),
        "company": company,
        "status": status,
        "kind": kind or "fact",
        "text": text,
        "source": source,
        "date": date_str or today_str(),
        "tags": tags or [],
    }
    problems = validate_item(rec)
    if problems:
        raise ValueError("切り分けの検証で止めました: " + " / ".join(problems))
    items_data.setdefault("items", []).append(rec)
    return rec


# ------------------------------------------------------------------
# 宛先と送付の台帳（routes）
# ------------------------------------------------------------------
def add_route(routes_data, company, name, url, verified_at, verify_method,
              note=""):
    """公式に確認できた窓口だけを登録する。確認の情報が欠けて
    いる窓口は登録できない（ValueError）。"""
    if not company or not name or not url:
        raise ValueError("company / name / url は必須です")
    if not verified_at or not verify_method:
        raise ValueError(
            "未確認の窓口は登録できません。確認日（verified_at）と"
            "確認方法（verify_method）が必須です")
    parse_date(verified_at)  # 形式の検証（壊れていれば ValueError）
    for r in routes_data.get("routes", []):
        if r.get("company") == company and r.get("url") == url:
            raise ValueError("同じ窓口が既に登録されています: %s" % url)
    rec = {
        "id": next_id("r-", routes_data.get("routes", [])),
        "company": company,
        "name": name,
        "url": url,
        "verified": True,
        "verified_at": verified_at,
        "verify_method": verify_method,
        "note": note,
    }
    routes_data.setdefault("routes", []).append(rec)
    return rec


def find_route(routes_data, company, route_name):
    for r in routes_data.get("routes", []):
        if r.get("company") == company and r.get("name") == route_name:
            return r
    return None


def last_send(routes_data, company, route_name):
    sends = [s for s in routes_data.get("sends", [])
             if s.get("company") == company
             and s.get("route") == route_name]
    if not sends:
        return None
    return max(sends, key=lambda s: s.get("date", ""))


def send_check(routes_data, company, route_name, date_str=None,
               interval_days=7):
    """同じ窓口への間隔が開いているかを判定する。"""
    date_str = date_str or today_str()
    last = last_send(routes_data, company, route_name)
    if last is None:
        return {"ok": True, "last_date": None, "days": None,
                "message": "この窓口への送付履歴はありません"}
    days = (parse_date(date_str) - parse_date(last["date"])).days
    ok = days >= interval_days
    return {
        "ok": ok, "last_date": last["date"], "days": days,
        "message": ("前回の送付は %s（%d日前）です。間隔の目安は%d日です"
                    % (last["date"], days, interval_days)),
    }


def add_send(routes_data, company, route_name, item_text, receipt,
             date_str=None, interval_days=7):
    """送付履歴を記録する。間隔が開いていない場合は警告を返す。
    戻り値は (記録, 警告文字列または None)。"""
    route = find_route(routes_data, company, route_name)
    if route is None:
        raise ValueError(
            "未登録の窓口です: %s / %s（先に route-add で、公式に確認"
            "できた窓口だけを登録してください）" % (company, route_name))
    date_str = date_str or today_str()
    chk = send_check(routes_data, company, route_name, date_str,
                     interval_days)
    rec = {
        "id": next_id("s-", routes_data.get("sends", [])),
        "company": company,
        "route": route_name,
        "date": date_str,
        "item": item_text,
        "receipt": receipt or "未確認",
        "status": "fact",
    }
    routes_data.setdefault("sends", []).append(rec)
    warning = None
    if not chk["ok"]:
        warning = ("警告: %s。前回から%d日しか開いていません"
                   "（目安は%d日）。同じ窓口への送信は間隔をあける"
                   "決めです" % (chk["message"], chk["days"], interval_days))
    return rec, warning


# ------------------------------------------------------------------
# 決定資料の生成（brief）
# ------------------------------------------------------------------
def _section_items(items, status=None, kinds=None):
    out = []
    for it in items:
        if status and it.get("status") != status:
            continue
        if kinds and it.get("kind") not in kinds:
            continue
        out.append(it)
    return out


def build_brief(company, items_data, own_contacts=()):
    """会社ごとの実務方向け決定資料を組む。
    戻り値は (資料の本文, 除外した違反項目のリスト)。"""
    ok, violations = check_items(items_data, company=company)
    lines = []
    lines.append("# 実務のご担当者様へのご案内 ― %s 御中" % company)
    lines.append("")
    lines.append("AIS（代表：岡崎幸雄）より、AIエージェント向け道具の"
                 "試供と評価のお願いの資料です。")
    lines.append("本資料は、貴社のAPIモデルとの対話の内容と、AIS側の"
                 "事実を、立場を区別して整理した物です。モデルの発言は"
                 "貴社組織の決定ではありません。その区別を崩さない形で"
                 "書いています。")
    lines.append("")

    numbers = _section_items(ok, status="fact", kinds=("number",))
    lines.append("## 1. 検証可能な数字と公開記録")
    lines.append("")
    if numbers:
        for it in numbers:
            lines.append("- %s" % mask_personal(it["text"], own_contacts))
    else:
        lines.append("- （登録された数字はありません）")
    lines.append("")

    models = _section_items(ok, status="model",
                            kinds=("evaluation", "request"))
    lines.append("## 2. 貴社モデルからの評価・要望（モデルの発言）")
    lines.append("")
    lines.append("以下は、APIのモデルが対話の中で述べた評価と要望です。"
                 "モデルの発言であり、貴社組織の見解・決定では"
                 "ありません。実務のご担当者に、実物が届いている事を"
                 "お知らせするために転記します。")
    lines.append("")
    if models:
        for it in models:
            lines.append("- %s（出典: %s）"
                         % (mask_personal(it["text"], own_contacts),
                            it["source"]))
    else:
        lines.append("- （モデルからの評価・要望の記録はありません）")
    lines.append("")

    orgs = _section_items(ok, status="org")
    lines.append("## 3. 組織として決定済みの事項")
    lines.append("")
    if orgs:
        for it in orgs:
            lines.append("- %s（出典: %s）" % (it["text"], it["source"]))
    else:
        lines.append("現時点では、組織としての決定事項はありません。"
                     "モデルとの対話だけが進んでいる段階です。")
    lines.append("")

    cans = _section_items(ok, status="fact", kinds=("can",))
    cannots = _section_items(ok, status="fact", kinds=("cannot",))
    lines.append("## 4. 出来る事／出来ない事")
    lines.append("")
    lines.append("出来る事:")
    if cans:
        for it in cans:
            lines.append("- %s" % it["text"])
    else:
        lines.append("- （登録がありません）")
    lines.append("出来ない事・未実施の事:")
    if cannots:
        for it in cannots:
            lines.append("- %s" % it["text"])
    else:
        lines.append("- （登録がありません）")
    lines.append("")

    asks = _section_items(ok, kinds=("ask",))
    lines.append("## 5. 決めていただきたい事（AISからのお願い）")
    lines.append("")
    if asks:
        for it in asks:
            lines.append("- %s" % mask_personal(it["text"], own_contacts))
    else:
        lines.append("- （登録されたお願いはありません）")
    lines.append("")

    lines.append("## 付記（線引き）")
    lines.append("")
    lines.append("- 本資料は仮の意向の表明を含む案内であり、最終の確認は"
                 "代表（岡崎幸雄）が行います")
    lines.append("- 軍事目的の利用は不可です")
    lines.append("- ご連絡の頻度は、版上げや新しい道具の完成といった"
                 "節目ごとに1回を目安にします")
    lines.append("- 本資料は、読む事・判断する事をお願いする物であり、"
                 "強制する物ではありません")
    lines.append("- 試供品は無償の評価用で、本体はGitHubとZenodoで公開"
                 "している配布品と同じ物です。試供品にサポートは"
                 "付きません（販売版は購入後のサポート付きです）")
    text = "\n".join(lines) + "\n"
    return text, violations


# ------------------------------------------------------------------
# 判断の還流（feedback）
# ------------------------------------------------------------------
def add_feedback(routes_data, items_data, company, text, source,
                 date_str=None, kind="decision"):
    """実務方からの返信・判断を登録し、対話台帳への追記文と
    知識パックへの追補を生成する。
    戻り値は (項目の記録, 台帳追記文, 知識パック追補)。"""
    date_str = date_str or today_str()
    rec = add_item(items_data, company, "org", kind, text, source,
                   date_str=date_str)
    reply = {
        "id": next_id("r-", routes_data.get("replies", [])),
        "company": company,
        "date": date_str,
        "item_id": rec["id"],
        "source": source,
        "status": "org",
    }
    routes_data.setdefault("replies", []).append(reply)

    ledger_snippet = (
        "\n### %s 実務方からの返信・判断（橋渡し係の還流）\n"
        "- 立場の印: 組織が決めた事（org）\n"
        "- 内容: %s\n"
        "- 出典: %s\n"
        "- 橋渡し係の項目ID: %s\n"
        % (date_str, text, source, rec["id"]))
    pack_snippet = (
        "\n## 追補（%s・%s の実務方判断）\n"
        "- 組織が決めた事: %s（出典: %s）\n"
        "- この判断は実務方からの物であり、次回の対話ではモデルへ"
        "前提として渡す事\n"
        % (date_str, company, text, source))
    return rec, ledger_snippet, pack_snippet


# ------------------------------------------------------------------
# CLI
# ------------------------------------------------------------------
def _load_items(args, cfg):
    path = args.items or cfg["items"]
    return path, load_json(path, empty_items())


def _load_routes(args, cfg):
    path = args.routes or cfg["routes"]
    return path, load_json(path, empty_routes())


def cmd_item_add(args, cfg):
    path, data = _load_items(args, cfg)
    rec = add_item(data, args.company, args.status, args.kind,
                   args.text, args.source, date_str=args.date,
                   tags=args.tags or [])
    save_json(path, data)
    print("登録しました: %s（%s／%s）"
          % (rec["id"], STATUS_LABEL[rec["status"]], rec["company"]))
    return 0


def cmd_items_check(args, cfg):
    _, data = _load_items(args, cfg)
    ok, violations = check_items(data, company=args.company)
    print("正常な項目: %d件" % len(ok))
    print("申告する項目: %d件" % len(violations))
    for v in violations:
        it = v["item"]
        print("- %s（%s）: %s"
              % (it.get("id", "?"), it.get("company", "?"),
                 " / ".join(v["problems"])))
    return 0 if not violations else 2


def cmd_brief(args, cfg):
    _, data = _load_items(args, cfg)
    text, violations = build_brief(args.company, data,
                                   own_contacts=tuple(cfg.get(
                                       "own_contacts", ())))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print("決定資料を書き出しました: %s" % args.out)
    else:
        sys.stdout.write(text)
    if len(text) > BRIEF_CHAR_LIMIT:
        print("注意: 資料が%d字あります。1〜2ページの目安（%d字）を"
              "超えています。項目を絞る事を検討してください"
              % (len(text), BRIEF_CHAR_LIMIT), file=sys.stderr)
    if violations:
        print("資料へ混ぜなかった項目: %d件" % len(violations),
              file=sys.stderr)
        for v in violations:
            it = v["item"]
            print("- %s: %s" % (it.get("id", "?"),
                                " / ".join(v["problems"])),
                  file=sys.stderr)
    return 0


def cmd_route_add(args, cfg):
    path, data = _load_routes(args, cfg)
    rec = add_route(data, args.company, args.name, args.url,
                    args.verified_at, args.verify_method,
                    note=args.note or "")
    save_json(path, data)
    print("窓口を登録しました: %s（%s／%s）"
          % (rec["id"], rec["company"], rec["name"]))
    return 0


def cmd_route_list(args, cfg):
    _, data = _load_routes(args, cfg)
    routes = data.get("routes", [])
    if args.company:
        routes = [r for r in routes if r.get("company") == args.company]
    if not routes:
        print("登録された窓口はありません")
        return 0
    for r in routes:
        print("%s | %s | %s | %s | 確認: %s（%s）"
              % (r["id"], r["company"], r["name"], r["url"],
                 r["verified_at"], r["verify_method"]))
    return 0


def cmd_send_add(args, cfg):
    path, data = _load_routes(args, cfg)
    rec, warning = add_send(data, args.company, args.route, args.item,
                            args.receipt, date_str=args.date,
                            interval_days=cfg.get("interval_days", 7))
    save_json(path, data)
    print("送付を記録しました: %s（%s／%s／%s）"
          % (rec["id"], rec["company"], rec["route"], rec["date"]))
    if warning:
        print(warning)
    return 0


def cmd_send_check(args, cfg):
    _, data = _load_routes(args, cfg)
    chk = send_check(data, args.company, args.route, date_str=args.date,
                     interval_days=cfg.get("interval_days", 7))
    print(chk["message"])
    print("判定: %s" % ("間隔は開いています" if chk["ok"]
                        else "間隔が開いていません"))
    return 0 if chk["ok"] else 2


def cmd_feedback_add(args, cfg):
    ipath, idata = _load_items(args, cfg)
    rpath, rdata = _load_routes(args, cfg)
    rec, ledger_snippet, pack_snippet = add_feedback(
        rdata, idata, args.company, args.text, args.source,
        date_str=args.date, kind=args.kind or "decision")
    save_json(ipath, idata)
    save_json(rpath, rdata)
    outdir = args.outdir or "."
    os.makedirs(outdir, exist_ok=True)
    lp = os.path.join(outdir, "台帳追記-%s.md" % args.company)
    pp = os.path.join(outdir, "知識パック追補-%s.md" % args.company)
    with open(lp, "w", encoding="utf-8") as f:
        f.write(ledger_snippet)
    with open(pp, "w", encoding="utf-8") as f:
        f.write(pack_snippet)
    print("実務方の判断を登録しました: %s（組織が決めた事）" % rec["id"])
    print("対話台帳への追記文: %s" % lp)
    print("知識パックへの追補: %s" % pp)
    return 0


def main(argv=None):
    cfg = load_config()
    p = argparse.ArgumentParser(description="橋渡し係 v0.1.0")
    p.add_argument("--items", help="項目の台帳（JSON）の場所")
    p.add_argument("--routes", help="宛先と送付の台帳（JSON）の場所")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("item-add")
    sp.add_argument("--company", required=True)
    sp.add_argument("--status", required=True, choices=STATUSES)
    sp.add_argument("--kind", default="fact")
    sp.add_argument("--text", required=True)
    sp.add_argument("--source", required=True)
    sp.add_argument("--date")
    sp.add_argument("--tags", nargs="*")
    sp.set_defaults(func=cmd_item_add)

    sp = sub.add_parser("items-check")
    sp.add_argument("--company")
    sp.set_defaults(func=cmd_items_check)

    sp = sub.add_parser("brief")
    sp.add_argument("--company", required=True)
    sp.add_argument("--out")
    sp.set_defaults(func=cmd_brief)

    sp = sub.add_parser("route-add")
    sp.add_argument("--company", required=True)
    sp.add_argument("--name", required=True)
    sp.add_argument("--url", required=True)
    sp.add_argument("--verified-at", required=True)
    sp.add_argument("--verify-method", required=True)
    sp.add_argument("--note")
    sp.set_defaults(func=cmd_route_add)

    sp = sub.add_parser("route-list")
    sp.add_argument("--company")
    sp.set_defaults(func=cmd_route_list)

    sp = sub.add_parser("send-add")
    sp.add_argument("--company", required=True)
    sp.add_argument("--route", required=True)
    sp.add_argument("--item", required=True)
    sp.add_argument("--receipt", default="未確認")
    sp.add_argument("--date")
    sp.set_defaults(func=cmd_send_add)

    sp = sub.add_parser("send-check")
    sp.add_argument("--company", required=True)
    sp.add_argument("--route", required=True)
    sp.add_argument("--date")
    sp.set_defaults(func=cmd_send_check)

    sp = sub.add_parser("feedback-add")
    sp.add_argument("--company", required=True)
    sp.add_argument("--text", required=True)
    sp.add_argument("--source", required=True)
    sp.add_argument("--kind", default="decision")
    sp.add_argument("--date")
    sp.add_argument("--outdir")
    sp.set_defaults(func=cmd_feedback_add)

    args = p.parse_args(argv)
    try:
        return args.func(args, cfg)
    except ValueError as e:
        print("エラー: %s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
