#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""delivery.py — 受け渡し便（ソフトウェアLANの基幹部品）

ソフトウェアLAN（~/workspace/ai-lan/）の設計にある「受け渡しの決め」を
実行する係の道具です。誰（どのノード・どの部署）へ、何を、いつ、
どの経路で渡したかと、受け取りの確認を台帳に記録します。

【設計の鉄則：個人データは扱いません】
記録する項目は、次のものだけです。
  delivery_id   渡しの番号（D-0001 のように自動で付ける）
  to            渡し先のノード名（ai-lan/nodes.json の名前で記録する）
  to_id         渡し先のノードID（nodes.json の id）
  dept          渡し先の部署名（任意。ノードでなく部署へ渡す場合など）
  item          物の名前（ファイル名・文書名・成果物の名前）
  route         経路（Drive／GitHub／Zenodo／注文書／手渡し／その他）
  sent_date     渡した日（YYYY-MM-DD）
  status        状態（発送済み／受け取り確認済み）
  received_date 受け取り確認の日（YYYY-MM-DD。未確認なら空）

個人名・住所・メールアドレス・電話番号などの項目は、
この道具には「最初から存在しません」。台帳ファイルにも作りません。
渡し先は、ノード名か部署名でだけ記録します。

バージョン：0.2.0

使い方：
  python3 delivery.py send --to ノード名またはID --item 物の名前 --route 経路 [--dept 部署名] [--date 渡した日] [--files ファイル...]
  python3 delivery.py verify --id 渡しの番号 --files ファイル...
  python3 delivery.py receive --id 渡しの番号 [--date 確認日]
  python3 delivery.py list                 渡しの一覧（状態つき）
  python3 delivery.py pending [--days N]   受け取り未確認のまま N 日（既定3日）過ぎた物の一覧
  python3 delivery.py check                台帳に決まった項目以外のキーが混ざっていないか点検

台帳ファイルは、このスクリプトと同じ場所の deliveries.json です。
--data で別のファイルを指定できます（試験用）。

