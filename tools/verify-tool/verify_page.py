# verify_page.py — 動作確認係（Webページ確認）
# 使い方: python3 verify_page.py <URL> [含まれるべき文字列 ...]
# 検査：ページを取得できる事（HTTP 200）、タイトル、指定した文字列が
#       本文に含まれている事。合否を機械的に出す。
import gzip
import re
import sys
import urllib.request
import urllib.error

TIMEOUT = 30


def fetch(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (verify-tool) AppleWebKit/537.36",
        "Accept-Encoding": "gzip",
    })
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        raw = resp.read()
        if resp.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
        charset = resp.headers.get_content_charset() or "utf-8"
        return resp.status, raw.decode(charset, errors="replace")


def main():
    if len(sys.argv) < 2:
        print("使い方: python3 verify_page.py <URL> [含まれるべき文字列 ...]")
        sys.exit(2)
    url = sys.argv[1]
    required = sys.argv[2:]
    fails, notes = [], []

    try:
        status, html = fetch(url)
    except urllib.error.HTTPError as e:
        status, html = e.code, ""
        fails.append("取得できませんでした（HTTP %d）" % e.code)
    except Exception as e:
        print("=== 動作確認係レポート（ページ） ===")
        print("対象:", url)
        print("× 不合格: 取得できませんでした（%s）" % e)
        print("判定: 不合格")
        sys.exit(1)

    if status == 200:
        notes.append("取得できました（HTTP 200、%d 文字）" % len(html))
    elif not fails:
        fails.append("取得できませんでした（HTTP %d）" % status)

    if html:
        m = re.search(r"<title[^>]*>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
        title = re.sub(r"\s+", " ", m.group(1)).strip() if m else ""
        if title:
            notes.append("タイトル: %s" % title)
        else:
            fails.append("タイトル（<title>）がありません")
        for s in required:
            if s in html:
                notes.append("文字列「%s」：含まれています" % s)
            else:
                fails.append("文字列「%s」が含まれていません" % s)

    print("=== 動作確認係レポート（ページ） ===")
    print("対象:", url)
    for n in notes:
        print("・", n)
    for f in fails:
        print("× 不合格:", f)
    print("判定:", "不合格" if fails else "合格")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
