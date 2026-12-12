#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
検印係（kenin-tool）v0.1.0 の自動テスト。
テスト用の置き場は test-run/ の中にだけ作る（正本とは混ぜない）。
記録つなぎ係・記憶係との連携テストは、両道具の実物を test-run/ws2 へ
写して実際に動かし、その出力を検印係で検証する。

  python3 run_tests.py
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kenin as kn  # noqa: E402

TEST_DIR = os.path.join(HERE, "test-run")
WS = os.path.join(TEST_DIR, "ws")
WS2 = os.path.join(TEST_DIR, "ws2")
results = []
skipped = []


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s ― %s" % ("PASS" if cond else "FAIL", name, evidence))


def skip(name, reason):
    skipped.append(name)
    print("SKIP %s ― %s" % (name, reason))


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def make_records(source_id, path, kind, data_or_text):
    """仕様書の分割規則で、出典から記録オブジェクトを作る（作り手側の再現）。"""
    if kind == "json":
        pairs = kn.split_json_records(data_or_text)
    elif kind == "md":
        pairs = kn.split_md_records(data_or_text)
    else:
        pairs = kn.split_text_records(data_or_text)
    out = []
    for locator, title, body in pairs:
        guarded = kn.looks_personal(body)
        out.append({
            "key": f"{source_id}|{path}|{locator}",
            "source_id": source_id,
            "source_label": path,
            "path": path,
            "locator": locator,
            "title": "" if guarded else title,
            "sha256": kn.sha256_text(body),
            "excerpt": "" if guarded else body[:50],
            "guarded": guarded,
        })
    return out


# ------------------------------------------------------------------
# 置き場の用意
# ------------------------------------------------------------------
shutil.rmtree(TEST_DIR, ignore_errors=True)
os.makedirs(WS, exist_ok=True)
os.makedirs(WS2, exist_ok=True)

ledger = {"items": [{"id": "a-1", "name": "台帳の項目1", "value": 10},
                    {"id": "a-2", "name": "連絡先は test@example.com です",
                     "value": 20}],
          "meta": {"owner": "AIS", "count": 2}}
write(os.path.join(WS, "ledger.json"), json.dumps(ledger, ensure_ascii=False))
doc = "# 見出し1\n本文その1。\n\n## 見出し2\n本文その2。\n"
write(os.path.join(WS, "doc.md"), doc)
memo = "1行目のメモ\n2行目のメモ\n"
write(os.path.join(WS, "memo.txt"), memo)

records = []
records += make_records("led", "ledger.json", "json", ledger)
records += make_records("doc", "doc.md", "md", doc)
records += make_records("memo", "memo.txt", "text", memo)
vault = {"snapshots": [{
    "tool": "記録つなぎ係", "version": "0.3.0", "label": "テスト",
    "taken_at": "2026-12-13T00:00:00+09:00",
    "record_count": len(records), "excluded_count": 1,
    "searched_sources": ["ledger.json", "doc.md", "memo.txt"],
    "errors": [], "records": records}]}
vault_path = os.path.join(WS, "vault.json")
write(vault_path, json.dumps(vault, ensure_ascii=False, indent=2))

# ------------------------------------------------------------------
# 分割規則
# ------------------------------------------------------------------
pairs = kn.split_json_records([{"id": "x"}, {"id": "y"}])
check("分割: JSONリストは [i] の locator",
      [p[0] for p in pairs] == ["[0]", "[1]"], str([p[0] for p in pairs]))
pairs = kn.split_json_records({"a": [1, 2], "b": 3})
check("分割: JSON辞書は key[i] と key",
      [p[0] for p in pairs] == ["a[0]", "a[1]", "b"],
      str([p[0] for p in pairs]))
pairs = kn.split_md_records(doc)
check("分割: Markdownは見出し単位で locator が L範囲",
      pairs[0][0] == "L1-L3" and pairs[1][0] == "L4-L5",
      str([p[0] for p in pairs]))
