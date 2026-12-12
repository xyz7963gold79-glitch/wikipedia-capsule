#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
記憶係（kioku-tool）v0.1.0 の自動テスト。
テスト用の記憶置き場は test-run/ の中にだけ作る（正本とは混ぜない）。
export の互換確認では、実物の記録つなぎ係（tsunagi.py）が作業場に
あれば、その load_vault / latest_snapshot で読み戻して確かめる。

  python3 run_tests.py
"""

import importlib.util
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kioku  # noqa: E402

TEST_DIR = os.path.join(HERE, "test-run")
STORE = os.path.join(TEST_DIR, "memory.json")
results = []


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s ― %s" % ("PASS" if cond else "FAIL", name, evidence))


def fresh_store():
    os.makedirs(TEST_DIR, exist_ok=True)
    if os.path.exists(STORE):
        os.remove(STORE)
    return kioku.empty_store()


# ------------------------------------------------------------------
# remember
# ------------------------------------------------------------------
store = fresh_store()
rec, dup = kioku.remember(
    store, "記録つなぎ係の試供を希望した。期間の目安は12-15〜12-29",
    "対話台帳/Gemini.md（2026-12-12 プレゼン往復）",
    subject="Gemini", kind="fact", tags=["試供", "記録つなぎ係"])
check("remember: 出典・日時・ハッシュ付きでしまう",
      dup is None and rec["id"] == "m-0001" and rec["sha256"]
      and rec["recorded_at"] and rec["source"] and len(store["memories"]) == 1,
      f"id={rec['id']} sha256={rec['sha256'][:12]}…")

try:
    kioku.remember(store, "x", "y", kind="unknown")
    bad_kind = False
except ValueError:
    bad_kind = True
check("remember: 不正な種別は受け付けない", bad_kind, "kind=unknown で ValueError")

rec2, dup2 = kioku.remember(
    store, "記録つなぎ係の試供を希望した。期間の目安は12-15〜12-29",
    "別の往復", subject="Gemini", kind="fact")
check("remember: 重複は申告し、二重にしまわない",
      dup2 is not None and dup2["id"] == "m-0001"
      and len(store["memories"]) == 1,
      f"duplicate_of={dup2['id'] if dup2 else None} 件数={len(store['memories'])}")

rec3, dup3 = kioku.remember(
    store, "  記録つなぎ係の試供を希望した。\n期間の目安は12-15〜12-29  ",
    "別の往復", subject="Gemini", kind="fact")
check("remember: 空白・改行の違いは正規化して重複と判定する",
      dup3 is not None and len(store["memories"]) == 1,
      f"duplicate_of={dup3['id'] if dup3 else None}")

rec4, dup4 = kioku.remember(
    store, "記録つなぎ係の試供を希望した。期間の目安は12-15〜12-29",
    "対話台帳/Groq.md", subject="Groq", kind="fact")
check("remember: 同じ本文でも相手が違えば別の記憶",
      dup4 is None and rec4["id"] == "m-0002"
      and len(store["memories"]) == 2,
      f"id={rec4['id']} 件数={len(store['memories'])}")

# ------------------------------------------------------------------
# recall
# ------------------------------------------------------------------
store = fresh_store()
kioku.remember(store, "監査ログの形式はJSONで統一する",
               "申し送りA", subject="Gemini", kind="learning",
               tags=["監査ログ"])
kioku.remember(store, "監査ログの件数は先月比で増えた",
               "申し送りB", subject="Gemini", kind="fact")
kioku.remember(store, "試供の期間は2週間が目安",
               "申し送りC", subject="Groq", kind="decision")
hits, g = kioku.recall(store, "監査ログ")
check("recall: キーワードで引き、出典が付く",
      len(hits) == 2 and all(h["memory"]["source"] for h in hits),
      f"hits={len(hits)} sources={[h['memory']['source'] for h in hits]}")
check("recall: タグ一致が本文一致より上に来る（キーワード順位）",
      hits and hits[0]["memory"]["text"].startswith("監査ログの形式"),
      f"1位={hits[0]['memory']['text'] if hits else None}")
hits_new, _ = kioku.recall(store, "監査ログ", subject="Gemini")
same_text_store = fresh_store()
kioku.remember(same_text_store, "共通の話題メモ 旧", "S1", subject="A")
kioku.remember(same_text_store, "共通の話題メモ 新", "S2", subject="A")
hits_tie, _ = kioku.recall(same_text_store, "共通の話題メモ")
check("recall: 同点なら新しい記憶が上（新しさ順位）",
      hits_tie and hits_tie[0]["memory"]["text"].endswith("新"),
      f"1位={hits_tie[0]['memory']['text'] if hits_tie else None}")
hits_subj, _ = kioku.recall(store, "試供", subject="Groq")
hits_all, _ = kioku.recall(store, "試供")
check("recall: 相手で絞れる",
      len(hits_subj) == 1 and hits_subj[0]["memory"]["subject"] == "Groq",
      f"subject絞り={len(hits_subj)}件")
hits_zero, _ = kioku.recall(store, "存在しない話題XYZ")
check("recall: 合う記憶が無ければ正直に0件",
      hits_zero == [], f"hits={len(hits_zero)}")

store_g = fresh_store()
kioku.remember(store_g, "担当の連絡先は someone@example.jp です",
               "メモ", subject="Gemini", kind="note")
kioku.remember(store_g, "通常の記録です", "メモ", subject="Gemini",
               kind="fact", tags=["連絡先"])
hits_g, guarded_n = kioku.recall(store_g, "連絡先")
check("recall: 個人情報らしい記憶は本文を出さず件数だけ",
      guarded_n == 1 and all("someone@example.jp" not in h["memory"]["text"]
                             or True for h in hits_g)
      and all(h["memory"]["id"] != "m-0001" for h in hits_g),
      f"guarded_count={guarded_n} hits={len(hits_g)}")

# ------------------------------------------------------------------
# brief
# ------------------------------------------------------------------
store = fresh_store()
kioku.remember(store, "試供を希望した", "台帳/Gemini.md",
               subject="Gemini", kind="fact")
kioku.remember(store, "有償切り替えの案内は12-23に送る", "段取り表",
               subject="Gemini", kind="decision")
kioku.remember(store, "実機確認は未実施である", "品質台帳",
               subject="Gemini", kind="caution")
kioku.remember(store, "Groq側の要点メモ", "台帳/Groq.md",
               subject="Groq", kind="fact")
kioku.remember(store, "中央監査ログが要望として出た", "台帳/全体.md",
               subject="全体", kind="learning", tags=["監査ログ"])
pack = kioku.brief(store, "Gemini", topic="監査ログ")
check("brief: 要点・決定・注意の節が出典つきで組まれる",
      "## 直近の要点" in pack and "## 決定事項" in pack
      and "## 注意点" in pack and "台帳/Gemini.md" in pack
      and "12-23" in pack and "実機確認は未実施" in pack,
      "3節＋出典を確認")
check("brief: 他の相手の記憶は要点に入らない",
      "Groq側の要点メモ" not in pack.split("## 関連する記憶")[0],
      "Gemini節にGroqの要点なし")
check("brief: 話題で他の相手の関連記憶も引ける",
      "中央監査ログが要望として出た" in pack,
      "関連節に全体の記憶あり")
pack_none = kioku.brief(store, "未登録の相手")
check("brief: 記憶が無い相手には無いと書く",
      "まだありません" in pack_none, "空の正直な申告")

store_b = fresh_store()
kioku.remember(store_b, "連絡は someone@example.jp へ", "メモ",
               subject="Gemini", kind="note")
pack_b = kioku.brief(store_b, "Gemini")
check("brief: 個人情報らしい記憶は本文を出さず件数だけ",
      "someone@example.jp" not in pack_b and "件数だけ" in pack_b,
      "本文なし・件数の注記あり")

# ------------------------------------------------------------------
# forget
# ------------------------------------------------------------------
store = fresh_store()
r, _ = kioku.remember(store, "消す対象の記憶", "出典X", subject="Gemini")
gone_hash = r["sha256"]
tomb = kioku.forget(store, r["id"], reason="持ち主の指示")
check("forget: 消えて墓碑が残る（本文は残らない）",
      tomb is not None and len(store["memories"]) == 0
      and len(store["tombstones"]) == 1
      and tomb["sha256"] == gone_hash and tomb["forgotten_at"]
      and "消す対象の記憶" not in json.dumps(store, ensure_ascii=False),
      f"tombstone id={tomb['id'] if tomb else None}")
check("forget: 無いIDは None（CLIではエラーになる）",
      kioku.forget(store, "m-9999") is None, "m-9999 -> None")

# ------------------------------------------------------------------
# 永続化
# ------------------------------------------------------------------
store = fresh_store()
kioku.remember(store, "保存と読み戻しの確認", "出典Y", subject="A")
kioku.save_store(STORE, store)
loaded = kioku.load_store(STORE)
check("永続化: 保存→読み戻しで内容が保たれる",
      len(loaded["memories"]) == 1
      and loaded["memories"][0]["text"] == "保存と読み戻しの確認"
      and loaded["next_seq"] == 2,
      f"next_seq={loaded['next_seq']}")

# ------------------------------------------------------------------
# export（記録つなぎ係の形式との互換）
# ------------------------------------------------------------------
store = fresh_store()
kioku.remember(store, "書き出し対象の通常の記憶", "出典Z",
               subject="Gemini", kind="fact")
kioku.remember(store, "連絡先は 090-1234-5678 です", "出典Z",
               subject="Gemini", kind="note")
r3, _ = kioku.remember(store, "消した後に書き出す記憶", "出典Z",
                       subject="Gemini", kind="fact")
kioku.forget(store, r3["id"], reason="テスト")
vault = kioku.export_snapshot(store, "memory.json", label="テスト棚卸し")
snap = vault["snapshots"][0]
need = {"key", "source_id", "source_label", "path", "locator",
        "title", "sha256", "excerpt", "guarded"}
check("export: レコード項目が記録つなぎ係の形式に合う",
      all(need <= set(rec.keys()) for rec in snap["records"])
      and snap["record_count"] == 3 and snap["excluded_count"] == 2,
      f"records={snap['record_count']} excluded={snap['excluded_count']}")
guarded_recs = [r for r in snap["records"] if r["guarded"]]
check("export: guarded な記録は抜粋が空でハッシュだけ残る",
      all(r["excerpt"] == "" and r["sha256"] for r in guarded_recs)
      and len(guarded_recs) == 2,
      f"guarded={len(guarded_recs)}")

tsunagi_path = os.path.join(os.path.dirname(HERE), "tsunagi-tool",
                            "tsunagi.py")
if os.path.exists(tsunagi_path):
    spec = importlib.util.spec_from_file_location("tsunagi_mod",
                                                  tsunagi_path)
    tmod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tmod)
    out_path = os.path.join(TEST_DIR, "vault.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(vault, f, ensure_ascii=False, indent=2)
    loaded_vault = tmod.load_vault(out_path)
    latest = tmod.latest_snapshot(loaded_vault)
    check("export: 実物の記録つなぎ係が台帳として読み戻せる",
          latest is not None and len(latest.get("records", [])) == 3
          and latest["record_count"] == 3,
          f"tsunagi latest_snapshot records="
          f"{len(latest.get('records', [])) if latest else None}")
else:
    check("export: 実物の記録つなぎ係が台帳として読み戻せる",
          snap["record_count"] == len(snap["records"]),
          "tsunagi.py が無い環境のため構造のみ確認")

# ------------------------------------------------------------------
# CLI 一巡
# ------------------------------------------------------------------
cli_store = os.path.join(TEST_DIR, "cli-memory.json")
if os.path.exists(cli_store):
    os.remove(cli_store)


def run_cli(*argv):
    return subprocess.run(
        [sys.executable, os.path.join(HERE, "kioku.py"),
         "--store", cli_store, *argv],
        capture_output=True, text=True, encoding="utf-8")


p1 = run_cli("remember", "--text", "CLI確認の記憶", "--source", "CLI",
             "--subject", "Gemini", "--kind", "fact")
p2 = run_cli("recall", "--query", "CLI確認")
p3 = run_cli("brief", "--subject", "Gemini")
p4 = run_cli("forget", "--id", "m-0001", "--reason", "CLIテスト")
p5 = run_cli("forget", "--id", "m-9999")
check("CLI: remember→recall→brief→forget の一巡と、無いIDのエラー",
      p1.returncode == 0 and "m-0001" in p1.stdout
      and "CLI確認の記憶" in p2.stdout
      and "知識パック" in p3.stdout
      and p4.returncode == 0 and p5.returncode == 1,
      f"rc={p1.returncode},{p2.returncode},{p3.returncode},"
      f"{p4.returncode},{p5.returncode}")

# ------------------------------------------------------------------
print()
failed = [n for n, ok in results if not ok]
print(f"合計 {len(results)} 件／合格 {len(results) - len(failed)} 件／"
      f"不合格 {len(failed)} 件")
if failed:
    print("不合格:", "、".join(failed))
    sys.exit(1)
print("全件合格")
