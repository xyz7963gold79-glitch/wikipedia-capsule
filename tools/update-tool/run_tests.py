#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""アップデート係（update-tool）のテスト。

新規機能（内容証明つき手順書／適用前照合）と、既存機能（台帳の点検・
手順書生成・証明のない手順書の後方互換）の回帰を確かめる。
一時フォルダに小さな作業場を作って動かすので、実物の台帳は汚さない。

実行: python3 run_tests.py
終了コード: 全件合格なら 0、失敗があれば 1。
"""
import importlib.util
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

spec = importlib.util.spec_from_file_location(
    "update_check", os.path.join(HERE, "update_check.py"))
uc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(uc)
from ais_pipeline import content_proof, verify_proof  # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print("[%s] %s%s" % ("合格" if cond else "不合格", name,
                          (" — " + detail) if (detail and not cond) else ""))


def build_ws(tmp):
    """tmp/ws/update-tool を uc の HERE/WS として使う小さな作業場を作る。"""
    ws = os.path.join(tmp, "ws")
    tool = os.path.join(ws, "update-tool")
    os.makedirs(os.path.join(tool, "plans"))
    os.makedirs(os.path.join(ws, "pkg"))
    with open(os.path.join(ws, "pkg", "a.txt"), "w", encoding="utf-8") as f:
        f.write("あたらしい中身A\n")
    with open(os.path.join(ws, "pkg", "b.txt"), "w", encoding="utf-8") as f:
        f.write("あたらしい中身B\n")
    with open(os.path.join(ws, "pkg", "manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"version": "1.0"}, f)
    uc.WS = ws
    uc.HERE = tool
    uc.BOOK_PATH = os.path.join(tool, "versions.json")
    book = {
        "version": uc.VERSION,
        "targets": [{
            "id": "demo", "name": "見本道具",
            "internal": {
                "path": "pkg", "version": "1.0",
                "version_source": {"kind": "json-field",
                                   "file": "pkg/manifest.json",
                                   "field": "version"},
                "watch_files": ["pkg/a.txt"],
            },
            "sales": None, "zenodo": None, "booth": None,
        }],
    }
    return ws, tool, book


def main():
    tmp = tempfile.mkdtemp(prefix="update-tool-test-")
    try:
        ws, tool, book = build_ws(tmp)

        # --- 既存機能の回帰 ---
        status, _ = uc.check_target(book["targets"][0])
        check("既存：台帳と実物が一致すれば正常", status == uc.OK, status)
        bad = json.loads(json.dumps(book["targets"][0]))
        bad["internal"]["version"] = "9.9"
        status, _ = uc.check_target(bad)
        check("既存：台帳と実物が食い違えば異常", status == uc.BAD, status)
        v, err = uc.read_version_from_source(
            {"kind": "json-field", "file": "pkg/manifest.json", "field": "version"})
        check("既存：json-field で実物の版が読める", err is None and v == "1.0", str((v, err)))
        v, err = uc.read_version_from_source(
            {"kind": "json-field", "file": "pkg/nai.json", "field": "version"})
        check("既存：無いファイルは理由つきで読めない", v is None and err is not None)

        # 証明なしの手順書（従来形式）が作れること
        rc = uc.make_plan(book, "demo")
        plans = [n for n in os.listdir(os.path.join(tool, "plans"))
                 if n.startswith("plan-demo-")]
        check("既存：証明なし手順書が生成できる", rc == 0 and len(plans) == 1, str(plans))
        plan_plain = os.path.join(tool, "plans", plans[0])
        with open(plan_plain, encoding="utf-8") as f:
            plain_text = f.read()
        check("既存：証明なし手順書に証明ブロックが無い",
              "proof-json" not in plain_text)
        rc = uc.apply_plan(plan_plain)
        check("互換：証明のない手順書の --apply は従来どおり 0",
              rc == 0, str(rc))

        # --- 新規：内容証明つき手順書 ---
        rc = uc.make_plan(book, "demo", files=["pkg/a.txt", "pkg/b.txt"])
        check("新規：証明つき手順書が生成できる", rc == 0, str(rc))
        plans = sorted(n for n in os.listdir(os.path.join(tool, "plans"))
                       if n.startswith("plan-demo-"))
        plan_proof = os.path.join(tool, "plans", plans[-1])
        with open(plan_proof, encoding="utf-8") as f:
            proof_text = f.read()
        check("新規：手順書に証明ブロックが記録される", "proof-json" in proof_text)
        m = uc.PROOF_BLOCK_RE.search(proof_text)
        data = json.loads(m.group(1))
        expect = content_proof([os.path.join(ws, "pkg/a.txt"),
                                os.path.join(ws, "pkg/b.txt")])
        check("新規：証明の件数が合う", data["proof"]["count"] == 2)
        check("新規：証明の合計バイト数が合う",
              data["proof"]["total_bytes"] == expect["total_bytes"])
        check("新規：証明のMerkleルートが基盤の計算と合う",
              data["proof"]["merkle_root"] == expect["merkle_root"])

        # --- 新規：適用前照合（合格） ---
        rc = uc.apply_plan(plan_proof)
        check("新規：中身が同じなら照合合格で 0", rc == 0, str(rc))
        with open(os.path.join(tool, "plans", "apply-log.json"), encoding="utf-8") as f:
            log = json.load(f)
        check("新規：合格が記録される",
              any(e["result"].startswith("照合合格") for e in log), str(log))

        # --- 新規：適用前照合（不一致なら止めて記録） ---
        with open(os.path.join(ws, "pkg", "b.txt"), "a", encoding="utf-8") as f:
            f.write("書き換え\n")
        rc = uc.apply_plan(plan_proof)
        check("新規：中身が変われば適用せず 1 で止まる", rc == 1, str(rc))
        with open(os.path.join(tool, "plans", "apply-log.json"), encoding="utf-8") as f:
            log = json.load(f)
        last = log[-1]
        check("新規：停止が記録される",
              last["result"].startswith("適用せず停止") and len(last["diffs"]) >= 1,
              str(last))
        with open(plan_proof, encoding="utf-8") as f:
            tail = f.read()
        check("新規：手順書の末尾にも停止が残る", "適用せず停止" in tail)

        # ファイルが消えた場合も止まる
        os.remove(os.path.join(ws, "pkg", "a.txt"))
        rc = uc.apply_plan(plan_proof)
        check("新規：ファイルが無ければ適用せず 1 で止まる", rc == 1, str(rc))

        # --- 基盤の決め：ファイルごとのハッシュは合否に使わない ---
        p2 = content_proof([os.path.join(ws, "pkg", "b.txt")])
        p2_fake = dict(p2)
        p2_fake["file_hashes"] = {"b.txt": "0" * 64}  # 参考記録だけ偽物にする
        ok, diffs = verify_proof([os.path.join(ws, "pkg", "b.txt")], p2_fake)
        check("決め：file_hashes が違っても合否には影響しない",
              ok and diffs == [], str((ok, diffs)))
        ok, diffs = verify_proof([os.path.join(ws, "pkg", "b.txt")],
                                 dict(p2, count=99))
        check("決め：件数が違えば不合格になる", not ok and len(diffs) >= 1)

        # --- 版の整合 ---
        check("版：本体 VERSION は 0.2.0", uc.VERSION == "0.2.0", uc.VERSION)
        real_book = json.load(open(os.path.join(HERE, "versions.json"),
                                   encoding="utf-8"))
        check("版：台帳の版と本体が一致する",
              real_book["version"] == uc.VERSION, real_book["version"])
        mine = [t for t in real_book["targets"] if t["id"] == "update-tool"][0]
        check("版：台帳のアップデート係の写しも同じ版",
              mine["internal"]["version"] == uc.VERSION,
              mine["internal"]["version"])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    failed = [r for r in RESULTS if not r[1]]
    print("-" * 60)
    print("合計 %d 件／合格 %d 件／不合格 %d 件"
          % (len(RESULTS), len(RESULTS) - len(failed), len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
