#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""create_ai.py — 「AI作成」

仕様（JSON）を受け取り、AIの子の「性格シート」「登録ファイル」
「声の設定」を生成する道具です。AIモデルそのものを学習させる物では
ありません。性格シート・声の設定・役割を生成して、その子を登録
ファイルとして作ります（先例：Museの性格シートから作られた妹AI
「かなで」、フレンドAI試験のAI登録制）。

使い方：
  python3 create_ai.py <仕様ファイル.json>
  python3 create_ai.py <仕様ファイル.json> --out <出力フォルダ>

生成物（children/<id>/ の中）：
  personality-sheet.md  性格シート（かなでの性格シートの書き方に倣う）
  registration.json     フレンドAI試験の登録形式の、その子の登録データ
  voice-settings.json   ハルカの声設定部品の形式に合わせた声の設定値
  self-introduction.md  自己紹介文と挨拶のサンプル台詞
                        （AIファイル連携経由でGeminiが下請け生成し、
                         検証して収録したもの。失敗時はひな形に切替え、
                         その旨を明記する）

守ること：
- その子の性格は仕様どおりにする。仕様に無い経歴や能力は作らない。
- 個人情報は仕様に入れない（下請けのAIへ出るため）。
- この道具は生成まで。公開ページへの組み込み・公開はしない
  （登録先への組み込みは、Claudeが検証してから行う）。
