#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""端末側の連携インストーラ（device_link_install.py）

連携導入係（renkei-install-tool）が端末へ届けるパッケージ
（ais-link-device）の中核です。端末（Pixel 8a／TCLタブレット／
Galaxy A23、Termux＋Python 標準ライブラリのみ）で動き、AISの
ソフトウェア群（十諦論演算エンジン／クウタル・メガクラウド／
橋渡し fleet_pass／仕事まわし device_jobs／管理の受け手
device_control）を、ホームの下の ais-link/ へ一括で配置し、
連携の設定まで済ませ、最後に全体の動作確認（一巡テスト）まで
行います。

使い方:
  python3 device_link_install.py --from-dir <展開済みフォルダ> --device <端末名>
  python3 device_link_install.py --zip <zipのパス> --device <端末名>

  端末名: pixel8a | tablet | a23
  --home で配置先を変えられます（既定は ~/ais-link）。
  --stage-dir で zip の展開先を変えられます（既定は ~/ais-link-stage）。

冪等性:
  状態ファイル（配置先の link_install_state.json）に版と各段の
  結果を残します。同じ版での再実行では、配置の段は照合だけして
  省き、動作確認は毎回行います。途中で失敗しても、直してから
  再実行すれば続きとして扱えます（壊れた上書きはしません）。

正直な線引き:
  - 端末版の土台は fake（疑似の土台）です。実モデル（Gemini 等）の
    接続ヘルパーと鍵は端末へ配りません。鍵その物はこのパッケージ
    にも、このプログラムにも含まれません。
  - 動作確認は「fake の土台で一巡が回る事」までです。実モデルでの
    応答確認は端末側の範囲外です。
  - 結果は link_install_result.json（配置先）に残します。受け手
    （device_control.py）が動いていれば、軍師側へ結果が返ります。
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile

VERSION = "0.1.0"
# vm-sim は、この機械の上に立てる端末役（動作確認用）の名前。
DEVICES = ("pixel8a", "tablet", "a23", "vm-sim")

# パッケージから配置先へ写す物（フォルダは再帰、ファイルは単体）。
# 実行時の生成物（jobs.jsonl 等）は含めません。
COPY_DIRS = ("engine", "megacloud")
COPY_FILES = (
    "fleet_pass.py", "device_jobs.py", "device_control.py",
    "device_link_install.py", "install_on_device.sh",
    "run_control.sh", "run_fleet.sh", "check_fleet.sh",
    "setup_device.sh", "jobs.example.jsonl",
    "README-端末導入.md", "README-端末版.md", "manifest.json",
)


def now_str():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def verify_manifest(src_dir, manifest):
    """パッケージの manifest.json と実ファイルのハッシュを照合する。"""
    files = manifest.get("files", {})
    bad = []
    for rel, want in files.items():
        p = os.path.join(src_dir, rel)
        if not os.path.exists(p) or sha256_of(p) != want:
            bad.append(rel)
    return bad


def step_place(src_dir, home, manifest, state):
    """部品の配置。同じ版で照合が通れば省く（冪等）。"""
    version = manifest.get("version")
    placed_version = state.get("placed_version")
    if placed_version == version:
        # 配置済みの物のハッシュが manifest と合うかだけ確かめる
        bad = []
        for rel, want in manifest.get("files", {}).items():
            if rel.startswith(("engine/", "megacloud/")) or rel in COPY_FILES:
                p = os.path.join(home, rel)
                if not os.path.exists(p) or sha256_of(p) != want:
                    bad.append(rel)
        if not bad:
            return {"status": "skipped", "detail": "同じ版が配置済みで照合も一致"}
    os.makedirs(home, exist_ok=True)
    for d in COPY_DIRS:
        s = os.path.join(src_dir, d)
        t = os.path.join(home, d)
        if os.path.isdir(s):
            shutil.copytree(s, t, dirs_exist_ok=True)
    for name in COPY_FILES:
        s = os.path.join(src_dir, name)
        if os.path.isfile(s):
            shutil.copy2(s, os.path.join(home, name))
    for name in ("run_control.sh", "run_fleet.sh", "check_fleet.sh",
                 "setup_device.sh", "install_on_device.sh"):
        p = os.path.join(home, name)
        if os.path.exists(p):
            try:
                os.chmod(p, 0o755)
            except Exception:
                pass
    state["placed_version"] = version
    return {"status": "ok", "detail": f"版 {version} を {home} へ配置"}


