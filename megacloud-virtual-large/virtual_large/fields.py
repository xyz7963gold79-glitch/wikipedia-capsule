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

# --- 出典の要否による種類（守りの掛け方、2026-12-20 v0.6.0 改良） --------
#
# 12コア試行と開発第1段の実測で、出典が要らない質問（挨拶・
# 簡単な計算・化学式のような基礎常識）まで出典確認の厳しい守りで
# 「分からない」に倒れる例が確認された。そこで分野とは別に、
# 質問の「種類」で出典の要否を判定し、統合の守りの掛け方を変える。
#
#   - greeting   （あいさつ等）  : 出典不要。会話の入口。
#   - arithmetic （簡単な計算）  : 出典不要。数と演算の形で判定。
#   - basic      （基礎常識）    : 出典不要。化学式・元素記号など、
#                                 決まった形の基礎知識。
#   - fact       （それ以外）    : 出典確認が要る質問。従来どおり
#                                 厳しい守り（出典優先・照合）。
#
# 個人的な事（personal の分野）は、ここで何と判定されても出典
# 不要にはしない（model 側で分野を優先する）。判定の根拠は
# reasons に残す。

KIND_NAMES = {
    "greeting": "あいさつ等（出典不要）",
    "arithmetic": "簡単な計算（出典不要）",
    "basic": "基礎常識（出典不要）",
    "fact": "事実の質問（出典確認が要る）",
}

# 出典不要の種類（統合の守りを緩める対象）
SOURCE_FREE_KINDS = ("greeting", "arithmetic", "basic")

_ARITHMETIC_OP_RE = re.compile(
    r"\d[\d０-９]*\s*(かける|たす|ひく|わる|掛ける|足す|引く|割る|"
    r"×|✕|＋|\+|－|-|÷|／|/|\*)\s*"
    r"\d")
_ARITHMETIC_WORD_RE = re.compile(r"(計算(して|する|し)|暗算)")
# 言い換えの形（v0.7.0）: 「23と4を掛けると」「23に4を足すと」など、
# 数―助詞―数―演算の動詞、の語順。
_ARITHMETIC_VERB_RE = re.compile(
    r"\d[\d０-９]*\s*(と|に)\s*\d[\d０-９]*\s*(を)?\s*"
    r"(足す|たす|引く|ひく|掛ける|かける|割る|わる|"
    r"足した|引いた|掛けた|割った|足し|引き|掛け|割り)")
_ARITHMETIC_NOUN_RE = re.compile(
    r"(足し算|引き算|掛け算|割り算|かけ算|わり算|たし算|ひき算)")

_BASIC_PATTERNS = [
    (re.compile(r"化学式"), "化学式（基礎常識）"),
    (re.compile(r"元素記号"), "元素記号（基礎常識）"),
    (re.compile(r"化学反応式"), "化学反応式（基礎常識）"),
    (re.compile(r"分子式"), "分子式（基礎常識）"),
    (re.compile(r"組成式"), "組成式（基礎常識）"),
    # 言い換えの形（v0.7.0）: 「水を記号で書くと？」など
    (re.compile(r"記号で(書|表|言)"), "記号での表し方（基礎常識）"),
    (re.compile(r"記号(に|で).{0,8}(何|なに|どう)"),
     "記号の言い換え（基礎常識）"),
    (re.compile(r"元素の(記号|名前)"), "元素の記号・名前（基礎常識）"),
    # 「面積の公式は？」の形（「公式サイト」とは助詞で区別する）
    (re.compile(r"公式(は|を|って|が)"), "公式（基礎常識）"),
    # 単位の換算: 「1メートルは何センチ？」の形。単位の後に
    # 疑問の言葉が続く場合だけを見る（「標高は何メートル」の
    # 逆向きには当たらない）。
    (re.compile(r"(メートル|センチ|ミリ|キロ|グラム|リットル|"
                r"インチ|フィート).{0,6}(何|いくつ)"),
     "単位の換算（基礎常識）"),
]


