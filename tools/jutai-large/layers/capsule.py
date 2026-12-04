# -*- coding: utf-8 -*-
"""世界カプセル接続（蔵層の外の蔵）：AIS API のタイトル引き。

流れ（しおり／capsule-ai の ask.py と同じ形）：
 1. 土台モデルに、質問の主題そのものを指す記事タイトル候補だけを出させる
    （答えは作らせない）
 2. 候補タイトルで AIS API の /capsule/lookup を引く
 3. 引けた場合：抜粋と出典（記事タイトル／データベース名／DOI）を材料にする
 4. 引けなかった場合：status="not_found" を返し、呼び出し側が
    モデルに推測させず「分からない」と返す形にする

HTTP の取得部分は fetch 引数で差し替えられる（テストはネットワークを使わない）。
"""
import json
import urllib.parse
import urllib.request

API_BASE = "https://ais-api.xyz7963gold79.workers.dev"
DB_FALLBACK = "Zカプセル日本語版（jawiki）"


def default_fetch(title, api_base=API_BASE, timeout=30):
    """AIS API の /capsule/lookup を実際に引く。応答 dict を返す。"""
    url = api_base.rstrip("/") + "/capsule/lookup?title=" + urllib.parse.quote(title)
    req = urllib.request.Request(url, headers={"User-Agent": "jutai-large/0.3"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def extract_titles(question, provider, model=None, max_titles=3):
    """土台モデルに記事タイトル候補だけを出させる。答えは作らせない。"""
    prompt = (
        "次の質問の主題そのものを指す、日本語版Wikipediaの記事タイトルの候補だけを、"
        "最大3つまで挙げてください。質問の言い回しが記事タイトルと違う場合に備え、"
        "主題そのものの言い換え（別名・正式名称・旧称）も候補に含めてください。"
        "主題と関係はあるが主題そのものではない一般的な記事"
        "（例: ジャンル名や上位概念の記事）は絶対に挙げないでください。"
        "答えや説明は書かず、タイトルだけを1行に1つずつ出力してください。\n"
        f"質問: {question}"
    )
    text = provider.generate(prompt, model=model)
    titles = []
    for line in text.splitlines():
        t = line.strip().lstrip("-*・0123456789.、)） ").strip()
        if t and t not in titles:
            titles.append(t)
    return titles[:max_titles]


def make_citation(source):
    title = source.get("article_title", "")
    db = source.get("database", DB_FALLBACK)
    doi = source.get("doi", "")
    cite = f"出典: 記事「{title}」／{db}"
    if doi:
        cite += f"／DOI {doi}"
    return cite


def search_capsule(question, provider, model=None, fetch=None, api_base=API_BASE):
    """質問からタイトル候補を作り、カプセルを引く。

    戻り値（dict）:
      status: "found" | "not_found"
      candidates: 出したタイトル候補の一覧
      tried: [{title, status}] の記録
      found の時: title / excerpt / source / citation
      not_found の時: diagnosis（知識の不足か、取得エラーを含むかの切り分け）
    """
    fetch = fetch or (lambda t: default_fetch(t, api_base=api_base))
    candidates = extract_titles(question, provider, model=model)
    tried = []
    for t in candidates:
        try:
            res = fetch(t)
        except Exception as e:
            tried.append({"title": t, "status": "error", "reason": str(e)[:200]})
            continue
        tried.append({"title": t, "status": res.get("status", "error")})
        if res.get("status") == "found":
            source = res.get("source") or {}
            return {
                "status": "found",
                "candidates": candidates,
                "tried": tried,
                "title": source.get("article_title", t),
                "excerpt": res.get("excerpt", ""),
                "source": source,
                "citation": make_citation(source),
            }
    # 引けなかった時の切り分け（進化の台帳 prop-002 の適用）：
    # 候補が全て「記事なし」で返ったなら、カプセル側に該当の記事が無い
    # 「知識の不足」。取得エラーが混ざるなら、引き方や接続の問題の可能性が残る。
    if tried and all(t["status"] == "not_found" for t in tried):
        diagnosis = "知識の不足（試した候補は全て、カプセルに該当の記事がありませんでした）"
    elif any(t["status"] == "error" for t in tried):
        diagnosis = "取得エラーを含む（引き方・接続の問題の可能性があります）"
    else:
        diagnosis = "切り分け不能（候補が出ませんでした）"
    return {"status": "not_found", "candidates": candidates, "tried": tried,
            "diagnosis": diagnosis}


def format_hit(result):
    """引けた材料を、蔵の材料テキスト（抜粋＋出典）にする。"""
    return (
        f"世界カプセルから引いた記事「{result['title']}」の抜粋:\n"
        f"{result['excerpt']}\n"
        f"{result['citation']}"
    )
