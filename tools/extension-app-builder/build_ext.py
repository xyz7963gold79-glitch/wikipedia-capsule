#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_ext.py — 拡張アプリ作成ソフトウェア（試作 v0.1.0）

既存のAIエージェントや既存のアプリへ、後から機能を足すための
「拡張アプリ（拡張モジュール／プラグイン）」を、仕様ファイルから
組み立てる道具です。あわせて、本体への組み込み（install）と
取り外し（uninstall）、組み込み前後の本体の動作確認（check）も担います。

作法はAISの既存資産に合わせています。
- アプリ作成メソッド：構想→段階分け→注文書（仕様）→検証→集成
- AI量産キット：点検（validate）→生成（build）→確認（check）→台帳
- 係シリーズ：単一ファイル・標準ライブラリのみ・正直な線引き

拡張の標準形（この道具が守る形）：
- 差し込み口：本体は host.json で api_version と中核コマンドを宣言し、
  拡張へは register_command / register_hook / log / api_version の
  窓口だけを渡します（見本の本体＝sample-host/mini_host.py）。
- 拡張の宣言：extension.json に id・版・必要なホストAPI・依存する
  他拡張・提供するコマンドとフックを書きます。
- 依存：depends は拡張idの並び。不足があれば組み込みません。
  依存されている拡張は、依存側がいる間は取り外せません。
- 壊さない点検：組み込み前に本体の selftest を取り（基準）、
  組み込み後にも selftest を取り、取り外し後に基準と一致するか
  照合します。拡張の読み込みに失敗しても本体が動く事は、本体側の
  隔離の仕組み（見本の本体に実装）が担います。

使い方：
  python3 build_ext.py list-parts
  python3 build_ext.py validate <仕様.yaml>
  python3 build_ext.py build <仕様.yaml> [--out DIR]
  python3 build_ext.py check-ext <拡張フォルダ>
  python3 build_ext.py install <拡張フォルダ> --host <本体フォルダ>
  python3 build_ext.py uninstall <拡張id> --host <本体フォルダ>
  python3 build_ext.py list --host <本体フォルダ>

守ること：
- 生成先・組み込み先に同じidが既にあれば、上書きしません（--force無し）。
- 仕様や宣言にメールアドレス・電話番号らしい文字列があれば止めます
  （個人データは扱わない、という係シリーズの鉄則）。
- この道具は生成・組み込み・取り外し・点検までです。公開
  （GitHub・Zenodo・BOOTH）はしません。
