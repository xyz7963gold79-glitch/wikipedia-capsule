#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
記録つなぎ係（tsunagi-tool）v0.3.0 の自動テスト。
テスト用の台帳と文書は test-run/ の中にだけ作る（正本とは混ぜない）。
最後に、実在のソフトウェアパソコン台帳への読み取り専用の確認を
1件だけ行う（snapshot はテスト用の台帳ファイルへ書く）。

  python3 run_tests.py
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tsunagi  # noqa: E402

TEST_DIR = os.path.join(HERE, "test-run")
WS_TEST = os.path.join(TEST_DIR, "ws")
results = []


def check(name, cond, evidence):
    results.append((name, bool(cond)))
    print("%s %s ― %s" % ("PASS" if cond else "FAIL", name, evidence))


def write(rel, content):
    path = os.path.join(WS_TEST, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    return path


def read(rel):
    with open(os.path.join(WS_TEST, rel), encoding="utf-8") as f:
        return f.read()


LEDGER = {
    "name": "テスト台帳",
    "items": [
        {"id": "T-001", "title": "期限の確認",
         "detail": "申し送りの期限は12月31日です"},
        {"id": "T-002", "title": "品質の記録",
         "detail": "確認の段階は実走確認です"},
        {"id": "T-003", "title": "連絡先メモ",
         "detail": "担当は someone@example.jp まで"},
    ],
}

DOC_V1 = (
    "# テスト文書\n\n"
    "冒頭の文です。\n\n"
    "## 期限の節\n\n"
    "期限と申し送りの話をここに書きます。\n\n"
    "## 別の節\n\n"
    "関係の無い話です。\n"
)

STATE = {
    "date": "2026-12-12",
    "owner": "記録部",
    "title": "テスト作業",
    "done": ["台帳の写し取り"],
    "pending": ["復元の確認"],
    "cautions": ["出典の無い事は作らない"],
    "next": ["restore を実行する"],
}


def main():
    os.makedirs(WS_TEST, exist_ok=True)
    # テスト用の作業場に読み替える（正本には触れない）
    tsunagi.WORKSPACE = WS_TEST
    tsunagi._HIKIDASHI = None
    hk = tsunagi.load_hikidashi()
    hk.WORKSPACE = WS_TEST

    write("ledger.json", json.dumps(LEDGER, ensure_ascii=False, indent=2))
    write("doc.md", DOC_V1)
    # 写しの組：copy-a と copy-b は同じはず、copy-c は食い違う物
    write("copy-a.txt", "同じはずの記録です。\n")
    write("copy-b.txt", "同じはずの記録です。\n")
    write("copy-c.txt", "中身が違う写しです。\n")

    config = {
        "sources": [
            {"id": "ledger", "label": "テスト台帳",
             "path": "ledger.json", "kind": "json"},
            {"id": "doc", "label": "テスト文書",
             "path": "doc.md", "kind": "md"},
        ],
        "mirrors": [
            {"name": "揃っている写し",
             "paths": ["copy-a.txt", "copy-b.txt"]},
            {"name": "食い違う写し",
             "paths": ["copy-a.txt", "copy-c.txt"]},
            {"name": "片方が無い写し",
             "paths": ["copy-a.txt", "copy-z.txt"]},
        ],
        "vault": "vault.json",
    }
    vpath = os.path.join(WS_TEST, "vault.json")
    if os.path.exists(vpath):
        os.remove(vpath)

    # 1. スナップショット：出典とハッシュ付きで台帳へ写し取る
    snap, _ = tsunagi.append_snapshot(config, label="初回", path=vpath)
    check("snapshot: レコードが台帳に入る",
          snap["record_count"] >= 5,
          f"record_count={snap['record_count']}")
    sample = [r for r in snap["records"] if not r["guarded"]][0]
    check("snapshot: 出典（場所＋位置）とハッシュが付く",
          bool(sample["path"] and sample["locator"]
               and len(sample["sha256"]) == 64),
          f"{sample['path']}（{sample['locator']}）")

    # 2. 個人情報ガード：連絡先メモは除外として数え、抜粋を出さない
    guarded = [r for r in snap["records"] if r["guarded"]]
    check("snapshot: 個人情報らしい記録は除外され抜粋が空",
          snap["excluded_count"] == 1 and len(guarded) == 1
          and guarded[0]["excerpt"] == "",
          f"excluded={snap['excluded_count']}")

    # 3. 検索は引き出し係の再利用：出典つきで当たる
    r = tsunagi.search_records(config, ["期限"])
    hit = r["hits"][0] if r["hits"] else {}
    check("search: 引き出し係の検索で出典つきヒット",
          r["hit_count"] >= 1 and bool(hit.get("path")),
          f"hit_count={r['hit_count']}")

    # 4. 写しの照合：一致／食い違い／不足を分けて申告する
    mirrors = tsunagi.check_mirrors(config)
    by_name = {g["name"]: g["status"] for g in mirrors}
    check("check mirrors: 揃っている写しは「一致」",
          by_name.get("揃っている写し") == "一致",
          str(by_name))
    check("check mirrors: 食い違う写しは「食い違い」",
          by_name.get("食い違う写し") == "食い違い",
          str(by_name))
    check("check mirrors: 片方が無ければ「不足」",
          by_name.get("片方が無い写し") == "不足",
          str(by_name))

    # 5. 時点の照合：無変更なら申告ゼロ
    vault = tsunagi.load_vault(vpath)
    drift0 = tsunagi.check_drift(config, vault)
    check("check drift: 無変更なら変更・消失・追加すべて0",
          drift0 is not None and not drift0["changed"]
          and not drift0["missing"] and not drift0["added"],
          f"unchanged={drift0['unchanged_count'] if drift0 else '-'}")

    # 5b. 増分スナップショット：変わっていないソースは写し直さない
    write("inc-ledger.json", json.dumps(LEDGER, ensure_ascii=False, indent=2))
    write("inc-doc.md", DOC_V1)
    inc_config = {
        "sources": [
            {"id": "inc-ledger", "label": "増分テスト台帳",
             "path": "inc-ledger.json", "kind": "json"},
            {"id": "inc-doc", "label": "増分テスト文書",
             "path": "inc-doc.md", "kind": "md"},
        ],
        "mirrors": [],
        "vault": "inc-vault.json",
    }
    inc_vpath = os.path.join(WS_TEST, "inc-vault.json")
    if os.path.exists(inc_vpath):
        os.remove(inc_vpath)
    inc1, _ = tsunagi.append_snapshot(inc_config, label="増分初回",
                                      path=inc_vpath)
    inc2, _ = tsunagi.append_snapshot(inc_config, label="増分2回目",
                                      path=inc_vpath)
    inc_raw = tsunagi.load_vault(inc_vpath)
    inc_storage = inc_raw["snapshots"][-1]
    check("incremental: 無変更の2回目はレコード実体を写し直さない",
          "records" not in inc_storage
          and all("records_from_snapshot" in g
                  for g in inc_storage["record_groups"])
          and inc2["incremental"]["reused_record_count"]
          == inc1["record_count"],
          f"reused={inc2['incremental']['reused_record_count']}")
    inc_latest = tsunagi.latest_snapshot(inc_raw)
    check("incremental: 参照入りでも最新スナップショットを展開できる",
          len(inc_latest["records"]) == inc1["record_count"],
          f"records={len(inc_latest['records'])}")
    write("inc-doc.md", DOC_V1.replace("期限と申し送りの話をここに書きます。",
                                       "期限の話を変更しました。"))
    inc3, _ = tsunagi.append_snapshot(inc_config, label="増分3回目",
                                      path=inc_vpath)
    inc3_groups = {g["source_id"]: g
                   for g in tsunagi.load_vault(inc_vpath)["snapshots"][-1]
                   ["record_groups"]}
    check("incremental: 変わったソースだけを読み直す",
          "records_from_snapshot" in inc3_groups["inc-ledger"]
          and "records" in inc3_groups["inc-doc"]
          and inc3["incremental"]["reused_sources"] == ["inc-ledger"],
          str(inc3["incremental"]))

    # 5c. 流し読み（v0.3.0）：一括収集と同じキー・ハッシュを返す
    bulk = tsunagi.collect_records(config)
    bulk_map = {r["key"]: r["sha256"] for r in bulk["records"]}
    stream_map = {}
    for src in config["sources"]:
        for rec in tsunagi.iter_source_records(src, light=True):
            stream_map[rec["key"]] = rec["sha256"]
    check("streaming: 流し読みのキーとハッシュが一括収集と一致する",
          stream_map == bulk_map and len(stream_map) == len(bulk_map),
          f"stream={len(stream_map)} bulk={len(bulk_map)}")
    inc_vault_now = tsunagi.load_vault(inc_vpath)
    inc_latest_raw = inc_vault_now["snapshots"][-1]
    iter_keys = [r["key"] for r in tsunagi.iter_snapshot_records(
        inc_latest_raw, inc_vault_now)]
    mat_keys = [r["key"] for r in
                tsunagi.latest_snapshot(inc_vault_now)["records"]]
    check("streaming: 世代参照の流し読みが展開と同じレコードをたどる",
          iter_keys == mat_keys,
          f"iter={len(iter_keys)} materialized={len(mat_keys)}")
    drift_inc = tsunagi.check_drift(inc_config, inc_vault_now)
    check("streaming: 参照入り台帳でも時点の照合ができ無変更なら申告0",
          drift_inc is not None and not drift_inc["changed"]
          and not drift_inc["missing"] and not drift_inc["added"],
          f"unchanged={drift_inc['unchanged_count'] if drift_inc else '-'}")
    write("inc-doc.md", DOC_V1.replace("冒頭の文です。",
                                       "冒頭の文を変更しました。"))
    drift_inc2 = tsunagi.check_drift(
        inc_config, tsunagi.load_vault(inc_vpath))
    check("streaming: 参照入り台帳で変更を申告できる",
          drift_inc2 is not None and len(drift_inc2["changed"]) >= 1,
          f"changed={len(drift_inc2['changed']) if drift_inc2 else '-'}")
    write("inc-doc.md", DOC_V1.replace(
        "期限と申し送りの話をここに書きます。", "期限の話を変更しました。"))

    # 6. 引き継ぎシート：状態と根拠一覧が1枚に固まる
    check_res = tsunagi.run_check(config, vault)
    sheet, basis = tsunagi.build_handoff(STATE, snap, check_res)
    check("handoff: 作業状態の項目がシートに入る",
          "テスト作業" in sheet and "台帳の写し取り" in sheet
          and "restore を実行する" in sheet,
          "title/done/next を確認")
    check("handoff: 根拠一覧（出典＋ハッシュ）が入る",
          len(basis) >= 5
          and all(len(b["sha256"]) == 64 for b in basis),
          f"basis={len(basis)}")
    check("handoff: 除外した記録は根拠に入らない",
          all("someone@example.jp" not in json.dumps(b, ensure_ascii=False)
              for b in basis),
          "連絡先メモは根拠に無い")
    parsed = tsunagi.parse_handoff_sheet(sheet)
    check("handoff: シートから根拠一覧を読み戻せる",
          len(parsed) == len(basis), f"parsed={len(parsed)}")

    # 7. 復元：無変更なら根拠の全件が出典つきで戻る
    res0 = tsunagi.restore(sheet, config)
    check("restore: 無変更なら全件復元",
          len(res0["restored"]) == len(basis)
          and not res0["changed"] and not res0["missing"],
          f"restored={len(res0['restored'])}/{res0['basis_count']}")
    check("restore: 復元した記録に出典と抜粋が付く",
          bool(res0["restored"][0]["basis"]["path"])
          and bool(res0["restored"][0]["excerpt"]),
          res0["restored"][0]["basis"]["path"])

    # 8. 実物を変更・削除・追加して、時点の照合と復元の申告を見る
    doc_v2 = (
        "# テスト文書\n\n"
        "冒頭の文です。\n\n"
        "## 期限の節\n\n"
        "期限は1月31日に変わりました。\n"
    )  # 期限の節は変更、「別の節」は節ごと削除
    write("doc.md", doc_v2)
    ledger2 = json.loads(json.dumps(LEDGER))
    del ledger2["items"][1]  # T-002 を消す
    ledger2["items"].append({"id": "T-004", "title": "新しい記録",
                             "detail": "追加された記録です"})
    write("ledger.json", json.dumps(ledger2, ensure_ascii=False, indent=2))

    drift1 = tsunagi.check_drift(config, tsunagi.load_vault(vpath))
    check("check drift: 変更・消失・追加を分けて申告する",
          len(drift1["changed"]) >= 1 and len(drift1["missing"]) >= 1
          and len(drift1["added"]) >= 1,
          f"changed={len(drift1['changed'])} "
          f"missing={len(drift1['missing'])} added={len(drift1['added'])}")

    res1 = tsunagi.restore(sheet, config)
    check("restore: 変わった記録と消えた記録を申告する",
          len(res1["changed"]) >= 1 and len(res1["missing"]) >= 1
          and len(res1["restored"]) < len(basis),
          f"restored={len(res1['restored'])} "
          f"changed={len(res1['changed'])} missing={len(res1['missing'])}")

    # 9. 正直な0件：空の置き場では作らない
    empty_cfg = {"sources": [], "mirrors": [], "vault": "vault.json"}
    snap_e = tsunagi.take_snapshot(empty_cfg)
    res_e = tsunagi.restore(
        tsunagi.build_handoff(STATE, snap_e, None)[0], empty_cfg)
    check("empty: 置き場が空なら記録0件・復元0件と正直に出す",
          snap_e["record_count"] == 0 and res_e["basis_count"] == 0
          and not res_e["restored"],
          f"records={snap_e['record_count']}")

    # 10. CLIの煙テスト
    sheet_path = write("sheet.md", sheet)
    rc = tsunagi.main(["--config", os.path.join(HERE, "config.json"),
                       "--vault", os.path.join(TEST_DIR, "cli-vault.json"),
                       "snapshot", "--label", "CLI確認"])
    check("CLI: snapshot が動く", rc == 0, f"rc={rc}")
    rc = tsunagi.main(["--config", os.path.join(HERE, "config.json"),
                       "--vault", os.path.join(TEST_DIR, "cli-vault.json"),
                       "check"])
    check("CLI: check が動く", rc == 0, f"rc={rc}")
    rc = tsunagi.main(["restore", "--sheet", sheet_path])
    check("CLI: restore が動く（テスト用の台帳で照合）",
          rc == 0, f"rc={rc}")

    # 11. 実在の台帳への読み取り専用の確認（引き出し係と同じ流儀）
    tsunagi.WORKSPACE = os.path.dirname(HERE)
    hk.WORKSPACE = tsunagi.WORKSPACE
    real_cfg = tsunagi.load_config()
    real = tsunagi.collect_records(real_cfg)
    check("実物: ソフトウェアパソコン台帳から記録が引ける",
          real["records"] and not real["errors"],
          f"records={len(real['records'])} errors={real['errors']}")

    failed = [n for n, ok in results if not ok]
    print("")
    print(f"合計 {len(results)} 件中 {len(results) - len(failed)} 件合格"
          f"／失敗 {len(failed)} 件")
    if failed:
        print("失敗: " + "、".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