【内容証明（0.2.0で追加）】
send の時に --files で渡す物（ファイル）を指定すると、その中身の証明
（件数・合計バイト数・Merkleルート）を、台帳とは別のファイル
proofs.json（delivery_id をキー）に記録します。受け取り側は verify で
手元のファイルを同じ物差しで照合し、「届いた物が渡した物と中身が
同じか」を確かめられます。合否は件数・合計バイト数・Merkleルートで
決め、ファイル全体のハッシュは参考記録に留めます（合否には使いません）。
証明の計算には、同梱の ais_pipeline.py（共通基盤）の
content_proof / verify_proof を使います。
台帳（deliveries.json）の9項目ホワイトリストは従来どおりで、
証明は台帳には混ぜません。--files を付けない従来の send も、
そのまま使えます（その渡しには証明は付きません）。
"""
import argparse
import json
import os
import re
import sys
from datetime import date

# アンドロイド対応：標準出力の文字コードが UTF-8 でない環境でも、
# 日本語の表示で落ちないようにする（UTF-8 の環境では何もしない）。
for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE = os.path.dirname(os.path.abspath(__file__))
if BASE not in sys.path:
    sys.path.insert(0, BASE)
from ais_pipeline import content_proof, verify_proof  # 同梱の共通基盤（内容証明）

VERSION = "0.2.0"
DEFAULT_DATA = os.path.join(BASE, "deliveries.json")
NODES_PATH = os.path.normpath(os.path.join(BASE, "..", "ai-lan", "nodes.json"))

# 記録してよい項目は、この9つだけ（ホワイトリスト）
ALLOWED_KEYS = {"delivery_id", "to", "to_id", "dept", "item", "route",
                "sent_date", "status", "received_date"}
ROUTES = ["Drive", "GitHub", "Zenodo", "注文書", "手渡し", "その他"]
STATUSES = ["発送済み", "受け取り確認済み"]
PENDING_DAYS = 3   # 受け取り未確認のまま過ぎたら知らせる日数（既定）

# 内容証明ファイル（proofs.json）に記録してよい項目は、この5つだけ。
# 台帳の9項目とは別ファイル・別ホワイトリストで持ち、混ぜない。
PROOF_KEYS = {"count", "total_bytes", "merkle_root", "file_hashes", "file_names"}
MERKLE_RE = re.compile(r"^[0-9a-f]{64}$")

# 項目に個人データらしい文字列が混ざっていないかの目安
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"\d{10,}")


def load(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path, rows):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)


def proofs_path(args):
    """証明ファイルの場所。--proofs 指定が無ければ、台帳と同じフォルダの proofs.json。"""
    if getattr(args, "proofs", ""):
        return args.proofs
    return os.path.join(os.path.dirname(os.path.abspath(args.data)), "proofs.json")


def load_proofs(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_proofs(path, proofs):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(proofs, f, ensure_ascii=False, indent=2)


def parse_day(s):
    return date.fromisoformat(s)


def check_text(label, text):
    """物の名前・部署名に、メールアドレスや電話番号らしい文字列があれば止める。"""
    if text and (EMAIL_RE.search(text) or PHONE_RE.search(text)):
        print(f"エラー：{label}に、メールアドレスや電話番号らしい文字列が含まれています。")
        print("この台帳では個人データを記録しません。物の名前や部署名だけを書いてください。")
        sys.exit(1)


def load_nodes():
    """ai-lan/nodes.json を読む。無ければ空の一覧を返す。"""
    if not os.path.exists(NODES_PATH):
        return []
    with open(NODES_PATH, encoding="utf-8") as f:
        return json.load(f).get("nodes", [])


def resolve_node(to):
    """渡し先の指定（ノードIDまたはノード名）を、台帳のノードに照らして確定する。"""
    nodes = load_nodes()
    if not nodes:
        # nodes.json が読めない場合は、名前のまま記録する（台帳だけは止めない）
        return to, ""
    for n in nodes:
        if n["id"] == to or n["name"] == to:
            return n["name"], n["id"]
    print(f"エラー：渡し先「{to}」が、ソフトウェアLANの台帳（nodes.json）にありません。")
    print("渡し先は、次のノード名かIDで指定してください：")
    for n in nodes:
        print(f"  {n['id']}｜{n['name']}")
    print("部署へ渡す場合は、実在のノードを1つ選び、--dept に部署名を書いてください。")
    sys.exit(1)


def next_id(rows):
    nums = []
    for r in rows:
        m = re.match(r"D-(\d+)$", r.get("delivery_id", ""))
        if m:
            nums.append(int(m.group(1)))
    return f"D-{(max(nums) + 1) if nums else 1:04d}"


def cmd_send(args):
    rows = load(args.data)
    if args.route not in ROUTES:
        print(f"エラー：経路は {'／'.join(ROUTES)} のいずれかにしてください。")
        sys.exit(1)
    check_text("物の名前", args.item)
    check_text("部署名", args.dept or "")
    proof = None
    if args.files:
        for fp in args.files:
            if not os.path.isfile(fp):
                print(f"エラー：渡す物「{fp}」がファイルとして見つかりません。内容証明は作れませんでした。")
                sys.exit(1)
            check_text("ファイル名", os.path.basename(fp))
        proof = content_proof(args.files)
        proof["file_names"] = [os.path.basename(fp) for fp in args.files]
    to_name, to_id = resolve_node(args.to)
    sent = parse_day(args.date) if args.date else date.today()
    row = {
        "delivery_id": next_id(rows),
        "to": to_name,
        "to_id": to_id,
        "dept": args.dept or "",
        "item": args.item,
        "route": args.route,
        "sent_date": sent.isoformat(),
        "status": "発送済み",
        "received_date": "",
    }
    rows.append(row)
    save(args.data, rows)
    dest = to_name + (f"（{row['dept']}）" if row["dept"] else "")
    print(f"記録しました：{row['delivery_id']}／{dest}へ／{row['item']}／経路 {row['route']}／{row['sent_date']}／状態 {row['status']}")
    if proof is not None:
        ppath = proofs_path(args)
        proofs = load_proofs(ppath)
        proofs[row["delivery_id"]] = proof
        save_proofs(ppath, proofs)
        print(f"内容証明を記録しました：{row['delivery_id']}／件数 {proof['count']}／合計 {proof['total_bytes']} バイト／Merkleルート {proof['merkle_root'][:16]}…（証明ファイル {os.path.basename(ppath)}）")


def cmd_receive(args):
    rows = load(args.data)
    for r in rows:
        if r["delivery_id"] == args.id:
            if r["status"] == "受け取り確認済み":
                print(f"エラー：{args.id} は、すでに受け取り確認済みです（{r['received_date']}）。")
                sys.exit(1)
            day = parse_day(args.date) if args.date else date.today()
            r["status"] = "受け取り確認済み"
            r["received_date"] = day.isoformat()
            save(args.data, rows)
            print(f"受け取り確認を記録しました：{args.id}／{r['item']}／確認日 {r['received_date']}")
            return
    print(f"エラー：渡しの番号 {args.id} が台帳にありません。")
    sys.exit(1)


def cmd_verify(args):
    """受け取り側の照合：手元のファイルが、記録した内容証明と中身が同じか確かめる。"""
    rows = load(args.data)
    if not any(r["delivery_id"] == args.id for r in rows):
        print(f"エラー：渡しの番号 {args.id} が台帳にありません。")
        sys.exit(1)
    ppath = proofs_path(args)
    proofs = load_proofs(ppath)
    proof = proofs.get(args.id)
    if proof is None:
        print(f"エラー：{args.id} には内容証明が記録されていません（send の時に --files を付けた渡しだけ照合できます）。")
        sys.exit(1)
    for fp in args.files:
        if not os.path.isfile(fp):
            print(f"エラー：照合するファイル「{fp}」が見つかりません。")
            sys.exit(1)
    ok, diffs = verify_proof(args.files, proof)
    if ok:
        print(f"照合OK：{args.id}／件数 {proof['count']}／合計 {proof['total_bytes']} バイト／Merkleルートが一致しました。届いた物は、渡した物と中身が同じです。")
        return
    print(f"照合NG：{args.id}／届いた物は、渡した物と中身が違います。")
    for d in diffs:
        print(f"  - {d}")
    sys.exit(1)


def fmt_row(r, today=None):
    dest = r["to"] + (f"（{r['dept']}）" if r.get("dept") else "")
    line = f"{r['delivery_id']}｜{dest}へ｜{r['item']}｜経路 {r['route']}｜渡した日 {r['sent_date']}｜{r['status']}"
    if r["status"] == "受け取り確認済み" and r.get("received_date"):
        line += f"（確認日 {r['received_date']}）"
    if today is not None and r["status"] == "発送済み":
        days = (today - parse_day(r["sent_date"])).days
        if days >= PENDING_DAYS:
            line += f"　⚠【未確認のまま{days}日経過】"
        elif days > 0:
            line += f"　（{days}日経過）"
    return line


def cmd_list(args):
    rows = load(args.data)
    if not rows:
        print("台帳は空です。")
        return
    today = date.today()
    for r in rows:
        print(fmt_row(r, today))


def cmd_pending(args):
    rows = load(args.data)
    today = date.today()
    hits = []
    for r in rows:
        if r["status"] != "発送済み":
            continue
        days = (today - parse_day(r["sent_date"])).days
        if days >= args.days:
            hits.append((days, r))
    if not hits:
        print(f"受け取り未確認のまま{args.days}日以上過ぎた物はありません。")
        return
    for days, r in sorted(hits, reverse=True):
        print(fmt_row(r, today))


def cmd_check(args):
    """台帳と証明ファイルを点検する。

    台帳：決まった9項目以外のキーや、個人データらしい文字列が無いか。
    証明ファイル：決まった5項目以外のキー、台帳に無い番号の証明、
    ファイル名への個人データらしい文字列の混入、Merkleルートの形。
    （ハッシュ値は16進文字列で、数字の並びを電話番号と誤認しないよう、
    電話番号らしい文字列の点検はファイル名だけに適用する。）
    """
    rows = load(args.data)
    bad = 0
    for r in rows:
        extra = set(r.keys()) - ALLOWED_KEYS
        if extra:
            bad += 1
            print(f"⚠ {r.get('delivery_id', '(番号なし)')}：決まった項目以外のキーがあります → {sorted(extra)}")
        for v in r.values():
            if isinstance(v, str) and (EMAIL_RE.search(v) or PHONE_RE.search(v)):
                bad += 1
                print(f"⚠ {r.get('delivery_id', '(番号なし)')}：個人データらしい文字列が含まれています")
                break
    ppath = proofs_path(args)
    proofs = {}
    if os.path.exists(ppath):
        try:
            proofs = load_proofs(ppath)
            if not isinstance(proofs, dict):
                bad += 1
                print("⚠ 証明ファイル：中身が「番号をキーにした形」になっていません")
                proofs = {}
        except Exception:
            bad += 1
            print("⚠ 証明ファイル：読み込めませんでした（壊れている可能性があります）")
            proofs = {}
    ledger_ids = {r.get("delivery_id") for r in rows}
    for pid, proof in proofs.items():
        if pid not in ledger_ids:
            bad += 1
            print(f"⚠ {pid}：証明はありますが、台帳にその番号の渡しがありません")
        if not isinstance(proof, dict):
            bad += 1
            print(f"⚠ {pid}：証明の形が違います")
            continue
        extra = set(proof.keys()) - PROOF_KEYS
        if extra:
            bad += 1
            print(f"⚠ {pid}（証明）：決まった項目以外のキーがあります → {sorted(extra)}")
        for name in proof.get("file_names", []) or []:
            if isinstance(name, str) and (EMAIL_RE.search(name) or PHONE_RE.search(name)):
                bad += 1
                print(f"⚠ {pid}（証明）：ファイル名に個人データらしい文字列が含まれています")
                break
        root = proof.get("merkle_root", "")
        if not (isinstance(root, str) and MERKLE_RE.match(root)):
            bad += 1
            print(f"⚠ {pid}（証明）：Merkleルートの形が違います")
    if bad == 0:
        msg = f"点検OK：{len(rows)}件すべて、決まった項目だけです。個人データらしい項目・文字列は混ざっていません。"
        if proofs:
            msg += f"内容証明は{len(proofs)}件、証明ファイルも決まった項目だけです。"
        print(msg)


def main():
    ap = argparse.ArgumentParser(description="受け渡し便（ソフトウェアLANの受け渡し台帳。個人データは扱いません）")
    ap.add_argument("--data", default=DEFAULT_DATA, help="台帳ファイルの場所（既定：deliveries.json）")
    ap.add_argument("--proofs", default="", help="証明ファイルの場所（既定：台帳と同じフォルダの proofs.json）")
    ap.add_argument("--version", action="version", version=f"受け渡し便 {VERSION}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("send", help="渡しを記録する")
    p.add_argument("--to", required=True, help="渡し先のノード名またはID（ai-lan/nodes.json の名前）")
    p.add_argument("--item", required=True, help="物の名前")
    p.add_argument("--route", required=True, help="経路（Drive／GitHub／Zenodo／注文書／手渡し／その他）")
    p.add_argument("--dept", default="", help="渡し先の部署名（任意）")
    p.add_argument("--date", default="", help="渡した日 YYYY-MM-DD（既定：今日）")
    p.add_argument("--files", nargs="+", default=None, help="渡す物のファイル（複数可）。内容証明を記録する")
    p.set_defaults(func=cmd_send)

    p = sub.add_parser("verify", help="届いた物が内容証明と中身が同じか照合する")
    p.add_argument("--id", required=True, help="渡しの番号（D-0001 など）")
    p.add_argument("--files", nargs="+", required=True, help="手元のファイル（渡した時と同じ並びで、複数可）")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("receive", help="受け取り確認を記録する")
    p.add_argument("--id", required=True, help="渡しの番号（D-0001 など）")
    p.add_argument("--date", default="", help="確認日 YYYY-MM-DD（既定：今日）")
    p.set_defaults(func=cmd_receive)

    p = sub.add_parser("list", help="渡しの一覧（状態つき）")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("pending", help="受け取り未確認のまま日数が過ぎた物の一覧")
    p.add_argument("--days", type=int, default=PENDING_DAYS, help="何日過ぎたら出すか（既定：3）")
    p.set_defaults(func=cmd_pending)

    p = sub.add_parser("check", help="台帳と証明ファイルに、個人データらしい項目が混ざっていないか点検")
    p.set_defaults(func=cmd_check)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
