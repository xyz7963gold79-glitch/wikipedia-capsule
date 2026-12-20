#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""しおりの進化の仕組み（自己改造進化）の道具。

しおり（世界カプセルAI）が、自分の弱点を記録し、振り返り、改良案を出し、
点検を通った物だけを採用していくための道具です。
経験係（experience-tool）と同じ型の「点検を通る進化の輪」で回します。

回す循環は、この4段です。
  1. 記録（record）……質問と結果（引けた／分からない／教えで答えた、
     出典、試したタイトル候補）を進化の台帳に残す。ask.py が自動で呼ぶ
  2. 振り返り（review）……台帳を読み返し、弱点（引けなかった質問の種類、
     不足している知識）を一覧化した報告書を出す
  3. 改良案（propose）……弱点から改良案の候補を作り、台帳に「候補」として残す
  4. 採用（submit → adopt／defer）……改良案は品質チェックと軍師の点検を
     通ってから採用する。採用の判断と理由は台帳に記録する

正直な線引き：
- これは、しおりが自分で本番のモジュールやプログラムを書き換える仕組みでは
  ありません。しおり側の仕組みは「記録・振り返り・改良案を出す所」までです。
- 採用された改良案を実際にモジュールや引き方へ適用する作業は、軍師が
  別途行い、その結果も台帳の採用記録に残します。この道具自体は、
  ask.py やモジュールを一切書き換えません。
- 台帳に残すのは質問文と結果だけです。質問した人の個人データは扱いません。

台帳は、この道具と同じフォルダに置きます。
  evolution-ledger.json …… 進化の台帳（質問の記録＋改良案＋採用の記録）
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
RESULT_STATUSES = ["found", "not_found", "teaching", "rate_limited_429", "error"]


def today():
    return date.today().isoformat()


def now_iso():
    return datetime.now().isoformat(timespec="seconds")


def load_ledger():
    if not os.path.exists(LEDGER_FILE):
        return {"records": [], "proposals": []}
    with open(LEDGER_FILE, encoding="utf-8") as f:
        data = json.load(f)
    return {"records": data.get("records", []), "proposals": data.get("proposals", [])}


def save_ledger(ledger):
    data = {
        "name": "しおりの進化の台帳",
        "version": "0.1.0",
        "records": ledger["records"],
        "proposals": ledger["proposals"],
        "updated": today(),
    }
    with open(LEDGER_FILE, "w", encoding="utf-8") as f:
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

def record_result(result):
    """ask.py の結果 dict を台帳へ1件記録する。失敗しても例外を外へ出さない。"""
    try:
        ledger = load_ledger()
        status = result.get("status") or "error"
        citation = ""
        found_title = ""
        if status == "found":
            cr = result.get("capsule_result") or {}
            src = cr.get("source") or {}
            found_title = src.get("article_title", "")
            citation = f"記事「{found_title}」／Zカプセル日本語版（jawiki）／DOI 10.5281/zenodo.24330325"
        elif status == "teaching":
            citation = "岡崎幸雄の著述／諸法実相モジュール"
        rec = {
            "id": next_id(ledger["records"], "evo"),
            "datetime": now_iso(),
            "question": result.get("question", ""),
            "status": status,
            "title_candidates": result.get("title_candidates", []),
            "capsule_tried": result.get("capsule_tried", []),
            "found_title": found_title,
            "citation": citation,
        }
        ledger["records"].append(rec)
        save_ledger(ledger)
        return rec
    except Exception:
        return None


def cmd_record(args):
    result = {
        "question": args.question,
        "status": args.status,
        "title_candidates": [t for t in (args.candidates or "").split(",") if t],
        "capsule_tried": [],
        "capsule_result": None,
    }
    if args.found_title:
        result["capsule_result"] = {"source": {"article_title": args.found_title}}
    rec = record_result(result)
    print(json.dumps(rec, ensure_ascii=False, indent=2))


