#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
記憶同期ブローカー（kioku-sync）v0.1.0 の自動テスト。
テスト用のファイルは test-run/ の中にだけ作る（正本とは混ぜない）。
棚卸しは、作業場に実物の記憶係（kioku.py）があればその
remember／forget／export で作り、無ければ記憶係 export と同じ
形式の記録を直接組み立てて代用する（その旨は結果に明記する）。
統合結果の読み戻しは、実物の記録つなぎ係（tsunagi.py）があれば
その load_vault／latest_snapshot で確かめ、無ければ数えない
（SKIPとして出す）。

  python3 run_tests.py
"""

import hashlib
import importlib.util
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kioku_sync  # noqa: E402

WORKSPACE = os.path.dirname(HERE)


def load_module(name, path):
    if not os.path.exists(path):
        return None
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


kioku = load_module("kioku", os.path.join(WORKSPACE, "kioku-tool", "kioku.py"))
tsunagi = load_module("tsunagi", os.path.join(WORKSPACE, "tsunagi-tool", "tsunagi.py"))

TEST_DIR = os.path.join(HERE, "test-run")
HISTORY = os.path.join(TEST_DIR, "history.json")
results = []
skips = []


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s ― %s" % ("PASS" if cond else "FAIL", name, evidence))


def skip(name, reason):
    skips.append(name)
    print("SKIP %s ― %s" % (name, reason))


# ------------------------------------------------------------------
# 棚卸しの用意（実物の記憶係があればそれで、無ければ同じ形式で）
# ------------------------------------------------------------------

KIND_LABELS = {"fact": "事実", "learning": "学び", "decision": "決定",
               "caution": "注意", "note": "メモ"}


class FallbackStore:
    """記憶係 export と同じ形式の棚卸しを直接組み立てる代用。"""

    def __init__(self):
        self.records = []
        self.seq = 0

    def remember(self, text, subject="", kind="fact", guarded=False):
        self.seq += 1
        mid = "m-%04d" % self.seq
        sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
        flat = " ".join(text.split())
        self.records.append({
            "id": mid, "text": text, "subject": subject, "kind": kind,
            "sha256": sha, "guarded": guarded,
        })
        return mid

    def forget(self, mid):
        for i, r in enumerate(self.records):
            if r["id"] == mid:
                gone = self.records.pop(i)
                self.records.append({
                    "id": mid + ":forgotten", "text": "",
                    "subject": gone["subject"], "kind": gone["kind"],
                    "sha256": gone["sha256"], "guarded": True,
                    "forgotten": True,
                })
                return
        raise KeyError(mid)

    def export(self, display):
        records = []
        excluded = 0
        for r in self.records:
            forgotten = r.get("forgotten", False)
            guarded = r["guarded"] or forgotten
            if guarded:
                excluded += 1
            loc = "#" + r["id"]
            records.append({
                "key": "kioku|%s|%s" % (display, loc),
                "source_id": "kioku",
                "source_label": "記憶係の記憶置き場",
                "path": display,
                "locator": loc,
                "title": "" if guarded else
                         "%s／%s" % (r["subject"], KIND_LABELS[r["kind"]]),
                "sha256": r["sha256"],
                "excerpt": "" if guarded else
                           " ".join(r["text"].split())[:400],
                "guarded": guarded,
            })
        return {"snapshots": [{
            "tool": "記憶係", "version": "0.1.0",
            "format": "記録つなぎ係スナップショット互換（記憶係 export）",
            "label": "", "taken_at": "2026-12-12T00:00:00+09:00",
            "record_count": len(records), "excluded_count": excluded,
            "searched_sources": ["記憶係の記憶置き場"], "errors": [],
            "records": records,
        }]}


def new_store():
    if kioku is not None:
        return ("kioku", kioku.empty_store())
    return ("fallback", FallbackStore())


def remember(store_pair, text, source, subject="", kind="fact"):
    mode, store = store_pair
    if mode == "kioku":
        rec, _dup = kioku.remember(store, text, source,
                                   subject=subject, kind=kind)
        return rec["id"]
    # 代用では、メールアドレスらしい本文だけを guarded とみなす
    return store.remember(text, subject=subject, kind=kind,
                          guarded=("@example.com" in text))


def forget(store_pair, mid):
    mode, store = store_pair
    if mode == "kioku":
        kioku.forget(store, mid, reason="持ち主の指示")
    else:
        store.forget(mid)


def export_of(store_pair, display, fname, label=""):
    mode, store = store_pair
    if mode == "kioku":
        vault = kioku.export_snapshot(store, display, label=label)
    else:
        vault = store.export(display)
    path = os.path.join(TEST_DIR, fname)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(vault, f, ensure_ascii=False, indent=2)
    return path


def load_inputs(paths):
    inputs = []
    for p in paths:
        snap, records = kioku_sync.load_inventory(p)
        inputs.append({"name": os.path.basename(p),
                       "snapshot": snap, "records": records})
    return inputs


def run_sync(paths, out_name, label=""):
    inputs = load_inputs(paths)
    records, report = kioku_sync.sync_inventories(inputs)
    vault = kioku_sync.build_merged_vault(records, report, inputs, label=label)
    out_path = os.path.join(TEST_DIR, out_name)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(vault, f, ensure_ascii=False, indent=2)
    return out_path, records, report


os.makedirs(TEST_DIR, exist_ok=True)
for f in os.listdir(TEST_DIR):
    os.remove(os.path.join(TEST_DIR, f))

print("棚卸しの用意：%s" % ("実物の記憶係（kioku.py）"
      if kioku is not None else "代用（記憶係 export と同じ形式を直接組立）"))

# ------------------------------------------------------------------
# 置き場A・B（別の端末で同じ相手を覚えた想定）
# ------------------------------------------------------------------
store_a = new_store()
remember(store_a, "記録つなぎ係の試供を希望した。期間は12-15〜12-29",
         "対話台帳/Gemini.md", subject="Gemini", kind="fact")
remember(store_a, "有償切り替えの案内は12-23に送る",
         "段取り表", subject="Gemini", kind="decision")
remember(store_a, "連絡先は taro@example.com です",
         "受信メモ", subject="Gemini", kind="note")

store_b = new_store()
remember(store_b, "記録つなぎ係の試供を希望した。期間は12-15〜12-29",
         "対話台帳/Gemini.md", subject="Gemini", kind="fact")
remember(store_b, "監査ビューアの要望が出た",
         "対話台帳/Groq.md", subject="Groq", kind="fact")
remember(store_b, "有償切り替えの案内は12-23に送る",
         "段取り表", subject="Groq", kind="decision")

pa = export_of(store_a, "phone-a.json", "vault-a.json")
pb = export_of(store_b, "tablet-b.json", "vault-b.json")

out, records, report = run_sync([pa, pb], "merged-ab.json")
live = [r for r in records if not kioku_sync.is_tombstone(r)]
check("同期: 同じ記憶（ハッシュ＋題が一致）は1つにまとまる",
      report["merged_duplicates"] == 1 and report["output_live"] == 5,
      f"重複まとめ {report['merged_duplicates']} 件／統合 {report['output_live']} 件")
check("同期: 同じ本文でも相手が違えば別の記憶として残る",
      sum(1 for r in live if r["title"].startswith("Gemini／決定")) == 1
      and sum(1 for r in live if r["title"].startswith("Groq／決定")) == 1,
      "決定の記憶が Gemini／Groq の2件")

# ------------------------------------------------------------------
# guarded（個人情報らしい記憶）
# ------------------------------------------------------------------
guarded = [r for r in live if r.get("guarded")]
check("ガード: 個人情報らしい記憶は統合後も抜粋を出さない",
      len(guarded) == 1 and guarded[0]["excerpt"] == ""
      and report["guarded_output"] == 1,
      f"guarded {len(guarded)} 件／抜粋は空")
rendered = kioku_sync.render_report(report)
check("ガード: 申告の文面に個人情報らしい抜粋・題が出ない",
      "taro@example.com" not in rendered and "連絡先は" not in rendered,
      "申告文面にアドレス文字列なし")

# ------------------------------------------------------------------
# 食い違い（同じ置き場・同じIDで内容が違う）
# ------------------------------------------------------------------
store_c1 = new_store()
remember(store_c1, "試用期間は2週間とする",
         "申し送り", subject="Gemini", kind="decision")
store_c2 = new_store()
remember(store_c2, "試用期間は3週間に延ばす",
         "申し送り改訂", subject="Gemini", kind="decision")
pc1 = export_of(store_c1, "memory.json", "vault-c1.json")
pc2 = export_of(store_c2, "memory.json", "vault-c2.json")
out_c, records_c, report_c = run_sync([pc1, pc2], "merged-c.json")
check("食い違い: 同じ置き場・IDで内容が違えば両方残して申告する",
      len(report_c["conflicts"]) == 1 and report_c["output_live"] == 2
      and any("#conflict-2" in (r.get("key") or "") for r in records_c),
      f"食い違い {len(report_c['conflicts'])} 組／統合 {report_c['output_live']} 件")

# ------------------------------------------------------------------
# 墓碑（消した記憶は復活させない）
# ------------------------------------------------------------------
store_d_before = new_store()
remember(store_d_before, "古い案内文はもう使わない",
         "申し送り", subject="Gemini", kind="caution")
store_d_after = new_store()
mid_d = remember(store_d_after, "古い案内文はもう使わない",
                 "申し送り", subject="Gemini", kind="caution")
forget(store_d_after, mid_d)
pd_before = export_of(store_d_before, "memory.json", "vault-d-before.json")
pd_after = export_of(store_d_after, "memory.json", "vault-d-after.json")
out_d, records_d, report_d = run_sync([pd_before, pd_after], "merged-d.json")
live_d = [r for r in records_d if not kioku_sync.is_tombstone(r)]
check("墓碑: 同じ置き場・IDの生き残りは復活させない",
      len(live_d) == 0 and report_d["output_tombstones"] == 1
      and len(report_d["suppressed_by_tombstone"]) == 1,
      f"生き残り {len(live_d)} 件／墓碑 {report_d['output_tombstones']} 件")

# ハッシュによる抑制（置き場が違っても、消した本文その物は戻さない）
store_e = new_store()
remember(store_e, "古い案内文はもう使わない",
         "申し送り", subject="Gemini", kind="caution")
pe = export_of(store_e, "other-device.json", "vault-e.json")
out_e, records_e, report_e = run_sync([pd_after, pe], "merged-e.json")
live_e = [r for r in records_e if not kioku_sync.is_tombstone(r)]
check("墓碑: 置き場が違っても消した本文（ハッシュ一致）は復活させない",
      len(live_e) == 0 and len(report_e["suppressed_by_tombstone"]) == 1,
      f"生き残り {len(live_e)} 件")

# ------------------------------------------------------------------
# 統合結果の読み戻し（実物の記録つなぎ係）
# ------------------------------------------------------------------
if tsunagi is not None:
    vault_back = tsunagi.load_vault(out)
    snap_back = tsunagi.latest_snapshot(vault_back)
    check("互換: 統合結果を実物の記録つなぎ係が読み戻せる",
          snap_back is not None
          and len(snap_back.get("records", [])) == report["output_records"],
          f"読み戻し {len(snap_back.get('records', []))} 件")
else:
    skip("互換: 統合結果を実物の記録つなぎ係が読み戻せる",
         "作業場に実物の記録つなぎ係（tsunagi.py）が無いため数えない")

# ------------------------------------------------------------------
# 履歴と CLI
# ------------------------------------------------------------------
if os.path.exists(HISTORY):
    os.remove(HISTORY)
inputs = load_inputs([pa, pb])
records_h, report_h = kioku_sync.sync_inventories(inputs)
kioku_sync.append_history(HISTORY, report_h, "merged-ab.json")
hist = kioku_sync.load_history(HISTORY)
check("履歴: 同期の記録が残る（いつ・どれと・何件）",
      len(hist["entries"]) == 1
      and hist["entries"][0]["merged_duplicates"] == 1
      and hist["entries"][0]["output_records"] == report_h["output_records"],
      f"履歴 {len(hist['entries'])} 件")

cli_out = os.path.join(TEST_DIR, "merged-cli.json")
cli_hist = os.path.join(TEST_DIR, "history-cli.json")
r = subprocess.run(
    [sys.executable, os.path.join(HERE, "kioku_sync.py"), "sync",
     "--inputs", pa, pb, pc1, "--out", cli_out, "--history", cli_hist],
    capture_output=True, text=True)
check("CLI: 3件の棚卸しの同期が一巡する",
      r.returncode == 0 and os.path.exists(cli_out)
      and "統合結果" in r.stdout,
      (r.stdout.strip().splitlines() or [""])[-2] if r.stdout else r.stderr[:100])
r2 = subprocess.run(
    [sys.executable, os.path.join(HERE, "kioku_sync.py"), "history",
     "--history", cli_hist],
    capture_output=True, text=True)
check("CLI: 履歴の表示ができる",
      r2.returncode == 0 and "merged-cli.json" in r2.stdout,
      (r2.stdout.strip().splitlines() or [""])[0][:80])

dry_out = os.path.join(TEST_DIR, "merged-dry.json")
r3 = subprocess.run(
    [sys.executable, os.path.join(HERE, "kioku_sync.py"), "sync",
     "--inputs", pa, pb, "--out", dry_out, "--dry-run",
     "--history", cli_hist],
    capture_output=True, text=True)
hist_after = kioku_sync.load_history(cli_hist)
check("CLI: 試し実行では書き出しも履歴も増えない",
      r3.returncode == 0 and not os.path.exists(dry_out)
      and len(hist_after["entries"]) == 1,
      f"履歴 {len(hist_after['entries'])} 件のまま")

r4 = subprocess.run(
    [sys.executable, os.path.join(HERE, "kioku_sync.py"), "sync",
     "--inputs", pa, "--out", dry_out],
    capture_output=True, text=True)
check("CLI: 棚卸し1件だけの同期は受け付けない",
      r4.returncode == 1, "終了コード 1")
r5 = subprocess.run(
    [sys.executable, os.path.join(HERE, "kioku_sync.py"), "sync",
     "--inputs", pa, os.path.join(TEST_DIR, "no-such.json"),
     "--out", dry_out],
    capture_output=True, text=True)
check("CLI: 無いファイルはエラーで知らせる",
      r5.returncode == 1 and "ありません" in r5.stderr,
      r5.stderr.strip()[:60])

failed = [n for n, ok in results if not ok]
print()
print("合計 %d 件／合格 %d 件／不合格 %d 件／対象外 %d 件"
      % (len(results), len(results) - len(failed), len(failed), len(skips)))
if failed:
    print("不合格:", "、".join(failed))
sys.exit(1 if failed else 0)
