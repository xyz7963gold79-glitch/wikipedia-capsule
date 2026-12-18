#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""エージェント調整係

AIエージェントが他のエージェントや係へ仕事を渡す時の「調整」の道具。
受け渡しの内容（何を・誰から・誰へ・いつまでに・何を受け取るか）を
台帳（JSON）に記録し、担当の重なりと、受け取りの抜けを見張る。

記録の保存と受け渡しには、クウタル技術のPythonライブラリ「kuutaru」
（v0.3.0、GitHub・Zenodo公開済み）のカプセル形式を使う。台帳を
pack すると、出典つきのカプセルとして Vault へ格納され、取り出す時
（unpack）は kuutaru 側の照合（全複製の完全性チェック）と、元の
バイト列の SHA-256 の突き合わせを通った物だけを書き戻す。

約束台帳係との連携：export-promises で、未完了の受け渡しを
約束台帳係の台帳形式（題・期限・報告・担当）の JSON に書き出せる。

使い方:
  python3 agent_adjuster.py --ledger 台帳.json add --task "第2話の脚本を作る" --from 軍師 --to 脚本係 --due 2026-12-25 --deliverable "脚本ファイル"
  python3 agent_adjuster.py --ledger 台帳.json list
  python3 agent_adjuster.py --ledger 台帳.json receive --id 1
  python3 agent_adjuster.py --ledger 台帳.json done --id 1
  python3 agent_adjuster.py --ledger 台帳.json check [--within 3] [--today 2026-12-19]
  python3 agent_adjuster.py --ledger 台帳.json export-promises --out 約束台帳用.json
  python3 agent_adjuster.py --ledger 台帳.json pack --vault 置き場 --name 2026-12-19分
  python3 agent_adjuster.py unpack --vault 置き場 --name 2026-12-19分 --out 復元台帳.json
  python3 agent_adjuster.py packs --vault 置き場