# ---------- 2. 振り返り ----------

def analyze(records):
    """台帳から弱点を洗い出す。"""
    counts = {}
    for r in records:
        counts[r.get("status", "error")] = counts.get(r.get("status", "error"), 0) + 1
    not_found = [r for r in records if r.get("status") == "not_found"]
    # 弱点の種類分け
    no_candidates = [r for r in not_found if not r.get("title_candidates")]
    candidates_missed = [r for r in not_found if r.get("title_candidates")]
    tried_titles = {}
    for r in candidates_missed:
        for t in r.get("title_candidates", []):
            tried_titles[t] = tried_titles.get(t, 0) + 1
    return {
        "total": len(records),
        "counts": counts,
        "not_found": not_found,
        "no_candidates": no_candidates,
        "candidates_missed": candidates_missed,
        "tried_titles": tried_titles,
        "rate_limited": counts.get("rate_limited_429", 0),
    }


def cmd_review(args):
    ledger = load_ledger()
    a = analyze(ledger["records"])
    lines = []
    lines.append(f"# しおりの振り返り報告書（{today()}）")
    lines.append("")
    lines.append(f"- 記録の総数： {a['total']}件")
    for st in RESULT_STATUSES:
        if a["counts"].get(st):
            lines.append(f"  - {st}： {a['counts'][st]}件")
    lines.append("")
    lines.append("## 弱点の一覧")
    lines.append("")
    if not a["not_found"] and not a["rate_limited"]:
        lines.append("- 「分からない」になった質問は、まだ記録にありません。")
    if a["candidates_missed"]:
        lines.append(f"### 引けなかった質問（タイトル候補は出たが記事が引けなかった： {len(a['candidates_missed'])}件）")
        lines.append("")
        for r in a["candidates_missed"]:
            cands = "、".join(r.get("title_candidates", []))
            lines.append(f"- [{r['id']}] {r['question']}（試した候補： {cands}）")
        lines.append("")
        lines.append("考えられる弱点： タイトル候補の出し方（言い換え・正式名称の当て方）が不足しているか、")
        lines.append("カプセル側に該当の記事が無い（知識の不足）可能性があります。点検で切り分ける事。")
        lines.append("")
    if a["no_candidates"]:
        lines.append(f"### 引けなかった質問（タイトル候補自体が出なかった： {len(a['no_candidates'])}件）")
        lines.append("")
        for r in a["no_candidates"]:
            lines.append(f"- [{r['id']}] {r['question']}")
        lines.append("")
        lines.append("考えられる弱点： 質問の主題の捉え方が不足しています。")
        lines.append("")
    if a["rate_limited"]:
        lines.append(f"### 土台モデルの上限で止まった質問： {a['rate_limited']}件")
        lines.append("")
        lines.append("考えられる弱点： これは知識の弱点ではなく、無料枠の上限の問題です。")
        lines.append("時間を置くか、別の無料モデルへ切り替える運用の改良が要ります。")
        lines.append("")
    lines.append("## 改良案の出し方")
    lines.append("")
    lines.append("弱点が見つかったら `evolution.py propose` で改良案の候補を作り、")
    lines.append("品質チェックと軍師の点検（submit → adopt／defer）を通してから採用します。")
    lines.append("しおり自身が本番を書き換える事はありません。")
    text = "\n".join(lines) + "\n"
    print(text)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"報告書を書き出しました: {args.out}")


# ---------- 3. 改良案 ----------

