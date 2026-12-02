#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""friend.py — フレンボット（個人の話し相手になる、小さなボット）第1段試作

一人でいる時間の話し相手になる、友達のようなボットです。マスコットボット
（店の「顔」の挨拶・案内係）の仕組みを土台に、役目を「個人の話し相手」へ
替えた発展形です。挨拶と、決まった話題（天気・季節／食事／趣味／思い出）
への定型の受け答え、話を聞く相づち、決まった励ましを返します。
名前・性格・口調・話題は、設定ファイル（config.json）で差し替えられます。

【守る線（構想書 第4節）】
- 人間の友達の代わりとは言いません。あくまで「話し相手になる道具」です。
- 医療・心の専門家の代わりにはなりません。診断・治療・カウンセリングは
  しません。
- 深い困り事の言葉（死にたい等）には、決まった案内文で、実在の専門の
  相談先（いのちの電話／#いのちSOS／よりそいホットライン）を案内します。
  この判定は、他のどの受け答えよりも先に行います。
- 会話の記録は残しません。入力された言葉を保存する機能はありません。
- 励ましは盛りません。根拠のない「絶対に大丈夫」は言いません。

【正直な線引き】
- 自由に会話できるAIではありません。定型の受け答えの範囲で動きます。
- 外部への通信は行いません。本当の天気予報など、ネットの情報は知りません。
- 個人データは扱いません。設定ファイルにメールアドレス・電話番号らしい
  文字列が入っていると check が警告します（ただし phrases.crisis にある
  公的な相談窓口の番号は、案内のために意図して入れてある物として除きます）。

使い方：
  python3 friend.py greet            時間帯に合った挨拶を表示する
  python3 friend.py ask 今日は寒いね  1回だけ言葉を渡して返事をもらう
  python3 friend.py topics           話せる話題の一覧を表示する
  python3 friend.py profile          キャラクターの設定を表示する
  python3 friend.py chat             対話モード（終わる時は「終了」）
  python3 friend.py check            設定ファイルの点検

