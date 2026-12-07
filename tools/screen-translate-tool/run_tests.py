# -*- coding: utf-8 -*-
"""画面翻訳係（screen-translate-tool）の自動テスト。

- OCR: PIL で作った英文の画像から Tesseract で文字が取れる事
- 翻訳: 英文テキストが Argos（オフライン）で日本語になる事
- 画像の一巡: 画像 -> OCR -> 翻訳 が通る事
- 経路: インストール済みペアと、使える経路（直接／英語経由）の一覧
- 線引き: README に正直な線引きの文言が入っている事

モデル未導入の環境では、翻訳系のテストは「未導入」として失敗にせず
報告だけにします（本体の setup を先に実行してください）。
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MAIN = os.path.join(HERE, "screen_translate.py")
TMPIMG = os.path.join(HERE, "_test_image.png")

RESULTS = []


def record(name, ok, detail=""):
    RESULTS.append((name, ok, detail))
    print(("PASS " if ok else "FAIL ") + name + ((" ― " + detail) if detail else ""))


def run_cli(*argv):
    r = subprocess.run([sys.executable, MAIN, *argv],
                       capture_output=True, text=True, timeout=600)
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        return {"ok": False, "reason": "bad_output", "detail": r.stdout[-300:] + r.stderr[-300:]}


def has_japanese(s):
    return bool(re.search(r"[぀-ヿ一-鿿]", s or ""))


def make_test_image():
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (900, 220), "white")
    d = ImageDraw.Draw(img)
    font = None
    for cand in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                 "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"):
        if os.path.isfile(cand):
            font = ImageFont.truetype(cand, 44)
            break
    if font is None:
        font = ImageFont.load_default()
    d.text((30, 40), "The library is open", fill="black", font=font)
    d.text((30, 120), "for everyone.", fill="black", font=font)
    img.save(TMPIMG)
    return TMPIMG


def main():
    # 1. ペアと経路
    pairs = run_cli("pairs")
    record("pairs command answers", bool(pairs.get("ok")), str(pairs.get("reason", "")))
    installed = {tuple(p) for p in pairs.get("installed_pairs", [])}
    en_ja = ("en", "ja") in installed
    record("en->ja model installed (required)", en_ja,
           "setup が必要です" if not en_ja else "")

    if en_ja:
        # 2. テキスト翻訳 en->ja
        out = run_cli("translate-text", "--from", "en", "--to", "ja",
                      "--text", "Hello. This library is open for everyone.")
        ok = bool(out.get("ok")) and has_japanese(out.get("translated_text", ""))
        record("text translation en->ja", ok,
               (out.get("translated_text", "") or str(out.get("reason", "")))[:80])

        # 3. OCR 単体（画像を作って本体の OCR 経路を通す）
        img = make_test_image()
        out = run_cli("translate-image", "--from", "en", "--to", "ja",
                      "--image", img)
        ocr = out.get("ocr_text", "")
        record("OCR reads the test image",
               "library" in ocr.lower(), ocr.replace("\n", " ")[:80])
        record("image -> OCR -> translation en->ja",
               bool(out.get("ok")) and has_japanese(out.get("translated_text", "")),
               (out.get("translated_text", "") or "")[:80])

        # 4. 他言語から日本語への経路（入っている物だけ数える）
        samples = {
            "zh": "这是一个图书馆。",
            "es": "La biblioteca está abierta para todos.",
            "fr": "La bibliothèque est ouverte à tous.",
            "ar": "المكتبة مفتوحة للجميع.",
        }
        for src, text in samples.items():
            out = run_cli("translate-text", "--from", src, "--to", "ja",
                          "--text", text)
            if out.get("ok"):
                record("translation %s->ja (route=%s)" % (src, out.get("route")),
                       has_japanese(out.get("translated_text", "")),
                       (out.get("translated_text", "") or "")[:60])
            else:
                print("INFO %s->ja not available: %s" % (src, out.get("reason")))
    else:
        print("INFO translation tests skipped: en->ja model not installed")

    # 5. README の線引き
    with open(os.path.join(HERE, "README.md"), encoding="utf-8") as f:
        readme = f.read()
    record("README states honest limits",
           ("Google翻訳に及ばない" in readme) and ("試作" in readme))

    if os.path.isfile(TMPIMG):
        os.remove(TMPIMG)

    passed = sum(1 for _, ok, _ in RESULTS if ok)
    print("== %d/%d passed ==" % (passed, len(RESULTS)))
    sys.exit(0 if passed == len(RESULTS) else 1)


if __name__ == "__main__":
    main()