"""
import argparse
import ast
import datetime
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys

VERSION = "0.1.0"
TOOL_DIR = os.path.dirname(os.path.abspath(__file__))

CORE_COMMANDS = ("help", "version", "echo", "extensions", "selftest")
EXT_TYPES = ("command", "hook")
HOOK_EVENTS = ("startup", "transform_echo")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")
NAME_RE = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
PII_RES = [re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),
           re.compile(r"\b0\d{1,4}-\d{2,4}-\d{3,4}\b"),
           re.compile(r"\b\d{10,11}\b")]

PARTS = {
    "command": "コマンド追加の部品。register_command で本体へ新しいコマンドを足す雛形を生成する。",
    "hook-transform": "変換フックの部品。transform_echo フックで本体の echo 出力を加工する雛形を生成する。",
    "pii-guard": "個人データ番人の部品。生成する拡張の宣言・仕様に連絡先らしい文字列が無いか、生成と点検の時点で止める（この道具本体に組み込み済み）。",
    "isolation": "隔離の確認部品。壊れた拡張を本体へ入れた時、本体の中核が動き続けるかをテストで確かめる作法（見本の本体側の仕組みと対）。",
}


class SpecError(Exception):
    pass


# ---------- 仕様ファイルの読み込み（YAMLの小さな部分集合とJSON） ----------

def _strip_quotes(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        return v[1:-1]
    return v


def parse_yaml_subset(text):
    """この道具の仕様に必要な範囲だけのYAML読み込み。
    対応：トップレベルの key: value、key: [a, b]、key: の下の '- 項目' の並び。"""
    spec = {}
    current_key = None
    for raw in text.splitlines():
        if not raw.strip() or raw.strip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip())
        stripped = raw.strip()
        if indent == 0:
            if ":" not in stripped:
                raise SpecError("仕様の行の形が違います: %s" % raw)
            key, val = stripped.split(":", 1)
            key, val = key.strip(), val.strip()
            if val.startswith("[") and val.endswith("]"):
                inner = val[1:-1].strip()
                spec[key] = [_strip_quotes(x) for x in inner.split(",") if x.strip()]
                current_key = None
            elif val:
                spec[key] = _strip_quotes(val)
                current_key = None
            else:
                spec[key] = []
                current_key = key
        elif stripped.startswith("- "):
            if current_key is None:
                raise SpecError("並びの置き場所が違います: %s" % raw)
            spec[current_key].append(_strip_quotes(stripped[2:]))
        else:
            raise SpecError("対応していない仕様の形です: %s" % raw)
    return spec


def load_spec(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if path.endswith(".json"):
        try:
            return json.loads(text)
        except json.JSONDecodeError as e:
            raise SpecError("JSONとして読めません: %s" % e)
    return parse_yaml_subset(text)


def find_pii(obj):
    hits = []
    def walk(x):
        if isinstance(x, str):
            for r in PII_RES:
                if r.search(x):
                    hits.append(x)
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(obj)
    return hits


# ---------- ホストAPIの版の照合 ----------

def parse_version(v):
    parts = []
    for p in str(v).strip().split("."):
        parts.append(int(p) if p.isdigit() else 0)
    while len(parts) < 2:
        parts.append(0)
    return tuple(parts)


def api_satisfied(api_version, constraint):
    """constraint は '>=1.0,<2.0' のような書き方。空なら無条件で可。"""
    if not constraint:
        return True
    have = parse_version(api_version)
    for term in str(constraint).split(","):
        term = term.strip()
        if not term:
            continue
        m = re.match(r"^(>=|<=|>|<|==|=)?\s*(\d+(?:\.\d+)*)$", term)
        if not m:
            raise SpecError("ホストAPIの条件の書き方が分かりません: %s" % term)
        op, want = m.group(1) or "==", parse_version(m.group(2))
        ok = {">=": have >= want, "<=": have <= want, ">": have > want,
              "<": have < want, "==": have == want, "=": have == want}[op]
        if not ok:
            return False
    return True


# ---------- 仕様の点検 ----------

def validate_spec(spec):
    errors = []
    ext_id = spec.get("id", "")
    if not ID_RE.match(str(ext_id)):
        errors.append("id は英小文字・数字・ハイフンで2〜41文字にしてください: %r" % ext_id)
    if not spec.get("title"):
        errors.append("title（名前）がありません")
    typ = spec.get("type", "")
    if typ not in EXT_TYPES:
        errors.append("type は %s のどれかです: %r" % ("/".join(EXT_TYPES), typ))
    if typ == "command":
        cmd = spec.get("command", "")
        if not NAME_RE.match(str(cmd)):
            errors.append("command（コマンド名）の形が違います: %r" % cmd)
        if cmd in CORE_COMMANDS:
            errors.append("command が本体の中核コマンドと重なります: %s" % cmd)
        if not spec.get("message"):
            errors.append("command型には message（返す文）が必要です")
    if typ == "hook":
        if spec.get("event") not in HOOK_EVENTS:
            errors.append("event は %s のどれかです" % "/".join(HOOK_EVENTS))
        if spec.get("event") == "transform_echo" and not spec.get("suffix"):
            errors.append("transform_echo には suffix（後ろに付ける文）が必要です")
    try:
        api_satisfied("1.0", spec.get("host_api", ""))
    except SpecError as e:
        errors.append(str(e))
    deps = spec.get("depends", [])
    if not isinstance(deps, list):
        errors.append("depends は並びで書いてください")
    else:
        for d in deps:
            if not ID_RE.match(str(d)):
                errors.append("depends のidの形が違います: %r" % d)
            if d == ext_id:
                errors.append("自分自身には依存できません")
    pii = find_pii(spec)
    if pii:
        errors.append("個人データらしい文字列が含まれています: %s" % pii[0])
    return errors


# ---------- 雛形の生成 ----------

COMMAND_TEMPLATE = '''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""__TITLE__（拡張id: __ID__）

拡張アプリ作成ソフトウェア v__TOOLVER__ が生成した拡張です。
本体へは、register(host) の窓口からだけ差し込みます。
"""

MESSAGE = "__MESSAGE__"


