#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""十諦論・大規模AI（jutai-large）の進化の仕組み。

回す循環は、この5段です。
 1. 記録（record）……一巡の実行（質問・各段の土台・カプセルの引き結果・
    出典・回答の状態）を進化の台帳に残す。jutai_large.py が自動で呼ぶ
 2. 振り返り（review）……台帳を読み返し、弱点（引けなかった質問、
    制限で止まった実行など）を一覧化した報告書を出す
 3. 改良案（propose）……弱点から改良案の候補を作り、台帳に「候補」として残す
 4. 点検（submit → check）……改良案を点検待ちへ移し、規則による点検
    （根拠の記録が実在するか／内容が具体的か／自己書き換えを含まないか）
    を通す。点検の結果は台帳に残る
 5. 採用（adopt／defer）……点検を通った改良案だけを「採用」と記録できる。
    点検を通っていない改良案は、採用にできない（プログラム側で止める）

正直な線引き（しおりの evolution.py と同じ）：
- これは、本体が自分でプログラムを書き換える仕組みではありません。
  仕組みは「記録・振り返り・改良案・点検・採用の記録」までです。
- 採用された改良案を実際にプログラムへ適用する作業は、軍師が別途行い、
  その結果を台帳の採用記録に追記します。この道具自体は一切書き換えません。
- 台帳に残すのは質問文と結果だけです。質問した人の個人データは扱いません。

台帳は、この道具と同じフォルダに置きます。
  evolution-ledger.json …… 進化の台帳（実行の記録＋改良案＋点検と採用の記録）

使い方:
  python3 evolution.py review [--out 報告書.md]
  python3 evolution.py propose
  python3 evolution.py submit prop-001
  python3 evolution.py check prop-001
  python3 evolution.py adopt prop-001 --by 軍師 --note "点検済み"
  python3 evolution.py defer prop-001 --by 軍師 --note "理由"
  python3 evolution.py list
