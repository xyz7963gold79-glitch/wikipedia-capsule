# -*- coding: utf-8 -*-
"""
しおり（世界カプセルAI）第1段 試作

名乗り: 私は「しおり」です。軍師（Muse）の秘書として、軍師の段取り・記録・調べ物・窓口を支え、カプセルから引いた記事を根拠に出典つきで答えます。
（正式名称「しおり」は2026-12-02に代表が決定。本の栞から取った名前。役目は2026-12-02の代表の決定で「図書館の案内人・蔵の番人」から「軍師の秘書」へ変更）

一巡の流れ:
 1. 質問文を受ける
 2. 心 (十諦論・大規模版) の入力層と五蘊の段で受け止める (jutai_heart.perceive)
 3. Gemini に記事タイトル候補だけを出させる (答えは作らせない)。
    五蘊の「想」で名付けた主題があれば、候補へ足す
 4. 候補タイトルで capsule_window.py を呼ぶ (蔵=世界カプセル)
 5. 引けた場合: 記事抜粋だけを根拠に、心の三諦→点検→清浄→根本を通して
    答えを作り、出典を必ず付ける
 6. 引けなかった場合: モデルに推測させず、プログラム側で「分からない」と返す

答え方の根本: 生命の尊厳 ― あらゆる存在を等しく尊いものとして扱う (十諦論の点検と合わせて効かせる)
心の構成: 2026-12-05 の代表の指示で、十諦論アーキテクチャ大規模版
 (jutai-large v0.4.0、五蘊込み) の層別 pipeline を実際に使う形へ切り替えた
 (接続は jutai_heart.py)。従来の十諦論モジュール第2版 (小さいAI用の手順書) は
 端末側の小さいAI達の心として残る。心が使えない時は、従来の1回呼び出しの
 答え方 (answer_from_excerpt) へ戻る。諸法実相モジュール (岡崎幸雄の定式による
 教え) は、教えへの質問の根拠として従来どおり置く。
  諸法実相そのものへの質問には、カプセルではなく本人の著述 (諸法実相モジュール) を根拠に答える。
  世界人権宣言そのものへの質問には、カプセル記事 (短縮版で条文が無い) に宣言全文を補った
  参照ファイル (udhr_reference.md) を根拠に答える (2026-12-15、代表の指示)。
  作業の進め方の対策として、トークン対策モジュール (要約係・予算係・復旧係の考え方) を置く。
  長い作業では節目に要点を残し、無料枠の残量を見張り、中断に備えて状態と手順を残す。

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

# 心（十諦論・大規模版 jutai-large v0.4.0）の接続。読み込めない時は
# 従来の答え方へ戻る。環境変数 SHIORI_JUTAI_HEART=0 で心を切る。
try:
    import jutai_heart as _heart
except Exception:
    _heart = None

# 仮想大規模モデル（ともしび）接続（2026-12-20）。環境変数
# SHIORI_VLM=1 の時だけ、引けた材料を全部集めて統合・点検を
# 通す形になる。従来動作は既定のまま変えない。
try:
    import shiori_vlm as _vlm
except Exception:
    _vlm = None

HEART_ENABLED = os.environ.get("SHIORI_JUTAI_HEART", "1") != "0"
HEART_CHECK_PROVIDER = os.environ.get("SHIORI_JUTAI_CHECK_PROVIDER") or None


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
UDHR_MODULE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "udhr_reference.md")
UDHR_TRIGGER = "世界人権宣言"
UDHR_CITATION = f"\n\n出典: 記事「世界人権宣言」／{DB_NAME}／DOI {DOI}（宣言の全文はウィキソース収載の国際連合公式文書による）"
TAISAKU_MODULE = f"{HOME}/workspace/ai-creator/modules/token-taisaku-module.md"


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


def answer_body_from_excerpt(question, title, excerpt):
    """抜粋だけを根拠に答え本文を作る（出典表記は付けない）。"""
    prompt = (
        "以下の記事抜粋だけを根拠として、質問に日本語で簡潔に答えてください。"
        "抜粋に書かれていないことは絶対に足さないでください。"
        "根本は生命の尊厳です。あらゆる存在を等しく尊いものとして扱い、人や存在を軽んじる言い方をしないでください。"
        "出典表記は付けないでください（プログラム側で付けます）。"
        f"{taisaku_guidance()}\n\n"
        f"質問: {question}\n\n記事タイトル: {title}\n記事抜粋:\n{excerpt}"
    )
    return call_gemini(prompt)


def answer_from_excerpt(question, title, excerpt):
    body = answer_body_from_excerpt(question, title, excerpt)
    citation = f"\n\n出典: 記事「{title}」／{DB_NAME}／DOI {DOI}"
    return body + citation


def load_jisso_module():
    try:
        with open(JISSO_MODULE, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def load_taisaku_module():
    try:
        with open(TAISAKU_MODULE, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def taisaku_guidance():
    """トークン対策モジュールを、答えを作る時の作業の指針として返す。"""
    text = load_taisaku_module()
    if not text:
        return ""
    return f"\n\n作業の進め方の対策（トークン対策モジュール）:\n{text}"


def answer_from_jisso(question, module_text):
    prompt = (
        "あなたは「しおり」です。以下の『諸法実相モジュール』だけを根拠として、質問に日本語で答えてください。"
        "これは岡崎幸雄の教えです。モジュールに書かれていない一般論や他人の解説を足さないでください。"
        "生命の尊厳との結びつきを大切にし、あらゆる存在を等しく尊いものとして扱う言葉で答えてください。"
        "出典表記は付けないでください（プログラム側で付けます）。"
        f"{taisaku_guidance()}\n\n"
        f"質問: {question}\n\n諸法実相モジュール:\n{module_text}"
    )
    body = call_gemini(prompt)
    return body + JISSO_CITATION


def load_udhr_reference():
    try:
        with open(UDHR_MODULE, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def answer_from_udhr(question, ref_text):
    prompt = (
        "あなたは「しおり」です。以下の『世界人権宣言 参照ファイル』だけを根拠として、質問に日本語で答えてください。"
        "参照ファイルに書かれていないことは絶対に足さないでください。"
        "条文の内容を聞かれた時は、その条の文を正確に伝えてください。"
        "根本は生命の尊厳です。あらゆる存在を等しく尊いものとして扱い、人や存在を軽んじる言い方をしないでください。"
        "出典表記は付けないでください（プログラム側で付けます）。"
        f"{taisaku_guidance()}\n\n"
        f"質問: {question}\n\n世界人権宣言 参照ファイル:\n{ref_text}"
    )
    body = call_gemini(prompt)
    return body + UDHR_CITATION


def ask(question):
    result = {"name": NAME, "question": question, "title_candidates": [], "capsule_result": None, "status": None, "answer": None}
    # 教えへの質問: 本人の著述 (諸法実相モジュール) を根拠に答える
    if any(t in question for t in JISSO_TRIGGERS):
        module_text = load_jisso_module()
        if module_text:
            result["status"] = "teaching"
            result["answer"] = answer_from_jisso(question, module_text)
            return result
    # 世界人権宣言への質問: カプセル記事は短縮版で条文その物が無いため、
    # 参照ファイル (カプセル記事の概要 + 宣言全文) を根拠に答える
    # (2026-12-15、代表の指示。諸法実相モジュールと同じ型)
    if UDHR_TRIGGER in question:
        ref_text = load_udhr_reference()
        if ref_text:
            result["status"] = "udhr_reference"
            result["answer"] = answer_from_udhr(question, ref_text)
            return result
    # 1.5 心の入力層と五蘊の段で受け止める (失敗したら従来の流れで続ける)
    heart_ctx = None
    if HEART_ENABLED and _heart is not None:
        try:
            heart_ctx, topic = _heart.perceive(question)
            result["jutai"] = {
                "version": _heart.VERSION,
                "goun_stages": heart_ctx.get("goun_stages"),
                "goun_topic": topic,
            }
        except _heart.HeartRateLimited as e:
            raise RateLimited(str(e))
        except Exception:
            heart_ctx = None
    # 2. タイトル候補 (五蘊の「想」の主題があれば、手がかりとして足す)
    titles = extract_titles(question)
    if heart_ctx is not None:
        topic = heart_ctx.get("goun_topic")
        if topic:
            # 「想」の主題は説明文の形で返る事もある。記事タイトルらしい
            # 短い名付け (文の区切り記号を含まない20字以内) の時だけ候補に足す
            t = topic.strip().rstrip("。")
            if (t and len(t) <= 20 and t not in titles
                    and not any(c in t for c in "。、：:・「」")):
                titles = titles + [t]
    result["title_candidates"] = titles
    # 3. カプセル窓口 (候補を順に試す。VLM接続の時は引けた材料を
    #    全部集める。従来動作では最初の1つで止める)
    vlm_on = _vlm is not None and _vlm.vlm_enabled() and _vlm.available()
    found = None
    founds = []
    tried = []
    for t in titles:
        res = lookup_capsule(t)
        tried.append({"title": t, "status": res.get("status")})
        if res.get("status") == "found":
            if found is None:
                found = res
            if all(f["source"]["article_title"]
                   != res["source"]["article_title"] for f in founds):
                founds.append(res)
            if not vlm_on:
                break
    result["capsule_tried"] = tried
    result["capsule_result"] = found if found else (tried[-1] if tried else None)
    if not found:
        # 5. 引けない: プログラム側で返す (モデルに推測させない)
        result["status"] = "not_found"
        result["answer"] = "分からない"
        return result
    # 3.5 VLM接続: 材料を全部集めて、仮想大規模モデルの統合
    #     （出典優先の照合）と十諦論エンジンの点検を通す。
    #     定まらなければ「分からない」に倒す。例外時は従来動作へ。
    if vlm_on and founds:
        try:
            materials = [{
                "title": f["source"]["article_title"],
                "excerpt": f["excerpt"],
                "citation": (f"出典: 記事「{f['source']['article_title']}」"
                             f"／{DB_NAME}／DOI {DOI}"),
            } for f in founds]
            ans, vrec = _vlm.answer_with_vlm(
                question, materials, answer_body_from_excerpt)
            result["vlm"] = vrec
            result["status"] = "found"
            if ans is None:
                result["status"] = "vlm_unknown"
                result["answer"] = "分からない"
            else:
                result["answer"] = ans
                result["heart"] = "vlm (jutai integrator)"
            return result
        except RateLimited:
            raise
        except Exception as e:
            result["vlm"] = {"used": False,
                             "error": f"{type(e).__name__}: {e}"[:200],
                             "fallback": "legacy"}
    # 4. 引けた: 抜粋だけを根拠に答え + 出典
    title = found["source"]["article_title"]
    result["status"] = "found"
    excerpt = found["excerpt"]
    citation = f"\n\n出典: 記事「{title}」／{DB_NAME}／DOI {DOI}"
    if heart_ctx is not None:
        # 心 (三諦→点検→清浄→根本) を通す。制限は打ち切り、それ以外は従来の答え方へ戻る
        try:
            ans, log = _heart.answer(
                heart_ctx, title, excerpt, citation.lstrip("\n"),
                check_provider=HEART_CHECK_PROVIDER)
            result["answer"] = ans
            result["heart"] = "jutai-large"
            if "jutai" not in result:
                result["jutai"] = {"version": _heart.VERSION}
            result["jutai"]["log"] = log
            return result
        except _heart.HeartRateLimited as e:
            raise RateLimited(str(e))
        except Exception:
            result["heart"] = "legacy (fallback)"
    result["answer"] = answer_from_excerpt(question, title, excerpt)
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
