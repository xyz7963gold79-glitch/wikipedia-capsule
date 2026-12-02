#!/usr/bin/env python3
"""アプリ作成スタートアップ（app-start-tool）の道具。

新しいアプリを作り始める時に、本人のアプリ作成方法（ブルーウィング8で
実証された方法）に沿った「最初の揃え」を用意する、起動キットです。

用意する揃えは、この5つです。
  1. 企画書.md ………… 目的・誰のためか・4段階の計画を書いたひな形
  2. 注文書/ …………… 部品ごとの注文書のひな形
  3. 点検チェックリスト.md … 方法の点検ルール（統合前・公開後・権利・安全）
  4. 記録/ ……………… 日誌と公開記録の置き場
  5. app.json ………… アプリ台帳（名前・目的・対象・段階・公開先・状態）

方法の4段階：
  第1段階＝画面／第2段階＝本物の機能／第3段階＝連携／第4段階＝磨き込みと言語

正直な線引き：
- これは、アプリのプログラムそのものを自動で書く道具ではありません。
  作り始めるための揃え（文書と手順と台帳）を用意する係です。
- 公開や送信は自動ではしません。人の指示と承認で行う前提です。
- 方法はブルーウィング8で実証された本人のやり方をひな形にした物で、
  どんなアプリにも合う保証はありません。
- 個人データは扱いません。名前や目的に、メールアドレスや電話番号らしい
  文字列が入っていたら、登録を止めます。

台帳は、この道具と同じフォルダに置きます。
  apps.json …… この道具で作ったアプリの一覧台帳
各アプリのフォルダの中にも、app.json（そのアプリの台帳）が入ります。
"""

import argparse
import json
import os
import re
import sys
from datetime import date

# アンドロイド対応：標準出力の文字コードが UTF-8 でない環境でも、
# 日本語の表示で落ちないようにする（UTF-8 の環境では何もしない）。
for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
APPS_FILE = os.path.join(HERE, "apps.json")
VERSION = "0.1.0"

PHASES = {
    1: {
        "name": "画面",
        "goal": "画面の顔ぶれを揃える。実際に動く仕組みは、まだ作らない。",
        "checks": [
            "画面の顔ぶれ（どんな画面が要るか）が揃っているか",
            "住所（URL）は短くなっているか",
            "ページは軽いか（重い部品を入れていないか）",
            "企画書の「目的」と「誰のためか」が、画面に表れているか",
        ],
    },
    2: {
        "name": "本物の機能",
        "goal": "実際に動く仕組み（保存・処理・サーバー等）を付ける。",
        "checks": [
            "部品ごとに注文書を書き、作る物・守る条件・出来上がりの形をはっきりさせたか",
            "部品を、統合する前に1つずつ点検したか（コードは実際に動かして確かめる。外部の読み込みは切り、制限時間を付ける）",
            "貼り付けで落ちた記号（${...}、バッククォート、固有名詞、=== が = になる等）を復元してから取り込んだか",
            "利用者の個人データは最小限か。パスワードをそのまま保存していないか",
        ],
    },
    3: {
        "name": "連携",
        "goal": "他のサービスとの連携を付ける。",
        "checks": [
            "連携先の権利のルールを確認したか（他人のコンテンツを勝手に載せない）",
            "YouTubeは公式の埋め込みだけか。動画・音楽は oEmbed で存在と埋め込みの可否と著者を確かめたか",
            "著者が「- Topic」で終わる音源動画を入れていないか（テレビのブラウザで再生出来ない）",
            "記事は、見出しと自分の言葉の短い紹介と、公式へのリンクの形か（全文や写真の転載をしない）",
            "鍵やトークンは、安全な入力の仕組みでのみ扱ったか（画面の写真に写さない）",
        ],
    },
    4: {
        "name": "磨き込みと言語",
        "goal": "仕上げと、多言語化。公開して、実物で確かめる。",
        "checks": [
            "公開の後、公開ページを取り直して、バイト数と目印の文字列が新しい物と一致するか照合したか（反映には数分かかるので、少し待ってから確かめる）",
            "実機で確かめたか（スマホ、タブレット。テレビは、タブレットで開いて映す形が確実）",
            "言葉を増やしたか（対応する言語を広げたか）",
            "小さい直しは、まとめてから公開したか（承認の手間を増やさない）",
            "公開の記録を、記録/公開記録.md に残したか",
            "合言葉で最後の点検：「世界中の子供達が使えるか」",
        ],
    },
}

STATUSES = ["企画中", "製作中", "公開済み", "保留", "終了"]

# 個人データの番人：メールアドレス・電話番号らしい文字列を止める。
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(\d{2,4}[- ]\d{2,4}[- ]\d{3,4}|0\d{9,10})")


def today():
    return date.today().isoformat()


