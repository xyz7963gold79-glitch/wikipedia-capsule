#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""仕訳係（shiwake-tool）v0.2.0

仕事を受け取り、処理の前に材料を仕訳して、最適な処理先へ振り分ける
前処理ツールです。

きっかけは2026-12-09の教訓です。世界カプセルの索引の完全性チェック
（sqlite・全348言語で合計約6.8GB）を、計算リソースブースター
（ブースターキュー）で実行しようとしましたが、ブースターキューが
扱えるのはテキスト渡しの小さい仕事だけで、大容量バイナリの本体を
端末へ届ける経路がありませんでした。仕事を入れる前に「大きさ・種類・
必要な能力」を点検し、処理先の能力表と照らす前処理があれば、
入れる前に理由つきで止められました。本ツールはその前処理です。

v0.2.0では「ファイル参照方式」を加えました。材料の本体はドライブ便
（Google Drive）で先に届け、ブースターキューのチケットには指示と
ファイルの参照（名前・大きさ・形式・SHA-256・DriveのファイルID）
だけを載せる届け方です。この方式では、材料の大きさやバイナリの
有無はキュー側の制限に触れないため、大きいファイルの仕事も
ブースターへ出せるようになります。ただし、参照を受け取った先の
ワーカーが材料を開いて処理する力は「ワーカー側の必要な能力」と
して切り分けて記録します。端末側ワーカーの実接続と、端末での
実処理は未確認です（2026-12-09時点）。

備える仕組みは3つです。

1. 仕訳：材料ごとに、大きさ（バイト数）と種類（テキスト／バイナリ、
   形式）を調べます。種類は拡張子と中身の先頭部分（既知の署名、
   UTF-8として読めるか、NULバイトの有無）で判定します。仕事の種類と
   申告された必要な能力に、材料から自動で分かる能力（バイナリを
   開く、大きいファイルを扱う）を加えて、必要な能力の一覧を作ります。
2. 振り分け：処理先の能力表（設定ファイルで変更可能）と照らし、
   決められた優先順に、最初に条件を満たした処理先へ振り分けます。
   振り分けには必ず理由を付け、見送った処理先についても理由を
   残します。
3. 停止：どの処理先の能力にも合わない仕事は、入れる前に理由つきで
   止めます（終了コード2）。

