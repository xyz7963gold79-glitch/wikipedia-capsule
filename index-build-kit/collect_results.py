# -*- coding: utf-8 -*-
"""遠隔建造の成果物を取り込む（この機械側）。

GitHub Actions の Release 資産、または Kaggle の出力フォルダから、
索引（<db>_index.sqlite / <db>_segments.json）と結果ファイル
（result-<db>.json）を受け取り、次の条件を全て満たした物だけを
data/ へ入れる:

  - result-<db>.json の status が "ok" で、照合（checks）が全て True
  - data/ へ置いた索引が manifest と一致する
    （build_index_lang.already_done の判定を通る）

取り込んだ言語は parallel_progress.json と index_progress.json に
"done" として記録する。照合不一致（nomatch）の結果は、索引を入れずに
"failed-nomatch" として記録だけする。

使い方:
  python3 collect_results.py --tag index-batch-20261210
  python3 collect_results.py --dir /path/to/kaggle/output
前提: env -u PYTHONNOUSERSITE
      PYTHONPATH=/home/hatch/.local/lib/python3.12/site-packages
"""
import json
import os
import shutil
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
LANGS = os.path.expanduser("~/workspace/z-wikipedia/world-build/langs")
DATA_DIR = os.path.join(HERE, "data")
COLLECT_DIR = os.path.join(HERE, "collected")
STATE_PATH = os.path.join(HERE, "parallel_progress.json")
INDEX_PROGRESS_PATH = os.path.join(HERE, "index_progress.json")
REPO = "xyz7963gold79-glitch/wikipedia-capsule"
UA = "CapsuleComputerBuilder/1.0 (personal research project; okazaki-yukio)"

sys.path.insert(0, os.path.expanduser("~/workspace/z-wikipedia/zdot"))
sys.path.insert(0, HERE)
import build_index_lang  # noqa: E402


def log(msg):
    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}", flush=True)


def save_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.rename(tmp, path)


def load_json(path):
    if os.path.exists(path):
        return json.load(open(path))
    return {}


def download(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as r, \
            open(dest, "wb") as f:
        shutil.copyfileobj(r, f, 8 * 1024 * 1024)


def fetch_release(tag, repo):
    """Release の資産一覧を取り、索引と結果ファイルを collected/<tag>/ へ。"""
    api = f"https://api.github.com/repos/{repo}/releases/tags/{tag}"
    req = urllib.request.Request(api, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        rel = json.load(r)
    dest_dir = os.path.join(COLLECT_DIR, tag)
    os.makedirs(dest_dir, exist_ok=True)
    n = 0
    for a in rel.get("assets", []):
        name = a["name"]
        if not (name.endswith("_index.sqlite")
                or name.endswith("_segments.json")
                or (name.startswith("result-") and name.endswith(".json"))):
            continue
        dest = os.path.join(dest_dir, name)
        if os.path.exists(dest) and os.path.getsize(dest) == a["size"]:
            n += 1
            continue
        log(f"取得 {name}（{a['size']:,} バイト）")
        dl = urllib.request.Request(
            a["url"], headers={"User-Agent": UA,
                               "Accept": "application/octet-stream"})
        with urllib.request.urlopen(dl, timeout=300) as r, \
                open(dest, "wb") as f:
            shutil.copyfileobj(r, f, 8 * 1024 * 1024)
        n += 1
    log(f"Release {tag}: {n} ファイルを用意")
    return dest_dir


def ingest(src_dir, source):
    results = {}
    for name in sorted(os.listdir(src_dir)):
        if name.startswith("result-") and name.endswith(".json"):
            res = json.load(open(os.path.join(src_dir, name)))
            results[res["db"]] = res
    if not results:
        log("result-*.json が無いため取り込めない")
        return
    st = load_json(STATE_PATH)
    ip = load_json(INDEX_PROGRESS_PATH)
    done_n = nomatch_n = reject_n = 0
    for db, res in sorted(results.items()):
        checks = res.get("checks", {})
        if res.get("status") == "nomatch":
            e = st.setdefault(db, {})
            if e.get("status") != "done":
                e.update(status="failed-nomatch", source=source,
                         updated=time.strftime("%Y-%m-%d %H:%M:%S"))
                ip.setdefault(db, {}).update(
                    status="failed-nomatch",
                    updated=time.strftime("%Y-%m-%d %H:%M:%S"))
            nomatch_n += 1
            log(f"{db}: 遠隔で照合不一致。この言語は止めたままにする")
            continue
        if res.get("status") != "ok" or not checks or \
                not all(v is True for v in checks.values()):
            reject_n += 1
            log(f"{db}: 結果が 'ok' でない／照合が揃っていないため取り込まない "
                f"({res.get('status')})")
            continue
        sql_src = os.path.join(src_dir, db + "_index.sqlite")
        seg_src = os.path.join(src_dir, db + "_segments.json")
        if not (os.path.exists(sql_src) and os.path.exists(seg_src)):
            reject_n += 1
            log(f"{db}: 索引ファイルが揃っていないため取り込まない")
            continue
        man = json.load(open(os.path.join(
            LANGS, db + ".body.xz.manifest.json")))
        sql_dst = os.path.join(DATA_DIR, db + "_index.sqlite")
        seg_dst = os.path.join(DATA_DIR, db + "_segments.json")
        shutil.copyfile(sql_src, sql_dst + ".tmp")
        shutil.copyfile(seg_src, seg_dst + ".tmp")
        os.rename(sql_dst + ".tmp", sql_dst)
        os.rename(seg_dst + ".tmp", seg_dst)
        if build_index_lang.already_done(db, man):
            st.setdefault(db, {}).update(
                status="done", articles=man["articles"], source=source,
                updated=time.strftime("%Y-%m-%d %H:%M:%S"))
            ip.setdefault(db, {}).update(
                status="done", articles=man["articles"],
                updated=time.strftime("%Y-%m-%d %H:%M:%S"))
            done_n += 1
            log(f"{db}: 取り込み完了（記事 {man['articles']:,} 件）")
        else:
            os.remove(sql_dst)
            os.remove(seg_dst)
            reject_n += 1
            log(f"{db}: 手元での照合に通らなかったため取り込まない")
    save_json(STATE_PATH, st)
    save_json(INDEX_PROGRESS_PATH, ip)
    log(f"取り込み終了: 完了 {done_n} / 照合不一致 {nomatch_n} / "
        f"取り込まず {reject_n}")


def main():
    args = sys.argv[1:]
    repo = REPO
    if "--repo" in args:
        repo = args[args.index("--repo") + 1]
    if "--tag" in args:
        tag = args[args.index("--tag") + 1]
        src = fetch_release(tag, repo)
        ingest(src, f"github-actions:{tag}")
    elif "--dir" in args:
        src = args[args.index("--dir") + 1]
        ingest(src, "local-dir")
    else:
        print("使い方: --tag <Releaseタグ> または --dir <フォルダ>")


if __name__ == "__main__":
    main()