pairs = kn.split_text_records(memo)
check("分割: テキストは行ごと",
      [p[0] for p in pairs] == ["L1", "L2"], str([p[0] for p in pairs]))

# ------------------------------------------------------------------
# ハッシュ照合（verify の中核）
# ------------------------------------------------------------------
res = kn.run_verify([vault_path], WS)
statuses = [r["status"] for pi in res["inputs"] for r in pi["results"]]
check("照合: 実物と一致する台帳は全件「一致」",
      statuses and all(s == "一致" for s in statuses),
      f"{len(statuses)}件 / 申告{res['problem_count']}件")
check("照合: 問題なしの時は problem_count が 0",
      res["problem_count"] == 0, str(res["problem_count"]))

guarded = [r for pi in res["inputs"] for r in pi["results"] if r["guarded"]]
check("ガード: 個人情報らしい記録は題を出さない",
      len(guarded) == 1 and guarded[0]["title"] == "",
      f"guarded {len(guarded)}件")

# 実物を書き換えると不一致になる
ledger2 = json.loads(json.dumps(ledger))
ledger2["items"][0]["value"] = 999
write(os.path.join(WS, "ledger.json"), json.dumps(ledger2, ensure_ascii=False))
res = kn.run_verify([vault_path], WS)
bad = [r for pi in res["inputs"] for r in pi["results"]
       if r["status"] == "不一致"]
check("照合: 実物の改変を「不一致」で申告する",
      len(bad) == 1 and bad[0]["locator"] == "items[0]",
      str([(r["locator"], r["status"]) for r in bad]))
write(os.path.join(WS, "ledger.json"), json.dumps(ledger, ensure_ascii=False))

# 実物を消すと参照先なし、記録を消すと位置なし
os.rename(os.path.join(WS, "memo.txt"), os.path.join(WS, "memo.txt.bak"))
res = kn.run_verify([vault_path], WS)
missing = [r for pi in res["inputs"] for r in pi["results"]
           if r["status"] == "参照先なし"]
check("照合: 出典ファイルが無ければ「参照先なし」",
      len(missing) == 2, f"{len(missing)}件")
os.rename(os.path.join(WS, "memo.txt.bak"), os.path.join(WS, "memo.txt"))

ledger3 = json.loads(json.dumps(ledger))
del ledger3["items"][1]
write(os.path.join(WS, "ledger.json"), json.dumps(ledger3, ensure_ascii=False))
res = kn.run_verify([vault_path], WS)
gone = [r for pi in res["inputs"] for r in pi["results"]
        if r["status"] == "位置なし"]
check("照合: 出典から記録が消えていれば「位置なし」",
      len(gone) == 1 and gone[0]["locator"] == "items[1]",
      str([(r["locator"], r["status"]) for r in gone]))
write(os.path.join(WS, "ledger.json"), json.dumps(ledger, ensure_ascii=False))

# 読み取り専用：入力ファイルは変わらない
before = hashlib.sha256(open(vault_path, "rb").read()).hexdigest()
kn.run_verify([vault_path], WS)
after = hashlib.sha256(open(vault_path, "rb").read()).hexdigest()
check("読み取り専用: 検証で入力ファイルは変わらない", before == after, "")

# ------------------------------------------------------------------
# 連なりダイジェスト
# ------------------------------------------------------------------
d1 = kn.compute_digest(records, None)
d2 = kn.compute_digest(list(reversed(records)), None)
check("digest: 記録の並び順に依存しない", d1 == d2, d1[:12])
tampered = [dict(r) for r in records]
tampered[0]["sha256"] = "0" * 64
check("digest: ハッシュが1件変われば digest も変わる",
      kn.compute_digest(tampered, None) != d1, "")
check("digest: prev が変われば digest も変わる",
      kn.compute_digest(records, d1) != d1, "")

# ------------------------------------------------------------------
# 封筒の適合（conform）
# ------------------------------------------------------------------
inp = kn.load_input(vault_path)
env = kn.wrap_envelope(inp)
items = kn.check_envelope(env)
check("適合: 正しい封筒は全項目適合",
      all(i["ok"] for i in items),
      "／".join(i["item"] for i in items if not i["ok"]) or "全項目ok")

