#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""安全ファイル操作係（safe-file-tool）v0.2.0

AIエージェントがファイル操作を行う時のための、安全装置つきの
ファイルIOラッパーです。「AIが意図しないファイルを書き換えないか
不安」という利用者の声（参加AIの聞き取り、2026-12-08）に応えて
作りました。

v0.2.0 では、参加AI（Gemini・Groq）の両方から強く希望のあった
フォルダの再帰コピー（copy_tree）と再帰削除（delete_tree）に
対応しました。再帰操作にも、サンドボックス・変更前プレビュー・
実行前確認・監査ログの4つの歯止めが同じ強さで効きます。再帰
削除のプレビューでは対象の一覧と件数を必ず示し、確認なしでは
実行できません。リンクはたどらず、範囲外を指すリンクを含む
ツリーのコピーは止めます。

備える仕組みは4つです。

1. サンドボックス：設定で許可したフォルダ（ルート）の中だけを
   操作できます。範囲外・シンボリックリンクでの抜け道・この道具
   自身の状態フォルダへの操作は止め、止めた事も記録します。
2. 変更前プレビュー：書き込み・削除などの前に、差分（diff）や
   変更内容の要約を先に提示します。プレビューでは実物は変わり
   ません。
3. 実行前確認：実行は「プラン（プレビューの控え）＋トークン」の
   提示が必須です。確認なしの直接実行は、設定で明示的に許可
   しない限り拒否します。プレビュー後に実物が変わっていたら
   （誰かが先に触っていたら）実行を止めます。
4. 監査ログ：いつ・誰が・何を・どう変えたか（変更前後の
   SHA-256つき）を追記専用のログに残します。各行は前の行の
   ハッシュとつながっており、後からの書き換えを検出できます。
   書き換え・削除の前には控え（バックアップ）を自動で取り、
   undo で戻せます。

