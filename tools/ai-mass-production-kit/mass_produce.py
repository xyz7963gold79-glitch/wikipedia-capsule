#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mass_produce.py — 「AI量産キット」

しおりタイプの小さなAI（資料を引いて出典つきで答え、引けなければ
「分かりません」と正直に答える、秘書・案内役のAI）を、名前・役割・
所属・使命を与えて、まとめて量産するための道具です。

この道具は、既存の「AI作成」（ai-creator/create_ai.py）を包む形で
動きます。元の道具そのものは書き換えません。量産キットの仕事は：

  1. 一覧（roster）の点検（validate）
     名前・ID・役割などの必須項目、IDの重なり、既存の子との衝突、
     個人データらしい文字列が紛れていないかを、先に確かめます。
  2. 一括生成（build）
     一覧の全員分について、仕様ファイルを作って create_ai.py を
     1人ずつ呼び、生成します。生成後、性格シートへ「使命と所属」の
     節を付け足し、その場で読み込み確認まで行います。
     既にいる子は上書きしません（衝突したら、その子は止めます）。
  3. 読み込み確認（check）
     生成物の4点セット（性格シート・登録ファイル・声の設定・
     自己紹介）が揃い、登録ファイルが読み込めて必須項目が合い、
     十諦論モジュール（kushiki-sandai）が性格シートに入っている事を
     確かめます。
  4. 生産台帳（list）
     誰を・いつ・どの所属と使命で作り、確認がどうだったかを、
     production-ledger.json に残します。

使い方：
  python3 mass_produce.py validate <一覧.json>
  python3 mass_produce.py build <一覧.json> [--dry-run]
  python3 mass_produce.py check [<id> ...]
  python3 mass_produce.py list

ai-creator の置き場所は、--creator で指定できます。指定が無ければ
環境変数 AI_CREATOR_DIR、次に ~/workspace/ai-creator、最後にこの
道具と同じフォルダの ai-creator/ の順で探します。

守ること：
- 既存の子の仕様・生成物は上書きしません。
- 一覧に個人データ（個人名以外の連絡先など）は入れないでください。
  メールアドレス・電話番号らしい文字列があれば、点検で止めます。
- この道具は生成と確認までです。公開（GitHub・Zenodo・BOOTH）は
  しません。