本ツールは振り分けの判定だけを行います。実際の処理（実行・投入）は
行いません。すべての命令は機械可読なJSONを返します（--format text
で人間向けの表も出せます）。標準ライブラリだけで動きます。
"""

import argparse
import hashlib
import json
import os
import sys

VERSION = "0.2.0"
TOOL = "shiwake-tool"
TOOL_JA = "仕訳係"

# 形式の署名（中身の先頭で判定する）
SIGNATURES = [
    (b"SQLite format 3\x00", "sqlite"),
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"PK\x03\x04", "zip"),
    (b"%PDF", "pdf"),
    (b"\x1f\x8b", "gzip"),
    (b"\xff\xd8\xff", "jpeg"),
]

# 拡張子から分かる形式
EXT_FORMATS = {
    ".sqlite": "sqlite", ".db": "sqlite",
    ".json": "json", ".md": "markdown", ".txt": "text",
    ".py": "python", ".csv": "csv", ".html": "html", ".htm": "html",
    ".zip": "zip", ".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg",
    ".mp3": "mp3", ".mp4": "mp4", ".pdf": "pdf", ".gz": "gzip",
}

# 拡張子だけでバイナリと分かる形式
BINARY_FORMATS = {"sqlite", "zip", "png", "jpeg", "mp3", "mp4", "pdf", "gzip"}

SNIFF_BYTES = 8192

DEFAULT_CONFIG = {
    "name": TOOL,
    "version": VERSION,
    "large_file_bytes": 10485760,
    "destinations": [
        {
            "id": "booster-queue",
            "name": "ブースターキュー",
            "accepts_binary": False,
            "accepts_file_reference": True,
            "max_total_bytes": 65536,
            "capabilities": ["index", "verify"],
            "note": "材料はテキスト渡し（payload_text）の設計。扱える仕事は index と verify のみ。v0.2からはファイル参照方式（材料の本体はドライブ便で別送し、チケットには指示と参照だけを載せる）にも対応し、その場合は材料の大きさ・バイナリの有無は制限に触れず、代わりに参照チケットの大きさが上限の対象になる",
        },
        {
            "id": "device-farm",
            "name": "実験代行",
            "accepts_binary": True,
            "max_total_bytes": None,
            "capabilities": ["real-device", "open-binary", "large-file", "compute"],
            "requires_capability": "real-device",
            "note": "実機が必要な仕事専用の受け先。実際の発注には別途の前提条件がある",
        },
        {
            "id": "subcontractor",
            "name": "下請け",
            "accepts_binary": False,
            "max_total_bytes": None,
            "capabilities": ["writing", "research", "translation", "summary"],
            "note": "文章・調査系の受け先。大きいファイルを開く仕事は受けない",
        },
        {
            "id": "local-parallel",
            "name": "この機械の並行処理",
            "accepts_binary": True,
            "max_total_bytes": None,
            "capabilities": ["index", "verify", "open-binary", "large-file",
                             "compute", "external-api"],
            "note": "大容量バイナリも扱える、この機械での並行処理",
        },
    ],
}


class ShiwakeError(Exception):
    """入力の誤りなど、仕訳を続けられない理由。"""


def human_bytes(n):
    """バイト数を人間向けの表記にする。"""
    if n < 1024:
        return "%dバイト" % n
    if n < 1024 ** 2:
        return "%.1fKiB" % (n / 1024)
    if n < 1024 ** 3:
        return "%.1fMiB" % (n / 1024 ** 2)
    return "%.2fGiB" % (n / 1024 ** 3)


def sniff_format(head):
    """中身の先頭バイト列から形式を判定する。分からなければ None。"""
    for sig, fmt in SIGNATURES:
        if head.startswith(sig):
            return fmt
    return None


def sha256_of_file(path):
    """ファイルの SHA-256 を、少しずつ読んで計算する。"""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def build_reference_ticket(job, classification):
    """ファイル参照方式の参照チケット（JSON化できる dict）を作る。

    材料の本体は含めず、名前・大きさ・形式・SHA-256・Driveの
    ファイルID（job の材料に drive_file_id があれば）だけを載せる。
    テキスト材料は小さいため、本文もあわせて載せる。
    """
    mats = []
    for src, c in zip(job.get("materials", []),
                      classification["materials"]):
        if c["source"] == "path":
            mats.append({
                "name": os.path.basename(c["ref"]),
                "bytes": c["bytes"],
                "format": c["format"],
                "kind": c["kind"],
                "sha256": c.get("sha256"),
                "drive_file_id": src.get("drive_file_id"),
            })
        else:
            mats.append({
                "name": "(テキスト材料)",
                "bytes": c["bytes"],
                "format": "text",
                "kind": "text",
                "text": src.get("text"),
            })
    return {
        "delivery": "file-reference",
        "tool": TOOL,
        "version": VERSION,
        "job_id": job.get("job_id"),
        "kind": job.get("kind"),
        "drive_folder_id": job.get("drive_folder_id"),
        "materials": mats,
        "worker_requirements": classification.get("worker_requirements", []),
        "note": "材料の本体はドライブ便（Google Drive）で別送します。"
                "このチケットには指示と参照だけを載せています",
    }


def looks_text(head):
    """先頭部分がテキストらしく見えるかを判定する。"""
    if b"\x00" in head:
        return False
    # 末尾でマルチバイト文字が途切れている場合があるため、
    # 末尾を最大3バイトまで落として判定する
    for cut in range(0, 4):
        try:
            head[:len(head) - cut].decode("utf-8")
            return True
        except UnicodeDecodeError:
            continue
    return False


class Shiwake:
    """仕訳と振り分けを行う本体。"""

    def __init__(self, config=None):
        cfg = config if config is not None else DEFAULT_CONFIG
        self.config = cfg
        self.large_file_bytes = int(cfg.get("large_file_bytes", 10485760))
        self.destinations = list(cfg.get("destinations", []))
        if not self.destinations:
            raise ShiwakeError("設定に処理先（destinations）がありません")

    # ---------- 仕訳 ----------

    def classify_material(self, material, need_hash=False):
        """材料1件を仕訳する。{path: ...} または {text: ...} を受け取る。

        need_hash が真の時は、ファイル材料の SHA-256 も計算する
        （ファイル参照方式の参照チケットに載せるため）。
        """
        if "path" in material:
            path = material["path"]
            if not os.path.isfile(path):
                raise ShiwakeError("材料のファイルが見つかりません: %s" % path)
            size = os.path.getsize(path)
            with open(path, "rb") as f:
                head = f.read(SNIFF_BYTES)
            ext = os.path.splitext(path)[1].lower()
            fmt = sniff_format(head) or EXT_FORMATS.get(ext)
            if fmt in BINARY_FORMATS:
                kind = "binary"
            elif looks_text(head):
                kind = "text"
            else:
                kind = "binary"
            if fmt is None:
                fmt = "text" if kind == "text" else "unknown"
            item = {"source": "path", "ref": path, "bytes": size,
                    "kind": kind, "format": fmt}
            if need_hash:
                item["sha256"] = sha256_of_file(path)
            return item
        if "text" in material:
            text = material["text"]
            data = text.encode("utf-8")
            return {"source": "text", "ref": "(テキスト %d文字)" % len(text),
                    "bytes": len(data), "kind": "text", "format": "text"}
        raise ShiwakeError("材料は {\"path\": ...} か {\"text\": ...} で指定してください")

    def classify(self, job):
        """仕事全体を仕訳し、必要な能力の一覧まで作る。

        届け方（delivery）は "inline"（材料その物を渡す、初期値）か
        "file-reference"（材料の本体はドライブ便で別送し、チケット
        には指示と参照だけを載せる）のどちらか。ファイル参照方式
        では、参照チケットの大きさと、ワーカー側の必要な能力
        （キュー側ではなく、参照を受け取って材料を開く側に要る
        能力）も切り分けて記録する。
        """
        materials = job.get("materials")
        if not materials:
            raise ShiwakeError("材料（materials）が空です")
        delivery = job.get("delivery", "inline")
        if delivery not in ("inline", "file-reference"):
            raise ShiwakeError(
                "届け方（delivery）は inline か file-reference で"
                "指定してください: %s" % delivery)
        classified = [self.classify_material(
            m, need_hash=(delivery == "file-reference")) for m in materials]
        total = sum(m["bytes"] for m in classified)
        has_binary = any(m["kind"] == "binary" for m in classified)

        required = []
        kind = job.get("kind")
        if kind:
            required.append(kind)
        for cap in job.get("requires", []):
            if cap not in required:
                required.append(cap)
        auto = []
        if has_binary and "open-binary" not in required:
            required.append("open-binary")
            auto.append("open-binary（材料にバイナリを含むため）")
        biggest = max(m["bytes"] for m in classified)
        if (biggest > self.large_file_bytes or total > self.large_file_bytes) \
                and "large-file" not in required:
            required.append("large-file")
            auto.append("large-file（材料が %s を超えるため）"
                        % human_bytes(self.large_file_bytes))

        result = {"materials": classified, "total_bytes": total,
                  "has_binary": has_binary, "kind": kind,
                  "delivery": delivery,
                  "required_capabilities": required,
                  "auto_added": auto,
                  "worker_requirements": [],
                  "ticket_bytes": None}
        if delivery == "file-reference":
            # キュー側に要るのは仕事の種類（index／verify）だけ。
            # それ以外の必要な能力は、参照を受け取るワーカー側の物
            # として切り分ける。
            queue_caps = set()
            for dest in self.destinations:
                if dest.get("accepts_file_reference"):
                    queue_caps.update(dest.get("capabilities", []))
            result["worker_requirements"] = [
                c for c in required if c not in queue_caps]
            ticket = build_reference_ticket(job, result)
            result["ticket_bytes"] = len(
                json.dumps(ticket, ensure_ascii=False).encode("utf-8"))
        return result

    # ---------- 振り分け ----------

    def _check_destination(self, dest, classification):
        """処理先1件について、受けられるかどうかと理由を返す。"""
        reasons = []
        if classification.get("delivery") == "file-reference" \
                and dest.get("accepts_file_reference"):
            # ファイル参照方式：材料の本体はドライブ便で別送され、
            # キューが運ぶのは参照チケットだけ。キュー側の判定は
            # 「仕事の種類」と「参照チケットの大きさ」で行い、
            # 材料の大きさ・バイナリの有無は対象にしない。
            # 残りの必要な能力はワーカー側の物として切り分ける。
            gate = dest.get("requires_capability")
            if gate and gate not in classification["required_capabilities"]:
                reasons.append("この処理先は %s が必要な仕事専用" % gate)
            kind = classification.get("kind")
            caps = dest.get("capabilities", [])
            if kind not in caps:
                reasons.append(
                    "仕事の種類 %s はこの処理先の扱える種類（%s）に無い"
                    % (kind, "・".join(caps)))
            max_bytes = dest.get("max_total_bytes")
            ticket_bytes = classification.get("ticket_bytes") or 0
            if max_bytes is not None and ticket_bytes > max_bytes:
                reasons.append("参照チケット %s が上限 %s を超える"
                               % (human_bytes(ticket_bytes),
                                  human_bytes(max_bytes)))
            return reasons
        required = classification["required_capabilities"]
        gate = dest.get("requires_capability")
        if gate and gate not in required:
            reasons.append("この処理先は %s が必要な仕事専用" % gate)
        caps = dest.get("capabilities", [])
        missing = [c for c in required if c not in caps]
        if missing:
            reasons.append("必要な能力 %s を持っていない"
                           % "・".join(missing))
        if classification["has_binary"] and not dest.get("accepts_binary", False):
            reasons.append("材料にバイナリを含むが、この処理先はテキストのみ")
        max_bytes = dest.get("max_total_bytes")
        if max_bytes is not None and classification["total_bytes"] > max_bytes:
            reasons.append("材料の合計 %s が上限 %s を超える"
                           % (human_bytes(classification["total_bytes"]),
                              human_bytes(max_bytes)))
        return reasons

    def route(self, job):
        """仕事を仕訳し、処理先へ振り分ける。結果は dict で返す。"""
        classification = self.classify(job)
        rejected = []
        chosen = None
        chosen_reason = ""
        for dest in self.destinations:
            problems = self._check_destination(dest, classification)
            if problems:
                rejected.append({"destination": dest["id"],
                                 "destination_name": dest["name"],
                                 "reasons": problems})
                continue
            chosen = dest
            if classification.get("delivery") == "file-reference" \
                    and dest.get("accepts_file_reference"):
                parts = ["ファイル参照方式のため、キュー側の条件"
                         "（仕事の種類 %s と、参照チケット %s が上限以下）"
                         "を満たす"
                         % (classification.get("kind"),
                            human_bytes(classification.get("ticket_bytes") or 0))]
                parts.append("材料の本体はドライブ便（Google Drive）で"
                             "別送し、チケットには指示と参照だけを載せる"
                             "ため、材料の大きさとバイナリの有無はこの"
                             "処理先の制限に触れない")
                if classification["auto_added"]:
                    parts.append("自動で加えた能力: %s"
                                 % "、".join(classification["auto_added"]))
                chosen_reason = "。".join(parts)
            else:
                parts = ["必要な能力（%s）を全て持ち、材料の条件も満たす"
                         % "・".join(classification["required_capabilities"])]
                if classification["auto_added"]:
                    parts.append("自動で加えた能力: %s"
                                 % "、".join(classification["auto_added"]))
                chosen_reason = "。".join(parts)
            break

        result = {
            "ok": chosen is not None,
            "tool": TOOL,
            "tool_ja": TOOL_JA,
            "version": VERSION,
            "job_id": job.get("job_id"),
            "kind": job.get("kind"),
            "classification": classification,
            "rejected": rejected if chosen is not None else rejected,
        }
        if chosen is not None:
            result["decision"] = {
                "destination": chosen["id"],
                "destination_name": chosen["name"],
                "reason": chosen_reason,
            }
            if classification.get("delivery") == "file-reference" \
                    and chosen.get("accepts_file_reference"):
                result["decision"]["delivery"] = "file-reference"
                result["decision"]["worker_requirements"] = \
                    classification.get("worker_requirements", [])
                result["decision"]["unverified"] = [
                    "端末側ワーカーの実接続と、端末での実処理は未確認"]
            result["stopped"] = False
        else:
            result["decision"] = None
            result["stopped"] = True
            result["stop_reason"] = (
                "どの処理先にも振り分けできませんでした。"
                "各処理先が見送りになった理由を確認してください")
        return result

    def destinations_table(self):
        """能力表を返す。"""
        return {"ok": True, "tool": TOOL, "version": VERSION,
                "large_file_bytes": self.large_file_bytes,
                "destinations": self.destinations}


# ---------- 表示 ----------

def format_text(result):
    """振り分け結果を人間向けの表にする。"""
    lines = []
    lines.append("仕事: %s（種類: %s）"
                 % (result.get("job_id") or "(無題)", result.get("kind")))
    lines.append("材料の仕訳:")
    for m in result["classification"]["materials"]:
        lines.append("  - %s — %s／%s（%s）"
                     % (m["ref"], human_bytes(m["bytes"]),
                        "テキスト" if m["kind"] == "text" else "バイナリ",
                        m["format"]))
    c = result["classification"]
    lines.append("  合計: %s" % human_bytes(c["total_bytes"]))
    lines.append("必要な能力: %s" % "・".join(c["required_capabilities"]))
    if c.get("delivery") == "file-reference":
        lines.append("届け方: ファイル参照方式（材料の本体はドライブ便で"
                     "別送し、チケットには指示と参照だけを載せる。"
                     "参照チケット: %s）"
                     % human_bytes(c.get("ticket_bytes") or 0))
        if c.get("worker_requirements"):
            lines.append("ワーカー側の必要な能力: %s"
                         % "・".join(c["worker_requirements"]))
    if result["stopped"]:
        lines.append("振り分け: 停止（振り分け不可）")
        lines.append("理由: %s" % result["stop_reason"])
    else:
        d = result["decision"]
        lines.append("振り分け: %s（%s）" % (d["destination_name"], d["destination"]))
        lines.append("理由: %s" % d["reason"])
        for u in d.get("unverified", []):
            lines.append("未確認: %s" % u)
    for r in result["rejected"]:
        lines.append("見送り: %s — %s"
                     % (r["destination_name"], "／".join(r["reasons"])))
    return "\n".join(lines)


# ---------- CLI ----------

def load_config(path):
    if path is None:
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_job(args):
    if args.job:
        with open(args.job, encoding="utf-8") as f:
            return json.load(f)
    materials = []
    for p in args.files or []:
        materials.append({"path": p})
    for t in args.text or []:
        materials.append({"text": t})
    job = {"job_id": args.job_id, "kind": args.kind, "materials": materials}
    if args.requires:
        job["requires"] = [r.strip() for r in args.requires.split(",") if r.strip()]
    if getattr(args, "delivery", None):
        job["delivery"] = args.delivery
    if getattr(args, "drive_folder_id", None):
        job["drive_folder_id"] = args.drive_folder_id
    return job


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="shiwake.py",
        description="仕訳係：仕事を処理の前に仕訳し、処理先へ振り分ける前処理ツール")
    parser.add_argument("--config", help="設定ファイル（JSON）のパス")
    sub = parser.add_subparsers(dest="command")

    p_route = sub.add_parser("route", help="仕事を仕訳して振り分ける")
    p_route.add_argument("--job", help="仕事のJSONファイル")
    p_route.add_argument("--job-id", help="仕事の名前")
    p_route.add_argument("--kind", help="仕事の種類（必要な能力の主項目）")
    p_route.add_argument("--requires", help="必要な能力（カンマ区切り）")
    p_route.add_argument("--delivery", choices=["inline", "file-reference"],
                         help="届け方（初期値: inline）")
    p_route.add_argument("--drive-folder-id",
                         help="ファイル参照方式で材料を届けるDriveフォルダのID")
    p_route.add_argument("--files", nargs="*", help="材料のファイルパス")
    p_route.add_argument("--text", nargs="*", help="材料のテキスト")
    p_route.add_argument("--format", choices=["json", "text"], default="json")

    sub.add_parser("destinations", help="処理先の能力表を表示する")

    args = parser.parse_args(argv)

    try:
        engine = Shiwake(load_config(args.config))
    except (OSError, ValueError, ShiwakeError) as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
        return 1

    if args.command == "destinations":
        print(json.dumps(engine.destinations_table(),
                         ensure_ascii=False, indent=2))
        return 0

    if args.command == "route":
        try:
            job = load_job(args)
            result = engine.route(job)
        except (OSError, ValueError, ShiwakeError) as e:
            print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
            return 1
        if args.format == "text":
            print(format_text(result))
        else:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2 if result["stopped"] else 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
