#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""連携導入係（renkei-install-tool）― 軍師側コンソール

AISのソフトウェア群（十諦論演算エンジン／クウタル・メガクラウド／
橋渡し／仕事まわし／管理の受け手）を、端末3台（Pixel 8a／
TCLタブレット／Galaxy A23）へ一括で導入・連携設定するための道具です。

作りは3段です:
  1. build    端末向けパッケージ（ais-link-device.zip）を組み立てる。
              受け手（device_control.py）には、連携の指示
              （link_status／link_install）を扱う拡張を組み込む。
  2. deliver  パッケージを Google Drive の「ドライブ便」フォルダへ
              置く。FolderSync（1時間ごと）で3台へ自動で届く。
  3. dispatch 端末管理係の API 経由で、端末へ link_status（導入の
              状態確認）や link_install（新しい包みでの再導入）の
              指示を入れる。受け手が動いている端末だけが拾う。

使い方:
  python3 link_install.py build [--json]
  python3 link_install.py deliver [--json]
  python3 link_install.py dispatch [--kind link_status|link_install|
                                   engine_status|engine_install]
                                   [--device pixel8a|tablet|a23] [--json]
  python3 link_install.py status [--json]
  python3 link_install.py verify-local [--json]
  python3 link_install.py module-register [--json]
  python3 link_install.py module-list [--json]

DB内蔵モジュール（v0.2.0で追加）:
  パッケージ一式（十諦論メガモジュールエンジン）を、ドライブ便で
  配る形とは別に、device-control-api の DB（D1）へも内蔵します
  （module-register）。端末の受け手は engine_install の指示で
  DB から取得し、SHA-256 で照合して ~/ais-link へ組み込みます。
  実物の置き場は D1 本体です（R2 は現在の接続トークンに権限が
  無いため使いません）。鍵その物はモジュールにも DB にも
  入れません。

正直な線引き:
  - 受け手が一度も開始されていない端末では、軍師側から導入を
    始める事は出来ません。初回だけ端末側の開始が要ります
    （手順は device/README-端末導入.md と手順メモに最小限で
    用意してあります）。dispatch した指示はキューに残り、
    受け手が開始された時に自動で拾われます。
  - 端末版の土台は fake です。実モデルの鍵は端末へ配りません。
  - 鍵その物は、このプログラムにもパッケージにも含まれません。
    API の鍵は端末管理係と同じ保管ファイルから実行時に読みます。
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import types
import zipfile

VERSION = "0.2.0"
MODULE_NAME = "jutai-mega-engine"
MODULE_DESC = (
    "十諦論メガモジュールエンジン一式（十諦論演算エンジン＋"
    "クウタル・メガクラウドの多連装＋橋渡し fleet_pass＋仕事まわし "
    "device_jobs＋管理の受け手＋連携インストーラ）。端末は "
    "device-control-api の DB から取得し、SHA-256 照合の上で "
    "~/ais-link へ組み込む。端末版の土台は fake。鍵は含まない。")
MODULE_CHUNK_BYTES = 16384  # 大きい応答が途中で切れる回線でも拾えるよう小さめに分割
HERE = os.path.dirname(os.path.abspath(__file__))
WORKSPACE = os.path.dirname(HERE)
DEVPKG = os.path.join(WORKSPACE, "megacloud-device-pkg", "megacloud-device")
DEVICE_SRC = os.path.join(HERE, "device")
DIST = os.path.join(HERE, "dist")
PKG_NAME = "ais-link-device"
ZIP_NAME = "ais-link-device.zip"
DRIVE_FOLDER_ID = "1kTQ7r_FQMhun90ZvjPyFvCpUptk-xHm3"  # ドライブ便
DEVICES = ("pixel8a", "tablet", "a23")
API_URL_DEFAULT = "https://device-control-api.xyz7963gold79.workers.dev"

