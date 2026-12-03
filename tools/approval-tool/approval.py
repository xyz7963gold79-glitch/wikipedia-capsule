#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""approval.py — 承認係（承認の前に集める係）

承認や判断が要る事項を一か所に集め、短く分かりやすく並べ、
決めた内容を記録し、実行側へ渡す所までを担う道具です。

【正直な線引き】
- この道具は「承認その物」を代行しません。プラットフォームの
  承認ボタンを押す機能は、ありません（安全の仕組みのため不可）。
- 決定（承認・却下・保留）を下すのは、代表だけです。この道具は
  決定の「記録」を残すだけで、決定その物はしません。
- 実行側への受け渡しは、この台帳の記録を見て行います。この道具
  自身が送信・公開・支払いなどを行う事はありません。
- 知らせる機能（通知）はありません。動かした時に表示するだけです。

【設計の鉄則：個人データは扱いません】
記録する項目は、次のものだけです。
  id       承認事項の番号（A-0001 のように自動で付ける）
  title    件名
  kind     種別（お金／契約／値段／送信／公開／その他）
  point    要点（3行以内）
  impact   決めなかった場合の影響
  due      期限（YYYY-MM-DD、任意）
  status   状態（承認待ち／保留／承認／却下）
  created  登録日時
  history  決定の記録（各記録に日時／結果／メモ）

委任（delegations）の項目：
  id       委任の番号（D-0001 のように自動で付ける）
  to       誰に委任するか
  what     何を委任するか
  target   範囲の対象
  amount   金額の上限（円、任意。無ければ上限なし）
  from     期間の開始日（YYYY-MM-DD）
  until    期間の終了日（YYYY-MM-DD）
  状態は期間から出す（有効／開始前／失効）

行為（acts）の項目：
  id       記録の番号（R-0001 のように自動で付ける）
  delegate 結びつける委任の番号
  what     行った事
  date     行為の日付（YYYY-MM-DD）

個人名・住所・メールアドレス・電話番号などの項目は作りません。
件名・要点・影響・メモに、メールアドレスや電話番号らしい
文字列が入っていたら、登録を止めます。

使い方：
  python3 approval.py add --title 件名 --kind 種別 --point 要点 --impact 影響 [--due 期限]
  python3 approval.py list
  python3 approval.py show A-0001
  python3 approval.py decide A-0001 --result 承認 [--memo 決定メモ]
  python3 approval.py morning
  python3 approval.py delegate-add --to 誰に --what 何を --target 対象 [--amount 金額の上限] --from 開始日 --until 終了日
  python3 approval.py delegate-list
  python3 approval.py delegate-show D-0001
  python3 approval.py act-add --delegate D-0001 --what 行った事 [--date 日付]
  python3 approval.py act-list [--delegate D-0001]

第2版で足した物：委任の台帳と、委任に基づく行為の記録。
委任は「責任の移転」ではなく、労力の分担です。委任を登録しても、
最終の決定者は代表のままです。委任の範囲（対象・金額の上限・期間）
と、委任に基づいて行った事を、後から確かめられる形で残します。
期間を過ぎた委任は「失効」と表示され、期間外の行為は記録できません。