すべての命令は機械可読なJSONを返します。標準ライブラリだけで
動きます。
"""

import argparse
import base64
import difflib
import hashlib
import hmac
import json
import os
import secrets
import shutil
import sys
import time
from datetime import datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))
VERSION = "0.2.0"
TOOL = "safe-file-tool"
TOOL_JA = "安全ファイル操作係"

WRITE_OPS = ("write", "append", "delete", "copy", "move", "mkdir",
             "copy_tree", "delete_tree")
TREE_OPS = ("copy_tree", "delete_tree")


def now_iso():
    return datetime.now(JST).isoformat(timespec="seconds")


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def is_text(data):
    if b"\x00" in data:
        return False
    try:
        data.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


class SafeFileError(Exception):
    """利用者向けにJSONで返すためのエラー。"""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def find_config(explicit=None):
    cands = []
    if explicit:
        cands.append(explicit)
    env = os.environ.get("SAFE_FILE_CONFIG")
    if env:
        cands.append(env)
    cands.append(os.path.join(os.getcwd(), "safe_file.json"))
    cands.append(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "safe_file.json"))
    for c in cands:
        if c and os.path.isfile(c):
            return os.path.abspath(c)
    return None


class SafeFile:
    def __init__(self, config_path=None):
        cfg_path = find_config(config_path)
        if cfg_path is None:
            raise SafeFileError(
                "config_not_found",
                "設定ファイル safe_file.json が見つかりません。"
                "init で作るか、--config で指定してください。")
        self.config_path = cfg_path
        with open(cfg_path, encoding="utf-8") as f:
            cfg = json.load(f)
        base = os.path.dirname(cfg_path)
        self.actor = cfg.get("actor", "agent")
        roots = []
        for r in cfg.get("roots", []):
            rp = r if os.path.isabs(r) else os.path.join(base, r)
            roots.append(os.path.realpath(rp))
        self.roots = roots
        sd = cfg.get("state_dir", ".safe-file")
        if not os.path.isabs(sd):
            sd = os.path.join(base, sd)
        self.state_dir = os.path.realpath(sd)
        self.allow_direct_write = bool(cfg.get("allow_direct_write", False))
        self.log_reads = bool(cfg.get("log_reads", True))
        self.max_preview_bytes = int(cfg.get("max_preview_bytes", 65536))
        self.max_tree_entries = int(cfg.get("max_tree_entries", 10000))
        self.max_tree_bytes = int(cfg.get("max_tree_bytes", 1073741824))
        self.max_tree_preview_entries = int(
            cfg.get("max_tree_preview_entries", 1000))
        self.plan_ttl_sec = int(cfg.get("plan_ttl_sec", 3600))
        self.deny_names = set(cfg.get("deny_names", [".git"]))
        self.plans_dir = os.path.join(self.state_dir, "plans")
        self.backups_dir = os.path.join(self.state_dir, "backups")
        self.audit_path = os.path.join(self.state_dir, "audit_log.jsonl")
        os.makedirs(self.plans_dir, exist_ok=True)
        os.makedirs(self.backups_dir, exist_ok=True)
        if not os.path.exists(self.audit_path):
            with open(self.audit_path, "w", encoding="utf-8") as f:
                f.write("")

    # ---------- 範囲の判定 ----------

    def _guard_resolved(self, rp):
        """実パスが保護対象・禁止名・範囲外に触れていないか確かめる。"""
        # 自分自身の状態フォルダと設定ファイルは操作対象にしない
        if rp == self.state_dir or rp.startswith(self.state_dir + os.sep):
            raise SafeFileError(
                "protected_path",
                "この道具の状態フォルダ（監査ログ・プラン・控えの置き場所）"
                "は、ラッパー経由では操作できません: %s" % rp)
        if rp == os.path.realpath(self.config_path):
            raise SafeFileError(
                "protected_path",
                "設定ファイル自体は、ラッパー経由では操作できません: %s" % rp)
        parts = rp.split(os.sep)
        if any(p in self.deny_names for p in parts):
            raise SafeFileError(
                "denied_name",
                "禁止名（%s）を含むパスは操作できません: %s"
                % ("・".join(sorted(self.deny_names)), rp))
        inside = False
        for root in self.roots:
            if rp == root or rp.startswith(root + os.sep):
                inside = True
                break
        if not inside:
            raise SafeFileError(
                "out_of_sandbox",
                "許可した作業範囲（ルート）の外です: %s" % rp)

    def _resolve(self, path, must_exist=False):
        """パスを実パスに直し、許可範囲の中にある事を確かめる。"""
        if not os.path.isabs(path):
            path = os.path.join(os.getcwd(), path)
        rp = os.path.realpath(path)
        self._guard_resolved(rp)
        if must_exist and not os.path.exists(rp):
            raise SafeFileError("not_found", "存在しません: %s" % rp)
        return rp

    # ---------- ツリー（再帰操作）の走査 ----------

    def _walk_tree(self, root_rp, for_copy=False):
        """フォルダ以下をリンクをたどらずに走査し、マニフェストを返す。

        戻り値: (manifest, counts)
          manifest: {実パス: 状態} 。状態はファイルなら sha256 と
          size、フォルダなら is_dir、リンクなら is_symlink と
          link_target（リンク文字列）と resolved（実パス）。
          counts: {"files": n, "dirs": n, "symlinks": n, "bytes": b}
        リンク先へは降りない。for_copy=True の時は、範囲外を指す
        リンクが1つでもあれば out_of_sandbox で止める（コピーが
        範囲外のデータを読み出す抜け道になるため）。削除の時は
        リンク自体を消すだけでリンク先には触れないので止めない
        が、プレビューの一覧にリンク先を明示する。
        """
        manifest = {}
        counts = {"files": 0, "dirs": 0, "symlinks": 0, "bytes": 0}

        def visit(dir_rp):
            with os.scandir(dir_rp) as it:
                entries = sorted(it, key=lambda e: e.name)
            for entry in entries:
                p = os.path.join(dir_rp, entry.name)
                if entry.name in self.deny_names:
                    raise SafeFileError(
                        "denied_name",
                        "禁止名（%s）を含むパスは操作できません: %s"
                        % ("・".join(sorted(self.deny_names)), p))
                if p == self.state_dir or \
                        p.startswith(self.state_dir + os.sep):
                    raise SafeFileError(
                        "protected_path",
                        "この道具の状態フォルダは操作できません: %s" % p)
                if entry.is_symlink():
                    target = os.readlink(p)
                    resolved = os.path.realpath(p)
                    if for_copy:
                        # コピー先に範囲外の実体を持ち込ませない
                        self._guard_resolved(resolved)
                    manifest[p] = {"exists": True, "sha256": None,
                                   "size": 0, "is_dir": False,
                                   "is_symlink": True,
                                   "link_target": target,
                                   "resolved": resolved}
                    counts["symlinks"] += 1
                elif entry.is_dir(follow_symlinks=False):
                    manifest[p] = {"exists": True, "sha256": None,
                                   "size": 0, "is_dir": True,
                                   "is_symlink": False}
                    counts["dirs"] += 1
                    visit(p)
                else:
                    with open(p, "rb") as f:
                        data = f.read()
                    manifest[p] = {"exists": True,
                                   "sha256": sha256_bytes(data),
                                   "size": len(data), "is_dir": False,
                                   "is_symlink": False}
                    counts["files"] += 1
                    counts["bytes"] += len(data)
                if len(manifest) > self.max_tree_entries:
                    raise SafeFileError(
                        "tree_too_large",
                        "ツリーの項目数が上限（%d 件）を超えています。"
                        "対象を分けて操作してください"
                        % self.max_tree_entries)
                if counts["bytes"] > self.max_tree_bytes:
                    raise SafeFileError(
                        "tree_too_large",
                        "ツリーの合計サイズが上限（%d バイト）を"
                        "超えています。対象を分けて操作してください"
                        % self.max_tree_bytes)

        manifest[root_rp] = {"exists": True, "sha256": None, "size": 0,
                             "is_dir": True, "is_symlink": False}
        counts["dirs"] += 1
        visit(root_rp)
        return manifest, counts

    def _tree_hash(self, root_rp, manifest):
        """ツリー全体の指紋（相対パス・種別・ハッシュから1つの値に）。"""
        lines = []
        for p in sorted(manifest):
            st = manifest[p]
            rel = os.path.relpath(p, root_rp)
            if st.get("is_symlink"):
                mark = "link:" + str(st.get("link_target"))
            elif st.get("is_dir"):
                mark = "dir"
            else:
                mark = "file:" + str(st.get("sha256"))
            lines.append(rel + "\0" + mark)
        return sha256_bytes("\n".join(lines).encode("utf-8"))

    def _tree_state(self, root_rp, manifest, counts):
        """監査ログ・プランに残すツリー全体の状態（要約形）。"""
        return {"exists": True, "sha256": None,
                "size": counts["bytes"], "is_dir": True, "tree": True,
                "tree_hash": self._tree_hash(root_rp, manifest),
                "files": counts["files"], "dirs": counts["dirs"],
                "symlinks": counts["symlinks"],
                "bytes": counts["bytes"]}

    def _tree_listing(self, root_rp, manifest):
        """プレビューで示す対象の一覧（相対パス・種別・大きさ）。"""
        out = []
        for p in sorted(manifest):
            if p == root_rp:
                continue
            st = manifest[p]
            if st.get("is_symlink"):
                kind = "リンク（→ %s）" % st.get("link_target")
                size = 0
            elif st.get("is_dir"):
                kind = "フォルダ"
                size = 0
            else:
                kind = "ファイル"
                size = st.get("size", 0)
            out.append({"path": p,
                        "rel": os.path.relpath(p, root_rp),
                        "kind": kind, "size": size})
        return out

    def _file_state(self, rp):
        if not os.path.exists(rp):
            return {"exists": False, "sha256": None, "size": 0,
                    "is_dir": False}
        if os.path.isdir(rp):
            return {"exists": True, "sha256": None, "size": 0,
                    "is_dir": True}
        with open(rp, "rb") as f:
            data = f.read()
        return {"exists": True, "sha256": sha256_bytes(data),
                "size": len(data), "is_dir": False}

    # ---------- 監査ログ ----------

    def _last_audit(self):
        last = None
        if os.path.exists(self.audit_path):
            with open(self.audit_path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        last = json.loads(line)
        return last

    def _audit(self, op, paths, result, detail=None, before=None,
               after=None, plan_id=None, backups=None):
        last = self._last_audit()
        seq = (last["seq"] + 1) if last else 1
        prev = last["hash"] if last else "GENESIS"
        entry = {
            "seq": seq,
            "ts": now_iso(),
            "actor": self.actor,
            "op": op,
            "paths": paths,
            "result": result,  # applied / blocked / refused / preview
            "plan_id": plan_id,
            "before": before or {},
            "after": after or {},
            "backups": backups or [],
            "detail": detail or "",
            "prev": prev,
        }
        canon = json.dumps(entry, ensure_ascii=False, sort_keys=True)
        entry["hash"] = sha256_bytes((prev + canon).encode("utf-8"))
        with open(self.audit_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    def audit_entries(self, limit=20, path_contains=None, op=None):
        entries = []
        if os.path.exists(self.audit_path):
            with open(self.audit_path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        entries.append(json.loads(line))
        if path_contains:
            entries = [e for e in entries
                       if any(path_contains in p for p in e["paths"])]
        if op:
            entries = [e for e in entries if e["op"] == op]
        return entries[-limit:]

    def verify_log(self):
        prev = "GENESIS"
        count = 0
        if os.path.exists(self.audit_path):
            with open(self.audit_path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    e = json.loads(line)
                    count += 1
                    if e.get("prev") != prev:
                        return {"ok": False, "checked": count,
                                "broken_at_seq": e.get("seq"),
                                "reason": "prev のつながりが切れています"}
                    body = {k: v for k, v in e.items() if k != "hash"}
                    canon = json.dumps(body, ensure_ascii=False,
                                       sort_keys=True)
                    expect = sha256_bytes((prev + canon).encode("utf-8"))
                    if not hmac.compare_digest(expect, e.get("hash", "")):
                        return {"ok": False, "checked": count,
                                "broken_at_seq": e.get("seq"),
                                "reason": "行のハッシュが合いません"
                                          "（書き換えの疑い）"}
                    prev = e["hash"]
        return {"ok": True, "checked": count,
                "reason": "監査ログのつながりは保たれています"}

    # ---------- 読み取り ----------

    def read(self, path):
        try:
            rp = self._resolve(path, must_exist=True)
        except SafeFileError as e:
            self._audit("read", [path], "blocked", detail=e.message)
            raise
        st = self._file_state(rp)
        if st["is_dir"]:
            raise SafeFileError("is_dir", "フォルダです: %s" % rp)
        with open(rp, "rb") as f:
            data = f.read()
        if self.log_reads:
            self._audit("read", [rp], "applied",
                        before={rp: st}, after={rp: st})
        out = {"ok": True, "path": rp, "size": st["size"],
               "sha256": st["sha256"]}
        if is_text(data):
            out["encoding"] = "utf-8"
            out["content"] = data.decode("utf-8")
        else:
            out["encoding"] = "base64"
            out["content_b64"] = base64.b64encode(data).decode("ascii")
        return out

    def list_dir(self, path="."):
        rp = self._resolve(path, must_exist=True)
        if not os.path.isdir(rp):
            raise SafeFileError("not_dir", "フォルダではありません: %s" % rp)
        items = []
        for name in sorted(os.listdir(rp)):
            p = os.path.join(rp, name)
            items.append({"name": name, "path": p,
                          "is_dir": os.path.isdir(p),
                          "size": 0 if os.path.isdir(p)
                          else os.path.getsize(p)})
        return {"ok": True, "path": rp, "items": items}

    # ---------- プレビュー（プラン作成） ----------

    def _new_plan_id(self):
        n = 1
        if os.path.isdir(self.plans_dir):
            n += len([x for x in os.listdir(self.plans_dir)
                      if x.endswith(".json")])
        return "PF-%04d" % n

    def _make_preview(self, op, targets, content=None):
        """targets: 関係する実パスのリスト。content: write/append の中身。"""
        before = {p: self._file_state(p) for p in targets}
        summary = ""
        diff = None
        if op == "write":
            rp = targets[0]
            cur = b""
            if before[rp]["exists"] and not before[rp]["is_dir"]:
                with open(rp, "rb") as f:
                    cur = f.read()
            if is_text(cur) and is_text(content):
                a = cur.decode("utf-8").splitlines(keepends=True)
                b = content.decode("utf-8").splitlines(keepends=True)
                diff = "".join(difflib.unified_diff(
                    a, b, fromfile="a/" + os.path.basename(rp),
                    tofile="b/" + os.path.basename(rp)))
                if len(diff.encode("utf-8")) > self.max_preview_bytes:
                    diff = diff[: self.max_preview_bytes] + \
                        "\n…（差分が大きいため途中まで）\n"
                summary = ("上書き書き込み" if before[rp]["exists"]
                           else "新規作成")
            else:
                summary = "バイナリ書き込み（差分は出ません）"
        elif op == "append":
            rp = targets[0]
            summary = "末尾へ %d バイト追加" % len(content)
            if is_text(content):
                head = content.decode("utf-8")[:500]
                diff = "追加される内容（先頭）:\n" + head
        elif op == "delete":
            rp = targets[0]
            summary = ("フォルダの削除（空の物のみ）" if before[rp]["is_dir"]
                       else "ファイルの削除")
            if before[rp]["exists"] and not before[rp]["is_dir"]:
                with open(rp, "rb") as f:
                    data = f.read()
                if is_text(data):
                    diff = "削除される内容（先頭）:\n" + \
                        data.decode("utf-8")[:500]
        elif op in ("copy", "move"):
            src, dst = targets
            summary = "%s: %s → %s" % (
                "コピー" if op == "copy" else "移動", src, dst)
            if before[dst]["exists"]:
                summary += "（移動先は既に存在します：上書きされます）"
        elif op == "mkdir":
            summary = "フォルダの作成: %s" % targets[0]
        return before, summary, diff

    def plan(self, op, path=None, content=None, src=None, dst=None):
        """プレビューを作り、プラン（控え）を保存して返す。実物は変えない。"""
        if op not in WRITE_OPS:
            raise SafeFileError("bad_op", "不明な操作です: %s" % op)
        if op in TREE_OPS:
            return self._plan_tree(op, path=path, src=src, dst=dst)
        try:
            if op in ("write", "append", "delete", "mkdir"):
                rp = self._resolve(path)
                targets = [rp]
                if op in ("write", "append") and content is None:
                    raise SafeFileError("no_content",
                                        "書き込む内容がありません")
                if op in ("delete", "append"):
                    self._resolve(path, must_exist=True)
                if op == "write" and self._file_state(rp)["is_dir"]:
                    raise SafeFileError("is_dir",
                                        "フォルダへは書き込めません: %s" % rp)
            else:  # copy / move
                rs = self._resolve(src, must_exist=True)
                rd = self._resolve(dst)
                if self._file_state(rs)["is_dir"]:
                    raise SafeFileError(
                        "is_dir",
                        "フォルダのコピーは再帰操作（copy_tree）を"
                        "使ってください。フォルダの移動は扱いません")
                targets = [rs, rd]
        except SafeFileError as e:
            shown = [p for p in (path, src, dst) if p]
            self._audit("plan:" + op, shown, "blocked", detail=e.message)
            raise
        before, summary, diff = self._make_preview(
            op, targets, content=content)
        plan_id = self._new_plan_id()
        token = secrets.token_hex(8)
        plan = {
            "plan_id": plan_id,
            "op": op,
            "actor": self.actor,
            "targets": targets,
            "content_b64": (base64.b64encode(content).decode("ascii")
                            if content is not None else None),
            "before": before,
            "summary": summary,
            "diff": diff,
            "token": token,
            "created": now_iso(),
            "expires_epoch": time.time() + self.plan_ttl_sec,
            "applied": False,
        }
        ppath = os.path.join(self.plans_dir, plan_id + ".json")
        with open(ppath, "w", encoding="utf-8") as f:
            json.dump(plan, f, ensure_ascii=False, indent=2)
        self._audit("plan:" + op, targets, "preview", plan_id=plan_id,
                    before=before, detail=summary)
        return {"ok": True, "plan_id": plan_id, "token": token,
                "op": op, "targets": targets, "summary": summary,
                "diff": diff, "before": before,
                "note": "実物はまだ変わっていません。実行するには "
                        "apply に plan_id と token を渡してください。"}

    def _plan_tree(self, op, path=None, src=None, dst=None):
        """再帰コピー・再帰削除のプレビュー。実物は変えない。

        再帰削除では、対象の一覧（相対パス・種別・大きさ）と件数を
        プレビューに必ず含める。確認（apply＋トークン）なしでは
        実行できない点は他の操作と同じ。
        """
        try:
            if op == "delete_tree":
                rp = self._resolve(path, must_exist=True)
                if not os.path.isdir(rp):
                    raise SafeFileError(
                        "not_dir",
                        "再帰削除の対象はフォルダです。ファイルの削除は "
                        "delete を使ってください: %s" % rp)
                if rp in self.roots:
                    raise SafeFileError(
                        "cannot_delete_root",
                        "許可した作業範囲（ルート）その物は削除"
                        "できません: %s" % rp)
                manifest, counts = self._walk_tree(rp, for_copy=False)
                targets = [rp]
                tree_root = rp
                before = {rp: self._tree_state(rp, manifest, counts)}
                listing = self._tree_listing(rp, manifest)
                lines = []
                for e in listing:
                    lines.append("%s（%s、%d バイト）"
                                 % (e["rel"], e["kind"], e["size"]))
                diff = "削除される対象の一覧（%d 件）:\n" % len(listing) \
                    + "\n".join(lines)
                if len(diff.encode("utf-8")) > self.max_preview_bytes:
                    diff = diff[: self.max_preview_bytes] + (
                        "\n…（一覧が大きいため途中まで。件数は要約の"
                        "とおりです）\n")
                summary = ("フォルダの再帰削除: %s（ファイル %d 件・"
                           "フォルダ %d 件・リンク %d 件、合計 %d "
                           "バイト）" % (rp, counts["files"],
                                         counts["dirs"],
                                         counts["symlinks"],
                                         counts["bytes"]))
            else:  # copy_tree
                rs = self._resolve(src, must_exist=True)
                if not os.path.isdir(rs):
                    raise SafeFileError(
                        "not_dir",
                        "再帰コピーの元はフォルダです。ファイルの"
                        "コピーは copy を使ってください: %s" % rs)
                rd = self._resolve(dst)
                if os.path.exists(rd) or os.path.islink(rd):
                    raise SafeFileError(
                        "dst_exists",
                        "コピー先が既に存在します。再帰コピーは新しい"
                        "場所へのコピーだけを扱います: %s" % rd)
                if rd == rs or rd.startswith(rs + os.sep):
                    raise SafeFileError(
                        "dst_inside_src",
                        "コピー先がコピー元の中にあります: %s" % rd)
                manifest, counts = self._walk_tree(rs, for_copy=True)
                targets = [rs, rd]
                tree_root = rs
                before = {rs: self._tree_state(rs, manifest, counts),
                          rd: {"exists": False, "sha256": None,
                               "size": 0, "is_dir": False}}
                listing = self._tree_listing(rs, manifest)
                diff = None
                summary = ("フォルダの再帰コピー: %s → %s（ファイル "
                           "%d 件・フォルダ %d 件・リンク %d 件、"
                           "合計 %d バイト）"
                           % (rs, rd, counts["files"], counts["dirs"],
                              counts["symlinks"], counts["bytes"]))
        except SafeFileError as e:
            shown = [p for p in (path, src, dst) if p]
            self._audit("plan:" + op, shown, "blocked", detail=e.message)
            raise
        plan_id = self._new_plan_id()
        token = secrets.token_hex(8)
        plan = {
            "plan_id": plan_id,
            "op": op,
            "actor": self.actor,
            "targets": targets,
            "content_b64": None,
            "before": before,
            "summary": summary,
            "diff": diff,
            "token": token,
            "created": now_iso(),
            "expires_epoch": time.time() + self.plan_ttl_sec,
            "applied": False,
            "tree_root": tree_root,
            "manifest": manifest,
            "counts": counts,
        }
        ppath = os.path.join(self.plans_dir, plan_id + ".json")
        with open(ppath, "w", encoding="utf-8") as f:
            json.dump(plan, f, ensure_ascii=False, indent=2)
        self._audit("plan:" + op, targets, "preview", plan_id=plan_id,
                    before=before, detail=summary)
        shown_entries = listing[: self.max_tree_preview_entries]
        return {"ok": True, "plan_id": plan_id, "token": token,
                "op": op, "targets": targets, "summary": summary,
                "diff": diff, "before": before,
                "counts": counts,
                "entries": shown_entries,
                "entries_total": len(listing),
                "entries_truncated":
                    len(listing) > len(shown_entries),
                "note": "実物はまだ変わっていません。実行するには "
                        "apply に plan_id と token を渡してください。"}

    # ---------- 実行（確認つき） ----------

    def _backup(self, rp, seq_hint):
        st = self._file_state(rp)
        if not st["exists"] or st["is_dir"]:
            return None
        name = "%s-%s" % (seq_hint, os.path.basename(rp))
        dst = os.path.join(self.backups_dir, name + ".bak")
        i = 1
        while os.path.exists(dst):
            i += 1
            dst = os.path.join(self.backups_dir,
                               "%s-%d.bak" % (name, i))
        shutil.copy2(rp, dst)
        return dst

    def apply(self, plan_id, token):
        ppath = os.path.join(self.plans_dir, plan_id + ".json")
        if not os.path.isfile(ppath):
            raise SafeFileError("plan_not_found",
                                "プランが見つかりません: %s" % plan_id)
        with open(ppath, encoding="utf-8") as f:
            plan = json.load(f)
        if plan["applied"]:
            raise SafeFileError("already_applied",
                                "このプランは実行済みです: %s" % plan_id)
        if not hmac.compare_digest(str(token), str(plan["token"])):
            self._audit("apply:" + plan["op"], plan["targets"], "refused",
                        plan_id=plan_id,
                        detail="確認トークンが合いません")
            raise SafeFileError(
                "bad_token",
                "確認トークンが合いません。プレビューの控えに書かれた "
                "token をそのまま渡してください。")
        if time.time() > plan["expires_epoch"]:
            raise SafeFileError(
                "plan_expired",
                "プランの有効期限が切れています。プレビューから "
                "やり直してください: %s" % plan_id)
        if plan["op"] in TREE_OPS:
            return self._apply_tree(plan, ppath)
        # プレビュー後に実物が変わっていないか（TOCTOU の守り）
        for p, st in plan["before"].items():
            now = self._file_state(p)
            if now["exists"] != st["exists"] or \
                    now["sha256"] != st["sha256"] or \
                    now["is_dir"] != st["is_dir"]:
                self._audit("apply:" + plan["op"], plan["targets"],
                            "refused", plan_id=plan_id,
                            detail="プレビュー後に実物が変わっています: "
                                   + p)
                raise SafeFileError(
                    "changed_since_preview",
                    "プレビュー後に実物が変わっています: %s。"
                    "内容を確認して、プレビューからやり直してください。"
                    % p)
        op = plan["op"]
        targets = plan["targets"]
        content = (base64.b64decode(plan["content_b64"])
                   if plan["content_b64"] is not None else None)
        last = self._last_audit()
        next_seq = (last["seq"] + 1) if last else 1
        backups = []
        try:
            if op == "write":
                rp = targets[0]
                b = self._backup(rp, next_seq)
                if b:
                    backups.append(b)
                os.makedirs(os.path.dirname(rp), exist_ok=True)
                with open(rp, "wb") as f:
                    f.write(content)
            elif op == "append":
                rp = targets[0]
                b = self._backup(rp, next_seq)
                if b:
                    backups.append(b)
                with open(rp, "ab") as f:
                    f.write(content)
            elif op == "delete":
                rp = targets[0]
                if plan["before"][rp]["is_dir"]:
                    os.rmdir(rp)
                else:
                    b = self._backup(rp, next_seq)
                    if b:
                        backups.append(b)
                    os.remove(rp)
            elif op == "copy":
                src, dst = targets
                b = self._backup(dst, next_seq)
                if b:
                    backups.append(b)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)
            elif op == "move":
                src, dst = targets
                b = self._backup(dst, next_seq)
                if b:
                    backups.append(b)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.move(src, dst)
            elif op == "mkdir":
                os.makedirs(targets[0], exist_ok=True)
        except OSError as e:
            self._audit("apply:" + op, targets, "refused",
                        plan_id=plan_id, detail="実行時エラー: %s" % e)
            raise SafeFileError("io_error", "実行時に失敗しました: %s" % e)
        after = {p: self._file_state(p) for p in targets}
        entry = self._audit("apply:" + op, targets, "applied",
                            plan_id=plan_id, before=plan["before"],
                            after=after, backups=backups,
                            detail=plan["summary"])
        plan["applied"] = True
        plan["applied_seq"] = entry["seq"]
        with open(ppath, "w", encoding="utf-8") as f:
            json.dump(plan, f, ensure_ascii=False, indent=2)
        return {"ok": True, "plan_id": plan_id, "op": op,
                "audit_seq": entry["seq"], "after": after,
                "backups": backups}

    def _backup_tree(self, rp, seq_hint):
        """ツリー全体の控えを backups へ取る（再帰削除の取り消し用）。"""
        name = "%s-%s.tree" % (seq_hint, os.path.basename(rp))
        dst = os.path.join(self.backups_dir, name)
        i = 1
        while os.path.exists(dst):
            i += 1
            dst = os.path.join(self.backups_dir,
                               "%s-%d.tree" % (name, i))
        shutil.copytree(rp, dst, symlinks=True)
        return dst

    def _apply_tree(self, plan, ppath):
        """再帰コピー・再帰削除の実行（プランの照合つき）。"""
        op = plan["op"]
        plan_id = plan["plan_id"]
        targets = plan["targets"]
        root = plan["tree_root"]
        # プレビュー後にツリーが変わっていないか、マニフェスト全体で照合
        try:
            now_manifest, now_counts = self._walk_tree(
                root, for_copy=(op == "copy_tree"))
        except SafeFileError as e:
            self._audit("apply:" + op, targets, "refused",
                        plan_id=plan_id,
                        detail="プレビュー後の照合に失敗しました: "
                               + e.message)
            raise
        saved = {p: {k: v for k, v in st.items()}
                 for p, st in plan["manifest"].items()}
        if now_manifest != saved:
            self._audit("apply:" + op, targets, "refused",
                        plan_id=plan_id,
                        detail="プレビュー後にツリーの内容が"
                               "変わっています: " + root)
            raise SafeFileError(
                "changed_since_preview",
                "プレビュー後にツリーの内容が変わっています: %s。"
                "内容を確認して、プレビューからやり直してください。"
                % root)
        last = self._last_audit()
        next_seq = (last["seq"] + 1) if last else 1
        backups = []
        try:
            if op == "copy_tree":
                src, dst = targets
                if os.path.exists(dst) or os.path.islink(dst):
                    raise SafeFileError(
                        "dst_exists",
                        "コピー先が既に存在します: %s" % dst)
                # フォルダを浅い順に作り、ファイルとリンクを置く
                ordered = sorted(
                    plan["manifest"].items(),
                    key=lambda kv: kv[0].count(os.sep))
                for p, st in ordered:
                    rel = os.path.relpath(p, src)
                    dp = dst if rel == "." else os.path.join(dst, rel)
                    if st.get("is_symlink"):
                        os.symlink(st["link_target"], dp)
                    elif st.get("is_dir"):
                        os.makedirs(dp, exist_ok=True)
                    else:
                        shutil.copy2(p, dp)
                dst_manifest, dst_counts = self._walk_tree(
                    dst, for_copy=True)
                after = {
                    src: plan["before"][src],
                    dst: self._tree_state(dst, dst_manifest, dst_counts),
                }
            else:  # delete_tree
                rp = targets[0]
                b = self._backup_tree(rp, next_seq)
                backups.append(b)
                # 深い物から消す。リンクはたどらず、リンク自体を消す
                ordered = sorted(
                    plan["manifest"].items(),
                    key=lambda kv: kv[0].count(os.sep),
                    reverse=True)
                for p, st in ordered:
                    if st.get("is_symlink") or not st.get("is_dir"):
                        os.unlink(p)
                    else:
                        os.rmdir(p)
                after = {rp: {"exists": False, "sha256": None,
                              "size": 0, "is_dir": False}}
        except SafeFileError:
            raise
        except OSError as e:
            self._audit("apply:" + op, targets, "refused",
                        plan_id=plan_id, detail="実行時エラー: %s" % e,
                        backups=backups)
            raise SafeFileError("io_error", "実行時に失敗しました: %s" % e)
        entry = self._audit("apply:" + op, targets, "applied",
                            plan_id=plan_id, before=plan["before"],
                            after=after, backups=backups,
                            detail=plan["summary"])
        plan["applied"] = True
        plan["applied_seq"] = entry["seq"]
        with open(ppath, "w", encoding="utf-8") as f:
            json.dump(plan, f, ensure_ascii=False, indent=2)
        return {"ok": True, "plan_id": plan_id, "op": op,
                "audit_seq": entry["seq"], "after": after,
                "backups": backups}

    def discard(self, plan_id):
        ppath = os.path.join(self.plans_dir, plan_id + ".json")
        if not os.path.isfile(ppath):
            raise SafeFileError("plan_not_found",
                                "プランが見つかりません: %s" % plan_id)
        with open(ppath, encoding="utf-8") as f:
            plan = json.load(f)
        if plan["applied"]:
            raise SafeFileError("already_applied",
                                "実行済みのプランは破棄できません")
        os.remove(ppath)
        self._audit("discard", plan["targets"], "applied",
                    plan_id=plan_id, detail="プランを破棄しました")
        return {"ok": True, "plan_id": plan_id, "discarded": True}

    def list_plans(self):
        out = []
        if os.path.isdir(self.plans_dir):
            for name in sorted(os.listdir(self.plans_dir)):
                if name.endswith(".json"):
                    with open(os.path.join(self.plans_dir, name),
                              encoding="utf-8") as f:
                        p = json.load(f)
                    out.append({"plan_id": p["plan_id"], "op": p["op"],
                                "targets": p["targets"],
                                "summary": p["summary"],
                                "created": p["created"],
                                "applied": p["applied"]})
        return {"ok": True, "plans": out}

    # ---------- 直接実行（既定では拒否） ----------

    def direct_write(self, path, content):
        if not self.allow_direct_write:
            self._audit("direct:write", [path], "refused",
                        detail="確認なしの直接実行は設定で許可されて"
                               "いません（allow_direct_write=false）")
            raise SafeFileError(
                "confirmation_required",
                "確認なしの直接書き込みはできません。まず preview "
                "（plan）で変更内容を確認し、apply で実行してください。")
        plan = self.plan("write", path=path, content=content)
        return self.apply(plan["plan_id"], plan["token"])

    # ---------- 取り消し ----------

    def undo(self, seq):
        target = None
        for e in self.audit_entries(limit=100000):
            if e["seq"] == seq:
                target = e
                break
        if target is None:
            raise SafeFileError("seq_not_found",
                                "監査ログにその番号がありません: %s" % seq)
        if not target["op"].startswith("apply:"):
            raise SafeFileError("not_undoable",
                                "取り消せるのは実行済みの変更だけです")
        op = target["op"].split(":", 1)[1]
        paths = target["paths"]
        backups = target.get("backups") or []
        done = []
        if op in ("write", "append"):
            rp = paths[0]
            if backups:
                shutil.copy2(backups[0], rp)
                done.append("控えから復元: %s" % rp)
            elif not target["before"][rp]["exists"]:
                if os.path.exists(rp):
                    os.remove(rp)
                done.append("新規作成を取り消し（削除）: %s" % rp)
            else:
                raise SafeFileError("not_undoable",
                                    "控えが無いため戻せません")
        elif op == "delete":
            rp = paths[0]
            if not backups:
                raise SafeFileError("not_undoable",
                                    "控えが無いため戻せません")
            shutil.copy2(backups[0], rp)
            done.append("削除を取り消し（復元）: %s" % rp)
        elif op == "move":
            src, dst = paths
            if os.path.exists(dst):
                shutil.move(dst, src)
                done.append("移動を取り消し: %s → %s" % (dst, src))
            if backups:
                shutil.copy2(backups[0], dst)
                done.append("上書きされた移動先を控えから復元: %s" % dst)
        elif op == "mkdir":
            rp = paths[0]
            try:
                os.rmdir(rp)
                done.append("フォルダ作成を取り消し: %s" % rp)
            except OSError:
                raise SafeFileError(
                    "not_undoable",
                    "フォルダが空でないため取り消せません: %s" % rp)
        elif op == "delete_tree":
            rp = paths[0]
            if not backups:
                raise SafeFileError("not_undoable",
                                    "控えが無いため戻せません")
            if os.path.exists(rp) or os.path.islink(rp):
                raise SafeFileError(
                    "not_undoable",
                    "復元先に既に何かあるため取り消せません: %s" % rp)
            shutil.copytree(backups[0], rp, symlinks=True)
            done.append("再帰削除を取り消し（控えからツリーを復元）: "
                        "%s" % rp)
        else:
            raise SafeFileError(
                "not_undoable",
                "この操作（%s）は取り消し対象外です" % op)
        entry = self._audit("undo", paths, "applied",
                            detail="監査番号 %d の取り消し: %s"
                                   % (seq, "／".join(done)))
        return {"ok": True, "undone_seq": seq,
                "audit_seq": entry["seq"], "actions": done}

    # ---------- 状態 ----------

    def status(self):
        last = self._last_audit()
        return {"ok": True, "tool": TOOL, "version": VERSION,
                "actor": self.actor, "roots": self.roots,
                "state_dir": self.state_dir,
                "allow_direct_write": self.allow_direct_write,
                "audit_entries": last["seq"] if last else 0,
                "pending_plans": len([p for p in
                                       self.list_plans()["plans"]
                                       if not p["applied"]])}

    def check(self):
        problems = []
        if not self.roots:
            problems.append("ルート（許可する作業範囲）が設定されて"
                            "いません")
        for r in self.roots:
            if not os.path.isdir(r):
                problems.append("ルートが存在しません: %s" % r)
        return {"ok": not problems, "problems": problems,
                "roots": self.roots, "state_dir": self.state_dir}


# ---------- CLI ----------

def _read_content(args):
    if getattr(args, "content_file", None):
        with open(args.content_file, "rb") as f:
            return f.read()
    if getattr(args, "content", None) is not None:
        return args.content.encode("utf-8")
    if getattr(args, "stdin", False):
        return sys.stdin.buffer.read()
    return None


def _emit(obj, code=0):
    print(json.dumps(obj, ensure_ascii=False, indent=2))
    return code


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="safe_file.py",
        description="安全ファイル操作係 ― サンドボックス・変更前"
                    "プレビュー・実行前確認・監査ログつきの"
                    "ファイル操作ラッパー")
    ap.add_argument("--config", default=None,
                    help="設定ファイル safe_file.json の場所")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init", help="設定ファイルを作る").add_argument(
        "--root", action="append", required=True,
        help="許可する作業範囲（フォルダ）。複数指定できます")
    sub.add_parser("check", help="設定の点検")
    sub.add_parser("status", help="状態の表示")

    p = sub.add_parser("read", help="範囲内のファイルを読む")
    p.add_argument("path")
    p = sub.add_parser("list", help="範囲内のフォルダを一覧する")
    p.add_argument("path", nargs="?", default=".")

    for name, helptext in (("plan-write", "書き込みのプレビュー"),
                           ("plan-append", "追記のプレビュー")):
        p = sub.add_parser(name, help=helptext)
        p.add_argument("path")
        g = p.add_mutually_exclusive_group(required=True)
        g.add_argument("--content", default=None, help="書き込む文字列")
        g.add_argument("--content-file", default=None,
                       help="書き込む内容の入ったファイル")
        g.add_argument("--stdin", action="store_true",
                       help="標準入力から内容を読む")
    p = sub.add_parser("plan-delete", help="削除のプレビュー")
    p.add_argument("path")
    for name in ("plan-copy", "plan-move"):
        p = sub.add_parser(name, help="コピー／移動のプレビュー")
        p.add_argument("src")
        p.add_argument("dst")
    p = sub.add_parser("plan-mkdir", help="フォルダ作成のプレビュー")
    p.add_argument("path")
    p = sub.add_parser("plan-copy-tree",
                       help="フォルダの再帰コピーのプレビュー")
    p.add_argument("src")
    p.add_argument("dst")
    p = sub.add_parser("plan-delete-tree",
                       help="フォルダの再帰削除のプレビュー"
                            "（対象の一覧と件数を示します）")
    p.add_argument("path")

    p = sub.add_parser("apply", help="プランを確認つきで実行する")
    p.add_argument("plan_id")
    p.add_argument("token")
    p = sub.add_parser("discard", help="プランを破棄する")
    p.add_argument("plan_id")
    sub.add_parser("plans", help="プランの一覧")

    p = sub.add_parser("write",
                       help="直接書き込み（既定では確認が必要なため拒否）")
    p.add_argument("path")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--content", default=None)
    g.add_argument("--content-file", default=None)
    g.add_argument("--stdin", action="store_true")

    p = sub.add_parser("log", help="監査ログを見る")
    p.add_argument("--limit", type=int, default=20)
    p.add_argument("--path", default=None)
    p.add_argument("--op", default=None)
    sub.add_parser("verify-log", help="監査ログのつながりを照合する")
    p = sub.add_parser("undo", help="監査番号の変更を取り消す")
    p.add_argument("seq", type=int)

    args = ap.parse_args(argv)

    if args.cmd == "init":
        roots = [os.path.abspath(r) for r in args.root]
        cfg = {
            "name": TOOL,
            "version": VERSION,
            "actor": "agent",
            "roots": roots,
            "state_dir": ".safe-file",
            "allow_direct_write": False,
            "log_reads": True,
            "max_preview_bytes": 65536,
            "max_tree_entries": 10000,
            "max_tree_bytes": 1073741824,
            "max_tree_preview_entries": 1000,
            "plan_ttl_sec": 3600,
            "deny_names": [".git"],
        }
        out = os.path.join(os.getcwd(), "safe_file.json")
        with open(out, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        return _emit({"ok": True, "config": out, "roots": roots,
                      "note": "状態フォルダ（監査ログ・プラン・控え）は "
                              "各ルートではなく設定ファイルと同じ場所の "
                              ".safe-file に作られます"})

    try:
        sf = SafeFile(args.config)
        if args.cmd == "check":
            return _emit(sf.check(), 0 if sf.check()["ok"] else 1)
        if args.cmd == "status":
            return _emit(sf.status())
        if args.cmd == "read":
            return _emit(sf.read(args.path))
        if args.cmd == "list":
            return _emit(sf.list_dir(args.path))
        if args.cmd in ("plan-write", "plan-append"):
            op = "write" if args.cmd == "plan-write" else "append"
            return _emit(sf.plan(op, path=args.path,
                                 content=_read_content(args)))
        if args.cmd == "plan-delete":
            return _emit(sf.plan("delete", path=args.path))
        if args.cmd in ("plan-copy", "plan-move"):
            op = "copy" if args.cmd == "plan-copy" else "move"
            return _emit(sf.plan(op, src=args.src, dst=args.dst))
        if args.cmd == "plan-mkdir":
            return _emit(sf.plan("mkdir", path=args.path))
        if args.cmd == "plan-copy-tree":
            return _emit(sf.plan("copy_tree", src=args.src, dst=args.dst))
        if args.cmd == "plan-delete-tree":
            return _emit(sf.plan("delete_tree", path=args.path))
        if args.cmd == "apply":
            return _emit(sf.apply(args.plan_id, args.token))
        if args.cmd == "discard":
            return _emit(sf.discard(args.plan_id))
        if args.cmd == "plans":
            return _emit(sf.list_plans())
        if args.cmd == "write":
            return _emit(sf.direct_write(args.path,
                                         _read_content(args)))
        if args.cmd == "log":
            return _emit({"ok": True, "entries": sf.audit_entries(
                limit=args.limit, path_contains=args.path, op=args.op)})
        if args.cmd == "verify-log":
            r = sf.verify_log()
            return _emit(r, 0 if r["ok"] else 1)
        if args.cmd == "undo":
            return _emit(sf.undo(args.seq))
    except SafeFileError as e:
        return _emit({"ok": False, "error": e.code,
                      "message": e.message}, 1)
    return 2


if __name__ == "__main__":
    sys.exit(main())