def guard_personal(texts):
    """個人データらしい文字列が混ざっていたら、(項目名, 種類) を返す。"""
    for label, text in texts:
        if not text:
            continue
        if EMAIL_RE.search(text):
            return (label, "メールアドレス")
        if PHONE_RE.search(text):
            return (label, "電話番号")
    return None


def load_apps():
    if not os.path.exists(APPS_FILE):
        return []
    with open(APPS_FILE, encoding="utf-8") as f:
        data = json.load(f)
    return data.get("apps", [])


def save_apps(apps):
    data = {"name": "アプリの台帳（アプリ作成スタートアップ）",
            "version": VERSION, "updated": today(), "apps": apps}
    with open(APPS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def find_app(apps, name):
    for a in apps:
        if a["name"] == name:
            return a
    return None


def resolve_path(path):
    """台帳に記録した置き場所を、実物のフォルダへ解決する。"""
    if os.path.isabs(path):
        return path
    if os.path.isdir(path):
        return path
    return os.path.join(HERE, path)


# ---------- 生成する文書のひな形 ----------

def plan_text(app):
    phases = ""
    for n in (1, 2, 3, 4):
        p = PHASES[n]
        phases += f"\n### 第{n}段階：{p['name']}\n\n- ねらい：{p['goal']}\n- この段階で作る物：\n- 点検の要点は「点検チェックリスト.md」の第{n}段階の節を見る。\n"
    return f"""# 企画書 ― {app['name']}

## 目的

{app['purpose']}

## 誰のためか

{app['audience']}

## 体制（本人のアプリ作成方法）

- 企画・監修：本人
- 監督・検証・公開：軍師（Muse）
- 部品の製作：下請けAI（注文書を渡して作ってもらう）

作る人は一人でも、体制は分担する。いきなり全部を揃えず、段階に分ける。

## 段階の計画
{phases}
## 基準

最後の基準は、いつも同じです。**「世界中の子供達が使えるか」**

- 住所は短く
- ページは軽く
- 言葉は増やし
- 特定のサービスに頼らない部分を太くする

## 現在の段階

第{app['phase']}段階（{PHASES[app['phase']]['name']}）

## 記録の付け方

- その日の出来事は「記録/日誌.md」へ
- 公開のたびに「記録/公開記録.md」へ（いつの公開が今の物か分かるように）
- 部品の候補の検証結果は、注文書の「点検の結果」の欄へ（採用・不採用と理由）
"""


def order_sheet_text(app):
    return f"""# 注文書（ひな形） ― {app['name']}

部品ごとに、この注文書を1枚書きます。コピーして、ファイル名を部品の名前に変えて使ってください。
注文書には「何を作るか」「守る条件」「出来上がりの形」をはっきり書くのが決めです。

## 部品の名前

（ここに部品の名前を書く）

## 何を作るか

（作る物を書く）

## 守る条件（制約）

- （条件を書く。例：端末の中でだけ動く事、外部へ通信しない事）
- 個人データは最小限にし、パスワードはそのまま保存しない

## 出来上がりの形（成果物の形）

（ファイルの形、画面の形、渡し方を書く）

## 渡し方・受け取り方

- 注文書を下請けAIへ渡し、成果物を持ち帰る
- 貼り付けで記号が落ちる事がある（${{...}}、バッククォート、固有名詞など）。監督が復元してから取り込む

## 点検の結果（監督が書く）

- 判定：（採用／不採用）
- 理由：
- 点検の方法：（実際に動かして確かめたか等）
"""


def checklist_text(app):
    phase_sections = ""
    for n in (1, 2, 3, 4):
        p = PHASES[n]
        items = "\n".join(f"- [ ] {c}" for c in p["checks"])
        phase_sections += f"\n## 第{n}段階（{p['name']}）の点検\n\n{items}\n"
    return f"""# 点検チェックリスト ― {app['name']}

本人のアプリ作成方法（ブルーウィング8で実証）の点検ルールです。
部品は、統合する前に点検する。公開した後は、実ページを取り直して照合する。
{phase_sections}
## いつの段階でも守る点検

### 統合の前

- [ ] 部品を1つずつ点検してから、本体へ統合したか
- [ ] コードは実際に動かして確かめたか（外部の読み込みは切り、制限時間を付ける）
- [ ] 貼り付けで落ちた記号を復元したか

### 公開の後

- [ ] 公開ページを取り直し、バイト数と目印の文字列が新しい物と一致するか照合したか
- [ ] 反映には数分かかる。少し待ってから確かめたか
- [ ] 本人が実機で確かめたか（スマホ、タブレット、テレビ）

### 権利のルール

- [ ] 他人のコンテンツを勝手に載せていないか
- [ ] 記事の全文や写真を転載していないか（見出し＋自分の言葉の短い紹介＋公式へのリンク）
- [ ] 自由に使える物（パブリックドメインの朗読・古典映画、コモンズの音楽）を太くしているか

### 安全のルール

- [ ] 鍵やトークンは、安全な入力の仕組みでのみ扱ったか（画面の写真に写さない）
- [ ] 承認は、出来るだけまとめて行ったか（カードを連発させない）
- [ ] 利用者の個人データは最小限か。パスワードはそのまま保存していないか

### 合言葉

- [ ] **「世界中の子供達が使えるか」** ― 住所は短く、ページは軽く、言葉は増やし、特定のサービスに頼らない部分を太くする
"""


def journal_text(app):
    return f"""# 日誌 ― {app['name']}

その日の出来事を、ここへ残します。

## {today()}

- プロジェクトの揃えを用意した（アプリ作成スタートアップ）。
"""


def publish_log_text(app):
    return f"""# 公開記録 ― {app['name']}

公開のたびに、1行ずつ残します。いつの公開が今の物か分かるようにするための記録です。

| 日付 | 公開先 | バイト数 | 目印の文字列 | 照合の結果 |
|---|---|---|---|---|
| （例） |  |  |  |  |
"""


# ---------- 命令 ----------

def cmd_new(args):
    bad = guard_personal([("名前", args.name), ("目的", args.purpose),
                          ("対象", args.audience)])
    if bad:
        print(f"登録を止めました：{bad[0]}に{bad[1]}らしい文字列が入っています。"
              "この道具は個人データを扱いません。")
        return 1
    if "/" in args.name or "\\" in args.name:
        print("登録を止めました：アプリの名前に「/」は使えません（フォルダの名前になるため）。")
        return 1
    apps = load_apps()
    if find_app(apps, args.name):
        print(f"登録を止めました：「{args.name}」は台帳に既にあります。")
        return 1
    base = args.base if args.base else os.getcwd()
    folder = os.path.join(base, args.name)
    if os.path.exists(folder):
        print(f"作成を止めました：フォルダが既にあります（{folder}）。"
              "上書きはしません。別の名前か、別の置き場所を指定してください。")
        return 1

    app = {"name": args.name, "purpose": args.purpose, "audience": args.audience,
           "phase": 1, "status": "企画中", "url": "",
           "path": os.path.relpath(folder, HERE) if not os.path.isabs(args.base or "") else folder,
           "created": today(), "updated": today()}
    # 台帳の path は、道具のフォルダから見た相対、または絶対で記録する。
    try:
        app["path"] = os.path.relpath(folder, HERE)
    except ValueError:
        app["path"] = folder

    os.makedirs(os.path.join(folder, "注文書"))
    os.makedirs(os.path.join(folder, "記録"))
    files = {
        "企画書.md": plan_text(app),
        os.path.join("注文書", "注文書・ひな形.md"): order_sheet_text(app),
        "点検チェックリスト.md": checklist_text(app),
        os.path.join("記録", "日誌.md"): journal_text(app),
        os.path.join("記録", "公開記録.md"): publish_log_text(app),
    }
    for rel, text in files.items():
        with open(os.path.join(folder, rel), "w", encoding="utf-8") as f:
            f.write(text)
    with open(os.path.join(folder, "app.json"), "w", encoding="utf-8") as f:
        json.dump(app, f, ensure_ascii=False, indent=2)
        f.write("\n")

    apps.append(app)
    save_apps(apps)
    print(f"アプリ「{args.name}」の揃えを用意しました：{folder}")
    print("  企画書.md／注文書/注文書・ひな形.md／点検チェックリスト.md／記録/（日誌・公開記録）／app.json")
    print(f"  現在の段階：第1段階（{PHASES[1]['name']}）")
    print("  次の段取り：企画書の段階計画を埋めてから、部品ごとの注文書を書きます。")
    return 0


def cmd_list(args):
    apps = load_apps()
    if not apps:
        print("台帳にアプリはまだありません。")
        return 0
    print(f"アプリの一覧（{len(apps)}件）")
    for a in apps:
        url = a.get("url") or "（未公開）"
        print(f"- {a['name']}：第{a['phase']}段階（{PHASES[a['phase']]['name']}）"
              f"／状態 {a['status']}／公開先 {url}")
        print(f"    目的：{a['purpose']}／誰のためか：{a['audience']}／置き場所：{a['path']}")
    return 0


def cmd_phase(args):
    apps = load_apps()
    app = find_app(apps, args.name)
    if not app:
        print(f"「{args.name}」は台帳に見当たりません。")
        return 1
    cur = app["phase"]
    target = args.to if args.to else cur + 1
    if target == cur:
        print(f"「{args.name}」は既に第{cur}段階（{PHASES[cur]['name']}）です。")
        return 0
    if target != cur + 1:
        print(f"段階は1つずつ進めます。今は第{cur}段階なので、次は第{cur + 1}段階です。"
              f"（指定された第{target}段階へは飛べません）")
        return 1
    if target > 4:
        print(f"「{args.name}」は既に最終の第4段階（{PHASES[4]['name']}）です。")
        return 0
    app["phase"] = target
    app["updated"] = today()
    if app["status"] == "企画中":
        app["status"] = "製作中"
    save_apps(apps)
    # アプリ側の台帳（app.json）も揃える。
    folder = resolve_path(app["path"])
    app_json = os.path.join(folder, "app.json")
    if os.path.exists(app_json):
        with open(app_json, encoding="utf-8") as f:
            own = json.load(f)
        own["phase"] = target
        own["status"] = app["status"]
        own["updated"] = today()
        with open(app_json, "w", encoding="utf-8") as f:
            json.dump(own, f, ensure_ascii=False, indent=2)
            f.write("\n")
    p = PHASES[target]
    print(f"「{args.name}」を第{target}段階（{p['name']}）へ進めました。")
    print(f"  ねらい：{p['goal']}")
    print("  この段階の点検項目：")
    for c in p["checks"]:
        print(f"  - {c}")
    return 0


def cmd_check(args):
    apps = load_apps()
    app = find_app(apps, args.name)
    if not app:
        print(f"「{args.name}」は台帳に見当たりません。")
        return 1
    folder = resolve_path(app["path"])
    print(f"アプリ「{args.name}」の点検（置き場所：{folder}）")
    problems = 0
    if not os.path.isdir(folder):
        print("  × プロジェクトのフォルダが見当たりません。")
        return 1
    targets = [
        ("企画書.md", "企画書"),
        ("点検チェックリスト.md", "点検チェックリスト"),
        (os.path.join("注文書", "注文書・ひな形.md"), "注文書のひな形"),
        (os.path.join("記録", "日誌.md"), "記録の日誌"),
        (os.path.join("記録", "公開記録.md"), "記録の公開記録"),
        ("app.json", "アプリ台帳（app.json）"),
    ]
    for rel, label in targets:
        if os.path.exists(os.path.join(folder, rel)):
            print(f"  ○ {label}：あります")
        else:
            print(f"  × {label}：見当たりません")
            problems += 1
    # 段階の食い違いの点検。
    app_json = os.path.join(folder, "app.json")
    if os.path.exists(app_json):
        with open(app_json, encoding="utf-8") as f:
            own = json.load(f)
        if own.get("phase") != app["phase"]:
            print(f"  × 段階の食い違い：台帳は第{app['phase']}段階、"
                  f"アプリ側の app.json は第{own.get('phase')}段階です")
            problems += 1
        else:
            print(f"  ○ 段階：台帳と app.json が一致（第{app['phase']}段階・{PHASES[app['phase']]['name']}）")
        # 企画書の中身の点検（4段階が書いてあるか）。
        plan = os.path.join(folder, "企画書.md")
        if os.path.exists(plan):
            with open(plan, encoding="utf-8") as f:
                body = f.read()
            missing = [n for n in (1, 2, 3, 4) if f"第{n}段階" not in body]
            if missing:
                print(f"  × 企画書に段階の記述が見当たりません：第{missing}段階")
                problems += 1
            else:
                print("  ○ 企画書：4段階の計画が書いてあります")
    if problems:
        print(f"点検の結果：{problems}件の不足・食い違いがあります。")
        return 1
    print("点検の結果：揃えは方法どおりです。不足はありません。")
    return 0


def main():
    parser = argparse.ArgumentParser(
        description="アプリ作成スタートアップ：新しいアプリの「最初の揃え」を、方法に沿って用意する道具")
    sub = parser.add_subparsers(dest="command")

    p_new = sub.add_parser("new", help="アプリのプロジェクトの揃えを作る")
    p_new.add_argument("--name", required=True, help="アプリの名前")
    p_new.add_argument("--purpose", required=True, help="目的")
    p_new.add_argument("--audience", required=True, help="誰のためか（対象）")
    p_new.add_argument("--base", default="", help="プロジェクトの置き場所（省略時は今のフォルダ）")

    sub.add_parser("list", help="この道具で作ったアプリの一覧")

    p_phase = sub.add_parser("phase", help="アプリの段階を1つ進め、その段階の点検項目を表示する")
    p_phase.add_argument("name", help="アプリの名前")
    p_phase.add_argument("--to", type=int, default=None, help="進める先の段階（省略時は次の段階）")

    p_check = sub.add_parser("check", help="アプリの揃えが方法どおりか点検する")
    p_check.add_argument("name", help="アプリの名前")

    args = parser.parse_args()
    if args.command == "new":
        return cmd_new(args)
    if args.command == "list":
        return cmd_list(args)
    if args.command == "phase":
        return cmd_phase(args)
    if args.command == "check":
        return cmd_check(args)
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
