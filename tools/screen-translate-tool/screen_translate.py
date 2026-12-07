# -*- coding: utf-8 -*-
"""画面翻訳係（screen-translate-tool）v0.1.0

Google翻訳に頼らず、オフラインで画面の文字を翻訳する道具の試作です。
画像（スクリーンショット等）から OCR（Tesseract）で文字を取り、
Argos Translate の公開モデルで端末・機械の中で翻訳します。
翻訳その物はネット接続なしで動きます。モデルの取得だけは
最初の setup の時にネットを使います。

使い方:
  python3 screen_translate.py setup [--pairs en-ja,zh-ja]
  python3 screen_translate.py pairs
  python3 screen_translate.py translate-text --from en --to ja --text "..."
  python3 screen_translate.py translate-image --from en --to ja --image shot.png

全ての命令は機械可読な JSON を標準出力へ返します。
"""
import argparse
import json
import os
import subprocess
import sys
import datetime

# 文の区切り検出は、重い Stanza ではなく軽い MiniSBD（ONNX）を使う。
# Argos の設定は環境変数 ARGOS_CHUNK_TYPE で切り替わるため、
# argostranslate を読み込む前にここで指定する（利用者が明示した場合はそちらを優先）。
os.environ.setdefault("ARGOS_CHUNK_TYPE", "MINISBD")

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "config.json")
LOG_PATH = os.path.join(HERE, "screen_translate_log.jsonl")
VERSION = "0.1.0"


def load_config():
    with open(CONFIG_PATH, encoding="utf-8") as f:
        return json.load(f)


