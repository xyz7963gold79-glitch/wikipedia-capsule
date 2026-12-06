#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ais_pipeline.py — 分業パイプライン基盤（計算機ソフトウェアから抜き出した共通部品）

世界百科事典アプリの索引づくりで作った「計算機ソフトウェア」
（分業体制の分散計算、DOI 10.5281/zenodo.24879078）の中核の仕組みを、
他の道具へ移せる形に抜き出した共通部品です。

持っている仕組みは3つです。

1. 段階パイプライン（Pipeline）
   仕事を段階（係）の並びで流します。係の間は状態ファイル（JSON）で
   受け渡し、状態の保存は「仮ファイルへ書いてから差し替え」で行うため、
   途中で止まっても状態ファイルが壊れません。各仕事には履歴が残ります。
   仕事には「占有」（担当の名乗り＋期限）が付けられ、期限を過ぎた占有は
   他の担当が引き継げます。1件が失敗しても、止まるのはその1件だけです。

2. 内容証明（content_proof / verify_proof）
   ファイルの集まりについて「件数／合計バイト数／Merkleルート」を
   証明として記録し、後から同じ物差しで照合します。
   ファイル全体のハッシュは参考として記録するだけで、合否には使いません
   （作り直すたびに変わる値があるためです。計算機ソフトウェアの点検で
   実証した決めを、そのまま持ってきました）。

3. 時間予算つき処理（Budget / run_chunked）
   決めた時間（分）の中で処理を進め、予算が尽きたら状態を残して
   きれいに止まります。続きは次回に再開できます。終了コード75は
   「予算切れで止まった。再実行で続きから」を表す約束です。

使い方の例：

  pipe = Pipeline("state.json", ["受付", "処理", "照合", "完了"])
  pipe.add("job-1", {"title": "報告書の照合"})
  pipe.claim("job-1", "処理", worker="係A")     # 占有（期限つき）
  pipe.advance("job-1", "処理", worker="係A")   # 次の段階へ
  pipe.fail("job-1", "理由")                     # この1件だけ止める

  proof = content_proof(["a.txt", "b.txt"])
  ok, diffs = verify_proof(["a.txt", "b.txt"], proof)

  budget = Budget(minutes=50)
  done, rest = run_chunked(items, do_something, budget)

