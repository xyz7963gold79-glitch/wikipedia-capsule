#!/usr/bin/env python3
# アップデート係（update-tool）: 版のずれと、台帳の記録と実物のずれを表示する。
# 設計書: ~/workspace/your_files/アップデートシステム・設計書.md
# 使い方:
#   python3 update_check.py            全対象の点検
#   python3 update_check.py --plan <id> 対象の更新手順書を生成する
# 終了コード: 台帳と実物の不一致（異常）があれば 1、なければ 0。
import json
import os
import sys
import zipfile
from datetime import date, datetime

# アンドロイド対応：標準出力の文字コードが UTF-8 でない環境でも、
# 日本語の表示で落ちないようにする（UTF-8 の環境では何もしない）。
for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
WS = os.path.dirname(HERE)
BOOK_PATH = os.path.join(HERE, "versions.json")

OK, WARN, BAD = "正常", "注意", "異常"
RANK = {OK: 0, WARN: 1, BAD: 2}


def ws_path(rel):
    return os.path.join(WS, rel)


def read_json_file(rel):
    with open(ws_path(rel), encoding="utf-8") as f:
        return json.load(f)


def read_version_from_source(source, zip_rel=None):
    """version_source の指定に従い、実物の版を読む。読めなければ (None, 理由)。"""
    if not source or source.get("kind") == "none":
        return None, "機械で読む欄なし（記録のみ）"
    kind = source.get("kind")
    if kind == "json-field":
        rel = source["file"]
        if not os.path.exists(ws_path(rel)):
            return None, "ファイルが見当たらない: %s" % rel
        try:
            data = read_json_file(rel)
        except Exception as e:
            return None, "読み取り失敗: %s" % e
        return data.get(source["field"]), None
    if kind == "zip-json-field":
        if not zip_rel or not os.path.exists(ws_path(zip_rel)):
            return None, "ZIPが見当たらない"
        try:
            with zipfile.ZipFile(ws_path(zip_rel)) as z:
                names = [n for n in z.namelist() if n.endswith(source["file"])]
                if not names:
                    return None, "ZIP内に %s が無い" % source["file"]
                data = json.loads(z.read(names[0]).decode("utf-8"))
        except Exception as e:
            return None, "ZIPの読み取り失敗: %s" % e
        return data.get(source["field"]), None
    return None, "未知の kind: %s" % kind


def fmt_ver(v):
    return "（版番号なし）" if v is None else str(v)


def mtime(rel):
    p = ws_path(rel)
    return os.path.getmtime(p) if os.path.exists(p) else None


def check_target(t):
    """1対象を点検し、(状態, 行リスト) を返す。"""
    lines = []
    status = OK

    def bump(s):
        nonlocal status
        if RANK[s] > RANK[status]:
            status = s

    internal = t.get("internal") or {}
    ipath = internal.get("path")
    if ipath:
        if os.path.exists(ws_path(ipath)):
            lines.append("  社内版: %s にあります" % ipath)
        else:
            lines.append("  社内版: %s が見当たりません" % ipath)
            bump(BAD)
    i_recorded = internal.get("version")
    i_actual, i_err = read_version_from_source(internal.get("version_source"))
    if i_err is None:
        lines.append("  社内版の版: 台帳 %s ／ 実物 %s" % (fmt_ver(i_recorded), fmt_ver(i_actual)))
        if i_recorded != i_actual:
            lines.append("    → 台帳の記録と実物が食い違っています")
            bump(BAD)
    else:
        lines.append("  社内版の版: 台帳 %s（%s）" % (fmt_ver(i_recorded), i_err))
    internal_ver = i_actual if i_err is None else i_recorded

    sales = t.get("sales")
    if sales:
        zip_rel = sales.get("zip")
        zip_ok = zip_rel and os.path.exists(ws_path(zip_rel))
        if zip_ok:
            lines.append("  販売版: ZIP あります（%s）" % zip_rel)
        else:
            lines.append("  販売版: ZIP が見当たりません（%s）" % zip_rel)
            bump(BAD)
        s_recorded = sales.get("version")
        s_actual, s_err = read_version_from_source(sales.get("version_source"), zip_rel=zip_rel)
        if s_err is None:
            lines.append("  販売版の版: 台帳 %s ／ 実物 %s" % (fmt_ver(s_recorded), fmt_ver(s_actual)))
            if s_recorded != s_actual:
                lines.append("    → 台帳の記録と実物が食い違っています")
                bump(BAD)
        else:
            lines.append("  販売版の版: 台帳 %s（%s）" % (fmt_ver(s_recorded), s_err))
        sales_ver = s_actual if s_err is None else s_recorded
        if internal_ver is not None and sales_ver is not None and internal_ver != sales_ver:
            lines.append("  → 版のずれ: 社内版 %s に対して販売版 %s" % (fmt_ver(internal_ver), fmt_ver(sales_ver)))
            bump(WARN)
        # 日付による判定: 社内版の監視ファイルが ZIP より新しければ、販売版が古い可能性
        if zip_ok:
            zip_m = mtime(zip_rel)
            newer = []
            for rel in internal.get("watch_files", []):
                m = mtime(rel)
                if m is not None and zip_m is not None and m > zip_m:
                    newer.append(rel)
            if newer:
                lines.append("  → 販売版が古い可能性: 社内版の方が新しいファイルがあります（%s）" % "、".join(newer))
                bump(WARN)
    else:
        lines.append("  販売版: なし（社内のみ）")

    zenodo = t.get("zenodo")
    if zenodo:
        sf = zenodo.get("state_file")
        if sf and os.path.exists(ws_path(sf)):
            try:
                st = read_json_file(sf)
                z_ver, z_doi = st.get("version"), st.get("doi")
                lines.append("  Zenodo: 状態ファイルの版 %s ／ DOI %s" % (fmt_ver(z_ver), z_doi))
                if z_ver != zenodo.get("version") or z_doi != zenodo.get("doi"):
                    lines.append("    → 台帳の記録と状態ファイルが食い違っています")
                    bump(BAD)
                if internal_ver is not None and z_ver is not None and internal_ver != z_ver:
                    lines.append("  → 版のずれ: 社内版 %s に対して Zenodo %s" % (fmt_ver(internal_ver), fmt_ver(z_ver)))
                    bump(WARN)
            except Exception as e:
                lines.append("  Zenodo: 状態ファイルの読み取り失敗: %s" % e)
                bump(BAD)
        else:
            lines.append("  Zenodo: 状態ファイルが見当たりません（%s）" % sf)
            bump(BAD)
    booth = t.get("booth")
    if booth:
        lines.append("  BOOTH: %s（ファイルの中身は機械で読めないため、手作業確認の対象）" % booth.get("item_url"))
    return status, lines


