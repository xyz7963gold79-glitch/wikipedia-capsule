#!/usr/bin/env python3
"""run_on_kaggle.py — Kaggleを計算の下請けとして使うための指示プログラム。

使い方:
  python3 run_on_kaggle.py <コードファイル.py> [スラッグ名]

コードファイルを Kaggle のノートブック（スクリプト）として送り、
GPU を有効にして実行し、終わるまで待って、実行ログを標準出力へ出す。
認証は custom.kaggle の登録済みトークン（代理経由）を使う。
"""
import json
import sys
import time
import urllib.request
import urllib.error

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request, read_json_response

BASE = "https://www.kaggle.com/api/v1"
HOSTS = ["www.kaggle.com"]
USER = "okazakiyukio"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused, verify the endpoint")


def call(method, path, body=None):
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(BASE + path, data=data, headers=headers,
                                     method=method)
    add_surrogate_to_request(request, "custom.kaggle", allowed_hosts=HOSTS)
    opener = urllib.request.build_opener(NoRedirect())
    with opener.open(request, timeout=60) as response:
        return read_json_response(response)


def push(code_text, slug):
    body = {
        "slug": USER + "/" + slug,
        "newTitle": slug.replace("-", " "),
        "text": code_text,
        "language": "python",
        "kernelType": "script",
        "isPrivate": True,
        "enableGpu": True,
        "enableTpu": False,
        "enableInternet": True,
        "datasetDataSources": [],
        "competitionDataSources": [],
        "kernelDataSources": [],
        "modelDataSources": [],
        "categoryIds": [],
        "machineShape": "NvidiaTeslaT4",
    }
    return call("POST", "/kernels/push", body)


def status(slug):
    return call("GET", "/kernels/status?userName=" + USER + "&kernelSlug=" + slug)


def output(slug):
    return call("GET", "/kernels/output?userName=" + USER + "&kernelSlug=" + slug)


def main(argv):
    if len(argv) < 2:
        print("usage: run_on_kaggle.py <code.py> [slug]", file=sys.stderr)
        return 2
    code_path = argv[1]
    slug = argv[2] if len(argv) > 2 else "subcontract-test"
    with open(code_path, encoding="utf-8") as f:
        code_text = f.read()

    print("PUSH:", json.dumps(push(code_text, slug), ensure_ascii=False)[:400])
    deadline = time.time() + 12 * 60
    last = None
    while time.time() < deadline:
        time.sleep(20)
        try:
            st = status(slug)
        except urllib.error.HTTPError as e:
            print("STATUS_HTTP:", e.code)
            continue
        cur = st.get("status") if isinstance(st, dict) else str(st)
        if cur != last:
            print("STATUS:", json.dumps(st, ensure_ascii=False)[:400], flush=True)
            last = cur
        if cur in ("complete", "error", "cancelAcknowledged"):
            break
    out = output(slug)
    log = ""
    if isinstance(out, dict):
        log = out.get("log") or ""
        files = out.get("outputFiles") or out.get("files") or []
        print("OUTPUT_FILES:", json.dumps(files, ensure_ascii=False)[:400])
    print("----- LOG -----")
    print(log[-4000:] if log else json.dumps(out, ensure_ascii=False)[:2000])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