def step_config(home):
    """連携の設定: エンジンの端末用設定を有効な場所へ置く。"""
    engine_dir = os.path.join(home, "engine")
    device_cfg = os.path.join(engine_dir, "config.device.json")
    cfg_path = os.path.join(engine_dir, "config.json")
    if not os.path.exists(device_cfg):
        return {"status": "ng", "detail": "config.device.json がありません"}
    if os.path.exists(cfg_path):
        return {"status": "skipped", "detail": "config.json は既にあります"}
    shutil.copy2(device_cfg, cfg_path)
    return {"status": "ok", "detail": "config.device.json を config.json として配置"}


def smoke_engine(home):
    """エンジン一巡（fake の土台）。"""
    engine_dir = os.path.join(home, "engine")
    cfg = load_json(os.path.join(engine_dir, "config.device.json"), {})
    code = (
        "import json, sys\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "from jutai_engine import JutaiEngine\n"
        "cfg = json.load(open(sys.argv[2], encoding='utf-8'))\n"
        "eng = JutaiEngine(config=cfg)\n"
        "r = eng.compute('連携導入の動作確認です')\n"
        "d = r.to_dict() if hasattr(r, 'to_dict') else {}\n"
        "ok = bool(d.get('answer')) and not d.get('unknown')\n"
        "print(json.dumps({'status': 'ok' if ok else 'ng'}))\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code, engine_dir,
         os.path.join(engine_dir, "config.device.json")],
        capture_output=True, text=True, timeout=300)
    if proc.returncode != 0:
        return {"status": "ng",
                "detail": (proc.stderr or proc.stdout or "")[-300:]}
    try:
        out = json.loads(proc.stdout.strip().splitlines()[-1])
    except Exception:
        return {"status": "ng", "detail": f"出力の解釈に失敗: {proc.stdout[-200:]}"}
    if out.get("status") in ("ok", None):
        return {"status": "ok", "detail": "エンジン一巡（fake）が完走"}
    return {"status": "ng", "detail": f"エンジンの状態: {out.get('status')}"}


def smoke_fleet(home):
    """メガクラウド演算リソースの状態確認（fake で起動）。"""
    proc = subprocess.run(
        [sys.executable, os.path.join(home, "fleet_pass.py"),
         "--status", "--modules", "2"],
        capture_output=True, text=True, timeout=300, cwd=home)
    if proc.returncode != 0:
        return {"status": "ng",
                "detail": (proc.stderr or proc.stdout or "")[-300:]}
    try:
        out = json.loads(proc.stdout.strip().splitlines()[-1])
    except Exception:
        return {"status": "ng", "detail": f"出力の解釈に失敗: {proc.stdout[-200:]}"}
    if out.get("status") == "ok":
        return {"status": "ok",
                "detail": f"モジュール {out.get('up')}/{out.get('total')} 基が稼働"}
    return {"status": "ng", "detail": f"fleet の状態: {out.get('status')}"}


def smoke_receiver(home):
    """管理の受け手（device_control.py）の読み込み確認と、連携の
    指示（link_status）と DB内蔵モジュールの指示（engine_install）
    が知られている事の確認。"""
    import ast
    path = os.path.join(home, "device_control.py")
    src = open(path, encoding="utf-8").read()
    ast.parse(src)
    if "link_status" in src and "link_install" in src \
            and "engine_install" in src and "engine_status" in src:
        return {"status": "ok",
                "detail": "受け手は連携とDB内蔵モジュールの指示に対応"}
    return {"status": "ng",
            "detail": "受け手が連携（link_status/link_install）または"
                      "DB内蔵モジュール（engine_install/engine_status）"
                      "の指示に未対応"}