def ng_items(env2):
    return {i["item"] for i in kn.check_envelope(env2) if not i["ok"]}

bad = json.loads(json.dumps(env))
bad["format"] = "別の形式"
check("適合: format が違えば不適合", "format の値" in ng_items(bad), "")

bad = json.loads(json.dumps(env))
bad["record_count"] = 999
check("適合: record_count の食い違いを申告",
      "record_count の一致" in ng_items(bad), "")

bad = json.loads(json.dumps(env))
bad["records"][0]["sha256"] = "f" * 64
check("適合: 記録の改変は digest の不一致で申告",
      "連なりダイジェストの一致" in ng_items(bad), "")

bad = json.loads(json.dumps(env))
del bad["records"][1]
bad["record_count"] = len(bad["records"])
check("適合: 記録の欠けも digest の不一致で申告",
      "連なりダイジェストの一致" in ng_items(bad), "")

bad = json.loads(json.dumps(env))
for r in bad["records"]:
    if r["guarded"]:
        r["excerpt"] = "抜粋が残っている"
        break
bad["chain"]["digest"] = kn.compute_digest(bad["records"], None)
check("適合: guarded な記録に抜粋があれば不適合",
      "guarded の空欄（題と抜粋）" in ng_items(bad), "")

bad = json.loads(json.dumps(env))
bad["records"].append(dict(bad["records"][0]))
bad["record_count"] = len(bad["records"])
bad["chain"]["digest"] = kn.compute_digest(bad["records"], None)
check("適合: key の重複を申告", "key の重複なし" in ng_items(bad), "")

bad = json.loads(json.dumps(env))
bad["records"][0]["key"] = "x|y|z"
bad["chain"]["digest"] = kn.compute_digest(bad["records"], None)
check("適合: key の形の食い違いを申告",
      "記録の必須項目と key の形" in ng_items(bad), "")

# ------------------------------------------------------------------
# 写し同士の整合（mirror）と連なり（chain）
# ------------------------------------------------------------------
vault2 = json.loads(json.dumps(vault))
vault2["snapshots"][0]["records"][0]["sha256"] = "e" * 64
vault2_path = os.path.join(WS, "vault-copy.json")
write(vault2_path, json.dumps(vault2, ensure_ascii=False, indent=2))
res = kn.run_verify([vault_path, vault2_path], WS)
kinds = {f["kind"] for f in res["mirror_findings"]}
check("写し: ハッシュの食い違いを申告する",
      kinds == {"食い違い"}, str(kinds))

def sheet(basis):
    return ("# 引き継ぎシート — テスト\n\n## 根拠一覧\n\n```json\n"
            + json.dumps(basis, ensure_ascii=False, indent=2)
            + "\n```\n")
basis = [{k: r[k] for k in ("key", "source_id", "source_label", "path",
                            "locator", "title", "sha256")}
         for r in records[:3]]
sheet1 = os.path.join(WS, "sheet1.md")
sheet2 = os.path.join(WS, "sheet2.md")
write(sheet1, sheet(basis))
write(sheet2, sheet(basis[:2]))
res = kn.run_verify([sheet1, sheet2], WS)
check("連なり: 次のシートで根拠が欠ければ「欠けの疑い」",
      len(res["chain_findings"]) == 1
      and res["chain_findings"][0]["kind"] == "欠けの疑い",
      str(res["chain_findings"]))

# ------------------------------------------------------------------
# 記憶係の置き場（形式0）
# ------------------------------------------------------------------
store = {"tool": "記憶係", "version": "0.1.0", "next_seq": 3,
         "memories": [
             {"id": "m-0001", "kind": "fact", "text": "通常の記憶",
              "source": "テスト", "subject": "相手", "tags": [],
              "recorded_at": "2026-12-13T00:00:00+09:00",
              "sha256": kn.sha256_text("通常の記憶"), "guarded": False},
             {"id": "m-0002", "kind": "note", "text": "改変された記憶",
              "source": "テスト", "subject": "相手", "tags": [],
              "recorded_at": "2026-12-13T00:00:00+09:00",
              "sha256": kn.sha256_text("元の本文"), "guarded": False}],
         "tombstones": [{"id": "m-0000", "forgotten_at": "2026-12-13",
                         "reason": "テスト", "sha256": "a" * 64}]}