check の終了コード: 重なり・抜けがあれば 1、無ければ 0。
"""
import argparse
import hashlib
import json
import os
import sys
from datetime import date, timedelta

STATUS_OPEN = "未受領"
STATUS_RECEIVED = "受領済"
STATUS_DONE = "完了"
INDEX_NAME = "目次"
LEDGER_ENTRY = "台帳"


class AdjusterError(Exception):
    """調整係が進められない理由を伝える例外。"""


# ---------------------------------------------------------------- 台帳

def load(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return []


def save(path, items):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)


def add_item(path, task, from_, to, due, deliverable="", note="", today=None):
    items = load(path)
    nid = max([i["id"] for i in items], default=0) + 1
    item = {
        "id": nid,
        "task": task,
        "from": from_,
        "to": to,
        "due": due,
        "deliverable": deliverable,
        "note": note,
        "status": STATUS_OPEN,
        "created": (today or date.today()).isoformat(),
        "received": "",
        "completed": "",
    }
    items.append(item)
    save(path, items)
    return item


def _change_status(path, nid, status, stamp_field, today=None):
    items = load(path)
    for i in items:
        if i["id"] == nid:
            i["status"] = status
            i[stamp_field] = (today or date.today()).isoformat()
            save(path, items)
            return i
    return None


def mark_received(path, nid, today=None):
    return _change_status(path, nid, STATUS_RECEIVED, "received", today)


def mark_done(path, nid, today=None):
    return _change_status(path, nid, STATUS_DONE, "completed", today)


# ---------------------------------------------------------------- 点検

def check_items(path, today=None, within=3):
    """重なりと抜けの点検。

    - 期限切れ未完了: 完了でなく期限を過ぎた物
    - 未受領のまま期限切れ: 受け取りの抜け（相手が受け取っていない）
    - 受け取る物が未記入: 何を受け取るかが決まっていない物
    - 重なり: 同じ仕事が、完了でない状態で複数の相手へ渡っている物
      （同じ相手への二重登録も含む）
    """
    today = today or date.today()
    items = load(path)
    open_items = [i for i in items if i["status"] != STATUS_DONE]
    overdue, unreceived_overdue, no_deliverable = [], [], []
    for i in open_items:
        d = date.fromisoformat(i["due"])
        if d < today:
            overdue.append(i)
            if i["status"] == STATUS_OPEN:
                unreceived_overdue.append(i)
        if not i.get("deliverable"):
            no_deliverable.append(i)
    by_task = {}
    for i in open_items:
        by_task.setdefault(i["task"], []).append(i)
    overlaps = []
    for task, group in by_task.items():
        if len(group) >= 2:
            overlaps.append({
                "task": task,
                "count": len(group),
                "tos": sorted(set(g["to"] for g in group)),
                "ids": [g["id"] for g in group],
            })
    due_soon = [i for i in open_items
                if today <= date.fromisoformat(i["due"]) <= today + timedelta(days=within)]
    return {
        "today": today.isoformat(),
        "open_count": len(open_items),
        "overdue": overdue,
        "unreceived_overdue": unreceived_overdue,
        "no_deliverable": no_deliverable,
        "overlaps": overlaps,
        "due_soon": due_soon,
    }


def has_issues(result):
    return bool(result["overdue"] or result["no_deliverable"] or result["overlaps"])


# ------------------------------------------------------- 約束台帳係連携

def export_promises(ledger_path):
    """未完了の受け渡しを、約束台帳係の台帳形式の一覧で返す。"""
    out = []
    for i in load(ledger_path):
        if i["status"] == STATUS_DONE:
            continue
        out.append({
            "title": i["task"],
            "due": i["due"],
            "report": i.get("deliverable", ""),
            "owner": i.get("to", ""),
            "status": "未完了",
            "created": i.get("created", ""),
        })
    # 約束台帳係は id を使うため、書き出し先で通し番号を振る
    for n, item in enumerate(out, start=1):
        item["id"] = n
    return out


# ---------------------------------------------------------- kuutaru連携

def load_kuutaru():
    """kuutaru モジュールを読み込んで返す。無ければ AdjusterError。

    探し方（アニメ制作エンジンの capsule_store.py と同じ流儀）:
      1. 環境変数 AGENT_ADJUSTER_KUUTARU_SRC の指定があればそれだけを使う
      2. 導入済みの kuutaru（import）を試す
      3. このファイルの隣の kuutaru-python/src と
         ~/workspace/kuutaru-python/src を探す
    """
    explicit = os.environ.get("AGENT_ADJUSTER_KUUTARU_SRC") or ""
    if explicit:
        cand = os.path.normpath(os.path.expanduser(explicit))
        if os.path.isdir(os.path.join(cand, "kuutaru")):
            if cand not in sys.path:
                sys.path.insert(0, cand)
            try:
                import kuutaru
                return kuutaru
            except ImportError as e:
                raise AdjusterError(
                    "指定された場所の kuutaru を読み込めませんでした：%s（%s）"
                    % (cand, e))
        raise AdjusterError(
            "kuutaru の指定場所にライブラリが見つかりません：%s。"
            "AGENT_ADJUSTER_KUUTARU_SRC を確かめてください。" % cand)
    try:
        import kuutaru
        return kuutaru
    except ImportError:
        pass
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.normpath(os.path.join(here, "..", "kuutaru-python", "src")),
        os.path.expanduser("~/workspace/kuutaru-python/src"),
    ]
    for cand in candidates:
        if os.path.isdir(os.path.join(cand, "kuutaru")):
            if cand not in sys.path:
                sys.path.insert(0, cand)
            try:
                import kuutaru
                return kuutaru
            except ImportError:
                if cand in sys.path:
                    sys.path.remove(cand)
    raise AdjusterError(
        "kuutaru ライブラリが見つかりません。kuutaru を導入するか、"
        "環境変数 AGENT_ADJUSTER_KUUTARU_SRC でライブラリの src フォルダを"
        "指定してください。")


def open_vault(vault_dir):
    kuutaru = load_kuutaru()
    return kuutaru, kuutaru.Vault(os.path.abspath(vault_dir))


def pack_ledger(ledger_path, vault_dir, name):
    """台帳ファイルを、出典つきカプセルとして Vault へ格納する。

    戻り値：目次（登録名・SHA-256・大きさを含む）。
    """
    if "/" in name or "\\" in name:
        raise AdjusterError("登録名に区切り文字（/）は使えません：%s" % name)
    if not os.path.exists(ledger_path):
        raise AdjusterError("台帳ファイルが見つかりません：%s" % ledger_path)
    with open(ledger_path, "rb") as f:
        data = f.read()
    _, vault = open_vault(vault_dir)
    entry = "%s/%s" % (name, LEDGER_ENTRY)
    source = "エージェント調整係 pack：受け渡し台帳（元ファイル %s）" % ledger_path
    vault.put_text(entry, data.decode("utf-8"), source=source)
    index = {
        "format": "agent-adjuster-pack/1",
        "name": name,
        "tool_version": "0.1.0",
        "entry": entry,
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "records": len(json.loads(data.decode("utf-8"))),
    }
    vault.put_text("%s/%s" % (name, INDEX_NAME),
                   json.dumps(index, ensure_ascii=False, indent=2),
                   source="エージェント調整係 pack：目次（%s）" % name)
    return index


def unpack_ledger(vault_dir, name, out_path):
    """照合を通った台帳だけを out_path へ書き戻す。

    戻り値：照合の結果（verified, same_bytes）。
    """
    _, vault = open_vault(vault_dir)
    try:
        index = json.loads(vault.get_text("%s/%s" % (name, INDEX_NAME)))
    except Exception as e:
        raise AdjusterError("カプセル置き場に「%s」の目次がありません：%s" % (name, e))
    v = vault.verify(index["entry"])
    verified = bool(v.get("all_replicas_ok") and v.get("grand_total_ok"))
    data = vault.get_data(index["entry"])
    same = (hashlib.sha256(data).hexdigest() == index["sha256"]
            and len(data) == index["size"])
    if not (verified and same):
        raise AdjusterError(
            "照合または元のバイト列との突き合わせに失敗したため、"
            "書き戻しを止めました（verified=%s, same_bytes=%s）" % (verified, same))
    with open(out_path, "wb") as f:
        f.write(data)
    return {"verified": verified, "same_bytes": same, "records": index["records"]}


def list_packs(vault_dir):
    """登録済みの pack 名と、目次の証明の要約を返す。"""
    _, vault = open_vault(vault_dir)
    names = [e["name"] if isinstance(e, dict) else e for e in vault.list()]
    packs = sorted(n[: -len("/" + INDEX_NAME)] for n in names
                   if n.endswith("/" + INDEX_NAME))
    out = []
    for p in packs:
        cert = vault.prove("%s/%s" % (p, INDEX_NAME))
        out.append({
            "name": p,
            "index_sha256": cert["sha256"],
            "index_source": cert["source"],
            "index_verified": bool(
                cert["verification"]["all_replicas_ok"]
                and cert["verification"]["grand_total_ok"]),
        })
    return out


# ---------------------------------------------------------------- 表示

def fmt(item):
    base = "  - [#%s] %s（%s → %s、期限 %s）" % (
        item["id"], item["task"], item["from"], item["to"], item["due"])
    if item.get("deliverable"):
        base += "／受け取る物: %s" % item["deliverable"]
    base += "／状態: %s" % item["status"]
    return base


def main(argv=None):
    ap = argparse.ArgumentParser(description="エージェント調整係：仕事の受け渡しの記録と調整")
    ap.add_argument("--ledger", default="adjuster.json", help="台帳ファイル（既定: adjuster.json）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_add = sub.add_parser("add", help="受け渡しを台帳へ足す")
    p_add.add_argument("--task", required=True, help="何を")
    p_add.add_argument("--from", dest="from_", required=True, help="誰から")
    p_add.add_argument("--to", required=True, help="誰へ")
    p_add.add_argument("--due", required=True, help="いつまでに YYYY-MM-DD")
    p_add.add_argument("--deliverable", default="", help="何を受け取るか")
    p_add.add_argument("--note", default="", help="備考")

    sub.add_parser("list", help="台帳の一覧")

    p_recv = sub.add_parser("receive", help="受領済にする")
    p_recv.add_argument("--id", type=int, required=True)

    p_done = sub.add_parser("done", help="完了にする")
    p_done.add_argument("--id", type=int, required=True)

    p_check = sub.add_parser("check", help="重なりと抜けの点検")
    p_check.add_argument("--within", type=int, default=3, help="何日以内を「間近」とするか（既定 3）")
    p_check.add_argument("--today", default="", help="基準日 YYYY-MM-DD（省略時は今日）")
    p_check.add_argument("--json", action="store_true")

    p_exp = sub.add_parser("export-promises", help="約束台帳係の形式で書き出す")
    p_exp.add_argument("--out", required=True, help="書き出し先のJSONファイル")

    p_pack = sub.add_parser("pack", help="台帳をkuutaruカプセルへ格納する")
    p_pack.add_argument("--vault", required=True, help="カプセル置き場のフォルダ")
    p_pack.add_argument("--name", required=True, help="登録名")

    p_unpack = sub.add_parser("unpack", help="照合を通った台帳を取り出す")
    p_unpack.add_argument("--vault", required=True)
    p_unpack.add_argument("--name", required=True)
    p_unpack.add_argument("--out", required=True, help="書き戻し先のJSONファイル")

    p_packs = sub.add_parser("packs", help="格納済みの一覧と証明の要約")
    p_packs.add_argument("--vault", required=True)

    args = ap.parse_args(argv)

    try:
        if args.cmd == "add":
            item = add_item(args.ledger, args.task, args.from_, args.to,
                            args.due, args.deliverable, args.note)
            print("登録しました: [#%s] %s（%s → %s、期限 %s）"
                  % (item["id"], item["task"], item["from"], item["to"], item["due"]))
            return 0

        if args.cmd == "list":
            items = load(args.ledger)
            print("台帳の件数: %s" % len(items))
            for i in items:
                print(fmt(i))
            return 0

        if args.cmd == "receive":
            item = mark_received(args.ledger, args.id)
            if item is None:
                print("#%s は台帳にありません" % args.id)
                return 1
            print("受領済にしました: [#%s] %s" % (item["id"], item["task"]))
            return 0

        if args.cmd == "done":
            item = mark_done(args.ledger, args.id)
            if item is None:
                print("#%s は台帳にありません" % args.id)
                return 1
            print("完了にしました: [#%s] %s" % (item["id"], item["task"]))
            return 0

        if args.cmd == "check":
            today = date.fromisoformat(args.today) if args.today else date.today()
            result = check_items(args.ledger, today=today, within=args.within)
            if args.json:
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                print("基準日: %s" % result["today"])
                print("未完了: %s" % result["open_count"])
                print("期限切れ: %s" % len(result["overdue"]))
                for i in result["overdue"]:
                    print(fmt(i))
                print("未受領のまま期限切れ: %s" % len(result["unreceived_overdue"]))
                for i in result["unreceived_overdue"]:
                    print(fmt(i))
                print("受け取る物が未記入: %s" % len(result["no_deliverable"]))
                for i in result["no_deliverable"]:
                    print(fmt(i))
                print("重なり: %s" % len(result["overlaps"]))
                for o in result["overlaps"]:
                    print("  - %s（%s件、相手: %s）"
                          % (o["task"], o["count"], "、".join(o["tos"])))
                print("期限間近: %s" % len(result["due_soon"]))
                for i in result["due_soon"]:
                    print(fmt(i))
            return 1 if has_issues(result) else 0

        if args.cmd == "export-promises":
            out = export_promises(args.ledger)
            with open(args.out, "w", encoding="utf-8") as f:
                json.dump(out, f, ensure_ascii=False, indent=2)
            print("書き出しました: %s件（%s）" % (len(out), args.out))
            return 0

        if args.cmd == "pack":
            index = pack_ledger(args.ledger, args.vault, args.name)
            print("格納しました: %s（記録 %s件、SHA-256 %s）"
                  % (index["name"], index["records"], index["sha256"]))
            return 0

        if args.cmd == "unpack":
            result = unpack_ledger(args.vault, args.name, args.out)
            print("取り出しました: %s（記録 %s件、照合 %s、バイト一致 %s）"
                  % (args.out, result["records"], result["verified"], result["same_bytes"]))
            return 0

        if args.cmd == "packs":
            for p in list_packs(args.vault):
                print("  - %s（目次SHA-256 %s、照合 %s）"
                      % (p["name"], p["index_sha256"], p["index_verified"]))
            return 0

    except AdjusterError as e:
        print("止まりました: %s" % e)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