def run_install(src_dir, home, device):
    """導入の一巡。結果 dict を返す（失敗した段も正直に残す）。"""
    started = time.time()
    result = {"tool": "device_link_install", "version": VERSION,
              "device": device, "home": home,
              "started_at": now_str(), "steps": {}, "smoke": {}}
    state_path = os.path.join(home, "link_install_state.json")
    state = load_json(state_path, {}) if os.path.exists(state_path) else {}

    manifest = load_json(os.path.join(src_dir, "manifest.json"))
    if not manifest:
        result["status"] = "ng"
        result["steps"]["manifest"] = {
            "status": "ng", "detail": "manifest.json がありません"}
        result["finished_at"] = now_str()
        return result
    bad = verify_manifest(src_dir, manifest)
    if bad:
        result["status"] = "ng"
        result["steps"]["manifest"] = {
            "status": "ng",
            "detail": f"ハッシュが合わないファイル: {', '.join(bad[:5])}"}
        result["finished_at"] = now_str()
        return result
    result["steps"]["manifest"] = {
        "status": "ok",
        "detail": f"パッケージ版 {manifest.get('version')}・"
                  f"{len(manifest.get('files', {}))}件の照合が一致"}
    result["package_version"] = manifest.get("version")

    try:
        result["steps"]["place"] = step_place(src_dir, home, manifest, state)
    except Exception as ex:
        result["steps"]["place"] = {"status": "ng", "detail": str(ex)[:300]}
    try:
        result["steps"]["config"] = step_config(home)
    except Exception as ex:
        result["steps"]["config"] = {"status": "ng", "detail": str(ex)[:300]}

    for name, fn in (("engine", smoke_engine), ("fleet", smoke_fleet),
                     ("receiver", smoke_receiver)):
        try:
            result["smoke"][name] = fn(home)
        except Exception as ex:
            result["smoke"][name] = {"status": "ng", "detail": str(ex)[:300]}

    state["device"] = device
    state["last_run"] = now_str()
    state["steps"] = {k: v.get("status") for k, v in result["steps"].items()}
    state["smoke"] = {k: v.get("status") for k, v in result["smoke"].items()}
    try:
        os.makedirs(home, exist_ok=True)
        save_json(state_path, state)
    except Exception:
        pass

    ng = [k for k, v in list(result["steps"].items()) +
          list(result["smoke"].items()) if v.get("status") == "ng"]
    result["status"] = "ng" if ng else "ok"
    if ng:
        result["failed"] = ng
    result["elapsed_sec"] = round(time.time() - started, 3)
    result["finished_at"] = now_str()
    try:
        save_json(os.path.join(home, "link_install_result.json"), result)
    except Exception:
        pass
    return result


def extract_zip(zip_path, stage_dir):
    if os.path.isdir(stage_dir):
        shutil.rmtree(stage_dir)
    os.makedirs(stage_dir, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(stage_dir)
    # zip の直下にフォルダが1つだけある形なら、その中身を源にする
    entries = [e for e in os.listdir(stage_dir)]
    if len(entries) == 1:
        only = os.path.join(stage_dir, entries[0])
        if os.path.isdir(only):
            return only
    return stage_dir


def main(argv=None):
    ap = argparse.ArgumentParser(description="端末側の連携インストーラ")
    ap.add_argument("--from-dir", default=None, help="展開済みパッケージの場所")
    ap.add_argument("--zip", default=None, help="パッケージ zip の場所")
    ap.add_argument("--device", required=True,
                    help="端末名（pixel8a / tablet / a23）")
    ap.add_argument("--home", default=os.path.expanduser("~/ais-link"),
                    help="配置先（既定は ~/ais-link）")
    ap.add_argument("--stage-dir",
                    default=os.path.expanduser("~/ais-link-stage"),
                    help="zip の展開先（既定は ~/ais-link-stage）")
    args = ap.parse_args(argv)
    if args.device not in DEVICES:
        print(json.dumps({"status": "ng",
                          "reason": f"端末名は {'/'.join(DEVICES)} のいずれか"},
                         ensure_ascii=False))
        return 2
    if args.zip:
        src_dir = extract_zip(args.zip, args.stage_dir)
    elif args.from_dir:
        src_dir = os.path.abspath(args.from_dir)
    else:
        src_dir = os.path.dirname(os.path.abspath(__file__))
    result = run_install(src_dir, os.path.abspath(args.home), args.device)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