PKG_FILES = (
    "fleet_pass.py", "device_jobs.py", "jobs.example.jsonl",
    "run_control.sh", "run_fleet.sh", "check_fleet.sh",
    "setup_device.sh", "README-端末版.md",
)
PKG_DIRS = ("engine", "megacloud")
EXCLUDE_NAMES = {"__pycache__", "status.json"}
EXCLUDE_SUFFIXES = (".pyc", ".pyo")


class BuildError(Exception):
    pass


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def md5_of(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------- 受け手（device_control.py）への連携拡張 ----------------

_LINK_HELPERS = '''
# ---------------- 連携導入（link_status / link_install） ----------------

LINK_HOME = os.path.join(os.path.expanduser("~"), "ais-link")
LINK_STAGE = os.path.join(os.path.expanduser("~"), "ais-link-stage")
LINK_ZIP_CANDIDATES = (
    os.path.join(os.path.expanduser("~"), "storage", "downloads",
                 "ドライブ便", "ais-link-device.zip"),
    os.path.join(os.path.expanduser("~"), "Download", "ドライブ便",
                 "ais-link-device.zip"),
    os.path.join(os.path.expanduser("~"), "storage", "downloads",
                 "ais-link-device.zip"),
    os.path.join(os.path.expanduser("~"), "Download",
                 "ais-link-device.zip"),
)


def _load_json_file(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def do_link_status():
    result = _load_json_file(os.path.join(
        LINK_HOME, "link_install_result.json"))
    state = _load_json_file(os.path.join(
        LINK_HOME, "link_install_state.json"))
    if result is None and state is None:
        return {"status": "ng", "detail": {
            "reason": "連携導入の記録がありません（未導入）"}}
    return {"status": "ok", "detail": {
        "installed": result is not None,
        "package_version": (result or {}).get("package_version"),
        "last_status": (result or {}).get("status"),
        "placed_version": (state or {}).get("placed_version"),
        "steps": (result or {}).get("steps"),
        "smoke": (result or {}).get("smoke"),
        "finished_at": (result or {}).get("finished_at")}}


def do_link_install(cmd, worker):
    payload = cmd.get("payload") or {}
    zip_path = payload.get("zip_path")
    if not zip_path:
        for cand in LINK_ZIP_CANDIDATES:
            if os.path.exists(cand):
                zip_path = cand
                break
    if not zip_path or not os.path.exists(zip_path):
        return {"status": "ng", "detail": {
            "reason": "ais-link-device.zip がドライブ便の置き場所に"
                      "見つかりません"}}
    try:
        if os.path.isdir(LINK_STAGE):
            shutil.rmtree(LINK_STAGE)
        os.makedirs(LINK_STAGE, exist_ok=True)
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(LINK_STAGE)
        src = LINK_STAGE
        entries = os.listdir(LINK_STAGE)
        if len(entries) == 1 and os.path.isdir(
                os.path.join(LINK_STAGE, entries[0])):
            src = os.path.join(LINK_STAGE, entries[0])
    except Exception as ex:
        return {"status": "ng",
                "detail": {"reason": f"zip の展開に失敗: {ex}"}}
    installer = os.path.join(src, "device_link_install.py")
    if not os.path.exists(installer):
        return {"status": "ng", "detail": {
            "reason": "パッケージに device_link_install.py がありません"}}
    proc = subprocess.run(
        [sys.executable, installer, "--from-dir", src,
         "--device", worker, "--home", LINK_HOME],
        capture_output=True, text=True, timeout=900)
    try:
        out = json.loads(proc.stdout.strip().splitlines()[-1])
    except Exception:
        return {"status": "ng", "detail": {
            "reason": "インストーラの出力が読めません",
            "stdout_tail": (proc.stdout or "")[-300:],
            "stderr_tail": (proc.stderr or "")[-300:]}}
    return {"status": out.get("status", "ng"), "detail": out}


'''

_LINK_BRANCHES_OLD = '''    if kind == "compute":
        r = do_compute(cmd, node_id)
        return {"status": r["status"], "detail": r}
    return {"status": "ng", "detail": {"reason": f"知らない kind: {kind}"}}'''

_LINK_BRANCHES_NEW = '''    if kind == "compute":
        r = do_compute(cmd, node_id)
        return {"status": r["status"], "detail": r}
    if kind == "link_status":
        return do_link_status()
    if kind == "link_install":
        return do_link_install(cmd, worker)
    return {"status": "ng", "detail": {"reason": f"知らない kind: {kind}"}}'''

_LINK_DOC_OLD = "                 その場で device_jobs を1巡だけ回します。\n"
_LINK_DOC_NEW = (
    "                 その場で device_jobs を1巡だけ回します。\n"
    "  link_status  … 連携導入の状態（版・各段と動作確認の結果）を返す。\n"
    "  link_install … ドライブ便に届いた ais-link-device.zip を拾って\n"
    "                 再導入する（冪等。配置先は ~/ais-link）。\n")


def patch_receiver(src_text):
    """端末パッケージの受け手へ、連携の指示の拡張を組み込む。
    埋め込み位置（アンカー）が1つでも欠けたら BuildError にする。"""
    text = src_text
    anchors = [
        ("import os\nimport signal", "import os\nimport shutil\nimport signal"),
        ("# ---------------- 指示の実行 ----------------",
         _LINK_HELPERS + "# ---------------- 指示の実行 ----------------"),
        (_LINK_BRANCHES_OLD, _LINK_BRANCHES_NEW),
        (_LINK_DOC_OLD, _LINK_DOC_NEW),
    ]
    for old, new in anchors:
        if text.count(old) != 1:
            raise BuildError(f"受け手のパッチのアンカーが見つかりません: {old[:40]!r}")
        text = text.replace(old, new)
    return text


# ---------------- build ----------------

def _copy_tree_filtered(src, dst):
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in EXCLUDE_NAMES]
        rel = os.path.relpath(root, src)
        for name in files:
            if name in EXCLUDE_NAMES or name.endswith(EXCLUDE_SUFFIXES):
                continue
            s = os.path.join(root, name)
            t = os.path.join(dst, rel, name) if rel != "." else \
                os.path.join(dst, name)
            os.makedirs(os.path.dirname(t), exist_ok=True)
            shutil.copy2(s, t)


