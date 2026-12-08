#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ブースターキュー投入ラッパー（仕訳係つき）v0.2.0

ブースターキューへ仕事を入れる前に、仕訳係（shiwake.py）で仕訳し、
「ブースターキュー向き」と判定された仕事だけをキューへ投入します。
向かない仕事は、ブースターが見送りになった理由を示して、投入前に
止めます（終了コード2）。これにより、運べない仕事をキューへ入れて
しまう事故を未然に防ぎます（2026-12-09の教訓の実装）。

届け方は2通りあります。

1. そのまま渡す（inline、初期値）：材料のテキストを payload_text に
   載せて投入します。小さいテキストの仕事向けです（v0.1からの形）。
2. ファイル参照方式（file-reference、v0.2で追加）：材料の本体は
   ドライブ便（Google Drive の届け先フォルダ）へ先にアップロード
   して届け、チケットの payload_text には指示とファイルの参照
   （名前・大きさ・形式・SHA-256・DriveのファイルID）だけを載せ
   ます。大きいファイルやバイナリの仕事もブースターへ出せます。
   ただし、参照を受け取った端末側ワーカーの実接続と、端末での
   実処理は未確認です（2026-12-09時点）。このラッパーが実際に行う
   のは、仕訳・材料のDrive配置・参照チケットの作成・キュー投入
   までです。

使い方の例：

  # テキストの小さい verify の仕事（ブースター向きなら投入される）
  python3 booster_submit.py \
    --ticket-id verify-20261209-001 --db jawiki --stage verify \
    --payload-name titles --payload-text "東京,大阪,京都" \
    --expect-json '{"count": 3}'

  # 材料ファイルで仕訳の門だけ通す（大きいバイナリはここで止まる）
  python3 booster_submit.py --ticket-id check-001 --db enwiki \
    --stage verify --material-file /path/to/enwiki_index.sqlite

  # ファイル参照方式で大きいファイルを出す（材料はDriveへ先に届く）
  python3 booster_submit.py --ticket-id ref-20261209-001 --db enwiki \
    --stage verify --delivery file-reference \
    --material-file /path/to/enwiki_index.sqlite

