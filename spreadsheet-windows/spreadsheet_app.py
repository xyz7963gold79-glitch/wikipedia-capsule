#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""spreadsheet_app.py — 表計算作成AI（Windowsアプリ版）

spreadsheet_ai.py（本体）の画面版です。コマンドラインではなく、
テンプレートを選んで、データ（JSON）を入力して、ボタン1つで
表計算ファイル（xlsx／csv）を作ります。

計算とファイル生成は本体 spreadsheet_ai.py の仕組みをそのまま
使います。このファイルは「画面」と「自己点検」の係です。

自己点検モード:
  spreadsheet_app.py --selftest
  画面を開かずに、見本データで全テンプレートの生成と点検を行い、
  結果を selftest-result.txt に書いて終了します（自動検証用）。

撮影用オプション:
  spreadsheet_app.py --shot-size 1920x1080
  ストア提出用スクリーンショットの撮影専用です。窓を最初から
  指定した大きさで組み立てます（画面より大きな窓でも、アプリ側で
  その大きさに組み立てるので、撮影係は窓の全面を取り出せます）。
  通常の利用では使いません。
"""

import json
import os
import sys
import tempfile

# 本体（同じフォルダ／PyInstaller の展開先から読み込む）
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import spreadsheet_ai as core

# Windows のコンソール（cp1252 等）でも日本語を表示できるよう、
# 標準出力と標準エラーを UTF-8 に切り替える。画面なし exe 等で
# 出力先が無い場合は何もしない。
for _stream in (sys.stdout, sys.stderr):
    try:
        if _stream is not None:
            _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

APP_NAME = "表計算作成AI"
APP_VERSION = core.VERSION + "-win1"

TEMPLATE_LABELS = [
    ("invoice", "請求書"),
    ("estimate", "見積書"),
    ("ledger", "台帳"),
    ("summary", "集計表"),
    ("custom", "カスタム（列の定義から作る自由な表）"),
]


def resource_path(rel):
    """開発時と PyInstaller 実行時の両方で、付属ファイルの場所を返す。"""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)


def load_sample(name):
    """見本データ（samples/<name>.json）を読み込む。"""
    path = resource_path(os.path.join("samples", name + ".json"))
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def build_from_text(template, text, out_path, blank=False):
    """画面の入力から表を作る。結果の要約（文字列）を返す。"""
    if blank:
        data = {}
        if template in ("invoice", "estimate"):
            data = {"items": [{}, {}, {}]}
        elif template == "ledger":
            data = {"entries": []}
        elif template == "summary":
            data = {"rows": []}
        sheet = core.BUILDERS[template](data)
    else:
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise core.SpecError("データの JSON が読み取れません: {}".format(e))
        if not isinstance(data, dict):
            raise core.SpecError("データの中身は { } で囲んだ形にしてください")
        if template == "custom":
            sheet = core.build_custom(data)
        else:
            sheet = core.BUILDERS[template](data)
    core.write_sheet(sheet, out_path)
    lines = ["作りました: {}".format(out_path)]
    for k, v in sheet.get("expect", {}).items():
        lines.append("  {} = {}".format(k, v))
    return "\n".join(lines)


# ----------------------------------------------------------------------------
# 自己点検（画面なし）
# ----------------------------------------------------------------------------

def run_selftest():
    results = []
    ok_all = True
    tmpdir = tempfile.mkdtemp(prefix="spreadsheet_selftest_")
    for name in ("invoice", "estimate", "ledger", "summary"):
        try:
            text = load_sample(name)
            data = json.loads(text)
            sheet = core.BUILDERS[name](data)
            for ext in ("xlsx", "csv"):
                out = os.path.join(tmpdir, "selftest_{}.{}".format(name, ext))
                core.write_sheet(sheet, out)
                problems = core.check_file(out, sheet)
                if problems:
                    raise core.SpecError("; ".join(problems))
            results.append("PASS {} (xlsx/csv 生成と点検)".format(name))
        except Exception as e:  # 点検のため、例外は結果に残す
            ok_all = False
            results.append("FAIL {}: {}".format(name, e))
    try:
        text = load_sample("custom")
        spec = json.loads(text)
        sheet = core.build_custom(spec)
        out = os.path.join(tmpdir, "selftest_custom.xlsx")
        core.write_sheet(sheet, out)
        problems = core.check_file(out, sheet)
        if problems:
            raise core.SpecError("; ".join(problems))
        results.append("PASS custom (xlsx 生成と点検)")
    except Exception as e:
        ok_all = False
        results.append("FAIL custom: {}".format(e))
    try:
        sheet = core.BUILDERS["invoice"]({"items": [{}, {}, {}]})
        out = os.path.join(tmpdir, "selftest_blank.xlsx")
        core.write_sheet(sheet, out)
        results.append("PASS blank invoice (雛形の生成)")
    except Exception as e:
        ok_all = False
        results.append("FAIL blank invoice: {}".format(e))

    header = "{} v{} 自己点検".format(APP_NAME, APP_VERSION)
    body = header + "\n" + "\n".join(results) + "\n"
    body += "結果: {}\n".format("全件合格" if ok_all else "不合格あり")
    result_path = os.path.join(os.getcwd(), "selftest-result.txt")
    with open(result_path, "w", encoding="utf-8") as fh:
        fh.write(body)
    try:
        print(body)
    except Exception:
        pass
    return 0 if ok_all else 1


# ----------------------------------------------------------------------------
# 画面
# ----------------------------------------------------------------------------

def parse_shot_size(argv):
    """撮影用オプション --shot-size WxH を解釈する。

    対応する書き方: --shot-size 1600x1000 / --shot-size=1600x1000
    解釈できない・範囲外の指定は None（通常サイズ）として扱います。
    """
    value = None
    args = list(argv)
    for i, token in enumerate(args):
        if token == "--shot-size" and i + 1 < len(args):
            value = args[i + 1]
        elif token.startswith("--shot-size="):
            value = token.split("=", 1)[1]
    if not value:
        return None
    try:
        w_text, h_text = value.lower().split("x", 1)
        w, h = int(w_text), int(h_text)
    except (ValueError, AttributeError):
        return None
    if 800 <= w <= 2560 and 600 <= h <= 1440:
        return (w, h)
    return None


def run_gui(shot_size=None):
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    root = tk.Tk()
    root.title("{} v{}".format(APP_NAME, APP_VERSION))
    if shot_size:
        # 撮影用: 最初から指定の大きさで組み立てる（外から広げるより確実）
        root.geometry("{}x{}".format(shot_size[0], shot_size[1]))
    else:
        root.geometry("820x720")
    root.minsize(720, 620)
    # 動作確認の撮影で大きな画面に広げられるよう、最大サイズだけ広げておく
    # （Tk の既定の最大サイズは画面サイズのため、小さな画面では窓が
    # 画面サイズに丸められてしまう）。通常の利用では初期サイズのまま変わらない。
    root.maxsize(2560, 1440)

    template_var = tk.StringVar(value="invoice")
    blank_var = tk.BooleanVar(value=False)
    format_var = tk.StringVar(value="xlsx")
    out_var = tk.StringVar(value="表.xlsx")

    pad = {"padx": 10, "pady": 4}

    title = tk.Label(root, text=APP_NAME, font=("", 16, "bold"))
    title.pack(anchor="w", **pad)
    intro = tk.Label(
        root,
        text="テンプレートを選んで、データを入力して、「表を作る」を押してください。\n"
             "金額・小計・消費税・合計・残高は自動で計算します。ネットワーク通信は行いません。",
        justify="left")
    intro.pack(anchor="w", **pad)

    # テンプレート選択
    frame_t = tk.LabelFrame(root, text="1. テンプレート")
    frame_t.pack(fill="x", **pad)
    row_t = tk.Frame(frame_t)
    row_t.pack(anchor="w")
    for name, label in TEMPLATE_LABELS:
        tk.Radiobutton(row_t, text=label, value=name,
                       variable=template_var).pack(side="left", padx=6, pady=4)
    tk.Checkbutton(frame_t, text="雛形（空）を作る（データは使いません）",
                   variable=blank_var).pack(anchor="w", padx=6, pady=2)

    # データ入力
    frame_d = tk.LabelFrame(root, text="2. データ（JSON）")
    frame_d.pack(fill="both", expand=True, **pad)
    text = tk.Text(frame_d, height=12, wrap="none")
    text.pack(fill="both", expand=True, padx=6, pady=4)

    def load_sample_into_text(*_args):
        try:
            text.delete("1.0", "end")
            text.insert("1.0", load_sample(template_var.get()))
        except Exception as e:
            messagebox.showerror(APP_NAME, "見本を読み込めませんでした: {}".format(e))

    def open_json_file():
        path = filedialog.askopenfilename(
            title="データの JSON ファイルを選ぶ",
            filetypes=[("JSON ファイル", "*.json"), ("すべてのファイル", "*.*")])
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as fh:
                content = fh.read()
            text.delete("1.0", "end")
            text.insert("1.0", content)
        except Exception as e:
            messagebox.showerror(APP_NAME, "読み込めませんでした: {}".format(e))

    frame_b = tk.Frame(frame_d)
    frame_b.pack(anchor="w", padx=6, pady=2)
    tk.Button(frame_b, text="見本を入れる", command=load_sample_into_text).pack(side="left", padx=4)
    tk.Button(frame_b, text="ファイルから読み込む", command=open_json_file).pack(side="left", padx=4)
    template_var.trace_add("write", load_sample_into_text)

    # 出力
    frame_o = tk.LabelFrame(root, text="3. 出力")
    frame_o.pack(fill="x", **pad)
    tk.Radiobutton(frame_o, text="Excel 形式（.xlsx）", value="xlsx",
                   variable=format_var).pack(side="left", padx=6, pady=4)
    tk.Radiobutton(frame_o, text="CSV 形式（.csv）", value="csv",
                   variable=format_var).pack(side="left", padx=6, pady=4)
    tk.Entry(frame_o, textvariable=out_var, width=28).pack(side="left", padx=6)

    def sync_ext(*_args):
        name = out_var.get().strip() or "表"
        stem = os.path.splitext(name)[0]
        out_var.set(stem + "." + format_var.get())

    format_var.trace_add("write", sync_ext)

    def choose_out():
        path = filedialog.asksaveasfilename(
            title="保存先を選ぶ",
            defaultextension="." + format_var.get(),
            filetypes=[("表計算ファイル", "*.xlsx *.csv"), ("すべてのファイル", "*.*")])
        if path:
            out_var.set(path)

    tk.Button(frame_o, text="保存先を選ぶ", command=choose_out).pack(side="left", padx=4)

    # 実行と結果
    result = tk.Text(root, height=6, state="disabled", bg="#f5f5f5")
    result.pack(fill="x", **pad)

    def show_result(msg):
        result.configure(state="normal")
        result.delete("1.0", "end")
        result.insert("1.0", msg)
        result.configure(state="disabled")

    def do_build():
        out = out_var.get().strip()
        if not out:
            messagebox.showwarning(APP_NAME, "出力ファイル名を入れてください")
            return
        if os.path.splitext(out)[1].lower() not in (".xlsx", ".csv"):
            out = out + "." + format_var.get()
            out_var.set(out)
        try:
            msg = build_from_text(template_var.get(),
                                  text.get("1.0", "end"),
                                  out,
                                  blank=bool(blank_var.get()))
            show_result(msg)
        except core.SpecError as e:
            show_result("エラー: {}".format(e))
            messagebox.showerror(APP_NAME, str(e))
        except Exception as e:
            show_result("エラー: {}".format(e))
            messagebox.showerror(APP_NAME, str(e))

    tk.Button(root, text="表を作る", font=("", 13, "bold"),
              command=do_build).pack(pady=8)

    load_sample_into_text()
    root.mainloop()
    return 0


def main(argv):
    if "--selftest" in argv:
        return run_selftest()
    return run_gui(parse_shot_size(argv))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