def build_package():
    if not os.path.isdir(DEVPKG):
        raise BuildError(f"端末パッケージの源がありません: {DEVPKG}")
    stage = os.path.join(DIST, PKG_NAME)
    if os.path.isdir(stage):
        shutil.rmtree(stage)
    os.makedirs(stage)
    for d in PKG_DIRS:
        _copy_tree_filtered(os.path.join(DEVPKG, d), os.path.join(stage, d))
    for name in PKG_FILES:
        s = os.path.join(DEVPKG, name)
        if not os.path.isfile(s):
            raise BuildError(f"端末パッケージに {name} がありません")
        shutil.copy2(s, os.path.join(stage, name))
    # 受け手は連携拡張を組み込んでから置く
    with open(os.path.join(DEVPKG, "device_control.py"),
              encoding="utf-8") as f:
        patched = patch_receiver(f.read())
    with open(os.path.join(stage, "device_control.py"), "w",
              encoding="utf-8") as f:
        f.write(patched)
    # 連携導入係の端末側ファイル
    for name in ("device_link_install.py", "install_on_device.sh",
                 "README-端末導入.md"):
        shutil.copy2(os.path.join(DEVICE_SRC, name),
                     os.path.join(stage, name))
    # manifest（ハッシュの台帳）
    files = {}
    for root, dirs, names in os.walk(stage):
        dirs[:] = [d for d in dirs if d not in EXCLUDE_NAMES]
        for name in names:
            p = os.path.join(root, name)
            rel = os.path.relpath(p, stage).replace(os.sep, "/")
            files[rel] = sha256_of(p)
    manifest = {"name": PKG_NAME, "version": VERSION,
                "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "files": files}
    with open(os.path.join(stage, "manifest.json"), "w",
              encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    zip_path = os.path.join(DIST, ZIP_NAME)
    if os.path.exists(zip_path):
        os.remove(zip_path)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for root, dirs, names in os.walk(stage):
            for name in names:
                p = os.path.join(root, name)
                z.write(p, os.path.relpath(p, stage))
    return {"zip": zip_path, "stage": stage,
            "size": os.path.getsize(zip_path), "md5": md5_of(zip_path),
            "files": len(files), "version": VERSION}


# ---------------- deliver ----------------

def deliver_package(zip_path):
    cli = "/opt/hatch/bin/hatch_gws_cli"
    proc = subprocess.run(
        [cli, "drive", "+upload", os.path.abspath(zip_path),
         "--parent", DRIVE_FOLDER_ID],
        capture_output=True, text=True, timeout=600)
    out = {"returncode": proc.returncode,
           "stdout_tail": (proc.stdout or "")[-500:],
           "stderr_tail": (proc.stderr or "")[-500:]}
    file_id = None
    try:
        data = json.loads(proc.stdout)
        if isinstance(data, dict):
            file_id = data.get("id") or data.get("file_id")
    except Exception:
        pass
    out["file_id"] = file_id
    out["ok"] = proc.returncode == 0
    return out


# ---------------- dispatch / status（端末管理係の API を再利用） ----------------

def _console_module():
    sys.path.insert(0, os.path.join(WORKSPACE, "device-control-tool"))
    import device_console
    extra = [k for k in ("link_status", "link_install",
                         "engine_install", "engine_status")
             if k not in device_console.KINDS]
    if extra:
        device_console.KINDS = list(device_console.KINDS) + extra
    return device_console


def dispatch(kind, devices):
    dc = _console_module()
    results = []
    for dev in devices:
        args = types.SimpleNamespace(
            kind=kind, device=dev, question=None, capsule=False,
            goun=False, job_id=None, module_name=None,
            module_version=None, api_url=None, json=True)
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        try:
            with redirect_stdout(buf):
                dc.cmd_send(args)
            sent = json.loads(buf.getvalue())
            results.append({"device": dev, "queued": True,
                            "cmd_id": sent.get("result", {}).get("cmd_id")})
        except Exception as ex:
            results.append({"device": dev, "queued": False,
                            "reason": str(ex)[:300]})
    return results


def api_status():
    dc = _console_module()
    args = types.SimpleNamespace(api_url=None, json=True)
    api = dc.make_api(args)
    st = api.get("/status")
    res = api.get("/results", params={"limit": 50})
    items = res.get("results", res.get("items", [])) \
        if isinstance(res, dict) else []
    link_results = [r for r in items
                    if str(r.get("kind", "")).startswith("link_")]
    return {"queue": st, "link_results": link_results}


# ---------------- DB内蔵モジュール（module-register / module-list） ----------------

def _make_api():
    dc = _console_module()
    return dc.make_api(types.SimpleNamespace(api_url=None, json=True))


def _api_retry(fn, attempts=6):
    """API 呼び出しを、回線の揺れ（応答の途中切断等）に備えて
    最大 attempts 回までやり直す。HTTP のエラー応答はやり直さない。"""
    last = None
    for i in range(attempts):
        try:
            return fn()
        except Exception as ex:
            if "api_http_error" in str(type(ex)) or \
                    getattr(ex, "code", None) == "api_http_error":
                raise
            last = ex
            time.sleep(2)
    raise last


def register_module(zip_path):
    """パッケージ zip を DB（device-control-api の D1）へ内蔵する。
    登録後に DB から読み戻して結合し、SHA-256 の一致まで確認する。"""
    import base64
    with open(zip_path, "rb") as f:
        data = f.read()
    sha = hashlib.sha256(data).hexdigest()
    chunks = [base64.b64encode(data[i:i + MODULE_CHUNK_BYTES]).decode("ascii")
              for i in range(0, len(data), MODULE_CHUNK_BYTES)]
    api = _make_api()
    body = {"name": MODULE_NAME, "version": VERSION,
            "description": MODULE_DESC, "sha256": sha,
            "size_bytes": len(data), "chunk_bytes": MODULE_CHUNK_BYTES,
            "chunks": chunks}
    # 同名・同版が既にある場合は置き換えとして登録し直す
    try:
        meta = _api_retry(lambda: api.get(
            "/module", params={"name": MODULE_NAME, "version": VERSION}))
        if (meta.get("module") or {}).get("version") == VERSION:
            body["replace"] = True
    except Exception:
        pass
    try:
        resp = _api_retry(lambda: api.post("/modules", body))
    except Exception as ex:
        # 応答が切れた回の登録が実は届いていた場合、再送は 409 になる。
        # その時は置き換えで登録し直して同じ結果にそろえる。
        if "module_already_exists" not in str(ex):
            raise
        body["replace"] = True
        resp = _api_retry(lambda: api.post("/modules", body))
    # 読み戻し照合: 目録→分割を全部取り直して結合し直す
    meta = _api_retry(lambda: api.get(
        "/module", params={"name": MODULE_NAME,
                           "version": VERSION})).get("module") or {}
    blob = bytearray()
    for idx in range(int(meta.get("chunk_count", 0))):
        r = _api_retry(lambda idx=idx: api.get("/module/chunk", params={
            "name": MODULE_NAME, "version": VERSION, "idx": idx}))
        blob += base64.b64decode(r["data_b64"])
    roundtrip_sha = hashlib.sha256(bytes(blob)).hexdigest()
    ok = (len(blob) == len(data) and roundtrip_sha == sha
          and meta.get("sha256") == sha)
    return {"registered": resp, "name": MODULE_NAME, "version": VERSION,
            "size_bytes": len(data), "sha256": sha,
            "chunk_count": len(chunks), "roundtrip_ok": ok}


def list_modules():
    api = _make_api()
    resp = api.get("/modules")
    return resp.get("modules", [])


# ---------------- verify-local ----------------

def verify_local(stage):
    tmp = tempfile.mkdtemp(prefix="ais-link-verify-")
    home = os.path.join(tmp, "ais-link")
    installer = os.path.join(stage, "device_link_install.py")
    runs = []
    for i in (1, 2):
        proc = subprocess.run(
            [sys.executable, installer, "--from-dir", stage,
             "--device", "pixel8a", "--home", home],
            capture_output=True, text=True, timeout=900)
        try:
            out = json.loads(proc.stdout.strip().splitlines()[-1])
        except Exception:
            out = {"status": "ng", "reason": "出力が読めません",
                   "stdout_tail": (proc.stdout or "")[-300:],
                   "stderr_tail": (proc.stderr or "")[-300:]}
        out["run"] = i
        out["returncode"] = proc.returncode
        runs.append(out)
    return {"sandbox": tmp, "runs": runs,
            "ok": all(r.get("status") == "ok" for r in runs)}


# ---------------- CLI ----------------

def emit(args, obj, lines=None):
    if getattr(args, "json", False):
        print(json.dumps(obj, ensure_ascii=False, indent=1))
    else:
        for line in (lines or []):
            print(line)
        if not lines:
            print(json.dumps(obj, ensure_ascii=False, indent=1))


def main(argv=None):
    ap = argparse.ArgumentParser(description="連携導入係（軍師側コンソール）")
    sub = ap.add_subparsers(dest="command", required=True)
    for name in ("build", "deliver", "status", "verify-local",
                 "module-register", "module-list"):
        sp = sub.add_parser(name)
        sp.add_argument("--json", action="store_true")
    sp = sub.add_parser("dispatch")
    sp.add_argument("--kind", default="link_status",
                    choices=("link_status", "link_install",
                             "engine_status", "engine_install"))
    sp.add_argument("--device", default=None,
                    choices=DEVICES, help="略すと3台全て")
    sp.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    if args.command == "build":
        try:
            info = build_package()
        except BuildError as ex:
            print(json.dumps({"status": "ng", "reason": str(ex)},
                             ensure_ascii=False))
            return 1
        emit(args, {"status": "ok", **info},
             [f"パッケージを作りました: {info['zip']}",
              f"サイズ {info['size']} バイト／MD5 {info['md5']}",
              f"収録ファイル {info['files']} 件（manifest 照合つき）"])
        return 0
    if args.command == "deliver":
        zip_path = os.path.join(DIST, ZIP_NAME)
        if not os.path.exists(zip_path):
            print(json.dumps({"status": "ng",
                              "reason": "先に build が必要です"},
                             ensure_ascii=False))
            return 1
        out = deliver_package(zip_path)
        emit(args, {"status": "ok" if out["ok"] else "ng", **out},
             ["ドライブ便へ置きました" if out["ok"]
              else "アップロードに失敗しました",
              f"Drive ファイル ID: {out.get('file_id')}"])
        return 0 if out["ok"] else 1
    if args.command == "dispatch":
        devices = [args.device] if args.device else list(DEVICES)
        out = dispatch(args.kind, devices)
        emit(args, {"status": "ok", "kind": args.kind, "results": out},
             [f"{r['device']}: " + ("指示を入れました " + str(r.get("cmd_id"))
              if r["queued"] else "失敗 " + str(r.get("reason")))
              for r in out])
        return 0 if all(r["queued"] for r in out) else 1
    if args.command == "status":
        out = api_status()
        lines = ["端末ごとの最終応答:"]
        for w, seen in sorted(
                out["queue"].get("last_seen", {}).items()):
            lines.append(f"- {w}: 結果の累計 {seen.get('results')} 件")
        for p in out["queue"].get("pending", []):
            lines.append(f"- 未完了: {p['target']} 宛て {p['kind']} "
                         f"{p['n']} 件")
        lines.append(f"連携の結果（最近）: {len(out['link_results'])} 件")
        emit(args, {"status": "ok", **out}, lines)
        return 0
    if args.command == "module-register":
        try:
            info = build_package()
        except BuildError as ex:
            print(json.dumps({"status": "ng", "reason": str(ex)},
                             ensure_ascii=False))
            return 1
        try:
            out = register_module(info["zip"])
        except Exception as ex:
            print(json.dumps({"status": "ng",
                              "reason": f"DB登録に失敗: {ex}"},
                             ensure_ascii=False))
            return 1
        status = "ok" if out["roundtrip_ok"] else "ng"
        emit(args, {"status": status, **out},
             [f"モジュール {out['name']} v{out['version']} を DB へ内蔵"
              f"しました（{out['size_bytes']} バイト／分割 "
              f"{out['chunk_count']} 件／SHA-256 {out['sha256'][:16]}…）",
              f"読み戻し照合: {'一致' if out['roundtrip_ok'] else '不一致'}"])
        return 0 if out["roundtrip_ok"] else 1
    if args.command == "module-list":
        mods = list_modules()
        lines = [f"DB内蔵モジュールは {len(mods)} 件です"]
        for m in mods:
            lines.append(f"- {m.get('name')} v{m.get('version')}"
                         f"{'（最新）' if m.get('latest') else ''}: "
                         f"{m.get('size_bytes')} バイト")
        emit(args, {"status": "ok", "modules": mods}, lines)
        return 0
    if args.command == "verify-local":
        stage = os.path.join(DIST, PKG_NAME)
        if not os.path.isdir(stage):
            print(json.dumps({"status": "ng",
                              "reason": "先に build が必要です"},
                             ensure_ascii=False))
            return 1
        out = verify_local(stage)
        lines = [f"サンドボックス: {out['sandbox']}"]
        for r in out["runs"]:
            lines.append(f"- {r['run']}回目: {r.get('status')}"
                         f"（配置: {(r.get('steps') or {}).get('place', {})}）")
        emit(args, {"status": "ok" if out["ok"] else "ng", **out}, lines)
        return 0 if out["ok"] else 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