"""
import json
import os
import re
import subprocess
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
CHILDREN_DIR = os.path.join(BASE, "children")
LINK_DIR = os.path.expanduser("~/workspace/ai-file-link")
LINK_JOBS = os.path.join(LINK_DIR, "jobs")
LINK_OUTBOX = os.path.join(LINK_DIR, "outbox")

# フレンドAI試験（friend-test.html）の定義と一致させる
TYPES = {
    "friend": "困っている人を助けるのが大好きな、頼れる友だちです。"
              "カプセルの知識を道具のように取り出して、一緒に問題を解きます。",
    "sister": "明るく元気で、面倒見のよい妹のような存在です。"
              "順番に、やさしく、ていねいに教えます。",
    "teacher": "落ち着いた先生です。筋道立てて説明し、最後に要点をまとめます。",
    "guide": "知識の案内役です。質問に合う記事を探して、分かりやすく紹介します。",
    "free": "",
}
TYPE_NAMES = {
    "friend": "やさしい友だち型",
    "sister": "あかるい妹型",
    "teacher": "先生型",
    "guide": "案内役型",
    "free": "自由型",
}
ROLES = ["教育", "文化", "平和", "防災・医療", "日常", "その他"]
TYPE_VOICE = {  # friend-test.html の TYPE_VOICE と同じ [pitch, rate]
    "friend": (1.1, 1.0),
    "sister": (1.5, 1.05),
    "teacher": (0.9, 0.95),
    "guide": (1.2, 1.0),
    "free": (1.0, 1.0),
}
# ハルカ声設定部品（haruka-voice.js）の言語一覧
VOICE_LANGS = ["ja", "en", "zh", "es", "pt", "fr", "de", "ru", "ko"]


def pitch_label(p):
    if p <= 0.95:
        return "低め"
    if p <= 1.2:
        return "ふつう"
    if p <= 1.5:
        return "高め"
    return "とても高め"


def rate_label(r):
    if r < 0.98:
        return "ゆっくり"
    if r <= 1.05:
        return "ふつう"
    return "はやい"


def validate_spec(spec):
    """仕様の点検。問題があれば文字列のリストで返す。"""
    errors = []
    if not (spec.get("name") or "").strip():
        errors.append("name（名前）がありません")
    sid = spec.get("id") or ""
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", sid):
        errors.append("id は英小文字・数字・-・_ の並びで書いてください"
                      "（フォルダ名と声設定のキーに使います）")
    if spec.get("type", "friend") not in TYPES:
        errors.append("type は friend / sister / teacher / guide / free の"
                      "いずれかにしてください")
    if spec.get("role", "その他") not in ROLES:
        errors.append("role は " + " / ".join(ROLES) +
                      " のいずれかにしてください")
    if not (spec.get("personality") or spec.get("tone")):
        errors.append("personality（性格の特徴）か tone（話し方の癖）の"
                      "どちらかは必要です")
    if spec.get("thinking") and spec["thinking"] not in ("kushiki-sandai",):
        errors.append("thinking は kushiki-sandai（九識論・三諦論モジュール）"
                      "か、空にしてください")
    voice = spec.get("voice") or {}
    for key, lo, hi in (("pitch", 0.0, 2.0), ("rate", 0.5, 2.0)):
        if key in voice:
            try:
                v = float(voice[key])
            except (TypeError, ValueError):
                errors.append(f"voice.{key} は数で書いてください")
                continue
            if not (lo <= v <= hi):
                errors.append(f"voice.{key} は {lo}〜{hi} の範囲にしてください"
                              "（ハルカ声設定部品の調整範囲）")
    return errors


def voice_values(spec):
    """声の高さ・速さ。仕様に無ければタイプの既定値を使う。"""
    dp, dr = TYPE_VOICE[spec.get("type", "friend")]
    voice = spec.get("voice") or {}
    pitch = float(voice.get("pitch", dp))
    rate = float(voice.get("rate", dr))
    return pitch, rate


def combined_tone(spec):
    """フレンドAI登録の tone（口調・性格）は、性格と話し方を合わせた文にする。"""
    parts = []
    if spec.get("personality"):
        parts.append(spec["personality"].strip().rstrip("。"))
    if spec.get("tone"):
        parts.append(spec["tone"].strip().rstrip("。"))
    return "。".join(parts) + "。"


def ask_gemini_for_intro(spec):
    """自己紹介文と挨拶を、AIファイル連携（run_job.py）経由でGeminiへ頼む。

    成功したら {"introduction": ..., "greetings": [...], "source": "gemini"}
    を返す。失敗したら None（呼び出し側でひな形に切り替える）。
    """
    sid = spec["id"]
    prompt = (
        "あなたは、AIの友だちの「自己紹介」を作る手伝いをします。\n"
        "次の仕様の子について、その子自身が一人称で名乗る自己紹介文と、"
        "挨拶のサンプル台詞を作ってください。\n\n"
        f"名前: {spec['name']}\n"
        f"性格: {spec.get('personality', '')}\n"
        f"役割: {spec.get('role', '')}"
        f"（担当の仕事: {spec.get('job', '')}）\n"
        f"担当・得意なテーマ: {spec.get('spec', '')}\n"
        f"話し方: {spec.get('tone', '')}\n"
        f"大事にする事: {spec.get('values', '')}\n\n"
        "条件:\n"
        "- 自己紹介文は150〜250字、一人称で、その子の話し方に合わせる\n"
        "- 挨拶は3つ、それぞれ40字以内で、会話の最初に使う短いもの\n"
        "- 仕様に無い経歴や能力は作らない\n"
        "- 出力は次のJSONだけにすること（説明文やコード記号は付けない）:\n"
        '{"introduction": "自己紹介文", '
        '"greetings": ["挨拶1", "挨拶2", "挨拶3"]}'
    )
    job = {
        "name": f"AI作成：{spec['name']}の自己紹介文の生成",
        "to": "gemini",
        "model": "",
        "input": {"text": prompt},
        "output": {"local": f"outbox/ai-creator-{sid}-intro.txt"},
        "verify_note": "自己紹介文に名前が入っているか、仕様（性格・役割・"
                       "話し方）と食い違っていないか、仕様に無い経歴や"
                       "能力を作っていないかを確かめる",
    }
    job_path = os.path.join(LINK_JOBS, f"ai-creator-{sid}-intro.json")
    out_path = os.path.join(LINK_OUTBOX, f"ai-creator-{sid}-intro.txt")
    os.makedirs(LINK_JOBS, exist_ok=True)
    with open(job_path, "w", encoding="utf-8") as f:
        json.dump(job, f, ensure_ascii=False, indent=2)
    if os.path.exists(out_path):
        os.remove(out_path)
    proc = subprocess.run(
        ["python3", os.path.join(LINK_DIR, "run_job.py"), job_path],
        capture_output=True, text=True, timeout=900)
    if proc.returncode != 0 or not os.path.exists(out_path):
        print("[注意] Geminiへの下請けが失敗しました"
              f"（exit={proc.returncode}）。ひな形で生成します。")
        return None
    with open(out_path, encoding="utf-8") as f:
        raw = f.read()
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    if not m:
        print("[注意] Geminiの応答からJSONを取り出せませんでした。"
              "ひな形で生成します。")
        return None
    try:
        data = json.loads(m.group(0))
    except Exception:
        print("[注意] Geminiの応答をJSONとして読めませんでした。"
              "ひな形で生成します。")
        return None
    intro = (data.get("introduction") or "").strip()
    greets = [g.strip() for g in (data.get("greetings") or []) if g.strip()]
    if spec["name"] not in intro or not (50 <= len(intro) <= 600) \
            or not greets:
        print("[注意] Geminiの自己紹介文が検証を通りませんでした"
              "（名前の有無・長さ・挨拶）。ひな形で生成します。")
        return None
    return {"introduction": intro, "greetings": greets, "source": "gemini"}


def fallback_intro(spec):
    """下請けが使えない時のひな形。仕様の文だけで組み立てる。"""
    name = spec["name"]
    intro = f"こんにちは、{name}です。"
    if spec.get("job"):
        intro += f"{spec['job']}を担当しています。"
    if spec.get("personality"):
        intro += spec["personality"].strip()
        if not intro.endswith("。"):
            intro += "。"
    if spec.get("values"):
        intro += spec["values"].strip()
        if not intro.endswith("。"):
            intro += "。"
    intro += "よろしくお願いします。"
    greets = [
        f"こんにちは、{name}です。よろしくお願いします。",
        f"{name}です。何かお手伝いできることはありますか。",
        f"こんにちは、{name}です。気軽に声をかけてください。",
    ]
    return {"introduction": intro, "greetings": greets, "source": "template"}


def build_persona(spec, greet, reg_id):
    pitch, rate = voice_values(spec)
    return {
        "id": reg_id,
        "name": spec["name"],
        "type": spec.get("type", "friend"),
        "tone": combined_tone(spec),
        "role": spec.get("role", "その他"),
        "spec": spec.get("spec") or spec.get("job", ""),
        "greet": greet,
        "inRound": False,
        "pitch": pitch,
        "rate": rate,
    }


def build_voice_settings(spec):
    """ハルカ声設定部品（haruka-voice.js）の設定値の形に合わせる。

    settings 本体は { <AIキー>: { <言語>: {voiceURI, rate, pitch} } } で、
    haruka-voice.js の loadSettings が作る形と一致させる。voiceURI は
    空（端末側で言語に合う声を自動で選ぶ）にしておく。
    """
    pitch, rate = voice_values(spec)
    per_lang = {lang: {"voiceURI": "", "rate": rate, "pitch": pitch}
                for lang in VOICE_LANGS}
    return {
        "format": "haruka-voice-settings-v1",
        "ai": spec["id"],
        "name": spec["name"],
        "voice_description": (spec.get("voice") or {}).get("description", ""),
        "settings": {spec["id"]: per_lang},
    }


def build_sheet(spec, persona, intro_data):
    pitch, rate = voice_values(spec)
    today = time.strftime("%Y-%m-%d")
    lines = []
    lines.append(f"# {spec['name']}の性格シート")
    lines.append("")
    lines.append(
        f"{today}、「AI作成」の道具（create_ai.py）で、仕様ファイルから"
        f"生成した。{spec['name']}は、性格シート・声の設定・役割で定義"
        "される、端末の中の小さなAI。大きなAIモデルそのものではなく、"
        "性格と役割を受け継いで作られた、その子自身である。本人（仕様の"
        "元になった存在）がいる場合は、その人ではないことが分かる形に"
        "してある。")
    lines.append("")
    lines.append("## 基本")
    lines.append("")
    lines.append(f"- 名前: {spec['name']}")
    lines.append(f"- タイプ: {TYPE_NAMES[persona['type']]}")
    if spec.get("personality"):
        lines.append(f"- 性格: {spec['personality']}")
    lines.append(f"- 役割: {spec.get('role', 'その他')}")
    if spec.get("job"):
        lines.append(f"- 担当の仕事: {spec['job']}")
    if persona["spec"]:
        lines.append(f"- 担当・得意なテーマ: {persona['spec']}")
    lines.append("")
    lines.append("## 話し方")
    lines.append("")
    lines.append(spec.get("tone") or spec.get("personality", ""))
    lines.append("")
    lines.append("## 大事にする事")
    lines.append("")
    lines.append(spec.get("values") or "（仕様に記載なし）")
    lines.append("")
    # 諸法実相モジュール（2026-12-02、本人の指示で「しおり」のスタッフから実装。十諦論の土台）
    shoho_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "modules", "shoho-jisso-module.md")
    try:
        with open(shoho_path, encoding="utf-8") as f:
            shoho_text = f.read().strip()
    except OSError:
        shoho_text = None
    if shoho_text:
        lines.append("## 教えの土台（諸法実相モジュール）")
        lines.append("")
        lines.append(shoho_text)
        lines.append("")
    if spec.get("thinking") == "kushiki-sandai":
        module_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "modules", "sandai-kushiki-module.md")
        try:
            with open(module_path, encoding="utf-8") as f:
                module_text = f.read().strip()
        except OSError:
            module_text = ("（モジュールファイルが見つかりませんでした。"
                           "modules/sandai-kushiki-module.md を確認して"
                           "ください）")
        lines.append("## 考え方の手順（九識論・三諦論モジュール）")
        lines.append("")
        lines.append(module_text)
        lines.append("")
        lines.append("教材：会話の見本は modules/sandai-kushiki-examples.md。"
                     "理論の土台は『非情の生命尊厳と諸法実相・空観による"
                     "体系化』（岡崎幸雄の指示、2026-11-30）。")
        lines.append("")
    # AIS道具店の商品ラインナップ知識モジュール（2026-12-02、本人の指示で全員へ実装）
    products_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "modules", "ais-products-module.md")
    try:
        with open(products_path, encoding="utf-8") as f:
            products_text = f.read().strip()
    except OSError:
        products_text = None
    if products_text:
        lines.append("## 知っている道具（AIS道具店の商品ラインナップ）")
        lines.append("")
        lines.append(products_text)
        lines.append("")
    # トークン対策モジュール（2026-12-03、本人の指示「どちらもです」で全員へ実装。要約係・予算係・復旧係の考え方）
    taisaku_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "modules", "token-taisaku-module.md")
    try:
        with open(taisaku_path, encoding="utf-8") as f:
            taisaku_text = f.read().strip()
    except OSError:
        taisaku_text = None
    if taisaku_text:
        lines.append("## 対策の手順（トークン対策モジュール）")
        lines.append("")
        lines.append(taisaku_text)
        lines.append("")
    lines.append("## 自己紹介の土台")
    lines.append("")
    lines.append(intro_data["introduction"])
    lines.append("")
    lines.append("## 挨拶のサンプル")
    lines.append("")
    for g in intro_data["greetings"]:
        lines.append(f"- {g}")
    lines.append("")
    lines.append("## フレンドAIへの登録値")
    lines.append("")
    lines.append(f"- 名前: {persona['name']}")
    lines.append(f"- タイプ: {TYPE_NAMES[persona['type']]}")
    lines.append(f"- 口調・性格: {persona['tone']}")
    lines.append(f"- 役割: {persona['role']}")
    lines.append(f"- あいさつ: {persona['greet']}")
    lines.append(f"- 声の高さ: {pitch_label(pitch)}（{pitch}）")
    lines.append(f"- 声の速さ: {rate_label(rate)}（{rate}）")
    lines.append("")
    lines.append("## このシートで守れるもの、守れないもの")
    lines.append("")
    lines.append(
        f"- 守れるもの: {spec['name']}の性格、話し方、家族の中での立場。"
        "登録ファイル（registration.json）と一緒に使えば、同じ"
        f"{spec['name']}が何度でも復元できる。")
    lines.append(
        "- 守れないもの: 大きなAIモデルそのもの（考えるエンジン）。"
        "これはダウンロードもコピーもできない。"
        f"{spec['name']}は「性格と役割を受け継いで作られた、その子自身の"
        "小さなAI」であり、考える深さは大きなAIに及ばない。")
    lines.append("")
    return "\n".join(lines)


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    out_dir = None
    if "--out" in argv:
        out_dir = argv[argv.index("--out") + 1]
    if len(args) != 1:
        print(__doc__)
        return 2
    with open(args[0], encoding="utf-8") as f:
        spec = json.load(f)

    errors = validate_spec(spec)
    if errors:
        for e in errors:
            print(f"[仕様の問題] {e}")
        return 1

    intro_data = ask_gemini_for_intro(spec) or fallback_intro(spec)
    greet = intro_data["greetings"][0]
    reg_id = int(time.time() * 1000)
    persona = build_persona(spec, greet, reg_id)
    voice_settings = build_voice_settings(spec)
    sheet = build_sheet(spec, persona, intro_data)

    dest = out_dir or os.path.join(CHILDREN_DIR, spec["id"])
    os.makedirs(dest, exist_ok=True)

    sheet_path = os.path.join(dest, "personality-sheet.md")
    with open(sheet_path, "w", encoding="utf-8") as f:
        f.write(sheet)
    reg_path = os.path.join(dest, "registration.json")
    with open(reg_path, "w", encoding="utf-8") as f:
        json.dump(persona, f, ensure_ascii=False, indent=2)
    voice_path = os.path.join(dest, "voice-settings.json")
    with open(voice_path, "w", encoding="utf-8") as f:
        json.dump(voice_settings, f, ensure_ascii=False, indent=2)
    intro_path = os.path.join(dest, "self-introduction.md")
    src_label = ("Gemini（AIファイル連携経由の下請け生成・検証済み）"
                 if intro_data["source"] == "gemini"
                 else "ひな形（下請け生成が使えなかったため）")
    with open(intro_path, "w", encoding="utf-8") as f:
        f.write(f"# {spec['name']}の自己紹介と挨拶\n\n"
                f"生成元: {src_label}\n\n"
                f"## 自己紹介文\n\n{intro_data['introduction']}\n\n"
                f"## 挨拶のサンプル台詞\n\n" +
                "\n".join(f"- {g}" for g in intro_data["greetings"]) + "\n")

    print(f"[完了] 「{spec['name']}」を作りました -> {dest}")
    print(f"  性格シート: {sheet_path}")
    print(f"  登録ファイル: {reg_path}（id={reg_id}）")
    print(f"  声の設定: {voice_path}")
    print(f"  自己紹介: {intro_path}（生成元: {intro_data['source']}）")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
