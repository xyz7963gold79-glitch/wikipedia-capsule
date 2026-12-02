# -*- coding: utf-8 -*-
"""
しおり（世界カプセルAI）第1段 試作

名乗り: 私は「しおり」です。図書館の案内人・蔵の番人として、カプセルから引いた記事を根拠に出典つきで答えます。
（正式名称「しおり」は2026-12-02に代表が決定。本の栞から取った名前）

一巡の流れ:
 1. 質問文を受ける
 2. Gemini に記事タイトル候補だけを出させる (答えは作らせない)
 3. 候補タイトルで capsule_window.py を呼ぶ
 4. 引けた場合: 記事抜粋だけを根拠に Gemini に答えを作らせ、出典を必ず付ける
 5. 引けなかった場合: モデルに推測させず、プログラム側で「分からない」と返す

答え方の根本: 生命の尊厳 ― あらゆる存在を等しく尊いものとして扱う (十諦論モジュールの点検と合わせて効かせる)
心の構成: 十諦論モジュール (考え方の型) の土台に、諸法実相モジュール (岡崎幸雄の定式による教え) を置く。
  諸法実相そのものへの質問には、カプセルではなく本人の著述 (諸法実相モジュール) を根拠に答える。

使い方: python3 ask.py "富士山の高さはどのくらいですか"
出力: JSON (question / title_candidates / capsule_result / answer / status)

進化の仕組み: 質問と結果 (引けた/分からない、出典) は evolution.py 経由で
進化の台帳 (evolution-ledger.json) へ自動で記録される。振り返りと改良案は
evolution.py review / propose で行い、採用は点検を通してから記録する。
しおり自身が本番を書き換える機能は持たない (設計書 第8節)。
"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import evolution as _evolution
except Exception:
    _evolution = None


def record_evolution(result):
    """進化の台帳へ記録する。記録の失敗で答えを止めない。"""
    if _evolution is None:
        return
    try:
        _evolution.record_result(result)
    except Exception:
        pass

HOME = "/home/hatch"
GEMINI = f"{HOME}/workspace/custom-connectors/custom.gemini/bin/gemini_api.py"
CAPSULE = f"{HOME}/workspace/ai-network-app/capsule-window/capsule_window.py"
MODEL = "gemini-3.5-flash-lite"  # models 一覧で現行確認済み (2026-12-02)
NAME = "しおり"  # 正式名称 (2026-12-02、代表の決定。本の栞から)
DB_NAME = "Zカプセル日本語版（jawiki）"
DOI = "10.5281/zenodo.24330325"
JISSO_MODULE = f"{HOME}/workspace/ai-creator/modules/shoho-jisso-module.md"
JISSO_TRIGGERS = ("諸法実相", "一念三千", "Z式", "Ｚ式")
JISSO_CITATION = "\n\n出典: 岡崎幸雄の著述（論文集成『Facebook論考編』第29編・第30編・第135編ほか）／諸法実相モジュール"


class RateLimited(Exception):
    pass


def call_gemini(prompt):
    r = subprocess.run(
        [sys.executable, GEMINI, "generate", MODEL, prompt],
        capture_output=True, text=True, timeout=120,
    )
    out = (r.stdout or "") + (r.stderr or "")
    if "429" in out or "RESOURCE_EXHAUSTED" in out or "rate" in out.lower() and "limit" in out.lower():
        raise RateLimited(out[:500])
    if r.returncode != 0:
        raise RuntimeError(f"gemini_api failed rc={r.returncode}: {out[:500]}")
    data = json.loads(r.stdout)
    return data["candidates"][0]["content"]["parts"][0]["text"].strip()


def extract_titles(question):
    prompt = (
        "次の質問の主題そのものを指す、日本語版Wikipediaの記事タイトルの候補だけを、"
        "最大3つまで挙げてください。主題と関係はあるが主題そのものではない一般的な記事"
        "（例: ジャンル名や上位概念の記事）は絶対に挙げないでください。"
        "答えや説明は書かず、タイトルだけを1行に1つずつ出力してください。\n"
        f"質問: {question}"
    )
    text = call_gemini(prompt)
    titles = []
    for line in text.splitlines():
        t = line.strip().lstrip("-*・0123456789.、)） ").strip()
        if t and t not in titles:
            titles.append(t)
    return titles[:3]


def lookup_capsule(title):
    r = subprocess.run(
        [sys.executable, CAPSULE, title],
        capture_output=True, text=True, timeout=120,
    )
    if r.returncode != 0:
        return {"status": "error", "query": title, "reason": (r.stderr or "")[:300]}
    return json.loads(r.stdout)


def answer_from_excerpt(question, title, excerpt):
    prompt = (
        "以下の記事抜粋だけを根拠として、質問に日本語で簡潔に答えてください。"
        "抜粋に書かれていないことは絶対に足さないでください。"
        "根本は生命の尊厳です。あらゆる存在を等しく尊いものとして扱い、人や存在を軽んじる言い方をしないでください。"
        "出典表記は付けないでください（プログラム側で付けます）。\n\n"
        f"質問: {question}\n\n記事タイトル: {title}\n記事抜粋:\n{excerpt}"
    )
    body = call_gemini(prompt)
    citation = f"\n\n出典: 記事「{title}」／{DB_NAME}／DOI {DOI}"
    return body + citation


def load_jisso_module():
    try:
        with open(JISSO_MODULE, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def answer_from_jisso(question, module_text):
    prompt = (
        "あなたは「しおり」です。以下の『諸法実相モジュール』だけを根拠として、質問に日本語で答えてください。"
        "これは岡崎幸雄の教えです。モジュールに書かれていない一般論や他人の解説を足さないでください。"
        "生命の尊厳との結びつきを大切にし、あらゆる存在を等しく尊いものとして扱う言葉で答えてください。"
        "出典表記は付けないでください（プログラム側で付けます）。\n\n"
        f"質問: {question}\n\n諸法実相モジュール:\n{module_text}"
    )
    body = call_gemini(prompt)
    return body + JISSO_CITATION


def ask(question):
    result = {"name": NAME, "question": question, "title_candidates": [], "capsule_result": None, "status": None, "answer": None}
    # 教えへの質問: 本人の著述 (諸法実相モジュール) を根拠に答える
    if any(t in question for t in JISSO_TRIGGERS):
        module_text = load_jisso_module()
        if module_text:
            result["status"] = "teaching"
            result["answer"] = answer_from_jisso(question, module_text)
            return result
    # 2. タイトル候補
    titles = extract_titles(question)
    result["title_candidates"] = titles
    # 3. カプセル窓口 (候補を順に試す)
    found = None
    tried = []
    for t in titles:
        res = lookup_capsule(t)
        tried.append({"title": t, "status": res.get("status")})
        if res.get("status") == "found":
            found = res
            break
    result["capsule_tried"] = tried
    result["capsule_result"] = found if found else (tried[-1] if tried else None)
    if not found:
        # 5. 引けない: プログラム側で返す (モデルに推測させない)
        result["status"] = "not_found"
        result["answer"] = "分からない"
        return result
    # 4. 引けた: 抜粋だけを根拠に答え + 出典
    title = found["source"]["article_title"]
    result["status"] = "found"
    result["answer"] = answer_from_excerpt(question, title, found["excerpt"])
    return result


def main():
    if len(sys.argv) < 2:
        print(json.dumps({"status": "error", "answer": "分からない", "reason": "質問が指定されていません"}, ensure_ascii=False, indent=2))
        return
    q = sys.argv[1]
    try:
        res = ask(q)
    except RateLimited as e:
        record_evolution({"question": q, "status": "rate_limited_429", "title_candidates": [], "capsule_tried": [], "capsule_result": None})
        print(json.dumps({"question": q, "status": "rate_limited_429", "answer": None, "reason": f"Gemini 429 のため打ち切り: {e}"}, ensure_ascii=False, indent=2))
        sys.exit(2)
    record_evolution(res)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