鍵は実行時に /home/hatch/.booster-queue/key.txt から読みます
（値は表示・記録しません。--key-file で変更可）。
キューAPIの仕様（エンドポイント・認証・bodyの形）は
booster-queue-api の README のとおりで、本ラッパーは仕様を
変えません。標準ライブラリだけで動きます。
"""

import argparse
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shiwake  # noqa: E402

API_BASE = "https://booster-queue-api.xyz7963gold79.workers.dev"
DEFAULT_KEY_FILE = os.path.expanduser("~/.booster-queue/key.txt")
GWS_CLI = "/opt/hatch/bin/hatch_gws_cli"
# ドライブ便の届け先フォルダ（Google Drive）。材料の本体はここへ
# 先に届け、チケットには参照だけを載せる。--drive-folder-id で変更可。
DEFAULT_DRIVE_FOLDER_ID = "1kTQ7r_FQMhun90ZvjPyFvCpUptk-xHm3"


class ShiwakeSubmitError(Exception):
    """キューAPIへの送信や、Driveへの配置に失敗した理由。"""


def read_key(path):
    with open(path, encoding="utf-8") as f:
        return f.read().strip()


def post_json(url, key, body):
    data = json.dumps(body).encode("utf-8")
    last_error = None
    for _attempt in range(2):
        req = urllib.request.Request(url, data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("X-Booster-Key", key)
        req.add_header("User-Agent", "booster-submit/2.0 (shiwake-tool)")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                payload = json.loads(e.read().decode("utf-8"))
            except Exception:
                payload = {}
            return e.code, payload
        except (urllib.error.URLError, ConnectionError, OSError) as e:
            last_error = e
            continue
    raise ShiwakeSubmitError("APIへの接続に失敗しました: %s" % last_error)


def upload_to_drive(path, folder_id):
    """材料ファイルをドライブ便のフォルダへアップロードし、
    DriveのファイルIDを返す。"""
    try:
        r = subprocess.run(
            [GWS_CLI, "drive", "+upload", path,
             "--parent", folder_id, "--format", "json"],
            capture_output=True, text=True, timeout=900)
    except (OSError, subprocess.SubprocessError) as e:
        raise ShiwakeSubmitError("Driveへのアップロードを開始できません: %s" % e)
    out = (r.stdout or "").strip()
    data = None
    if out:
        try:
            data = json.loads(out)
        except ValueError:
            start, end = out.find("{"), out.rfind("}")
            if start >= 0 and end > start:
                try:
                    data = json.loads(out[start:end + 1])
                except ValueError:
                    data = None
    if r.returncode != 0 or not data or not data.get("id"):
        raise ShiwakeSubmitError(
            "Driveへのアップロードに失敗しました: %s"
            % ((r.stderr or out)[:300]))
    return data["id"]


def booster_reasons(result):
    """仕訳結果から、ブースターキューが見送りになった理由を取り出す。"""
    for r in result.get("rejected", []):
        if r.get("destination") == "booster-queue":
            return r.get("reasons", [])
    return []


def gate_stop(result, decision):
    """仕訳の門で止まった時の出力。"""
    gate = {
        "submitted": False,
        "stopped_at_gate": True,
        "routed_to": decision.get("destination"),
        "routed_to_name": decision.get("destination_name"),
        "booster_reasons": booster_reasons(result),
        "note": "仕訳の結果、ブースターキュー向きではないため、"
                "キューへは投入しませんでした",
    }
    if result.get("stopped"):
        gate["stop_reason"] = result.get("stop_reason")
    print(json.dumps(gate, ensure_ascii=False, indent=2))
    return 2


def submit_file_reference(args, engine, job, result):
    """ファイル参照方式：材料をDriveへ届け、参照チケットを投入する。"""
    decision = result.get("decision") or {}
    if args.dry_run:
        ticket = shiwake.build_reference_ticket(job, result["classification"])
        print(json.dumps(
            {"submitted": False, "dry_run": True,
             "delivery": "file-reference",
             "reference_ticket": ticket,
             "note": "仕訳ではブースター向きです。dry-runのため、"
                     "Driveへの配置もキューへの投入もしていません。"
                     "参照チケットの drive_file_id は配置後に決まります"},
            ensure_ascii=False, indent=2))
        return 0

    drive_files = []
    for material, classified in zip(job["materials"],
                                    result["classification"]["materials"]):
        path = material["path"]
        try:
            file_id = upload_to_drive(path, args.drive_folder_id)
        except ShiwakeSubmitError as e:
            print(json.dumps({"submitted": False, "error": str(e)},
                             ensure_ascii=False))
            return 1
        material["drive_file_id"] = file_id
        drive_files.append({
            "name": os.path.basename(path),
            "drive_file_id": file_id,
            "bytes": classified["bytes"],
            "format": classified["format"],
            "sha256": classified.get("sha256"),
        })

    # 配置後のIDを入れて、参照チケットを作り直す
    try:
        classification = engine.classify(job)
    except shiwake.ShiwakeError as e:
        print(json.dumps({"submitted": False, "error": str(e)},
                         ensure_ascii=False))
        return 1
    ticket = shiwake.build_reference_ticket(job, classification)
    payload_text = json.dumps(ticket, ensure_ascii=False)
    payload_name = args.payload_name or drive_files[0]["name"]

    try:
        expect = json.loads(args.expect_json)
    except ValueError as e:
        print(json.dumps({"submitted": False,
                          "error": "--expect-json が正しいJSONではありません: %s" % e},
                         ensure_ascii=False))
        return 1
    try:
        key = read_key(args.key_file)
    except OSError as e:
        print(json.dumps({"submitted": False, "error": str(e)},
                         ensure_ascii=False))
        return 1
    body = {"ticket_id": args.ticket_id, "db": args.db, "stage": args.stage,
            "payload_name": payload_name, "payload_text": payload_text,
            "expect": expect}
    try:
        status, resp = post_json(API_BASE + "/tickets", key, body)
    except ShiwakeSubmitError as e:
        print(json.dumps({"submitted": False, "error": str(e)},
                         ensure_ascii=False))
        return 1
    submitted = status == 200 and resp.get("ok") is True
    print(json.dumps(
        {"submitted": submitted, "http_status": status,
         "delivery": "file-reference",
         "drive_files": drive_files,
         "payload_bytes": len(payload_text.encode("utf-8")),
         "api_response": resp,
         "unverified": "端末側ワーカーの実接続と、端末での実処理は未確認"},
        ensure_ascii=False))
    return 0 if submitted else 1


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="booster_submit.py",
        description="仕訳係で判定してからブースターキューへ投入するラッパー")
    parser.add_argument("--ticket-id", required=True, help="チケットID")
    parser.add_argument("--db", required=True, help="対象DB名")
    parser.add_argument("--stage", required=True, choices=["index", "verify"],
                        help="仕事の種類")
    parser.add_argument("--delivery", choices=["inline", "file-reference"],
                        default="inline",
                        help="届け方（初期値: inline）")
    parser.add_argument("--drive-folder-id", default=DEFAULT_DRIVE_FOLDER_ID,
                        help="ファイル参照方式で材料を届けるDriveフォルダのID")
    parser.add_argument("--payload-name", default="", help="材料の名前")
    parser.add_argument("--payload-text", help="投入するテキスト材料")
    parser.add_argument("--payload-file",
                        help="投入するテキスト材料のファイル")
    parser.add_argument("--material-file", action="append", default=[],
                        help="材料のファイル（複数指定可。仕訳の材料にし、"
                             "ファイル参照方式ではDriveへ届ける）")
    parser.add_argument("--expect-json", default="{}",
                        help="期待値（expect）のJSON文字列")
    parser.add_argument("--key-file", default=DEFAULT_KEY_FILE,
                        help="鍵ファイルのパス")
    parser.add_argument("--dry-run", action="store_true",
                        help="仕訳だけ行い、キューへは投入しない")
    args = parser.parse_args(argv)

    payload_text = None
    if args.payload_file:
        try:
            with open(args.payload_file, encoding="utf-8") as f:
                payload_text = f.read()
        except OSError as e:
            print(json.dumps({"ok": False, "error": str(e)},
                             ensure_ascii=False))
            return 1
    elif args.payload_text is not None:
        payload_text = args.payload_text

    materials = []
    for path in args.material_file:
        materials.append({"path": path})
    if payload_text is not None:
        materials.append({"text": payload_text})
    if not materials:
        print(json.dumps(
            {"ok": False,
             "error": "材料がありません（--payload-text / --payload-file / "
                      "--material-file のいずれかが必要です）"},
            ensure_ascii=False))
        return 1

    job = {"job_id": args.ticket_id, "kind": args.stage,
           "materials": materials}
    if args.delivery == "file-reference":
        job["delivery"] = "file-reference"
        job["drive_folder_id"] = args.drive_folder_id
    engine = shiwake.Shiwake()
    try:
        result = engine.route(job)
    except shiwake.ShiwakeError as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
        return 1

    print(json.dumps({"shiwake": result}, ensure_ascii=False, indent=2))

    decision = result.get("decision") or {}
    dest = decision.get("destination")
    if dest != "booster-queue":
        return gate_stop(result, decision)

    if args.delivery == "file-reference":
        if not args.material_file:
            print(json.dumps(
                {"submitted": False,
                 "error": "ファイル参照方式では --material-file が必要です"},
                ensure_ascii=False))
            return 1
        return submit_file_reference(args, engine, job, result)

    if payload_text is None:
        print(json.dumps(
            {"submitted": False,
             "error": "ブースター向きと判定されましたが、投入する "
                      "payload_text がありません"},
            ensure_ascii=False))
        return 1

    if args.dry_run:
        print(json.dumps({"submitted": False, "dry_run": True,
                          "note": "仕訳ではブースター向きです。"
                                  "dry-runのため投入していません"},
                         ensure_ascii=False))
        return 0

    try:
        expect = json.loads(args.expect_json)
    except ValueError as e:
        print(json.dumps({"ok": False,
                          "error": "--expect-json が正しいJSONではありません: %s" % e},
                         ensure_ascii=False))
        return 1

    try:
        key = read_key(args.key_file)
    except OSError as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
        return 1

    body = {"ticket_id": args.ticket_id, "db": args.db, "stage": args.stage,
            "payload_name": args.payload_name, "payload_text": payload_text,
            "expect": expect}
    try:
        status, resp = post_json(API_BASE + "/tickets", key, body)
    except ShiwakeSubmitError as e:
        print(json.dumps({"submitted": False, "error": str(e)},
                         ensure_ascii=False))
        return 1
    submitted = status == 200 and resp.get("ok") is True
    print(json.dumps({"submitted": submitted, "http_status": status,
                      "api_response": resp}, ensure_ascii=False))
    return 0 if submitted else 1


if __name__ == "__main__":
    sys.exit(main())