def log_event(event):
    event = dict(event)
    event["at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
    except OSError:
        pass


def emit(obj, code=0):
    print(json.dumps(obj, ensure_ascii=False, indent=2))
    sys.exit(code)


def err(reason, detail="", code=1):
    emit({"ok": False, "reason": reason, "detail": detail}, code)


# ---------------------------------------------------------------- OCR

def ocr_image(image_path, from_code, cfg):
    """Tesseract で画像から文字を取る。失敗したら (None, 理由) を返す。"""
    tess_lang = cfg["ocr_langs"].get(from_code)
    if not tess_lang:
        return None, "ocr_lang_not_supported"
    if not os.path.isfile(image_path):
        return None, "image_not_found"
    try:
        r = subprocess.run(
            ["tesseract", image_path, "stdout", "-l", tess_lang,
             "--psm", "6"],
            capture_output=True, text=True, timeout=120)
    except FileNotFoundError:
        return None, "tesseract_not_installed"
    except subprocess.TimeoutExpired:
        return None, "ocr_timeout"
    if r.returncode != 0:
        return None, "ocr_failed: " + (r.stderr or "")[:200]
    text = (r.stdout or "").strip()
    if not text:
        return None, "ocr_empty"
    return text, None


# ---------------------------------------------------------------- 翻訳

def _installed_pairs():
    """使える翻訳の {(from, to): 種別} を返す。

    種別は direct（そのペアのモデルが直接ある）か pivot-en
    （Argos の中で英語を経由する複合翻訳）のどちらか。
    """
    from argostranslate import translate as at
    pairs = {}
    for lang in at.get_installed_languages():
        for tr in lang.translations_from:
            kind = "pivot-en" if type(tr).__name__ == "CompositeTranslation" \
                else "direct"
            key = (tr.from_lang.code, tr.to_lang.code)
            if pairs.get(key) != "direct":
                pairs[key] = kind
    return pairs


def _translate_once(text, from_code, to_code):
    from argostranslate import translate as at
    langs = at.get_installed_languages()
    from_lang = next((l for l in langs if l.code == from_code), None)
    to_lang = next((l for l in langs if l.code == to_code), None)
    if from_lang is None or to_lang is None:
        return None
    tr = from_lang.get_translation(to_lang)
    if tr is None:
        return None
    return tr.translate(text)


def find_route(from_code, to_code, pairs):
    """使える経路を返す。direct / pivot-en / same / None（使えない）。"""
    if from_code == to_code:
        return "same"
    return pairs.get((from_code, to_code))


def translate_text(text, from_code, to_code):
    """(訳文, route) を返す。失敗したら (None, 理由)。

    pivot-en の場合は Argos の複合翻訳が内部で英語を経由する
    （1回の呼び出しで2段翻訳される）。
    """
    try:
        pairs = _installed_pairs()
    except ImportError:
        return None, "argos_not_installed"
    route = find_route(from_code, to_code, pairs)
    if route is None:
        return None, "pair_not_installed"
    if route == "same":
        return text, route
    out = _translate_once(text, from_code, to_code)
    return (out, route) if out else (None, "translate_failed")


# ---------------------------------------------------------------- 命令

def cmd_pairs(_args):
    cfg = load_config()
    try:
        pair_kinds = _installed_pairs()
    except ImportError:
        err("argos_not_installed",
            "pip install argostranslate が必要です")
    routes = []
    for src in cfg["try_pairs_sources"]:
        for dst in cfg["try_pairs_targets"]:
            if src == dst:
                continue
            route = find_route(src, dst, pair_kinds)
            if route:
                routes.append({"from": src, "to": dst, "route": route})
    emit({"ok": True, "version": VERSION,
          "installed_pairs": [list(p) for p in sorted(pair_kinds)],
          "usable_routes": routes})


def cmd_translate_text(args):
    out, route_or_reason = translate_text(args.text, args.src, args.dst)
    if out is None:
        err(route_or_reason,
            "setup でモデルを入れてください（初回のみネットが必要です）")
    log_event({"kind": "translate-text", "from": args.src, "to": args.dst,
               "route": route_or_reason, "chars": len(args.text)})
    emit({"ok": True, "from": args.src, "to": args.dst,
          "route": route_or_reason,
          "source_text": args.text, "translated_text": out,
          "engine": "argos-translate (offline)"})


def cmd_translate_image(args):
    cfg = load_config()
    text, reason = ocr_image(args.image, args.src, cfg)
    if text is None:
        err(reason, "画像から文字が取れませんでした")
    out, route_or_reason = translate_text(text, args.src, args.dst)
    if out is None:
        err(route_or_reason,
            "OCR は出来ましたが翻訳モデルがありません")
    log_event({"kind": "translate-image", "from": args.src, "to": args.dst,
               "route": route_or_reason, "image": os.path.basename(args.image),
               "ocr_chars": len(text)})
    emit({"ok": True, "from": args.src, "to": args.dst,
          "route": route_or_reason,
          "ocr_text": text, "translated_text": out,
          "engine": "tesseract + argos-translate (offline)"})


def cmd_setup(args):
    """Argos の公開モデルを取得して入れる（この時だけネットを使う）。"""
    from argostranslate import package
    cfg = load_config()
    wanted = []
    if args.pairs:
        for p in args.pairs.split(","):
            a, b = p.strip().split("-")
            wanted.append((a, b))
    else:
        for pair in cfg["setup_pairs"]:
            wanted.append(tuple(pair))
    package.update_package_index()
    available = {(p.from_code, p.to_code): p
                 for p in package.get_available_packages()}
    already = set()
    try:
        already = _installed_pairs()
    except ImportError:
        err("argos_not_installed",
            "pip install argostranslate が必要です")
    results = []
    for pair in wanted:
        if pair in already:
            results.append({"pair": list(pair), "status": "already"})
            continue
        pkg = available.get(pair)
        if pkg is None:
            results.append({"pair": list(pair), "status": "not_available"})
            continue
        path = pkg.download()
        package.install_from_path(path)
        results.append({"pair": list(pair), "status": "installed"})
    log_event({"kind": "setup", "results": results})
    emit({"ok": True, "results": results,
          "note": "モデルの取得はこの setup の時だけネットを使います"})


def main():
    ap = argparse.ArgumentParser(description="画面翻訳係（screen-translate-tool）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("setup")
    p.add_argument("--pairs", default="",
                   help="例: en-ja,zh-en（省略時は config.json の setup_pairs）")
    p.set_defaults(fn=cmd_setup)

    p = sub.add_parser("pairs")
    p.set_defaults(fn=cmd_pairs)

    for name in ("translate-text", "translate-image"):
        p = sub.add_parser(name)
        p.add_argument("--from", dest="src", required=True)
        p.add_argument("--to", dest="dst", required=True)
        if name == "translate-text":
            p.add_argument("--text", required=True)
            p.set_defaults(fn=cmd_translate_text)
        else:
            p.add_argument("--image", required=True)
            p.set_defaults(fn=cmd_translate_image)

    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