store_path = os.path.join(WS, "memory.json")
write(store_path, json.dumps(store, ensure_ascii=False, indent=2))
res = kn.run_verify([store_path], WS)
st = {r["locator"]: r["status"] for pi in res["inputs"] for r in pi["results"]}
check("記憶係: 置き場の本文ハッシュを照合する",
      st.get("#m-0001") == "一致" and st.get("#m-0002") == "不一致"
      and st.get("#m-0000:forgotten") == "墓碑（ハッシュのみ）",
      str(st))

# ------------------------------------------------------------------
# 連携：記録つなぎ係の実物で作った台帳とシートを検証する
# ------------------------------------------------------------------
WS2_ROOT = os.path.dirname(HERE)  # ~/workspace
SIBLINGS_OK = all(os.path.isdir(os.path.join(WS2_ROOT, d))
                  for d in ("tsunagi-tool", "kioku-tool"))
if not SIBLINGS_OK:
    for _n in ("連携: 記録つなぎ係の実物でスナップショットが作れる",
               "連携: 記録つなぎ係の台帳を検印係が「一致」と検証する",
               "連携: 記録つなぎ係の引き継ぎシートを検証する",
               "連携: 実物の改変をシートの検証で申告する",
               "連携: 記憶係の export を検印係が検証する"):
        skip(_n, "同じ作業場に記録つなぎ係・記憶係が無いため")
for tool_dir in ("tsunagi-tool", "kioku-tool") if SIBLINGS_OK else ():
    shutil.copytree(os.path.join(WS2_ROOT, tool_dir),
                    os.path.join(WS2, tool_dir),
                    ignore=shutil.ignore_patterns("test-run", "__pycache__",
                                                  "vault.json", "memory.json"))