def register(host):
    def __CMDFUNC__(args):
        if args:
            return MESSAGE + " " + " ".join(args)
        return MESSAGE

    host.register_command("__CMD__", __CMDFUNC__, "__TITLE__")
'''

HOOK_TEMPLATE = '''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""__TITLE__（拡張id: __ID__）

拡張アプリ作成ソフトウェア v__TOOLVER__ が生成した拡張です。
transform_echo フックで、本体の echo 出力の後ろに決まった文を付けます。
取り外せば、本体の echo は元どおりになります。
"""

SUFFIX = "__SUFFIX__"


def register(host):
    def add_suffix(text):
        return text + SUFFIX

    host.register_hook("transform_echo", add_suffix)
'''

STARTUP_TEMPLATE = '''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""__TITLE__（拡張id: __ID__）

拡張アプリ作成ソフトウェア v__TOOLVER__ が生成した拡張です。
startup フックで、本体の起動時に記録（log）だけを行います。
本体の表示には触れません。
"""


def register(host):
    def on_startup():
        host.log("__ID__ started")

    host.register_hook("startup", on_startup)
'''

EXT_TEST_TEMPLATE = '''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""この拡張だけの動作テスト。本体の代わりに小さな偽の窓口を使います。
  python3 run_tests.py
"""
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
results = []


def check(name, cond, evidence):
    results.append(bool(cond))
    print("%s %s ― %s" % ("PASS" if cond else "FAIL", name, evidence))


class FakeHost:
    def __init__(self):
        self.api_version = "1.0"
        self.commands = {}
        self.hooks = {}
        self.logs = []

    def log(self, m):
        self.logs.append(str(m))

    def register_command(self, name, func, help_text=""):
        self.commands[name] = func

    def register_hook(self, event, func):
        self.hooks.setdefault(event, []).append(func)


def main():
    with open(os.path.join(HERE, "extension.json"), encoding="utf-8") as f:
        manifest = json.load(f)
    spec = importlib.util.spec_from_file_location("ext_under_test",
                                                  os.path.join(HERE, "extension.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    host = FakeHost()
    module.register(host)
    check("宣言のidと一致する", manifest["id"] == "__ID__", manifest["id"])
    __ASSERTS__
    print("== %d/%d passed ==" % (sum(results), len(results)))
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
'''


def render(template, mapping):
    out = template
    for k, v in mapping.items():
        out = out.replace(k, v)
    return out


def build_extension(spec, out_base, force=False):
    ext_id = spec["id"]
    out_dir = os.path.join(out_base, ext_id)
    if os.path.exists(out_dir) and not force:
        raise SpecError("生成先が既にあります（上書きしません）: %s" % out_dir)
    os.makedirs(out_dir, exist_ok=True)
    typ = spec["type"]
    mapping = {"__ID__": ext_id, "__TITLE__": spec["title"],
               "__TOOLVER__": VERSION}
    provides = {"commands": [], "hooks": []}
    if typ == "command":
        cmd = spec["command"]
        mapping.update({"__MESSAGE__": spec["message"].replace('"', "'"),
                        "__CMD__": cmd,
                        "__CMDFUNC__": "cmd_" + cmd.replace("-", "_")})
        code = render(COMMAND_TEMPLATE, mapping)
        asserts = ('check("コマンドが登録される", "__CMD__" in host.commands, '
                   '",".join(sorted(host.commands)))\n'
                   '    check("コマンドが文を返す", host.commands["__CMD__"]([]) == "__MESSAGE__", '
                   'host.commands["__CMD__"]([]))').replace("__CMD__", cmd).replace(
                       "__MESSAGE__", spec["message"].replace('"', "'"))
        provides["commands"] = [cmd]
    elif spec.get("event") == "transform_echo":
        mapping.update({"__SUFFIX__": spec["suffix"].replace('"', "'")})
        code = render(HOOK_TEMPLATE, mapping)
        asserts = ('check("フックが登録される", "transform_echo" in host.hooks, '
                   '",".join(sorted(host.hooks)))\n'
                   '    check("出力に後付けされる", host.hooks["transform_echo"][0]("abc") == '
                   '"abc__SUFFIX__", host.hooks["transform_echo"][0]("abc"))').replace(
                       "__SUFFIX__", spec["suffix"].replace('"', "'"))
        provides["hooks"] = ["transform_echo"]
    else:
        code = render(STARTUP_TEMPLATE, mapping)
        asserts = ('check("フックが登録される", "startup" in host.hooks, '
                   '",".join(sorted(host.hooks)))\n'
                   '    host.hooks["startup"][0]()\n'
                   '    check("起動時に記録される", len(host.logs) == 1, str(host.logs))')
        provides["hooks"] = ["startup"]
    manifest = {
        "id": ext_id,
        "title": spec["title"],
        "version": str(spec.get("version", "0.1.0")),
        "description": spec.get("description", ""),
        "type": typ,
        "entry": "extension.py",
        "host_api": spec.get("host_api", ">=1.0,<2.0"),
        "depends": list(spec.get("depends", [])),
        "provides": provides,
        "generated_by": "extension-app-builder %s" % VERSION,
        "generated_at": datetime.date.today().isoformat(),
    }
    with open(os.path.join(out_dir, "extension.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "extension.py"), "w", encoding="utf-8") as f:
        f.write(code)
    test_code = render(EXT_TEST_TEMPLATE, {"__ID__": ext_id, "__ASSERTS__": asserts})
    with open(os.path.join(out_dir, "run_tests.py"), "w", encoding="utf-8") as f:
        f.write(test_code)
    readme = ("# %s（拡張id: %s）\n\n%s\n\n"
              "- 種類: %s\n- 版: %s\n- 必要なホストAPI: %s\n- 依存する拡張: %s\n"
              "- 提供: コマンド %s / フック %s\n\n"
              "本体への組み込みと取り外しは、拡張アプリ作成ソフトウェアの "
              "install / uninstall で行います。\n"
              % (spec["title"], ext_id, spec.get("description", ""), typ,
                 manifest["version"], manifest["host_api"],
                 ", ".join(manifest["depends"]) or "なし",
                 ", ".join(provides["commands"]) or "なし",
                 ", ".join(provides["hooks"]) or "なし"))
    with open(os.path.join(out_dir, "README.md"), "w", encoding="utf-8") as f:
        f.write(readme)
    return out_dir, manifest


# ---------- 拡張の点検 ----------

class _FakeHost:
    def __init__(self):
        self.api_version = "1.0"
        self.commands = {}
        self.hooks = {}
        self.logs = []

    def log(self, m):
        self.logs.append(str(m))

    def register_command(self, name, func, help_text=""):
        if name in CORE_COMMANDS:
            raise ValueError("中核コマンドは上書きできません: %s" % name)
        if name in self.commands:
            raise ValueError("コマンドが重なっています: %s" % name)
        self.commands[name] = func

    def register_hook(self, event, func):
        if event not in HOOK_EVENTS:
            raise ValueError("未知のフックです: %s" % event)
        self.hooks.setdefault(event, []).append(func)


def check_extension(ext_dir):
    """宣言の形、文法、register の動き、中核との衝突を確かめる。"""
    errors = []
    mpath = os.path.join(ext_dir, "extension.json")
    if not os.path.isfile(mpath):
        return ["extension.json がありません"]
    with open(mpath, encoding="utf-8") as f:
        manifest = json.load(f)
    for key in ("id", "title", "version", "host_api", "depends", "provides"):
        if key not in manifest:
            errors.append("宣言に %s がありません" % key)
    if not ID_RE.match(str(manifest.get("id", ""))):
        errors.append("宣言のidの形が違います")
    pii = find_pii(manifest)
    if pii:
        errors.append("宣言に個人データらしい文字列があります: %s" % pii[0])
    entry = os.path.join(ext_dir, manifest.get("entry", "extension.py"))
    if not os.path.isfile(entry):
        errors.append("本体ファイルがありません: %s" % manifest.get("entry"))
        return errors
    try:
        with open(entry, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        if not any(isinstance(n, ast.FunctionDef) and n.name == "register" for n in tree.body):
            errors.append("register(host) が定義されていません")
    except SyntaxError as e:
        errors.append("文法エラー: %s" % e)
        return errors
    if errors:
        return errors
    spec = importlib.util.spec_from_file_location("ext_check", entry)
    module = importlib.util.module_from_spec(spec)
    host = _FakeHost()
    try:
        sys.dont_write_bytecode = True  # 生成物フォルダに __pycache__ を残さない
        spec.loader.exec_module(module)
        module.register(host)
    except Exception as e:
        errors.append("register の実行で失敗しました: %s: %s" % (type(e).__name__, e))
        return errors
    declared_cmds = set(manifest.get("provides", {}).get("commands", []))
    if declared_cmds != set(host.commands):
        errors.append("宣言のコマンドと実際の登録が合いません: 宣言=%s 実際=%s"
                      % (sorted(declared_cmds), sorted(host.commands)))
    declared_hooks = set(manifest.get("provides", {}).get("hooks", []))
    if declared_hooks != set(host.hooks):
        errors.append("宣言のフックと実際の登録が合いません: 宣言=%s 実際=%s"
                      % (sorted(declared_hooks), sorted(host.hooks)))
    return errors


# ---------- 本体まわり（組み込み・取り外し・点検） ----------

def load_host_info(host_dir):
    with open(os.path.join(host_dir, "host.json"), encoding="utf-8") as f:
        return json.load(f)


def host_selftest(host_dir, info):
    entry = os.path.join(host_dir, info.get("entry", "mini_host.py"))
    proc = subprocess.run([sys.executable, entry, "selftest"],
                          capture_output=True, text=True, timeout=30)
    return proc.returncode, proc.stdout


def selftest_hash(out):
    return hashlib.sha256(out.encode("utf-8")).hexdigest()


def installs_path(host_dir, info):
    return os.path.join(host_dir, info.get("extensions_dir", "extensions"),
                        ".installs.json")


def load_installs(host_dir, info):
    p = installs_path(host_dir, info)
    if os.path.isfile(p):
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_installs(host_dir, info, data):
    p = installs_path(host_dir, info)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def installed_manifests(host_dir, info):
    ext_root = os.path.join(host_dir, info.get("extensions_dir", "extensions"))
    out = {}
    if os.path.isdir(ext_root):
        for name in sorted(os.listdir(ext_root)):
            mp = os.path.join(ext_root, name, "extension.json")
            if os.path.isfile(mp):
                with open(mp, encoding="utf-8") as f:
                    m = json.load(f)
                out[m["id"]] = m
    return out


def install_extension(ext_dir, host_dir):
    info = load_host_info(host_dir)
    errors = check_extension(ext_dir)
    if errors:
        return None, ["拡張の点検で止まりました: %s" % e for e in errors]
    with open(os.path.join(ext_dir, "extension.json"), encoding="utf-8") as f:
        manifest = json.load(f)
    ext_id = manifest["id"]
    if not api_satisfied(info["api_version"], manifest.get("host_api", "")):
        return None, ["ホストAPIが合いません: 本体=%s 拡張の条件=%s"
                      % (info["api_version"], manifest.get("host_api"))]
    installed = installed_manifests(host_dir, info)
    if ext_id in installed:
        return None, ["同じidの拡張が既に組み込まれています（上書きしません）: %s" % ext_id]
    missing = [d for d in manifest.get("depends", []) if d not in installed]
    if missing:
        return None, ["依存する拡張が本体にありません: %s" % ", ".join(missing)]
    # 組み込み前：本体の基準を取る
    rc, before = host_selftest(host_dir, info)
    if rc != 0 or "SELFTEST OK" not in before:
        return None, ["組み込み前の本体の selftest が合格しませんでした"]
    ext_root = os.path.join(host_dir, info.get("extensions_dir", "extensions"))
    dest = os.path.join(ext_root, ext_id)
    os.makedirs(ext_root, exist_ok=True)
    shutil.copytree(ext_dir, dest)
    # 組み込み後：本体が動き、提供コマンドが応答するか
    rc, after = host_selftest(host_dir, info)
    smoke_ok = True
    if rc != 0 or "SELFTEST OK" not in after:
        smoke_ok = False
    for cmd in manifest.get("provides", {}).get("commands", []):
        proc = subprocess.run([sys.executable,
                               os.path.join(host_dir, info.get("entry", "mini_host.py")),
                               cmd], capture_output=True, text=True, timeout=30)
        if proc.returncode != 0:
            smoke_ok = False
    if not smoke_ok:
        shutil.rmtree(dest, ignore_errors=True)
        return None, ["組み込み後の確認が失敗したため、組み込みを取り消しました"]
    installs = load_installs(host_dir, info)
    installs[ext_id] = {
        "version": manifest["version"],
        "installed_at": datetime.date.today().isoformat(),
        "baseline_selftest_sha256": selftest_hash(before),
        "from": os.path.abspath(ext_dir),
    }
    save_installs(host_dir, info, installs)
    return manifest, []


def uninstall_extension(ext_id, host_dir):
    info = load_host_info(host_dir)
    installed = installed_manifests(host_dir, info)
    if ext_id not in installed:
        return ["組み込まれていない拡張です: %s" % ext_id], None
    dependents = [m["id"] for m in installed.values()
                  if ext_id in m.get("depends", [])]
    if dependents:
        return ["この拡張に依存している拡張があるため取り外せません: %s"
                % ", ".join(dependents)], None
    installs = load_installs(host_dir, info)
    baseline = installs.get(ext_id, {}).get("baseline_selftest_sha256")
    ext_root = os.path.join(host_dir, info.get("extensions_dir", "extensions"))
    shutil.rmtree(os.path.join(ext_root, ext_id), ignore_errors=True)
    if ext_id in installs:
        del installs[ext_id]
        save_installs(host_dir, info, installs)
    rc, after = host_selftest(host_dir, info)
    restored = None
    if baseline:
        restored = (rc == 0 and selftest_hash(after) == baseline)
    return [], restored


# ---------- CLI ----------

def main(argv=None):
    ap = argparse.ArgumentParser(description="拡張アプリ作成ソフトウェア v%s" % VERSION)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list-parts")
    p = sub.add_parser("validate"); p.add_argument("spec")
    p = sub.add_parser("build"); p.add_argument("spec")
    p.add_argument("--out", default=os.path.join(TOOL_DIR, "dist"))
    p.add_argument("--force", action="store_true")
    p = sub.add_parser("check-ext"); p.add_argument("ext_dir")
    p = sub.add_parser("install"); p.add_argument("ext_dir")
    p.add_argument("--host", required=True)
    p = sub.add_parser("uninstall"); p.add_argument("ext_id")
    p.add_argument("--host", required=True)
    p = sub.add_parser("list"); p.add_argument("--host", required=True)
    args = ap.parse_args(argv)

    if args.cmd == "list-parts":
        for k, v in PARTS.items():
            print("%s: %s" % (k, v))
        return 0
    if args.cmd == "validate":
        spec = load_spec(args.spec)
        errors = validate_spec(spec)
        if errors:
            for e in errors:
                print("NG: %s" % e)
            return 1
        print("OK: 仕様は正しい形です（id=%s type=%s）" % (spec["id"], spec["type"]))
        return 0
    if args.cmd == "build":
        spec = load_spec(args.spec)
        errors = validate_spec(spec)
        if errors:
            for e in errors:
                print("NG: %s" % e)
            return 1
        try:
            out_dir, manifest = build_extension(spec, args.out, force=args.force)
        except SpecError as e:
            print("NG: %s" % e)
            return 1
        errs = check_extension(out_dir)
        if errs:
            for e in errs:
                print("NG: 生成物の点検: %s" % e)
            return 1
        print("生成しました: %s（id=%s 版=%s）" % (out_dir, manifest["id"], manifest["version"]))
        return 0
    if args.cmd == "check-ext":
        errs = check_extension(args.ext_dir)
        if errs:
            for e in errs:
                print("NG: %s" % e)
            return 1
        print("OK: 拡張の点検に合格しました: %s" % args.ext_dir)
        return 0
    if args.cmd == "install":
        manifest, errors = install_extension(args.ext_dir, args.host)
        if errors:
            for e in errors:
                print("NG: %s" % e)
            return 1
        print("組み込みました: %s %s → %s" % (manifest["id"], manifest["version"], args.host))
        return 0
    if args.cmd == "uninstall":
        errors, restored = uninstall_extension(args.ext_id, args.host)
        if errors:
            for e in errors:
                print("NG: %s" % e)
            return 1
        print("取り外しました: %s" % args.ext_id)
        if restored is True:
            print("本体の selftest は組み込み前の基準と一致しました（元どおり）")
        elif restored is False:
            print("注意: 本体の selftest が組み込み前の基準と一致しません")
            return 1
        return 0
    if args.cmd == "list":
        info = load_host_info(args.host)
        installed = installed_manifests(args.host, info)
        if not installed:
            print("組み込まれている拡張はありません")
        for ext_id, m in installed.items():
            print("%s %s 依存:%s" % (ext_id, m.get("version", "?"),
                                     ",".join(m.get("depends", [])) or "なし"))
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
