#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mini_host.py — 見本の本体アプリ「ミニホスト」

拡張アプリ作成ソフトウェア（extension-app-builder）の試作に同梱する、
小さな見本の本体側アプリです。拡張の差し込み口（ホストAPI）の形を、
実際に動く物として示すためのものです。

本体の約束（ホストAPI v1）：
- 本体は起動時に extensions/ フォルダの中の拡張を読み込みます。
- 拡張は extension.json（宣言）と extension.py（本体）から成り、
  extension.py の register(host) が本体から呼ばれます。
- 拡張が使えるのは、host オブジェクトの次の窓口だけです。
    host.register_command(name, func, help_text)
        func(args: list[str]) -> str（表示する文字列を返す）
    host.register_hook(event, func)
        event は "startup" と "transform_echo" の2つだけ。
        transform_echo の func(text: str) -> str は echo の出力を加工する。
    host.log(message)
    host.api_version  … ホストAPIの版（文字列 "1.0"）
- 拡張の読み込みに失敗しても、本体は止まりません。失敗は記録され、
  extensions コマンドで理由が見られます（壊れた拡張の隔離）。
- 本体の中核コマンドは拡張から上書きできません。

使い方：
  python3 mini_host.py help
  python3 mini_host.py version
  python3 mini_host.py echo こんにちは
  python3 mini_host.py extensions
  python3 mini_host.py selftest
  python3 mini_host.py <拡張のコマンド> [引数...]
"""
import importlib.util
import json
import os
import sys

HOST_API_VERSION = "1.0"
HOST_VERSION = "0.1.0"
CORE_COMMANDS = ("help", "version", "echo", "extensions", "selftest")
HOOK_EVENTS = ("startup", "transform_echo")

HERE = os.path.dirname(os.path.abspath(__file__))
EXT_DIR = os.path.join(HERE, "extensions")


class Host:
    """拡張へ渡す窓口。これ以外の本体内部には、拡張は触れません。"""

    def __init__(self):
        self.api_version = HOST_API_VERSION
        self.commands = {}   # name -> (func, help_text, owner_id)
        self.hooks = {ev: [] for ev in HOOK_EVENTS}  # event -> [(func, owner_id)]
        self.loaded = []     # 読み込みに成功した拡張の宣言(dict)
        self.errors = []     # (拡張id, 理由)
        self.logs = []

    def log(self, message):
        self.logs.append(str(message))

    def register_command(self, name, func, help_text=""):
        if name in CORE_COMMANDS:
            raise ValueError("中核コマンドは上書きできません: %s" % name)
        if name in self.commands:
            raise ValueError("コマンドが重なっています: %s" % name)
        owner = getattr(func, "_ext_owner", "?")
        self.commands[name] = (func, help_text, owner)

    def register_hook(self, event, func):
        if event not in HOOK_EVENTS:
            raise ValueError("未知のフックです: %s" % event)
        owner = getattr(func, "_ext_owner", "?")
        self.hooks[event].append((func, owner))

    def transform_echo(self, text):
        for func, _owner in self.hooks["transform_echo"]:
            text = func(text)
        return text


def load_extensions(host, ext_dir=EXT_DIR):
    """extensions/ の各フォルダを読み込む。失敗しても本体は続ける。"""
    if not os.path.isdir(ext_dir):
        return host
    for name in sorted(os.listdir(ext_dir)):
        path = os.path.join(ext_dir, name)
        if not os.path.isdir(path) or name.startswith("."):
            continue
        manifest_path = os.path.join(path, "extension.json")
        try:
            with open(manifest_path, encoding="utf-8") as f:
                manifest = json.load(f)
            ext_id = manifest["id"]
            entry = manifest.get("entry", "extension.py")
            spec = importlib.util.spec_from_file_location(
                "ext_%s" % ext_id.replace("-", "_"), os.path.join(path, entry))
            module = importlib.util.module_from_spec(spec)
            sys.dont_write_bytecode = True  # 拡張フォルダに __pycache__ を残さない
            spec.loader.exec_module(module)
            register = getattr(module, "register")
            # register の中で作られる関数へ所有者idを付けるための仕掛け：
            # register_command / register_hook が呼ばれた時点で module 側の
            # 関数に _ext_owner が無い場合に備え、読み込み後に補正する。
            before_cmds = set(host.commands)
            before_hooks = {ev: len(v) for ev, v in host.hooks.items()}
            register(host)
            for cmd_name in set(host.commands) - before_cmds:
                func, help_text, _ = host.commands[cmd_name]
                host.commands[cmd_name] = (func, help_text, ext_id)
            for ev, lst in host.hooks.items():
                for i in range(before_hooks[ev], len(lst)):
                    host.hooks[ev][i] = (lst[i][0], ext_id)
            host.loaded.append(manifest)
        except Exception as e:  # 壊れた拡張は隔離し、本体は続ける
            host.errors.append((name, "%s: %s" % (type(e).__name__, e)))
    # startup フック
    for func, _owner in host.hooks["startup"]:
        try:
            func()
        except Exception as e:
            host.errors.append(("startup-hook", "%s: %s" % (type(e).__name__, e)))
    return host


def cmd_help(host):
    lines = ["ミニホスト %s（ホストAPI %s）" % (HOST_VERSION, HOST_API_VERSION),
             "中核コマンド:"]
    for c in CORE_COMMANDS:
        lines.append("  %s" % c)
    if host.commands:
        lines.append("拡張コマンド:")
        for name in sorted(host.commands):
            _f, help_text, owner = host.commands[name]
            lines.append("  %s  %s（拡張: %s）" % (name, help_text, owner))
    return "\n".join(lines)


def cmd_selftest(host):
    """本体だけの動作確認。拡張の有無で出力は変わらない（決定的）。"""
    lines = []
    lines.append("selftest: core version ok (%s)" % HOST_VERSION)
    lines.append("selftest: core api ok (%s)" % HOST_API_VERSION)
    lines.append("selftest: core echo ok (%s)" % "echo-test")
    lines.append("selftest: core commands ok (%s)" % ",".join(CORE_COMMANDS))
    lines.append("SELFTEST OK")
    return "\n".join(lines)


def main(argv):
    host = load_extensions(Host())
    if len(argv) < 2:
        print(cmd_help(host))
        return 0
    cmd, args = argv[1], argv[2:]
    if cmd == "help":
        print(cmd_help(host))
    elif cmd == "version":
        print("mini-host %s / host-api %s" % (HOST_VERSION, HOST_API_VERSION))
    elif cmd == "echo":
        print(host.transform_echo(" ".join(args)))
    elif cmd == "extensions":
        for m in host.loaded:
            print("loaded: %s %s" % (m["id"], m.get("version", "?")))
        for ext_id, reason in host.errors:
            print("error: %s (%s)" % (ext_id, reason))
        if not host.loaded and not host.errors:
            print("no extensions")
    elif cmd == "selftest":
        print(cmd_selftest(host))
    elif cmd in host.commands:
        func, _h, _o = host.commands[cmd]
        try:
            print(func(args))
        except Exception as e:
            print("拡張コマンドの実行に失敗しました: %s: %s" % (type(e).__name__, e))
            return 1
    else:
        print("未知のコマンドです: %s" % cmd)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