設定ファイルは、このスクリプトと同じ場所の config.json です。
--config で別のファイルを指定できます（試験用）。
"""
import argparse
import datetime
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

# 深い困り事の言葉。どの受け答えよりも先に判定し、相談先の案内を返す。
CRISIS_WORDS = ["死にたい", "死のう", "自殺", "消えたい", "いなくなりたい",
                "生きていたくない", "生きるのがつらい", "生きるのが辛い"]
# 決まった励ましを返す言葉（危機の言葉に当たらない場合）。
ENCOURAGE_WORDS = ["疲れた", "つかれた", "落ち込", "寂しい", "さみしい",
                   "しんどい", "悲しい", "泣きたい", "不安", "眠れない",
                   "元気が出ない", "つらい", "辛い"]
# 話を聞いてほしい時の言葉。
LISTEN_WORDS = ["聞いて", "聞いてほしい", "話したい", "話を聞"]


def load_config(path):
    if not os.path.exists(path):
        print("設定ファイルが見つかりません: %s" % path)
        sys.exit(1)
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def find_personal_data(value, path=""):
    """設定の中にメールアドレス・電話番号らしい文字列が無いか探す。

    phrases.crisis（公的な相談窓口の案内）は、案内のために番号を意図して
    入れてある節なので、点検の対象から除く。
    """
    hits = []
    if isinstance(value, str):
        if EMAIL_RE.search(value) or PHONE_RE.search(value):
            hits.append(path)
    elif isinstance(value, dict):
        for k, v in value.items():
            if path == "phrases" and k == "crisis":
                continue
            hits.extend(find_personal_data(v, "%s.%s" % (path, k) if path else k))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            hits.extend(find_personal_data(v, "%s[%d]" % (path, i)))
    return hits


def pick(phrases_list, text):
    """文の並びから、入力に応じて決まった1つを選ぶ（毎回同じ入力には同じ返事）。"""
    if not phrases_list:
        return ""
    if isinstance(phrases_list, str):
        return phrases_list
    return phrases_list[sum(ord(c) for c in text) % len(phrases_list)]


def greeting_for_now(config):
    """今の時間帯に合った挨拶を返す。"""
    g = config.get("phrases", {}).get("greetings", {})
    hour = datetime.datetime.now().hour
    if 5 <= hour < 11:
        key = "morning"
    elif 11 <= hour < 17:
        key = "afternoon"
    else:
        key = "evening"
    return g.get(key) or g.get("afternoon") or "こんにちは。"


def reply_to(config, text):
    """入力された言葉への返事を返す。判定の順番が守る線を決める。"""
    phrases = config.get("phrases", {})
    t = text.strip().lower()
    if not t:
        return phrases.get("fallback", "すみません、よく分かりませんでした。")
    # 1. 深い困り事の言葉には、まず相談先を案内する。
    for w in CRISIS_WORDS:
        if w in t:
            return phrases.get("crisis", "")
    # 2. 別れ・お礼・挨拶の定型。
    for w in FAREWELL_WORDS:
        if w in t:
            return phrases.get("farewell", "またお話ししましょう。")
    for w in THANKS_WORDS:
        if w in t:
            return phrases.get("thanks", "どういたしまして。")
    for w in GREETING_WORDS:
        if w in t:
            return greeting_for_now(config)
    # 3. 疲れや寂しさの言葉には、決まった励ましを返す。
    for w in ENCOURAGE_WORDS:
        if w in t:
            return pick(phrases.get("encouragement", []), t)
    # 4. 用意した話題。
    for rule in config.get("topics", []):
        for kw in rule.get("keywords", []):
            if kw.lower() in t:
                return rule.get("answer", "")
    # 5. 話を聞いてほしい時と、長めの話には、相づちで聞く。
    if any(w in t for w in LISTEN_WORDS) or len(t) >= 12:
        return pick(phrases.get("listening", []), t)
    # 6. どれにも当たらなければ、正直に分からないと答える。
    return phrases.get("fallback", "すみません、よく分かりませんでした。")


def cmd_greet(config, _args):
    print(greeting_for_now(config))
    return 0


def cmd_ask(config, args):
    if not args.words:
        print("言葉を指定してください。例: python3 friend.py ask こんにちは")
        return 1
    print(reply_to(config, " ".join(args.words)))
    return 0


def cmd_topics(config, _args):
    ch = config.get("character", {})
    print("%sと話せる話題です：" % ch.get("name", "フレンボット"))
    for rule in config.get("topics", []):
        print("- %s" % rule.get("topic", ""))
    return 0


def cmd_profile(config, _args):
    ch = config.get("character", {})
    print("名前：%s" % ch.get("name", ""))
    print("役割：%s" % ch.get("role", ""))
    print("性格：%s" % ch.get("personality", ""))
    print("口調：%s" % ch.get("tone", ""))
    return 0


def cmd_check(config, args):
    problems = []
    for key in ("character", "phrases", "topics"):
        if key not in config:
            problems.append("必須の節がありません: %s" % key)
    ch = config.get("character", {})
    for key in ("name", "role", "personality", "tone"):
        if not ch.get(key):
            problems.append("キャラクター設定が空です: character.%s" % key)
    phrases = config.get("phrases", {})
    g = phrases.get("greetings", {})
    for key in ("morning", "afternoon", "evening"):
        if not g.get(key):
            problems.append("挨拶が空です: phrases.greetings.%s" % key)
    for key in ("farewell", "thanks", "fallback"):
        if not phrases.get(key):
            problems.append("定型文が空です: phrases.%s" % key)
    if not phrases.get("listening"):
        problems.append("相づちが空です: phrases.listening")
    if not phrases.get("encouragement"):
        problems.append("励ましが空です: phrases.encouragement")
    crisis = phrases.get("crisis", "")
    if not crisis:
        problems.append("相談先の案内が空です: phrases.crisis（守る線のため必須）")
    elif "いのちの電話" not in crisis and "よりそいホットライン" not in crisis \
            and "#いのちSOS" not in crisis:
        problems.append("相談先の案内に、実在の相談窓口の名前が見当たりません: phrases.crisis")
    for i, rule in enumerate(config.get("topics", [])):
        if not rule.get("topic") or not rule.get("keywords") or not rule.get("answer"):
            problems.append("話題の %d 件目に不足があります（topic/keywords/answer）" % (i + 1))
    hits = find_personal_data(config)
    for h in hits:
        problems.append("個人データらしい文字列があります: %s" % h)
    if problems:
        print("点検の結果、直す所があります：")
        for p in problems:
            print("- %s" % p)
        return 1
    print("点検OK：設定に不足はありません。話題は %d 件です。" % len(config.get("topics", [])))
    return 0


def cmd_chat(config, _args):
    ch = config.get("character", {})
    name = ch.get("name", "フレンボット")
    print(greeting_for_now(config))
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
    parser = argparse.ArgumentParser(description="フレンボット（個人の話し相手）")
    parser.add_argument("--config", default=DEFAULT_CONFIG, help="設定ファイルの場所")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("greet", help="時間帯に合った挨拶を表示する")
    p_ask = sub.add_parser("ask", help="1回だけ言葉を渡して返事をもらう")
    p_ask.add_argument("words", nargs="*")
    sub.add_parser("topics", help="話せる話題の一覧")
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
        "topics": cmd_topics,
        "profile": cmd_profile,
        "chat": cmd_chat,
        "check": cmd_check,
    }
    return handlers[args.command](config, args)


if __name__ == "__main__":
    sys.exit(main())