台帳ファイルは、このスクリプトと同じ場所の approval.json です。
初回に自動で作ります。--data で別のファイルを指定できます（試験用）。
"""
import argparse
import json
import os
import re
import sys
from datetime import date, datetime

# アンドロイド対応：標準出力の文字コードが UTF-8 でない環境でも、
# 日本語の表示で落ちないようにする（UTF-8 の環境では何もしない）。
for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

KINDS = ["お金", "契約", "値段", "送信", "公開", "その他"]
RESULTS = ["承認", "却下", "保留"]
STATUS_PENDING = "承認待ち"
STATUS_HELD = "保留"
STATUS_DONE = {"承認": "承認", "却下": "却下"}

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"\d[\d\- ]{8,}\d")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

DATA_DEFAULT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "approval.json")


def fail(msg):
    print("止めました：%s" % msg, file=sys.stderr)
    sys.exit(1)


def check_text(label, text):
    """個人データらしい文字列が混ざっていたら止める。"""
    if text is None:
        return
    if EMAIL_RE.search(text):
        fail("%s にメールアドレスらしい文字列があります。個人データは記録しません。" % label)
    m = PHONE_RE.search(text or "")
    if m and sum(c.isdigit() for c in m.group(0)) >= 10:
        fail("%s に電話番号らしい文字列があります。個人データは記録しません。" % label)


def check_date(label, value):
    if value is None:
        return
    if not DATE_RE.match(value):
        fail("%s は YYYY-MM-DD の形で書いてください（例：2026-12-10）。" % label)
    try:
        date.fromisoformat(value)
    except ValueError:
        fail("%s の日付が正しくありません：%s" % (label, value))


def load(path):
    if not os.path.exists(path):
        return {"items": [], "next_no": 1,
                "delegations": [], "next_delegate_no": 1,
                "acts": [], "next_act_no": 1}
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    # 第1版の台帳（委任・行為の欄が無い物）でも、そのまま読めるようにする
    data.setdefault("items", [])
    data.setdefault("next_no", 1)
    data.setdefault("delegations", [])
    data.setdefault("next_delegate_no", 1)
    data.setdefault("acts", [])
    data.setdefault("next_act_no", 1)
    return data


def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def find_item(data, item_id):
    for it in data["items"]:
        if it["id"] == item_id:
            return it
    return None


def sort_key(it):
    # 期限のある物を先に（近い順）、期限なしは後ろ。同条件なら登録順。
    return (0, it["due"]) if it.get("due") else (1, "9999-99-99")


def cmd_add(args):
    check_text("件名", args.title)
    check_text("要点", args.point)
    check_text("影響", args.impact)
    check_text("メモ", args.memo)
    if args.kind not in KINDS:
        fail("種別は %s のどれかです。" % "／".join(KINDS))
    lines = [ln for ln in (args.point or "").split("\n")]
    if len(lines) > 3:
        fail("要点は3行以内で書いてください（今は%d行です）。" % len(lines))
    if not (args.title or "").strip():
        fail("件名が空です。")
    if not (args.point or "").strip():
        fail("要点が空です。")
    if not (args.impact or "").strip():
        fail("決めなかった場合の影響が空です。")
    check_date("期限", args.due)

    data = load(args.data)
    item_id = "A-%04d" % data["next_no"]
    data["next_no"] += 1
    item = {
        "id": item_id,
        "title": args.title.strip(),
        "kind": args.kind,
        "point": args.point.strip(),
        "impact": args.impact.strip(),
        "due": args.due,
        "status": STATUS_PENDING,
        "created": now_str(),
        "history": [],
    }
    if args.memo:
        item["memo"] = args.memo.strip()
    data["items"].append(item)
    save(args.data, data)
    print("登録しました：%s" % item_id)
    print_item(item)


def print_item(it):
    print("  %s [%s] %s" % (it["id"], it["kind"], it["title"]))
    for ln in it["point"].split("\n"):
        print("    要点：%s" % ln)
    print("    影響：%s" % it["impact"])
    print("    期限：%s" % (it["due"] if it.get("due") else "なし"))
    print("    状態：%s" % it["status"])


def cmd_list(args):
    data = load(args.data)
    waiting = [it for it in data["items"] if it["status"] in (STATUS_PENDING, STATUS_HELD)]
    waiting.sort(key=sort_key)
    print("承認待ち：%d件" % len(waiting))
    counts = {}
    for it in waiting:
        counts[it["kind"]] = counts.get(it["kind"], 0) + 1
    if counts:
        parts = ["%s %d件" % (k, counts[k]) for k in KINDS if k in counts]
        print("種別：%s" % "／".join(parts))
    today = date.today().isoformat()
    for it in waiting:
        mark = ""
        if it.get("due") and it["due"] < today:
            mark = "（期限過ぎ）"
        elif it.get("due") and it["due"] == today:
            mark = "（今日が期限）"
        held = "［保留中］" if it["status"] == STATUS_HELD else ""
        print("- %s [%s] %s 期限：%s%s%s" % (
            it["id"], it["kind"], it["title"],
            it["due"] if it.get("due") else "なし", mark, held))


def cmd_show(args):
    data = load(args.data)
    it = find_item(data, args.id)
    if it is None:
        fail("その番号の事項はありません：%s" % args.id)
    print_item(it)
    print("    登録：%s" % it["created"])
    if it.get("memo"):
        print("    メモ：%s" % it["memo"])
    if it["history"]:
        print("    決定の記録：")
        for h in it["history"]:
            print("      %s %s%s" % (h["at"], h["result"], ("（%s）" % h["memo"]) if h.get("memo") else ""))


def cmd_decide(args):
    check_text("決定メモ", args.memo)
    if args.result not in RESULTS:
        fail("決定は %s のどれかです。" % "／".join(RESULTS))
    data = load(args.data)
    it = find_item(data, args.id)
    if it is None:
        fail("その番号の事項はありません：%s" % args.id)
    if it["status"] in ("承認", "却下"):
        fail("この事項は既に「%s」で決まっています：%s" % (it["status"], args.id))
    rec = {"at": now_str(), "result": args.result}
    if args.memo:
        rec["memo"] = args.memo.strip()
    it["history"].append(rec)
    if args.result == "保留":
        it["status"] = STATUS_HELD
    else:
        it["status"] = STATUS_DONE[args.result]
    save(args.data, data)
    print("記録しました：%s → %s" % (args.id, args.result))
    print("  実行側へは、この記録を見て渡してください。この道具は実行しません。")


# ===== 委任の台帳（第2版で追加） =====
# 委任は「責任の移転」ではなく、労力の分担です。委任を登録しても、
# 最終の決定者は代表のままです。この台帳は、委任の範囲（対象・金額の
# 上限・期間）と、委任に基づいて行った事を、後から一覧で確かめられる
# 形で残すための物です。

def delegate_status(d, today=None):
    """委任の状態（有効／開始前／失効）を、期間と今日の日付から出す。"""
    today = today or date.today().isoformat()
    if today < d["from"]:
        return "開始前"
    if today > d["until"]:
        return "失効"
    return "有効"


def find_delegate(data, delegate_id):
    for d in data["delegations"]:
        if d["id"] == delegate_id:
            return d
    return None


def amount_text(d):
    if d.get("amount") is not None:
        return "上限 %s円" % format(d["amount"], ",")
    return "金額の上限なし"


def print_delegate(d, today=None):
    print("  %s → %s：%s" % (d["id"], d["to"], d["what"]))
    print("    対象：%s" % d["target"])
    print("    金額：%s" % amount_text(d))
    print("    期間：%s 〜 %s" % (d["from"], d["until"]))
    print("    状態：%s" % delegate_status(d, today))


def cmd_delegate_add(args):
    check_text("委任先", args.to)
    check_text("委任の内容", args.what)
    check_text("対象", args.target)
    check_text("メモ", args.memo)
    if not (args.to or "").strip():
        fail("委任先（誰に）が空です。")
    if not (args.what or "").strip():
        fail("委任の内容（何を）が空です。")
    if not (args.target or "").strip():
        fail("範囲の対象が空です。")
    check_date("期間の開始日", args.start)
    check_date("期間の終了日", args.until)
    if args.start > args.until:
        fail("期間の開始日が終了日より後になっています。")
    if args.amount is not None and args.amount < 0:
        fail("金額の上限は0以上で書いてください。")

    data = load(args.data)
    delegate_id = "D-%04d" % data["next_delegate_no"]
    data["next_delegate_no"] += 1
    d = {
        "id": delegate_id,
        "to": args.to.strip(),
        "what": args.what.strip(),
        "target": args.target.strip(),
        "amount": args.amount,
        "from": args.start,
        "until": args.until,
        "created": now_str(),
    }
    if args.memo:
        d["memo"] = args.memo.strip()
    data["delegations"].append(d)
    save(args.data, data)
    print("委任を登録しました：%s" % delegate_id)
    print_delegate(d)
    print("  委任は労力の分担であり、責任の移転ではありません。最終の決定者は代表です。")


def cmd_delegate_list(args):
    data = load(args.data)
    today = date.today().isoformat()
    order = {"有効": 0, "開始前": 1, "失効": 2}
    dels = sorted(data["delegations"],
                  key=lambda d: (order[delegate_status(d, today)], d["until"]))
    active = [d for d in dels if delegate_status(d, today) == "有効"]
    print("委任：全%d件（有効 %d件）" % (len(dels), len(active)))
    act_counts = {}
    for a in data["acts"]:
        act_counts[a["delegate"]] = act_counts.get(a["delegate"], 0) + 1
    for d in dels:
        st = delegate_status(d, today)
        print("- %s → %s：%s（対象：%s／%s／期間 %s〜%s）［%s］行為の記録 %d件" % (
            d["id"], d["to"], d["what"], d["target"], amount_text(d),
            d["from"], d["until"], st, act_counts.get(d["id"], 0)))


def cmd_delegate_show(args):
    data = load(args.data)
    d = find_delegate(data, args.id)
    if d is None:
        fail("その番号の委任はありません：%s" % args.id)
    print_delegate(d)
    print("    登録：%s" % d["created"])
    if d.get("memo"):
        print("    メモ：%s" % d["memo"])
    acts = [a for a in data["acts"] if a["delegate"] == d["id"]]
    acts.sort(key=lambda a: (a["date"], a["id"]))
    print("    委任に基づく行為の記録：%d件" % len(acts))
    for a in acts:
        print("      %s %s %s%s" % (
            a["id"], a["date"], a["what"],
            ("（%s）" % a["memo"]) if a.get("memo") else ""))


def cmd_act_add(args):
    check_text("行った事", args.what)
    check_text("メモ", args.memo)
    if not (args.what or "").strip():
        fail("行った事が空です。")
    act_date = args.date or date.today().isoformat()
    check_date("行為の日付", act_date)
    data = load(args.data)
    d = find_delegate(data, args.delegate)
    if d is None:
        fail("その番号の委任はありません：%s" % args.delegate)
    if not (d["from"] <= act_date <= d["until"]):
        fail("その日付は委任の期間（%s 〜 %s）の外です。期間外の行為は記録できません。"
             % (d["from"], d["until"]))
    act_id = "R-%04d" % data["next_act_no"]
    data["next_act_no"] += 1
    a = {
        "id": act_id,
        "delegate": d["id"],
        "what": args.what.strip(),
        "date": act_date,
        "created": now_str(),
    }
    if args.memo:
        a["memo"] = args.memo.strip()
    data["acts"].append(a)
    save(args.data, data)
    print("記録しました：%s（委任 %s に基づく行為）" % (act_id, d["id"]))
    print("  %s %s" % (act_date, a["what"]))


def cmd_act_list(args):
    data = load(args.data)
    acts = list(data["acts"])
    if args.delegate:
        if find_delegate(data, args.delegate) is None:
            fail("その番号の委任はありません：%s" % args.delegate)
        acts = [a for a in acts if a["delegate"] == args.delegate]
    acts.sort(key=lambda a: (a["date"], a["id"]))
    print("委任に基づく行為の記録：%d件" % len(acts))
    for a in acts:
        print("- %s [%s] %s %s" % (a["id"], a["delegate"], a["date"], a["what"]))


def cmd_morning(args):
    data = load(args.data)
    today = date.today().isoformat()
    waiting = [it for it in data["items"] if it["status"] in (STATUS_PENDING, STATUS_HELD)]
    waiting.sort(key=sort_key)
    print("今日の承認待ち（%s）" % today)
    if not waiting:
        print("承認待ちはありません。")
    else:
        urgent = [it for it in waiting if it.get("due") and it["due"] <= today]
        rest = [it for it in waiting if not (it.get("due") and it["due"] <= today)]
        for it in urgent + rest:
            due = it["due"] if it.get("due") else "期限なし"
            print("- %s [%s] %s（%s）" % (it["id"], it["kind"], it["title"], due))
        print("合計 %d件。決めるのは代表だけです。" % len(waiting))
    # 第2版：有効な委任も、朝のまとめに一緒に短く出す
    dels = data["delegations"]
    active = [d for d in dels if delegate_status(d, today) == "有効"]
    expired = [d for d in dels if delegate_status(d, today) == "失効"]
    active.sort(key=lambda d: d["until"])
    print("有効な委任：%d件" % len(active))
    for d in active:
        print("- %s → %s：%s（%sまで）" % (d["id"], d["to"], d["what"], d["until"]))
    if expired:
        print("失効した委任：%d件" % len(expired))


def main(argv=None):
    p = argparse.ArgumentParser(prog="approval.py", description="承認係（承認の前に集める係）")
    p.add_argument("--data", default=DATA_DEFAULT, help="台帳ファイルの場所（既定は本体と同じ場所）")
    sub = p.add_subparsers(dest="cmd")

    pa = sub.add_parser("add", help="承認待ちを登録する")
    pa.add_argument("--title", required=True, help="件名")
    pa.add_argument("--kind", required=True, help="種別（お金／契約／値段／送信／公開／その他）")
    pa.add_argument("--point", required=True, help="要点（3行以内）")
    pa.add_argument("--impact", required=True, help="決めなかった場合の影響")
    pa.add_argument("--due", default=None, help="期限（YYYY-MM-DD）")
    pa.add_argument("--memo", default=None, help="分類メモ")
    pa.set_defaults(func=cmd_add)

    pl = sub.add_parser("list", help="承認待ちを期限の近い順に並べる")
    pl.set_defaults(func=cmd_list)

    ps = sub.add_parser("show", help="1件の詳しい表示")
    ps.add_argument("id", help="番号（A-0001 など）")
    ps.set_defaults(func=cmd_show)

    pd = sub.add_parser("decide", help="決定を記録する（決定者は代表のみ）")
    pd.add_argument("id", help="番号（A-0001 など）")
    pd.add_argument("--result", required=True, help="承認／却下／保留")
    pd.add_argument("--memo", default=None, help="決定メモ")
    pd.set_defaults(func=cmd_decide)

    pm = sub.add_parser("morning", help="今日の承認待ちと有効な委任を短く出す")
    pm.set_defaults(func=cmd_morning)

    pda = sub.add_parser("delegate-add", help="委任を登録する")
    pda.add_argument("--to", required=True, help="誰に委任するか")
    pda.add_argument("--what", required=True, help="何を委任するか")
    pda.add_argument("--target", required=True, help="範囲の対象")
    pda.add_argument("--amount", type=int, default=None, help="金額の上限（円、任意）")
    pda.add_argument("--from", dest="start", required=True, help="期間の開始日（YYYY-MM-DD）")
    pda.add_argument("--until", required=True, help="期間の終了日（YYYY-MM-DD）")
    pda.add_argument("--memo", default=None, help="分類メモ")
    pda.set_defaults(func=cmd_delegate_add)

    pdl = sub.add_parser("delegate-list", help="委任の一覧（有効な委任の数つき）")
    pdl.set_defaults(func=cmd_delegate_list)

    pds = sub.add_parser("delegate-show", help="委任1件の詳しい表示（行為の記録つき）")
    pds.add_argument("id", help="番号（D-0001 など）")
    pds.set_defaults(func=cmd_delegate_show)

    paa = sub.add_parser("act-add", help="委任に基づく行為を記録する")
    paa.add_argument("--delegate", required=True, help="委任の番号（D-0001 など）")
    paa.add_argument("--what", required=True, help="行った事")
    paa.add_argument("--date", default=None, help="行為の日付（YYYY-MM-DD、省略時は今日）")
    paa.add_argument("--memo", default=None, help="分類メモ")
    paa.set_defaults(func=cmd_act_add)

    pal = sub.add_parser("act-list", help="委任に基づく行為の記録の一覧")
    pal.add_argument("--delegate", default=None, help="委任の番号で絞る（任意）")
    pal.set_defaults(func=cmd_act_list)

    args = p.parse_args(argv)
    if not getattr(args, "func", None):
        p.print_help()
        return 1
    args.func(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
