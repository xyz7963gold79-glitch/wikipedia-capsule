#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AIS商品群の部品の組み込み（ハルカ改良、2026-12-16）。

採用した道具（いずれも BOOTH販売版の正本コピーを tools/ に置いた物）：
- 記憶係（kioku.py）：続きの質問で、直前の根拠と会話の履歴の中から
  今の質問に合う文脈を、出典つきの記憶として引き直す（recall）。
  記憶はリクエストの中だけで作る仮の置き場に入れ、サーバーには残さない。
- 要約係（summary.py）：答えられなかった質問を、チェックポイント
  （題名・決まった事・未完了・次の一手）として台帳へ残し、読み戻せる
  ようにする。質問の持ち越しの引き継ぎに使う。
  ※要約係の実物は「文章の要約器」ではなくチェックポイント台帳であり、
  プロンプト圧縮には当てはまらなかった（正直な切り分けは実装記録へ）。

段取り係・記録つなぎ係は、受け口の実行時には組み込まず、改良作業の
段取り管理と、記録の引き継ぎスナップショットに使う（別途の運用）。
"""
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.join(HERE, "tools")
sys.path.insert(0, os.path.join(TOOLS, "kioku"))

import kioku  # noqa: E402

SUMMARY_PY = os.path.join(TOOLS, "summary-tool", "summary.py")
CHECKPOINTS = os.path.join(HERE, "checkpoints.json")


def choose_context(question, history, context_text):
    """記憶係の recall で、直前の根拠が今の質問に合うかを判定する。
    戻り値：{"use_context": bool, "score": 数値, "matched": [...]}"""
    store = kioku.empty_store()
    if context_text:
        try:
            kioku.remember(store, context_text[:2000], "直前の根拠",
                           subject="context", kind="fact")
        except Exception:
            pass
    for h in history or []:
        text = str(h.get("content") or "").strip()
        if not text:
            continue
        try:
            kioku.remember(store, text[:1000],
                           "会話の履歴", subject="history", kind="fact")
        except Exception:
            continue
    hits, _guarded = kioku.recall(store, question, limit=5)
    ctx_hits = [h for h in hits
                if h["memory"].get("subject") == "context"]
    if ctx_hits:
        return {"use_context": True, "score": ctx_hits[0]["score"],
                "matched": ctx_hits[0]["matched"]}
    return {"use_context": False,
            "score": hits[0]["score"] if hits else 0,
            "matched": hits[0]["matched"] if hits else []}


def save_pending_checkpoint(question, level):
    """要約係で、持ち越し質問のチェックポイントを残す。
    戻り値：チェックポイント番号（S-0001 等）または None。"""
    try:
        r = subprocess.run(
            [sys.executable, SUMMARY_PY, "--data", CHECKPOINTS, "save",
             "--title", f"持ち越し質問（{level}）",
             "--purpose", "オフラインで答えられなかった質問を、オンラインで調べて返す",
             "--position", "受け口で根拠が引けず「分からない」となった",
             "--decisions", "根拠が無い事実は作らない",
             "--pending", question,
             "--next", "オンライン解決で調べ、端末の控えと照合して知らせる",
             "--caution", "個人情報は含めない"],
            capture_output=True, text=True, timeout=30)
        m = re.search(r"S-\d+", r.stdout or "")
        return m.group(0) if m else None
    except Exception:
        return None


def latest_checkpoint_text():
    """要約係の latest（読み戻し用の形）を返す。"""
    try:
        r = subprocess.run(
            [sys.executable, SUMMARY_PY, "--data", CHECKPOINTS, "latest"],
            capture_output=True, text=True, timeout=30)
        return (r.stdout or "").strip()
    except Exception:
        return ""