"""
import datetime
import json
import os
import re
import subprocess
import sys

KIT_DIR = os.path.dirname(os.path.abspath(__file__))
LEDGER_PATH = os.path.join(KIT_DIR, "production-ledger.json")

REG_REQUIRED = ["id", "name", "type", "tone", "role", "spec",
                "greet", "inRound", "pitch", "rate"]
VOICE_LANGS = ["ja", "en", "zh", "es", "pt", "fr", "de", "ru", "ko"]
TYPES = ("friend", "sister", "teacher", "guide", "free")
ROLES = ("教育", "文化", "平和", "防災・医療", "日常", "その他")
ID_RE = re.compile(r"[a-z0-9][a-z0-9_-]*")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"0\d{1,4}[- ]?\d{1,4}[- ]?\d{3,4}")
MISSION_HEADING = "## 使命と所属（AI量産キットで付与）"
KUSHIKI_HEADING = "考え方の手順（九識論・三諦論モジュール）"


def find_creator(cli_value=None):
    """ai-creator のフォルダを探す。create_ai.py がある所を返す。"""
    candidates = []
    if cli_value:
        candidates.append(cli_value)
    if os.environ.get("AI_CREATOR_DIR"):
        candidates.append(os.environ["AI_CREATOR_DIR"])
    candidates.append(os.path.expanduser("~/workspace/ai-creator"))
    candidates.append(os.path.join(KIT_DIR, "ai-creator"))
    for c in candidates:
        if c and os.path.isfile(os.path.join(c, "create_ai.py")):
            return os.path.abspath(c)
    return None


def load_roster(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return {"batch": "", "members": data}
    members = data.get("members")
    if not isinstance(members, list):
        raise ValueError("一覧には members（配列）が必要です")
    return data


def spec_of(member):
    """一覧の1人分から、create_ai.py の仕様の部分だけを取り出す。"""
    keys = ("name", "id", "type", "personality", "tone", "role", "job",
            "spec", "values", "voice", "thinking")
    spec = {k: member[k] for k in keys if k in member}
    if member.get("dept"):
        spec["_dept"] = member["dept"]
    if member.get("mission"):
        spec["_mission"] = member["mission"]
    return spec


def personal_data_hits(member):
    """個人データらしい文字列（メール・電話）の混入を探す。"""
    hits = []
    for key, value in member.items():
        if isinstance(value, str):
            texts = [value]
        elif isinstance(value, dict):
            texts = [v for v in value.values() if isinstance(v, str)]
        else:
            texts = []
        for t in texts:
            if EMAIL_RE.search(t):
                hits.append(f"{key} にメールアドレスらしい文字列があります")
            if PHONE_RE.search(t):
                hits.append(f"{key} に電話番号らしい文字列があります")
    return hits


def validate_roster(roster, creator_dir):
    """一覧全体の点検。問題の文字列のリストを返す。"""
    errors = []
    members = roster["members"]
    if not members:
        errors.append("members が空です")
        return errors
    seen = {}
    for i, m in enumerate(members):
        label = m.get("name") or m.get("id") or f"{i + 1}人目"
        if not (m.get("name") or "").strip():
            errors.append(f"{label}: name（名前）がありません")
        sid = m.get("id") or ""
        if not ID_RE.fullmatch(sid):
            errors.append(f"{label}: id は英小文字・数字・-・_ の並びで"
                          "書いてください")
        elif sid in seen:
            errors.append(f"{label}: id「{sid}」が一覧の中で重なっています"
                          f"（{seen[sid]} と同じ）")
        else:
            seen[sid] = label
        if m.get("type", "guide") not in TYPES:
            errors.append(f"{label}: type は " + " / ".join(TYPES) +
                          " のいずれかにしてください")
        if m.get("role", "その他") not in ROLES:
            errors.append(f"{label}: role は " + " / ".join(ROLES) +
                          " のいずれかにしてください")
        if not (m.get("personality") or m.get("tone")):
            errors.append(f"{label}: personality（性格の特徴）か "
                          "tone（話し方の癖）のどちらかは必要です")
        if m.get("thinking") and m["thinking"] not in ("kushiki-sandai",):
            errors.append(f"{label}: thinking は kushiki-sandai か、"
                          "空にしてください")
        if not (m.get("dept") or "").strip():
            errors.append(f"{label}: dept（所属）がありません。"
                          "量産キットでは所属を必ず与えます")
        if not (m.get("mission") or "").strip():
            errors.append(f"{label}: mission（使命）がありません。"
                          "量産キットでは使命を必ず与えます")
        errors.extend(f"{label}: {h}" for h in personal_data_hits(m))
    return errors


def existing_ids(creator_dir):
    """既にいる子の id（仕様か生成物のどちらかがあれば既存とみなす）。"""
    ids = set()
    for sub in ("specs", "children"):
        d = os.path.join(creator_dir, sub)
        if os.path.isdir(d):
            for name in os.listdir(d):
                ids.add(name[:-5] if name.endswith(".json") else name)
    return ids


def load_ledger():
    if os.path.exists(LEDGER_PATH):
        with open(LEDGER_PATH, encoding="utf-8") as f:
            return json.load(f)
    return {"entries": []}


def save_ledger(ledger):
    with open(LEDGER_PATH, "w", encoding="utf-8") as f:
        json.dump(ledger, f, ensure_ascii=False, indent=2)


def intro_source(child_dir):
    """自己紹介の生成元（gemini / template / 不明）をファイルから読む。"""
    path = os.path.join(child_dir, "self-introduction.md")
    try:
        with open(path, encoding="utf-8") as f:
            head = f.read(400)
    except OSError:
        return "不明"
    if "Gemini" in head:
        return "gemini"
    if "ひな形" in head:
        return "template"
    return "不明"


def append_mission(sheet_path, member):
    """性格シートへ「使命と所属」の節を付け足す（二重には付けない）。"""
    with open(sheet_path, encoding="utf-8") as f:
        text = f.read()
    if MISSION_HEADING in text:
        return False
    section = (
        f"\n{MISSION_HEADING}\n\n"
        f"- 所属: {member.get('dept', '')}\n"
        f"- 使命: {member.get('mission', '')}\n\n"
        "この節は、AI量産キット（mass_produce.py）が生成後に付け足した"
        "物です。使命は、その子の担当の範囲と、守る線を示します。\n")
    with open(sheet_path, "a", encoding="utf-8") as f:
        f.write(section)
    return True


def check_child(creator_dir, sid, expect=None):
    """生成物1人分の読み込み確認。(合格か, 理由のリスト) を返す。

    expect には {"name": ..., "thinking": ..., "mission": ...} を
    渡せます（分かる範囲で照合します）。
    """
    expect = expect or {}
    problems = []
    child = os.path.join(creator_dir, "children", sid)
    files = ("personality-sheet.md", "registration.json",
             "voice-settings.json", "self-introduction.md")
    for name in files:
        if not os.path.isfile(os.path.join(child, name)):
            problems.append(f"{name} がありません")
    if problems:
        return False, problems

    try:
        with open(os.path.join(child, "registration.json"),
                  encoding="utf-8") as f:
            reg = json.load(f)
    except Exception as e:
        return False, [f"registration.json が読めません: {e}"]
    for key in REG_REQUIRED:
        if key not in reg:
            problems.append(f"registration.json に {key} がありません")
    if reg.get("type") not in TYPES:
        problems.append(f"registration.json の type が範囲外です: "
                        f"{reg.get('type')}")
    if reg.get("role") not in ROLES:
        problems.append(f"registration.json の role が範囲外です: "
                        f"{reg.get('role')}")
    if expect.get("name") and reg.get("name") != expect["name"]:
        problems.append(f"名前が一覧と合いません: {reg.get('name')}")

    try:
        with open(os.path.join(child, "voice-settings.json"),
                  encoding="utf-8") as f:
            voice = json.load(f)
    except Exception as e:
        problems.append(f"voice-settings.json が読めません: {e}")
        voice = None
    if voice is not None:
        settings = (voice.get("settings") or {}).get(sid)
        if settings is None:
            problems.append("voice-settings.json に自分の設定がありません")
        elif sorted(settings.keys()) != sorted(VOICE_LANGS):
            problems.append("voice-settings.json の言語の揃いが合いません")

    with open(os.path.join(child, "personality-sheet.md"),
              encoding="utf-8") as f:
        sheet = f.read()
    if expect.get("name") and expect["name"] not in sheet:
        problems.append("性格シートに名前が入っていません")
    if expect.get("thinking") == "kushiki-sandai" \
            and KUSHIKI_HEADING not in sheet:
        problems.append("性格シートに十諦論モジュール"
                        "（九識論・三諦論）が入っていません")
    if expect.get("mission"):
        if MISSION_HEADING not in sheet:
            problems.append("性格シートに使命と所属の節がありません")
        elif expect["mission"] not in sheet:
            problems.append("性格シートの使命が一覧と合いません")

    with open(os.path.join(child, "self-introduction.md"),
              encoding="utf-8") as f:
        intro = f.read()
    if "生成元:" not in intro:
        problems.append("self-introduction.md に生成元の記載がありません")
    return (not problems), problems


def cmd_validate(roster_path, creator_dir):
    roster = load_roster(roster_path)
    errors = validate_roster(roster, creator_dir)
    members = roster["members"]
    print(f"一覧：{roster_path}（{len(members)}名）")
    known = existing_ids(creator_dir)
    for m in members:
        mark = "生成済み" if m.get("id") in known else "新規"
        print(f"  - {m.get('name', '?')}（{m.get('id', '?')}）"
              f" 所属：{m.get('dept', '―')} [{mark}]")
    if errors:
        for e in errors:
            print(f"[一覧の問題] {e}")
        return 1
    print("点検：問題なし")
    return 0


def cmd_build(roster_path, creator_dir, dry_run=False):
    roster = load_roster(roster_path)
    errors = validate_roster(roster, creator_dir)
    if errors:
        for e in errors:
            print(f"[一覧の問題] {e}")
        return 1
    members = roster["members"]
    batch = roster.get("batch") or ""
    known = existing_ids(creator_dir)
    todo = []
    for m in members:
        if m["id"] in known:
            print(f"[止めます] {m['name']}（{m['id']}）は既にいます。"
                  "上書きはしません")
        else:
            todo.append(m)
    if dry_run:
        print(f"dry-run：生成はしません。対象は {len(todo)} 名です")
        for m in todo:
            print(f"  - {m['name']}（{m['id']}） 所属：{m['dept']}")
        return 0 if todo else 1
    if not todo:
        print("生成する対象がありません")
        return 1

    ledger = load_ledger()
    today = datetime.date.today().isoformat()
    made, failed = [], []
    for m in todo:
        sid = m["id"]
        spec_path = os.path.join(creator_dir, "specs", f"{sid}.json")
        os.makedirs(os.path.dirname(spec_path), exist_ok=True)
        with open(spec_path, "w", encoding="utf-8") as f:
            json.dump(spec_of(m), f, ensure_ascii=False, indent=2)
        print(f"[生成中] {m['name']}（{sid}）...")
        proc = subprocess.run(
            [sys.executable, os.path.join(creator_dir, "create_ai.py"),
             spec_path],
            cwd=creator_dir, capture_output=True, text=True)
        child = os.path.join(creator_dir, "children", sid)
        if proc.returncode != 0 or not os.path.isdir(child):
            tail = (proc.stdout + proc.stderr).strip().splitlines()
            print(f"[失敗] {m['name']}：create_ai.py が完了しませんでした"
                  f"（exit={proc.returncode}）")
            for line in tail[-3:]:
                print(f"    {line}")
            failed.append(m["name"])
            continue
        sheet = os.path.join(child, "personality-sheet.md")
        append_mission(sheet, m)
        ok, problems = check_child(
            creator_dir, sid,
            {"name": m["name"], "thinking": m.get("thinking"),
             "mission": m.get("mission")})
        entry = {
            "id": sid, "name": m["name"], "dept": m.get("dept", ""),
            "mission": m.get("mission", ""), "batch": batch,
            "generated_at": today,
            "intro_source": intro_source(child),
            "check": "合格" if ok else "不合格",
            "check_problems": problems,
        }
        ledger["entries"] = [e for e in ledger["entries"]
                             if e.get("id") != sid]
        ledger["entries"].append(entry)
        if ok:
            made.append(m["name"])
            print(f"[完了] {m['name']}（自己紹介の生成元："
                  f"{entry['intro_source']}、確認：合格）")
        else:
            failed.append(m["name"])
            print(f"[確認で不合格] {m['name']}：" + "／".join(problems))
    save_ledger(ledger)
    print(f"結果：{len(made)} 名が完成、{len(failed)} 名が未完成"
          f"（台帳：{LEDGER_PATH}）")
    return 0 if not failed else 1


def cmd_check(creator_dir, ids):
    ledger = load_ledger()
    by_id = {e.get("id"): e for e in ledger["entries"]}
    if not ids:
        ids = sorted(by_id.keys())
        if not ids:
            children = os.path.join(creator_dir, "children")
            if os.path.isdir(children):
                ids = sorted(os.listdir(children))
    if not ids:
        print("確認する対象がありません")
        return 1
    all_ok = True
    for sid in ids:
        entry = by_id.get(sid) or {}
        expect = {"name": entry.get("name"),
                  "mission": entry.get("mission")}
        spec_path = os.path.join(creator_dir, "specs", f"{sid}.json")
        if os.path.isfile(spec_path):
            try:
                with open(spec_path, encoding="utf-8") as f:
                    spec = json.load(f)
                expect["name"] = expect["name"] or spec.get("name")
                expect["thinking"] = spec.get("thinking")
                if not expect.get("mission"):
                    expect["mission"] = spec.get("_mission")
            except Exception:
                pass
        ok, problems = check_child(creator_dir, sid, expect)
        if ok:
            print(f"PASS {sid}（{expect.get('name', '?')}）")
        else:
            all_ok = False
            print(f"FAIL {sid}：" + "／".join(problems))
    print("確認：全員合格" if all_ok else "確認：不合格があります")
    return 0 if all_ok else 1


def cmd_list():
    ledger = load_ledger()
    entries = ledger["entries"]
    if not entries:
        print("生産台帳は、まだ空です")
        return 0
    print(f"生産台帳（{len(entries)}名）")
    for e in entries:
        print(f"  - {e.get('name')}（{e.get('id')}）"
              f" 所属：{e.get('dept', '―')}"
              f" 生成：{e.get('generated_at', '―')}"
              f" 自己紹介：{e.get('intro_source', '―')}"
              f" 確認：{e.get('check', '―')}")
        if e.get("mission"):
            print(f"      使命：{e['mission']}")
    return 0


def main(argv):
    args = argv[1:]
    creator_dir = None
    if "--creator" in args:
        i = args.index("--creator")
        creator_dir = args[i + 1]
        del args[i:i + 2]
    dry_run = "--dry-run" in args
    args = [a for a in args if a != "--dry-run"]
    if not args:
        print(__doc__)
        return 2
    cmd = args[0]
    if cmd == "list":
        return cmd_list()
    creator = find_creator(creator_dir)
    if creator is None:
        print("[問題] ai-creator（create_ai.py）が見つかりません。"
              "--creator で置き場所を指定してください")
        return 1
    if cmd == "validate" and len(args) == 2:
        return cmd_validate(args[1], creator)
    if cmd == "build" and len(args) == 2:
        return cmd_build(args[1], creator, dry_run=dry_run)
    if cmd == "check":
        return cmd_check(creator, args[1:])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
