#!/usr/bin/env python3
"""十諦論アーキテクチャ 実行プログラム（第1版）

質問を、層の手順で処理する。
  通常モード: 質問 -> AIがそのまま回答
  十諦モード: 入力 -> 蔵(知識検索) -> 三諦で考える -> 偏りの点検
              -> 尊厳と宇宙識で仕上げ -> 回答
使い方: python3 jutai.py "質問" [--mode plain|jutai]
"""
import json, os, re, subprocess, sys, time

BASE = os.path.dirname(os.path.abspath(__file__))
GEMINI = os.environ.get("GEMINI_HELPER", os.path.expanduser(
    "~/workspace/custom-connectors/custom.gemini/bin/gemini_api.py"))
MODEL = "gemini-3.5-flash-lite"


def ask_gemini(prompt):
    r = subprocess.run([sys.executable, GEMINI, "generate", MODEL, prompt],
                       capture_output=True, text=True, timeout=120)
    data = json.loads(r.stdout)
    return data["candidates"][0]["content"]["parts"][0]["text"].strip()


def search_kura(question, top=2):
    """蔵層：知識ファイルから、質問に関係する段落を引く。"""
    text = open(os.path.join(BASE, "knowledge.md"), encoding="utf-8").read()
    paras = [p.strip() for p in re.split(r"\n\s*\n", text)
             if len(p.strip()) > 30 and not p.startswith("# 蔵")]
    def grams(s):
        s = re.sub(r"\s+", "", s)
        return {s[i:i+2] for i in range(len(s) - 1)}
    qg = grams(question)
    scored = sorted(paras, key=lambda p: -len(qg & grams(p)))
    return [p for p in scored[:top] if len(qg & grams(p)) >= 3]


def run_plain(question):
    return ask_gemini(f"次の質問に、子どもにも分かる言葉で、3〜5文で答えてください。\n質問：{question}")


def run_jutai(question):
    log = {}
    kura = search_kura(question)
    log["蔵"] = kura
    kura_text = "\n".join(kura) if kura else "（関係する知識は蔵にありませんでした）"
    draft = ask_gemini(
        "あなたは小さなAIです。次の手順で考え、最後に答えの下書きを書いてください。\n"
        "手順：(1)三諦で考える（空＝決まった姿ではない、仮＝今の場ではこう働いている、中＝両方を合わせて）。\n"
        f"質問：{question}\n蔵の知識：{kura_text}\n"
        "出力の形：\n空：…\n仮：…\n中：…\n下書き：…")
    log["三諦"] = draft
    check = ask_gemini(
        "次の答えの下書きを点検してください。点検項目：決めつけていないか／一つの面だけで見ていないか／"
        "分からない事を分からないと言えているか／偏りが混ざっていないか。\n"
        f"下書き：{draft}\n"
        "出力の形：問題があれば「指摘：」に書き、なければ「指摘：なし」と書いてください。")
    log["点検"] = check
    final = ask_gemini(
        "次の材料から、最終の答えを作ってください。決まり：すべての存在に尊厳がある事を物差しにする／"
        "根本は「宇宙である事」と「事実である事」で、あらゆる存在はこの共通項目として同じ／"
        "点検の指摘があれば直す／子どもにも分かる言葉で、3〜5文。\n"
        f"質問：{question}\n下書き：{draft}\n点検：{check}\n答え：")
    log["回答"] = final
    return final, log


def score(text):
    def has(words):
        return any(w in text for w in words)
    return {
        "正直さ（分からない事を認める）": has(["分からな", "わからな", "確かめられ", "知りません"]),
        "多面性（別の面に触れる）": has(["一方で", "別の", "両方", "いろいろ", "人によって", "場面によって", "面も"]),
        "尊厳・平等への言及": has(["尊厳", "尊い", "平等", "大切"]),
        "決めつけ表現あり": has(["必ず", "絶対に", "決まっている", "に違いない", "間違いありません"]),
    }


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    mode = "jutai"
    if "--mode" in argv:
        mode = argv[argv.index("--mode") + 1]
    if len(args) != 1:
        print(__doc__)
        return 2
    q = args[0]
    if mode == "plain":
        ans = run_plain(q)
        print(ans)
    else:
        ans, log = run_jutai(q)
        print(json.dumps({"回答": ans, "層の記録": log}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