def make_plan(book, target_id):
    t = next((x for x in book["targets"] if x["id"] == target_id), None)
    if t is None:
        print("対象が見当たりません: %s" % target_id)
        print("登録済み: %s" % "、".join(x["id"] for x in book["targets"]))
        return 1
    today = date.today().isoformat()
    internal = t.get("internal") or {}
    lines = []
    lines.append("# 更新手順書：%s" % t["name"])
    lines.append("")
    lines.append("（%s 生成。アップデート係 update_check.py --plan %s）" % (today, target_id))
    lines.append("")
    lines.append("現在の版：社内版 %s" % fmt_ver(internal.get("version")))
    if t.get("sales"):
        lines.append("／販売版 %s" % fmt_ver(t["sales"].get("version")))
    if t.get("zenodo"):
        lines.append("／Zenodo %s（DOI %s）" % (fmt_ver(t["zenodo"].get("version")), t["zenodo"].get("doi")))
    lines.append("")
    lines.append("## 手順")
    lines.append("")
    lines.append("- [ ] 1. 社内版（%s）を変更し、版を上げる" % internal.get("path"))
    lines.append("- [ ] 2. versions.json の写しを新しい版に直す")
    lines.append("- [ ] 3. `python3 update_check.py` を回し、影響範囲（版のずれ）を確認する")
    n = 4
    if t.get("sales"):
        lines.append("- [ ] %d. 販売パッケージ（%s）のファイルを差し替え、ZIP を作り直す" % (n, t["sales"].get("package_dir")))
        n += 1
        lines.append("- [ ] %d. ZIP の中身と版が社内版と一致することを確かめる（update_check.py で再確認）" % n)
        n += 1
    if t.get("zenodo"):
        lines.append("- [ ] %d. Zenodo へ新版を出す（※公開は指示と承認を受けてから。自動では行わない）" % n)
        n += 1
        lines.append("- [ ] %d. 状態ファイル（%s）の版と DOI を更新し、公開 API で published を確認する" % (n, t["zenodo"].get("state_file")))
        n += 1
    if t.get("booth"):
        lines.append("- [ ] %d. BOOTH の商品ファイルを差し替える（※ブラウザでの手作業。商品ページ: %s）" % (n, t["booth"].get("item_url")))
        n += 1
    lines.append("- [ ] %d. 整備係（maintenance-tool/maint.py）を回し、台帳と実物のずれが無いことを確かめる" % n)
    lines.append("")
    text = "\n".join(lines)
    out_rel = os.path.join("plans", "plan-%s-%s.md" % (target_id, today))
    with open(os.path.join(HERE, out_rel), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    print(text)
    print("手順書を保存しました: update-tool/%s" % out_rel)
    return 0


def main(argv):
    with open(BOOK_PATH, encoding="utf-8") as f:
        book = json.load(f)
    if len(argv) >= 3 and argv[1] == "--plan":
        return make_plan(book, argv[2])
    print("=" * 60)
    print("アップデート係（版のずれ・台帳と実物のずれの点検）")
    print("台帳の版：%s　対象：%d件　%s" % (book.get("version"), len(book["targets"]), datetime.now().strftime("%Y-%m-%d %H:%M")))
    print("=" * 60)
    counts = {OK: 0, WARN: 0, BAD: 0}
    for t in book["targets"]:
        status, lines = check_target(t)
        counts[status] += 1
        print("[%s] %s（%s）" % (status, t["name"], t["id"]))
        for ln in lines:
            print(ln)
    print("-" * 60)
    print("合計: 正常 %d ／ 注意 %d ／ 異常 %d" % (counts[OK], counts[WARN], counts[BAD]))
    if counts[BAD]:
        print("台帳の記録と実物に食い違いがあります。まず台帳か実物を直してください。")
        return 1
    if counts[WARN]:
        print("版のずれ、または販売版が古い可能性があります。--plan で手順書を出せます。")
    else:
        print("版のずれは見つかりませんでした。")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