"""

import argparse
import json
import os
import sys
from datetime import date, datetime

for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
LEDGER_FILE = os.path.join(HERE, "evolution-ledger.json")

PROPOSAL_STATUSES = ["候補", "点検待ち", "採用", "見送り"]
RESULT_STATUSES = ["found", "answered", "not_found", "rate_limited", "error"]
# 改良案に含まれていたら点検で落とす言葉（本体の自己書き換えの示唆）
FORBIDDEN_PHRASES = ["自分で書き換える", "自動で書き換える", "自動で適用する",
                     "プログラムを書き換える", "本体を書き換える"]


def today():
    return date.today().isoformat()


def now_iso():
    return datetime.now().isoformat(timespec="seconds")


def load_ledger(path=LEDGER_FILE):
    if not os.path.exists(path):
        return {"records": [], "proposals": []}
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return {"records": data.get("records", []), "proposals": data.get("proposals", [])}


def save_ledger(ledger, path=LEDGER_FILE):
    data = {
        "name": "十諦論・大規模AIの進化の台帳",
        "version": "0.3.0",
        "records": ledger["records"],
        "proposals": ledger["proposals"],
        "updated": today(),
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def next_id(items, prefix):
    n = 0
    for it in items:
        i = str(it.get("id", ""))
        if i.startswith(prefix + "-"):
            try:
                n = max(n, int(i.split("-", 1)[1]))
            except ValueError:
                pass
    return f"{prefix}-{n + 1:03d}"


def find(items, item_id):
    for it in items:
        if it.get("id") == item_id:
            return it
    return None


# ---------- 1. 記録 ----------

def record_run(ctx, path=LEDGER_FILE):
    """一巡の文脈（pipeline.run の戻り値）を台帳へ1件記録する。

    記録の失敗で本体の答えを止めないため、例外は外へ出さない。
    """
    try:
        ledger = load_ledger(path)
        cap = ctx.get("capsule") or {}
        if ctx.get("unknown"):
            status = "not_found"
        elif cap.get("status") == "found":
            status = "found"
        else:
            status = "answered"
        log = ctx.get("log", {})
        stages = {}
        for key, label in (("五蘊の土台", "goun"),
                           ("三諦（第6識）の土台", "reason"),
                           ("点検（第7識）の土台", "check"),
                           ("清浄（第9識）の土台", "purify"),
                           ("根本（第10識）の土台", "root")):
            if log.get(key):
                stages[label] = log[key]
        rec = {
            "id": next_id(ledger["records"], "run"),
            "datetime": now_iso(),
            "question": ctx.get("question", ""),
            "status": status,
            "stages": stages,
            "capsule_candidates": cap.get("candidates", []),
            "capsule_title": cap.get("title", "") if cap.get("status") == "found" else "",
            "citation": ctx.get("citation", "") or "",
        }
        ledger["records"].append(rec)
        save_ledger(ledger, path)
        return rec
    except Exception:
        return None


def record_event(question, status, path=LEDGER_FILE, note=""):
    """制限などで一巡できなかった実行を、最小限の形で記録する。"""
    try:
        ledger = load_ledger(path)
        rec = {
            "id": next_id(ledger["records"], "run"),
            "datetime": now_iso(),
            "question": question,
            "status": status,
            "stages": {},
            "capsule_candidates": [],
            "capsule_title": "",
            "citation": "",
            "note": note,
        }
        ledger["records"].append(rec)
        save_ledger(ledger, path)
        return rec
    except Exception:
        return None


# ---------- 2. 振り返り ----------

def analyze(records):
    counts = {}
    for r in records:
        counts[r.get("status", "error")] = counts.get(r.get("status", "error"), 0) + 1
    return {
        "total": len(records),
        "counts": counts,
        "not_found": [r for r in records if r.get("status") == "not_found"],
        "rate_limited": [r for r in records if r.get("status") == "rate_limited"],
        "errors": [r for r in records if r.get("status") == "error"],
    }


def review_text(records):
    a = analyze(records)
    lines = []
    lines.append(f"# 十諦論・大規模AIの振り返り報告書（{today()}）")
    lines.append("")
    lines.append(f"- 実行の記録： {a['total']}件")
    for st in RESULT_STATUSES:
        if a["counts"].get(st):
            lines.append(f"  - {st}： {a['counts'][st]}件")
    lines.append("")
    lines.append("## 弱点の一覧")
    lines.append("")
    if not a["not_found"] and not a["rate_limited"] and not a["errors"]:
        lines.append("- 弱点に当たる記録は、まだありません。")
    if a["not_found"]:
        lines.append(f"### 材料が引けず「分からない」になった質問： {len(a['not_found'])}件")
        lines.append("")
        for r in a["not_found"]:
            cands = "、".join(r.get("capsule_candidates", []))
            lines.append(f"- [{r['id']}] {r['question']}（試した候補： {cands or 'なし'}）")
        lines.append("")
        lines.append("考えられる弱点： タイトル候補の出し方（言い換え・正式名称の当て方）が"
                     "不足しているか、カプセル側に該当の記事が無い（知識の不足）可能性があります。")
        lines.append("")
    if a["rate_limited"]:
        lines.append(f"### 土台モデルの上限で止まった実行： {len(a['rate_limited'])}件")
        lines.append("")
        lines.append("考えられる弱点： 知識の弱点ではなく、無料枠の上限の問題です。"
                     "時間を置くか、別の無料モデルへ切り替える運用の改良が要ります。")
        lines.append("")
    if a["errors"]:
        lines.append(f"### エラーで止まった実行： {len(a['errors'])}件")
        lines.append("")
    lines.append("## 改良案の出し方")
    lines.append("")
    lines.append("弱点が見つかったら `evolution.py propose` で改良案の候補を作り、")
    lines.append("点検（submit → check）を通してから採用します（adopt）。")
    lines.append("本体が自分を書き換える事はありません。")
    return "\n".join(lines) + "\n"


# ---------- 3. 改良案 ----------

def make_proposals(ledger):
    a = analyze(ledger["records"])
    existing = {(p.get("kind"), p.get("basis")) for p in ledger["proposals"]}
    drafts = []
    if a["not_found"]:
        ids = "、".join(r["id"] for r in a["not_found"])
        drafts.append({
            "kind": "引き方の改良",
            "basis": ids,
            "proposal": "タイトル候補の出し方を改良する： 質問の言い換え（別名・正式名称・旧称）を候補に含める手順を、タイトル抽出の指示へ追加する案。",
            "reason": f"材料が引けなかった記録が{len(a['not_found'])}件ある（{ids}）。",
        })
        drafts.append({
            "kind": "知識の不足の切り分け",
            "basis": ids,
            "proposal": "引けなかった候補タイトルがカプセル（日本語版）に実在する記事かどうかを点検し、実在しない場合は「知識の不足」として記録に残す案。",
            "reason": "引き方の問題か知識の不足かで、改良の行き先が違うため。",
        })
    if a["rate_limited"]:
        ids = "、".join(r["id"] for r in a["rate_limited"])
        drafts.append({
            "kind": "運用の改良",
            "basis": ids,
            "proposal": "土台モデルが上限に達した時は、時間を置いて再試行するか、別の無料モデルへ切り替える運用手順を決める案。",
            "reason": f"無料枠の上限で止まった記録が{len(a['rate_limited'])}件ある（{ids}）。",
        })
    if a["errors"]:
        ids = "、".join(r["id"] for r in a["errors"])
        drafts.append({
            "kind": "エラーの切り分け",
            "basis": ids,
            "proposal": "エラーで止まった実行の記録を読み返し、土台側の問題か、接続の問題か、プログラム側の問題かを切り分けて、再発を防ぐ直し方を決める案。",
            "reason": f"エラーで止まった記録が{len(a['errors'])}件ある（{ids}）。",
        })
    made = []
    for d in drafts:
        if (d["kind"], d["basis"]) in existing:
            continue
        prop = {
            "id": next_id(ledger["proposals"], "prop"),
            "date": today(),
            "kind": d["kind"],
            "basis": d["basis"],
            "proposal": d["proposal"],
            "reason": d["reason"],
            "status": "候補",
            "check": None,
            "decided_by": "",
            "decision_note": "",
            "applied": "",
        }
        ledger["proposals"].append(prop)
        made.append(prop)
    return made


# ---------- 4. 点検 ----------

def check_proposal(ledger, prop):
    """改良案の規則点検。結果 dict（passed／details）を返す。"""
    details = []
    ok = True
    # (1) 根拠の記録が台帳に実在するか
    record_ids = {r.get("id") for r in ledger["records"]}
    basis_ids = [b.strip() for b in str(prop.get("basis", "")).split("、") if b.strip()]
    missing = [b for b in basis_ids if b not in record_ids]
    if not basis_ids:
        ok = False
        details.append("根拠の記録が指定されていません")
    elif missing:
        ok = False
        details.append(f"根拠の記録が台帳にありません: {', '.join(missing)}")
    else:
        details.append(f"根拠の記録 {len(basis_ids)}件が台帳に実在します")
    # (2) 内容が具体的か（短すぎる案は落とす）
    body = str(prop.get("proposal", ""))
    if len(body) < 30:
        ok = False
        details.append(f"改良案の内容が短すぎます（{len(body)}字）")
    else:
        details.append(f"改良案の内容は {len(body)}字あります")
    # (3) 本体の自己書き換えを含まないか
    bad = [w for w in FORBIDDEN_PHRASES if w in body]
    if bad:
        ok = False
        details.append(f"自己書き換えを示す言葉が含まれています: {', '.join(bad)}")
    else:
        details.append("自己書き換えを示す言葉は含まれていません")
    return {"passed": ok, "details": details,
            "checked_by": "evolution.check（規則点検）", "date": today()}


# ---------- CLI ----------

def cmd_record(args):
    rec = record_event(args.question, args.status, note=args.note or "")
    print(json.dumps(rec, ensure_ascii=False, indent=2))


def cmd_review(args):
    ledger = load_ledger()
    text = review_text(ledger["records"])
    print(text)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"報告書を書き出しました: {args.out}")


def cmd_propose(args):
    ledger = load_ledger()
    made = make_proposals(ledger)
    save_ledger(ledger)
    if made:
        for p in made:
            print(f"改良案の候補を作りました: [{p['id']}] {p['kind']} ― {p['proposal']}")
    else:
        print("新しい改良案の候補はありません（弱点の記録が無いか、既に候補があります）。")


def cmd_submit(args):
    ledger = load_ledger()
    p = find(ledger["proposals"], args.id)
    if not p:
        print(f"改良案が見つかりません: {args.id}")
        sys.exit(1)
    if p["status"] != "候補":
        print(f"[{p['id']}] は「{p['status']}」のため、点検待ちへは移せません。")
        sys.exit(1)
    p["status"] = "点検待ち"
    save_ledger(ledger)
    print(f"[{p['id']}] を点検待ちにしました。`evolution.py check {p['id']}` で点検してください。")


def cmd_check(args):
    ledger = load_ledger()
    p = find(ledger["proposals"], args.id)
    if not p:
        print(f"改良案が見つかりません: {args.id}")
        sys.exit(1)
    if p["status"] not in ("候補", "点検待ち"):
        print(f"[{p['id']}] は「{p['status']}」のため、点検できません。")
        sys.exit(1)
    result = check_proposal(ledger, p)
    p["check"] = result
    save_ledger(ledger)
    print(f"[{p['id']}] の点検結果: {'合格' if result['passed'] else '不合格'}")
    for d in result["details"]:
        print(f"  - {d}")


def cmd_decide(args):
    ledger = load_ledger()
    p = find(ledger["proposals"], args.id)
    if not p:
        print(f"改良案が見つかりません: {args.id}")
        sys.exit(1)
    if p["status"] not in ("候補", "点検待ち"):
        print(f"[{p['id']}] は既に「{p['status']}」で決まっています。")
        sys.exit(1)
    if args.adopt:
        chk = p.get("check") or {}
        if p["status"] != "点検待ち" or not chk.get("passed"):
            print(f"[{p['id']}] は点検を通っていないため、採用できません。"
                  "先に submit → check を通してください。")
            sys.exit(1)
    p["status"] = "採用" if args.adopt else "見送り"
    p["decided_by"] = args.by
    p["decision_note"] = args.note or ""
    p["decided_date"] = today()
    if args.adopt:
        p["applied"] = "未適用（適用作業は軍師が別途行い、結果をここへ追記する）"
    save_ledger(ledger)
    print(f"[{p['id']}] を「{p['status']}」と記録しました（決定者： {args.by}）。")
    if args.adopt:
        print("注意： この道具はプログラムを書き換えません。適用は軍師の別作業です。")


def cmd_list(args):
    ledger = load_ledger()
    print(f"実行の記録： {len(ledger['records'])}件")
    for r in ledger["records"]:
        print(f"  [{r['id']}] {r['datetime']} {r['status']} ― {r['question']}")
    print(f"改良案： {len(ledger['proposals'])}件")
    for p in ledger["proposals"]:
        chk = p.get("check") or {}
        chk_s = f"／点検：{'合格' if chk.get('passed') else '不合格'}" if chk else ""
        print(f"  [{p['id']}] {p['status']}{chk_s} {p['kind']} ― {p['proposal']}")


def main():
    ap = argparse.ArgumentParser(description="十諦論・大規模AIの進化の仕組み（記録・振り返り・改良案・点検・採用）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    pr = sub.add_parser("record", help="制限などで一巡できなかった実行を台帳へ記録する")
    pr.add_argument("--question", required=True)
    pr.add_argument("--status", required=True, choices=RESULT_STATUSES)
    pr.add_argument("--note", default="")
    pr.set_defaults(func=cmd_record)

    pv = sub.add_parser("review", help="台帳を読み返し、弱点の一覧（振り返り報告書）を出す")
    pv.add_argument("--out", default="")
    pv.set_defaults(func=cmd_review)

    pp = sub.add_parser("propose", help="弱点から改良案の候補を作る")
    pp.set_defaults(func=cmd_propose)

    ps = sub.add_parser("submit", help="改良案を点検待ちへ移す")
    ps.add_argument("id")
    ps.set_defaults(func=cmd_submit)

    pc = sub.add_parser("check", help="改良案の規則点検を行う")
    pc.add_argument("id")
    pc.set_defaults(func=cmd_check)

    pd = sub.add_parser("adopt", help="点検を通った改良案を採用と記録する（適用は軍師の別作業）")
    pd.add_argument("id")
    pd.add_argument("--by", required=True, help="点検・決定をした者")
    pd.add_argument("--note", default="")
    pd.set_defaults(func=cmd_decide, adopt=True)

    pf = sub.add_parser("defer", help="改良案を見送りと記録する")
    pf.add_argument("id")
    pf.add_argument("--by", required=True)
    pf.add_argument("--note", default="")
    pf.set_defaults(func=cmd_decide, adopt=False)

    pl = sub.add_parser("list", help="台帳の一覧を出す")
    pl.set_defaults(func=cmd_list)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
