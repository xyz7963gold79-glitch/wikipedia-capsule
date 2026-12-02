#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mascot.py — マスコットボット（店や活動の「顔」の挨拶・案内係）

店や活動の入口に立つ、小さなマスコットボットです。決まった挨拶と、
あらかじめ用意した案内（営業時間・場所・商品・サポートなど）を、
キャラクターの口調で返します。初期設定のキャラクターは、AISの
応対キャラクターを土台にした「こまち」です。名前・性格・口調・挨拶・案内は、
設定ファイル（config.json）で自由に差し替えられます。

【正直な線引き】
- これは、自由に会話できるAIではありません。挨拶と、用意した案内の
  キーワードに合った定型の受け答えだけを行う道具です。
- 用意していない質問には、決まった文句（分からない時の返事）で答えます。
  知ったかぶりはしません。
- 外部への通信は行いません。インターネットにも、他のAIにもつながりません。
- 会話の記録は残しません。入力された言葉を保存する機能はありません。
- 個人データは扱いません。設定ファイルに、メールアドレス・電話番号
  らしい文字列が入っていると、check が警告します。

使い方：
  python3 mascot.py greet            挨拶を表示する
  python3 mascot.py ask 営業時間は？  1回だけ質問して答えをもらう
  python3 mascot.py guide            案内できる話題の一覧を表示する
  python3 mascot.py profile          キャラクターの設定を表示する
  python3 mascot.py chat             対話モード（終わる時は「終了」）
  python3 mascot.py check            設定ファイルの点検

設定ファイルは、このスクリプトと同じ場所の config.json です。
--config で別のファイルを指定できます（試験用）。
"""
import argparse
import json
import os
import re
import sys

DEFAULT_CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.json")

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(\d{2,4}-\d{2,4}-\d{4}|\d{10,11})")

GREETING_WORDS = ["こんにちは", "こんばんは", "おはよう", "はじめまして", "やあ", "hello", "hi"]
FAREWELL_WORDS = ["さようなら", "バイバイ", "またね", "終了", "おわり", "bye"]
THANKS_WORDS = ["ありがとう", "ありがと", "助かる", "thanks"]


def load_config(path):
    if not os.path.exists(path):
        print("設定ファイルが見つかりません: %s" % path)
        sys.exit(1)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def find_personal_data(value, path=""):
    """設定の中にメールアドレス・電話番号らしい文字列が無いか探す。"""
    hits = []
    if isinstance(value, str):
        if EMAIL_RE.search(value) or PHONE_RE.search(value):
            hits.append(path)
    elif isinstance(value, dict):
        for k, v in value.items():
            hits.extend(find_personal_data(v, "%s.%s" % (path, k)))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            hits.extend(find_personal_data(v, "%s[%d]" % (path, i)))
    return hits


def reply_to(config, text):
    """入力された言葉への返事を返す。"""
    phrases = config.get("phrases", {})
    t = text.strip().lower()
    if not t:
        return phrases.get("fallback", "すみません、よく分かりませんでした。")
    for w in FAREWELL_WORDS:
        if w in t:
            return phrases.get("farewell", "ありがとうございました。またお越しください。")
    for w in THANKS_WORDS:
        if w in t:
            return phrases.get("thanks", "どういたしまして。")
    for w in GREETING_WORDS:
        if w in t:
            return phrases.get("greeting", "いらっしゃいませ。")
    for rule in config.get("guide", []):
        for kw in rule.get("keywords", []):
            if kw.lower() in t:
                return rule.get("answer", "")
    return phrases.get("fallback", "すみません、よく分かりませんでした。")


def cmd_greet(config, _args):
    print(config.get("phrases", {}).get("greeting", "いらっしゃいませ。"))
    return 0


def cmd_ask(config, args):
    if not args.words:
        print("質問の言葉を指定してください。例: python3 mascot.py ask 営業時間は？")
        return 1
    print(reply_to(config, " ".join(args.words)))
    return 0


def cmd_guide(config, _args):
    ch = config.get("character", {})
    print("%sが案内できる話題です：" % ch.get("name", "マスコット"))
    for rule in config.get("guide", []):
        print("- %s" % rule.get("topic", ""))
    return 0


def cmd_profile(config, _args):
    ch = config.get("character", {})
    shop = config.get("shop", {})
    print("名前：%s" % ch.get("name", ""))
    print("役割：%s" % ch.get("role", ""))
    print("性格：%s" % ch.get("personality", ""))
    print("口調：%s" % ch.get("tone", ""))
    if shop.get("name"):
        print("店・活動：%s" % shop.get("name", ""))
        print("説明：%s" % shop.get("description", ""))
    return 0


def cmd_check(config, args):
    problems = []
    for key in ("character", "phrases", "guide"):
        if key not in config:
            problems.append("必須の節がありません: %s" % key)
    ch = config.get("character", {})
    for key in ("name", "role", "personality", "tone"):
        if not ch.get(key):
            problems.append("キャラクター設定が空です: character.%s" % key)
    for key in ("greeting", "farewell", "fallback"):
        if not config.get("phrases", {}).get(key):
            problems.append("定型文が空です: phrases.%s" % key)
    for i, rule in enumerate(config.get("guide", [])):
        if not rule.get("topic") or not rule.get("keywords") or not rule.get("answer"):
            problems.append("案内の %d 件目に不足があります（topic/keywords/answer）" % (i + 1))
    hits = find_personal_data(config)
    for h in hits:
        problems.append("個人データらしい文字列があります: %s" % h)
    if problems:
        print("点検の結果、直す所があります：")
        for p in problems:
            print("- %s" % p)
        return 1
    print("点検OK：設定に不足はありません。案内は %d 件です。" % len(config.get("guide", [])))
    return 0


def cmd_chat(config, _args):
    ch = config.get("character", {})
    name = ch.get("name", "マスコット")
    print(config.get("phrases", {}).get("greeting", "いらっしゃいませ。"))
    print("（終わる時は「終了」と入力してください）")
    while True:
        try:
            line = input("%s > " % "あなた")
        except (EOFError, KeyboardInterrupt):
            print()
            break
        answer = reply_to(config, line)
        print("%s：%s" % (name, answer))
        if any(w in line.strip().lower() for w in FAREWELL_WORDS):
            break
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="マスコットボット（挨拶・案内係）")
    parser.add_argument("--config", default=DEFAULT_CONFIG, help="設定ファイルの場所")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("greet", help="挨拶を表示する")
    p_ask = sub.add_parser("ask", help="1回だけ質問して答えをもらう")
    p_ask.add_argument("words", nargs="*")
    sub.add_parser("guide", help="案内できる話題の一覧")
    sub.add_parser("profile", help="キャラクターの設定を表示する")
    sub.add_parser("chat", help="対話モード")
    sub.add_parser("check", help="設定ファイルの点検")
    args = parser.parse_args(argv)

    if not args.command:
        parser.print_help()
        return 1
    config = load_config(args.config)
    handlers = {
        "greet": cmd_greet,
        "ask": cmd_ask,
        "guide": cmd_guide,
        "profile": cmd_profile,
        "chat": cmd_chat,
        "check": cmd_check,
    }
    return handlers[args.command](config, args)


if __name__ == "__main__":
    sys.exit(main())