def cmd_propose(args):
    ledger = load_ledger()
    a = analyze(ledger["records"])
    made = []
    existing = {(p.get("kind"), p.get("basis")) for p in ledger["proposals"]}
    drafts = []
    if a["candidates_missed"]:
        ids = "、".join(r["id"] for r in a["candidates_missed"])
        drafts.append({
            "kind": "引き方の改良",
            "basis": ids,
            "proposal": "タイトル候補の出し方を改良する： 質問の言い換え（別名・正式名称・旧称）を候補に含める手順を、タイトル抽出の指示へ追加する案。",
            "reason": f"タイトル候補は出たが記事が引けなかった記録が{len(a['candidates_missed'])}件ある（{ids}）。",
        })
        drafts.append({
            "kind": "知識の不足の切り分け",
            "basis": ids,
            "proposal": "引けなかった候補タイトルが、カプセル（日本語版）に実在する記事かどうかを点検し、実在しない場合は「知識の不足」として世界版への拡大（第2段）の材料に回す案。",
            "reason": "引き方の問題か知識の不足かで、改良の行き先が違うため。",
        })
    if a["no_candidates"]:
        ids = "、".join(r["id"] for r in a["no_candidates"])
        drafts.append({
            "kind": "質問理解の改良",
            "basis": ids,
            "proposal": "タイトル候補が出なかった質問の型を集め、主題の捉え方の手順を見直す案。",
            "reason": f"タイトル候補自体が出なかった記録が{len(a['no_candidates'])}件ある（{ids}）。",
        })
    if a["rate_limited"]:
        drafts.append({
            "kind": "運用の改良",
            "basis": f"rate_limited_429 x{a['rate_limited']}",
            "proposal": "土台モデルが上限に達した時は、時間を置いて再試行するか、別の無料モデルへ切り替える運用手順を決める案。",
            "reason": "無料枠の上限で答えが止まる事があるため。",
        })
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
            "decided_by": "",
            "decision_note": "",
            "applied": "",
        }
        ledger["proposals"].append(prop)
        made.append(prop)
    save_ledger(ledger)
    if made:
        for p in made:
            print(f"改良案の候補を作りました: [{p['id']}] {p['kind']} ― {p['proposal']}")
    else:
        print("新しい改良案の候補はありません（弱点の記録が無いか、既に候補があります）。")


# ---------- 4. 採用（点検制） ----------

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
    print(f"[{p['id']}] を点検待ちにしました。品質チェックと軍師の点検を通してください。")


def cmd_decide(args):
    ledger = load_ledger()
    p = find(ledger["proposals"], args.id)
    if not p:
        print(f"改良案が見つかりません: {args.id}")
        sys.exit(1)
    if p["status"] not in ("候補", "点検待ち"):
        print(f"[{p['id']}] は既に「{p['status']}」で決まっています。")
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
        print("注意： この道具はモジュールやプログラムを書き換えません。適用は軍師の別作業です。")


def cmd_list(args):
    ledger = load_ledger()
    print(f"質問の記録： {len(ledger['records'])}件")
    for r in ledger["records"]:
        print(f"  [{r['id']}] {r['datetime']} {r['status']} ― {r['question']}")
    print(f"改良案： {len(ledger['proposals'])}件")
    for p in ledger["proposals"]:
        print(f"  [{p['id']}] {p['status']} {p['kind']} ― {p['proposal']}")


def main():
    ap = argparse.ArgumentParser(description="しおりの進化の仕組み（記録・振り返り・改良案・採用）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    pr = sub.add_parser("record", help="質問の結果を台帳へ記録する（ask.py からも自動で呼ばれる）")
    pr.add_argument("--question", required=True)
    pr.add_argument("--status", required=True, choices=RESULT_STATUSES)
    pr.add_argument("--candidates", default="")
    pr.add_argument("--found-title", default="")
    pr.set_defaults(func=cmd_record)

    pv = sub.add_parser("review", help="台帳を読み返し、弱点の一覧（振り返り報告書）を出す")
    pv.add_argument("--out", default="")
    pv.set_defaults(func=cmd_review)

    pp = sub.add_parser("propose", help="弱点から改良案の候補を作る")
    pp.set_defaults(func=cmd_propose)

    ps = sub.add_parser("submit", help="改良案を点検待ちへ移す")
    ps.add_argument("id")
    ps.set_defaults(func=cmd_submit)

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
