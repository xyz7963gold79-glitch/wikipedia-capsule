# -*- coding: utf-8 -*-
"""
分野判定モジュール（2026-12-19、代表の決定「分野毎の振り分け」）。

質問の分野を判定し、分野ごとに使う経路と材料を変えるための部品。
判定は単純で確かな形（キーワードと文の形の規則）から始め、判定の
根拠（どの規則に当たったか）を必ず記録に残す。学習モデルによる
判定はしない（根拠を説明できないため）。

分野と方針:
  - education （教育）     : 教科書群・要点層を優先する。
                             経路は local-grounded を軸に、大きな
                             経路1つを補いに回す（並列）。
  - fact      （事実）     : 出典引きを優先する。local-grounded に
                             大きな経路2つを照合役として添える（並列）。
  - conversation（会話）   : 連装の会話経路を逐次に試し、最初に
                             成功した答えを使う（統合の多数決的な
                             扱いは会話には要らない）。
  - summary   （整理・要約）: 大きな経路を優先し、逐次に試す
                             （長い文章の扱いは大きな経路が得意）。
  - personal  （個人的な事）: 材料（出典）が引けた時だけ答える。
                             材料が無ければ「分からない」に倒す。
  - general   （その他）   : 従来どおり全経路の並列連装。

判定の順序は personal → summary → education → conversation →
fact → general。個人的な事を他の分野に誤判定すると、材料の無い
答えを作ってしまうため、personal を最初に見る。
"""
import re

FIELDS = ("personal", "summary", "education", "conversation",
          "fact", "general")

FIELD_NAMES = {
    "personal": "個人的な事",
    "summary": "文章の整理・要約",
    "education": "教育",
    "conversation": "会話",
    "fact": "事実の質問",
    "general": "その他",
}

# 分野ごとの実行方針。routes はオンライン時の経路列（offline 時は
# Router が local 系だけに絞る）。require_sources=True の分野では、
# 統合結果に出典が無い場合は答えを出さず「分からない」に倒す。
FIELD_POLICIES = {
    "education": {
        "mode": "parallel",
        "routes": ["local-grounded", "gemini"],
        "require_sources": False,
        "note": "教科書群・要点層を優先し、大きな経路1つを補いにする",
    },
    "fact": {
        "mode": "parallel",
        "routes": ["local-grounded", "gemini", "groq"],
        "require_sources": False,
        "note": "出典引きを優先し、大きな経路2つを照合役に添える",
    },
    "conversation": {
        "mode": "sequential",
        "routes": ["gemini", "groq", "openrouter", "cloudflare", "local"],
        "require_sources": False,
        "note": "会話経路を逐次に試し、最初の成功を使う",
    },
    "summary": {
        "mode": "sequential",
        "routes": ["gemini", "groq", "openrouter", "cloudflare", "local"],
        "require_sources": False,
        "note": "大きな経路を優先し、逐次に試す",
    },
    "personal": {
        "mode": "parallel",
        "routes": ["local-grounded"],
        "require_sources": True,
        "note": "材料（出典）が引けた時だけ答える。無ければ分からない",
    },
    "general": {
        "mode": "parallel",
        "routes": None,  # None = 従来の既定経路（DEFAULT_ROUTES）
        "require_sources": False,
        "note": "従来どおり全経路の並列連装",
    },
}

# --- 判定規則（単純なキーワードと文の形） --------------------------------

# 個人的な事: 一人称の所有（私の〜）や、本人・家庭だけが知る対象。
_PERSONAL_PATTERNS = [
    (re.compile(r"(私|わたし|僕|ぼく|俺)の"), "一人称の所有（〜の）"),
    (re.compile(r"(うち|我が家)の"), "家庭の所有（うちの〜）"),
    (re.compile(r"(飼い猫|飼い犬|ペット)の(体重|名前|年齢|種類)"),
     "ペットの個人的な属性"),
    (re.compile(r"(私|わたし)は(何歳|誰|どこ)"), "本人についての質問"),
    (re.compile(r"(私|わたし)の(名前|住所|電話|誕生日|体重|身長)"),
     "本人の個人的な属性"),
]

_SUMMARY_WORDS = ["要約", "まとめ", "短くし", "整理して", "要点",
                  "校正", "書き直し", "推敲", "リライト"]
_SUMMARY_RE = re.compile(r"(要約|まとめ|短く|整理|要点|校正|書き直し)")

_EDUCATION_WORDS = [
    # 教科・学習の言葉
    "算数", "数学", "理科", "社会科", "国語", "英語", "歴史", "地理",
    "生物", "化学", "物理", "教科書", "勉強", "授業", "宿題", "テスト",
    "受験", "学校", "小学校", "中学校", "高校", "大学", "学習", "問題集",
    # 教科書によく出る題材（要点層・教科書群が材料を持ちやすい）
    "光合成", "方程式", "関数", "面積", "体積", "電流", "電圧", "元素",
    "細胞", "遺伝", "地震", "火山", "太陽系", "惑星", "文法", "漢字",
    "四字熟語", "慣用句", "戦国", "江戸時代", "明治", "鎌倉", "平安",
]

_CONVERSATION_PATTERNS = [
    (re.compile(r"^(こんにちは|こんばんは|おはよう|やあ|ハロー|hello)"),
     "あいさつ"),
    (re.compile(r"(ありがとう|感謝)"), "お礼"),
    (re.compile(r"(元気|調子はどう|最近どう)"), "近況の会話"),
    (re.compile(r"(さようなら|またね|バイバイ)"), "別れのあいさつ"),
]

_FACT_RE = re.compile(
    r"(何(ですか|でしょう|が|を|に|の|と|メートル|キロ|グラム|度|"
    r"年|月|日|時|人|円|歳)|どこ|いつ|誰|いくつ|"
    r"標高|人口|面積|距離|長さ|高さ)")


def classify(question):
    """質問文から分野を判定する。

    戻り値: {"field": 分野キー, "field_name": 表示名,
             "reasons": [当たった規則の説明], "policy": 方針の写し}
    判定の根拠は reasons に残す（記録用）。
    """
    q = str(question or "").strip()
    reasons = []

    for pat, why in _PERSONAL_PATTERNS:
        if pat.search(q):
            reasons.append("personal: %s" % why)
            return _result("personal", reasons)
    if _SUMMARY_RE.search(q):
        hit = [w for w in _SUMMARY_WORDS if w in q]
        reasons.append("summary: 整理・要約の言葉（%s）"
                       % "、".join(hit[:3]))
        return _result("summary", reasons)
    edu_hits = [w for w in _EDUCATION_WORDS if w in q]
    if edu_hits:
        reasons.append("education: 教科・学習の言葉（%s）"
                       % "、".join(edu_hits[:3]))
        return _result("education", reasons)
    for pat, why in _CONVERSATION_PATTERNS:
        if pat.search(q):
            reasons.append("conversation: %s" % why)
            return _result("conversation", reasons)
    if _FACT_RE.search(q) or q.endswith(("？", "?")):
        reasons.append("fact: 事実を尋ねる文の形")
        return _result("fact", reasons)
    reasons.append("general: どの規則にも当たらなかった")
    return _result("general", reasons)


def _result(field, reasons):
    return {"field": field, "field_name": FIELD_NAMES[field],
            "reasons": reasons,
            "policy": dict(FIELD_POLICIES[field])}


def policy_for(field):
    """分野キーの方針を返す（未知の分野は general）。"""
    return dict(FIELD_POLICIES.get(field, FIELD_POLICIES["general"]))


__all__ = ["FIELDS", "FIELD_NAMES", "FIELD_POLICIES",
           "classify", "policy_for"]