外部ライブラリは使いません（標準ライブラリだけ）。
"""
import hashlib
import json
import os
import time

EXIT_BUDGET = 75  # 「予算切れで止まった。再実行で続きから」の終了コード


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _save_json(path, data):
    """仮ファイルへ書いてから差し替える（途中で止まっても壊れない）。"""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.rename(tmp, path)


# ---------------- 1. 段階パイプライン ----------------

class Pipeline:
    """段階（係）の並びで仕事を流す、状態ファイル受け渡しのパイプライン。

    状態ファイルの形：
      {仕事ID: {"stage": 現在の段階名, "claim": {"worker":..., "until": epoch} or None,
                "history": [{"stage":..., "worker":..., "result":..., "at":...}],
                "updated": "...", ...任意の項目...}}
    """

    def __init__(self, state_path, stages, claim_ttl=None):
        self.path = state_path
        self.stages = list(stages)
        # 段階ごとの占有の期限（秒）。指定が無ければ1時間。
        self.claim_ttl = claim_ttl or {}
        self.state = self._load()

    def _load(self):
        if os.path.exists(self.path):
            with open(self.path, encoding="utf-8") as f:
                return json.load(f)
        return {}

    def save(self):
        _save_json(self.path, self.state)

    # --- 仕事の登録 ---
    def add(self, item_id, info=None):
        """仕事を最初の段階で登録する。既にあれば何もしない（冪等）。"""
        if item_id in self.state:
            return False
        e = {"stage": self.stages[0], "claim": None, "history": [],
             "updated": _now()}
        if info:
            e.update(info)
        self.state[item_id] = e
        self.save()
        return True

    def entry(self, item_id):
        return self.state.get(item_id)

    def ids(self):
        return list(self.state.keys())

    # --- 占有（担当の名乗り＋期限。過ぎたら引き継げる） ---
    def claim(self, item_id, stage, worker, ttl=None):
        e = self.state.get(item_id)
        if e is None or e.get("stage") != stage:
            return False
        c = e.get("claim")
        now = time.time()
        if c and c.get("until", 0) > now and c.get("worker") != worker:
            return False  # 他の担当が占有中
        sec = ttl if ttl is not None else self.claim_ttl.get(stage, 3600)
        e["claim"] = {"worker": worker, "until": now + sec}
        e["updated"] = _now()
        self.save()
        return True

    def release(self, item_id, worker=None):
        e = self.state.get(item_id)
        if e is None:
            return
        if worker is None or (e.get("claim") or {}).get("worker") == worker:
            e["claim"] = None
            e["updated"] = _now()
            self.save()

    # --- 段階を進める／止める ---
    def _next_stage(self, stage):
        i = self.stages.index(stage)
        return self.stages[i + 1] if i + 1 < len(self.stages) else None

    def advance(self, item_id, stage, worker="", result="ok"):
        """現在の段階を終え、次の段階へ進める。最後の段階なら 'done' になる。"""
        e = self.state.get(item_id)
        if e is None or e.get("stage") != stage:
            return False
        e.setdefault("history", []).append(
            {"stage": stage, "worker": worker, "result": result, "at": _now()})
        nxt = self._next_stage(stage)
        e["stage"] = nxt if nxt is not None else "done"
        e["claim"] = None
        e["updated"] = _now()
        self.save()
        return True

    def fail(self, item_id, reason, worker=""):
        """この1件だけを止めて記録する（全体は止まらない）。"""
        e = self.state.get(item_id)
        if e is None:
            return False
        e.setdefault("history", []).append(
            {"stage": e.get("stage"), "worker": worker,
             "result": "failed: " + reason, "at": _now()})
        e["stage"] = "failed"
        e["fail_reason"] = reason
        e["claim"] = None
        e["updated"] = _now()
        self.save()
        return True

    def retry(self, item_id):
        """止まった1件を、最初の段階へ戻す。"""
        e = self.state.get(item_id)
        if e is None or e.get("stage") != "failed":
            return False
        e["stage"] = self.stages[0]
        e["claim"] = None
        e.pop("fail_reason", None)
        e["updated"] = _now()
        self.save()
        return True

    def ready(self, stage):
        """その段階にいて、占有が空いている（または期限切れの）仕事のID一覧。"""
        now = time.time()
        out = []
        for item_id, e in self.state.items():
            if e.get("stage") != stage:
                continue
            c = e.get("claim")
            if c and c.get("until", 0) > now:
                continue
            out.append(item_id)
        return out

    def summary(self):
        """段階ごとの件数。"""
        counts = {}
        for e in self.state.values():
            counts[e.get("stage")] = counts.get(e.get("stage"), 0) + 1
        return counts


# ---------------- 2. 内容証明 ----------------

def _file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _merkle(leaf_hashes):
    """葉（各ファイルのSHA-256）から Merkle ルートを作る。"""
    if not leaf_hashes:
        return hashlib.sha256(b"").hexdigest()
    level = [bytes.fromhex(x) for x in leaf_hashes]
    while len(level) > 1:
        nxt = []
        for i in range(0, len(level), 2):
            left = level[i]
            right = level[i + 1] if i + 1 < len(level) else level[i]
            nxt.append(hashlib.sha256(left + right).digest())
        level = nxt
    return level[0].hex()


def content_proof(paths):
    """ファイルの集まりの内容証明を作る。

    合否の物差しは「件数／合計バイト数／Merkleルート」。
    ファイルごとのハッシュは参考記録（合否には使わない）。
    """
    paths = [str(p) for p in paths]
    hashes = {}
    total = 0
    for p in paths:
        hashes[os.path.basename(p)] = _file_sha256(p)
        total += os.path.getsize(p)
    return {
        "count": len(paths),
        "total_bytes": total,
        "merkle_root": _merkle([hashes[os.path.basename(p)] for p in paths]),
        "file_hashes": hashes,  # 参考記録（合否の対象外）
    }


def verify_proof(paths, proof):
    """今のファイルが、記録した証明と中身が同じか照合する。

    戻り値は (一致したか, 違っていた点の説明の一覧)。
    合否は件数・合計バイト数・Merkleルートだけで決める。
    """
    now = content_proof(paths)
    diffs = []
    if now["count"] != proof.get("count"):
        diffs.append(f"件数：記録 {proof.get('count')} ／ 現在 {now['count']}")
    if now["total_bytes"] != proof.get("total_bytes"):
        diffs.append(
            f"合計バイト数：記録 {proof.get('total_bytes')} ／ 現在 {now['total_bytes']}")
    if now["merkle_root"] != proof.get("merkle_root"):
        diffs.append("Merkleルートが一致しません（中身が変わっています）")
    return (len(diffs) == 0), diffs


# ---------------- 3. 時間予算つき処理 ----------------

class Budget:
    """時間予算。minutes で決め、尽きたかどうかを expired() で見る。"""

    def __init__(self, minutes=None, seconds=None):
        if seconds is not None:
            self.limit = seconds
        elif minutes is not None:
            self.limit = minutes * 60
        else:
            self.limit = None  # 無制限
        self.started = time.time()

    def expired(self):
        if self.limit is None:
            return False
        return (time.time() - self.started) >= self.limit

    def remaining(self):
        if self.limit is None:
            return None
        return max(0.0, self.limit - (time.time() - self.started))


def run_chunked(items, fn, budget):
    """予算の中で items を順に処理する。fn(item) が処理本体。

    戻り値は (処理できた物の一覧, 残りの物の一覧)。
    予算が尽きたら、残りを返して止まる（状態の保存は呼び出し側の役目）。
    1件が例外で落ちても、その1件を「失敗」として分けて続ける。
    """
    done, failed, rest = [], [], []
    items = list(items)
    for i, item in enumerate(items):
        if budget is not None and budget.expired():
            rest = items[i:]
            break
        try:
            fn(item)
            done.append(item)
        except Exception:
            failed.append(item)
    return done, failed, rest