def question_kind(question):
    """質問の種類（出典の要否）を判定する。

    戻り値: {"kind": 種類キー, "kind_name": 表示名,
             "reasons": [当たった規則の説明],
             "source_free": 出典不要なら True}
    """
    q = str(question or "").strip()
    reasons = []
    for pat, why in _CONVERSATION_PATTERNS:
        if pat.search(q):
            reasons.append("greeting: %s" % why)
            return _kind_result("greeting", reasons)
    if _ARITHMETIC_OP_RE.search(q):
        reasons.append("arithmetic: 数と演算の形")
        return _kind_result("arithmetic", reasons)
    if _ARITHMETIC_VERB_RE.search(q):
        reasons.append("arithmetic: 数と演算の動詞の語順（言い換え）")
        return _kind_result("arithmetic", reasons)
    if _ARITHMETIC_NOUN_RE.search(q) and re.search(r"\d", q):
        reasons.append("arithmetic: 四則の名前と数")
        return _kind_result("arithmetic", reasons)
    if _ARITHMETIC_WORD_RE.search(q) and re.search(r"\d", q):
        reasons.append("arithmetic: 計算の言葉と数")
        return _kind_result("arithmetic", reasons)
    for pat, why in _BASIC_PATTERNS:
        if pat.search(q):
            reasons.append("basic: %s" % why)
            return _kind_result("basic", reasons)
    reasons.append("fact: 出典不要の規則に当たらなかった")
    return _kind_result("fact", reasons)


def _kind_result(kind, reasons):
    return {"kind": kind, "kind_name": KIND_NAMES[kind],
            "reasons": reasons,
            "source_free": kind in SOURCE_FREE_KINDS}


# --- 質問の主題（材料の取り違え対策、2026-12-20 v0.7.0） ------------------
#
# 実測で、材料引きが質問の主題と関係の薄い記事を掴む事故が
# 確認された（「日本で一番大きい湖は？」に記事「日本」の冒頭が
# 材料になり、その抜粋が答えに採用された）。材料引きの決め打ち
# 候補は、助詞で割った断片のうち汎用的な物（「日本」）でも
# 当たってしまうため、引けた材料が主題に合っているかを、
# 材料を使う側で確かめる歯止めが要る。
#
# 主題の取り方: 疑問の言葉（何・どこ・いつ・誰・いくつ等）の
# 前までを主題の範囲とし、助詞で割った最後の断片と、その末尾の
# 漢字の連なり（題目の名詞。例: 「一番大きい湖」→「湖」）を
# 主題の語とする。材料（出典）の題名か本文の冒頭に主題の語が
# 無ければ、その材料は主題を取り違えた物として扱う。
# 主題が定まらない質問では、歯止めは掛けない（従来どおり）。

_INTERROGATIVE_RE = re.compile(r"(何|どこ|いつ|誰|いくつ|どちら|なぜ|どれ)")
_TOPIC_SPLIT_RE = re.compile(r"[はがをにでへとのもや、。・]")
_TOPIC_TRAILING_RE = re.compile(r"(とは|って|は|が|を|に|で|へ|と|の|も)+$")
_HEAD_NOUN_RE = re.compile(r"[一-龥]+$")
_REQUEST_SEG_RE = re.compile(r"(ください|教えて|お願い|ますか|ですか|"
                             r"でしょう|たい|たいです)")
_MEASURE_SEG_RE = re.compile(
    r"^何(キロ|メートル|センチ|ミリ|グラム|人|個|枚|本|匹|歳|年|月|"
    r"日|時|分|秒|円|度|回|番|位|％|パーセント)")


def question_focus(question):
    """質問の主題の語の列を返す（定まらなければ空の列）。

    例: 「日本で一番大きい湖は何ですか？」→ ["一番大きい湖", "湖"]
        「日本の首都はどこですか？」→ ["首都"]
        「富士山の標高は何メートルですか？」→ ["標高"]
    """
    q = re.sub(r"[\s　？?！!]", "", str(question or ""))
    if not q:
        return []
    m = _INTERROGATIVE_RE.search(q)
    topic = q[:m.start()] if m else q
    topic = _TOPIC_TRAILING_RE.sub("", topic)
    segs = [s for s in _TOPIC_SPLIT_RE.split(topic)
            if len(s) >= 2 and not _REQUEST_SEG_RE.search(s)
            and not _MEASURE_SEG_RE.match(s)]
    if not segs:
        return []
    last = segs[-1]
    terms = [last]
    head = _HEAD_NOUN_RE.search(last)
    if head and head.group(0) != last:
        terms.append(head.group(0))
    return terms


def source_on_topic(question, source):
    """出典（材料）が質問の主題に合っているか。

    主題の語のいずれかが、出典の題名か本文の冒頭（800字）に
    現れれば主題に合っているとする。主題が定まらない質問では
    True（歯止めを掛けない）。
    """
    terms = question_focus(question)
    if not terms:
        return True
    hay = "%s\n%s" % (source.get("title", "") or "",
                      (source.get("text", "") or "")[:800])
    return any(t in hay for t in terms)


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
    (re.compile(r"(お疲れさま|お疲れ様|おつかれさま)"),
     "あいさつ（お疲れさま）"),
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
           "classify", "policy_for",
           "KIND_NAMES", "SOURCE_FREE_KINDS", "question_kind",
           "question_focus", "source_on_topic"]