if SIBLINGS_OK:
    write(os.path.join(WS2, "src.json"),
          json.dumps({"rows": [{"id": "r1", "name": "連携テスト行"}]},
                     ensure_ascii=False))
    tsunagi_cfg = {"sources": [{"id": "src", "kind": "json", "label": "連携元",
                                "path": "src.json"}],
                   "mirrors": [], "vault": "tsunagi-tool/vault.json"}
    write(os.path.join(WS2, "tsunagi-tool", "config.json"),
          json.dumps(tsunagi_cfg, ensure_ascii=False))
    r = subprocess.run([sys.executable,
                        os.path.join(WS2, "tsunagi-tool", "tsunagi.py"),
                        "snapshot", "--label", "連携テスト"],
                       capture_output=True, text=True)
    check("連携: 記録つなぎ係の実物でスナップショットが作れる",
          r.returncode == 0 and "保管した記録: 1件" in r.stdout,
          (r.stdout + r.stderr).strip()[:80])
    res = kn.run_verify([os.path.join(WS2, "tsunagi-tool", "vault.json")], WS2)
    st = [x["status"] for pi in res["inputs"] for x in pi["results"]]
    check("連携: 記録つなぎ係の台帳を検印係が「一致」と検証する",
          st == ["一致"], str(st))

    state = {"date": "2026-12-13", "owner": "テスト", "title": "連携シート",
             "done": ["済んだ事"], "pending": [], "cautions": [], "next": []}
    state_path = os.path.join(WS2, "state.json")
    write(state_path, json.dumps(state, ensure_ascii=False))
    sheet_path = os.path.join(WS2, "sheet.md")
    r = subprocess.run([sys.executable,
                        os.path.join(WS2, "tsunagi-tool", "tsunagi.py"),
                        "handoff", "--state", state_path, "--out", sheet_path],
                       capture_output=True, text=True)
    res = kn.run_verify([sheet_path], WS2)
    st = [x["status"] for pi in res["inputs"] for x in pi["results"]]
    check("連携: 記録つなぎ係の引き継ぎシートを検証する",
          r.returncode == 0 and st == ["一致"], str(st))

    # 連携元の実物を書き換えると、シートの検証で不一致になる
    write(os.path.join(WS2, "src.json"),
          json.dumps({"rows": [{"id": "r1", "name": "書き換えた行"}]},
                     ensure_ascii=False))
    res = kn.run_verify([sheet_path], WS2)
    st = [x["status"] for pi in res["inputs"] for x in pi["results"]]
    check("連携: 実物の改変をシートの検証で申告する",
          st == ["不一致"], str(st))
    write(os.path.join(WS2, "src.json"),
          json.dumps({"rows": [{"id": "r1", "name": "連携テスト行"}]},
                     ensure_ascii=False))

    # ------------------------------------------------------------------
    # 連携：記憶係の実物の export を検証する
    # ------------------------------------------------------------------
    kio = os.path.join(WS2, "kioku-tool", "kioku.py")
    def run_kioku(*argv):
        return subprocess.run([sys.executable, kio, *argv],
                              capture_output=True, text=True,
                              cwd=os.path.join(WS2, "kioku-tool"))
    r1 = run_kioku("remember", "--text", "連携テストの記憶", "--source", "テスト")
    r2 = run_kioku("remember", "--text", "連絡先は test@example.com です",
                   "--source", "テスト")
    export_path = os.path.join(WS2, "kioku-export.json")
    r3 = run_kioku("export", "--out", export_path)
    res = kn.run_verify([export_path], os.path.join(WS2, "kioku-tool"))
    st = [x["status"] for pi in res["inputs"] for x in pi["results"]]
    check("連携: 記憶係の export を検印係が検証する",
          r1.returncode == 0 and r3.returncode == 0
          and st and all(s == "一致" for s in st),
          str(st))

# ------------------------------------------------------------------
# CLI の終了コード
# ------------------------------------------------------------------
def run_cli(*argv):
    return subprocess.run([sys.executable, os.path.join(HERE, "kenin.py"),
                           *argv], capture_output=True, text=True)
r = run_cli("verify", vault_path, "--base", WS)
check("CLI: 問題なしの verify は終了コード0", r.returncode == 0,
      str(r.returncode))
env_path = os.path.join(WS, "envelope.json")
r = run_cli("wrap", vault_path, "--out", env_path)
env_data = read_json(env_path)
check("CLI: wrap で封筒が作られ digest が付く",
      r.returncode == 0 and bool(env_data["chain"]["digest"]),
      env_data["chain"]["digest"][:12])
r = run_cli("conform", env_path)
check("CLI: 正しい封筒の conform は終了コード0", r.returncode == 0,
      str(r.returncode))
bad_env = json.loads(json.dumps(env_data))
bad_env["records"] = bad_env["records"][:-1]
bad_path = os.path.join(WS, "envelope-bad.json")
write(bad_path, json.dumps(bad_env, ensure_ascii=False))
r = run_cli("conform", bad_path)
check("CLI: 記録の欠けた封筒の conform は終了コード1", r.returncode == 1,
      str(r.returncode))
# 封筒の連なり：次の封筒を prev でつなぐ
r = run_cli("wrap", vault_path, "--prev", env_data["chain"]["digest"],
            "--out", os.path.join(WS, "envelope2.json"))
env2 = read_json(os.path.join(WS, "envelope2.json"))
check("CLI: 封筒の連なり（prev）が付く",
      env2["chain"]["prev"] == env_data["chain"]["digest"], "")

# ------------------------------------------------------------------
failed = [n for n, ok in results if not ok]
print("")
print("合計 %d 件 / 合格 %d 件 / 失敗 %d 件 / 省略 %d 件"
      % (len(results), len(results) - len(failed), len(failed),
         len(skipped)))
if failed:
    print("失敗: %s" % "、".join(failed))
sys.exit(1 if failed else 0)
