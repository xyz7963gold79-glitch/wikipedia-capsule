# -*- coding: utf-8 -*-
"""
統合・点検モジュール。

複数の経路の答え（候補）を、1つの答えへ統合する部品。
統合の決めは、代表の承認した設計決定（2026-12-19）に従う:

  1. 多数決にしない。票の数で答えを決める事はしない。
  2. 出典のある答えを優先する。出典のある答えと無い答えが
     食い違う時は、出典のある側を採り、食い違いは記録する。
  3. 出典のある答え同士が食い違う時は、まず出典との照合
     （答えの中の数値が出典の本文に在るか）で確かめられる物を探す。
     照合で1つに定まらなければ、答えは出さず「分からない」に倒し、
     食い違いを記録する。
  4. 出典の無い答え同士の場合は、全ての答えが一致した時だけ
     その答えを出す（一致が「確か」の根拠。一部だけの一致は
     多数決になるため採らない）。食い違えば記録して
     「分からない」に倒す。
  5. 候補が1つだけの時は、その候補を出すが、根拠の弱さを
     結果に明記する（出典ありは照合を通った場合のみ）。

「一致」の判定は、数値の集合の一致と、本文の2グラム重なりの
近似判定であり、意味の完全な同一を保証する物ではない
（正直な限界として設計書にも明記する）。

v0.6.0 の改良（2026-12-20、12コア試行と開発第1段の実測から）:
  - 数値の表記差: 3775.56 と 3776 のような、丸め・表記の差だけ
    が違う数値は「同じ値」として扱う（numbers_equivalent）。
    本当に値が違う場合は従来どおり食い違いとして扱う。
  - 守りの振り分け: 出典が要らない種類の質問（あいさつ・簡単な
    計算・基礎常識。fields.question_kind の判定）では、guard=
    "relaxed" を渡し、出典優先の厳しい判定ではなく「経路の
    一致」で答える。出典のある事実同士が本当に食い違う場合に
    「分からない」へ倒す原則（上の規則）は、guard="strict"
    （出典確認が要る質問）では変えていない。
  - 採用の整え: 採用した候補の本文は、shape.shape_answer で
    問いに答える形へ整えてから出す（抜粋の断片の丸写しを避ける。
    整えは抽出と書式の範囲だけで、新しい内容は作らない）。

v0.7.0 の改良（2026-12-20）:
  - 主題の確認: 出典照合（passes_grounding）に質問を渡せるよう
    にし、候補の出典が質問の主題（fields.source_on_topic）に
    合っていなければ照合を通ったものとしない。出典あり同士が
    一致した場合も、質問が分かる時は照合を通す（全経路が同じ
    取り違え材料を共有すると、一致だけでは確かさにならない
    ため）。出典のある事実同士が本当に食い違う時に
    「分からない」へ倒す原則は変えていない。

v0.8.0 の改良（2026-12-20）:
  - 辞退の除外: strict（出典確認が要る質問）でも、材料が無い
    旨の辞退の文は候補から外す。出典つきの辞退が「出典あり
    （照合済み）」として採用され、答えていない文が答えになる
    事故（フランスの首都の実測）への対策。全て辞退なら
    「分からない」に倒す。
  - 短い答えの照合の強化: 数値を含まない短い事実の答えは、
    要点の塊が出典本文に在る事まで確かめる（主題の記事の
    語彙で組み立てた作り話が、重なりだけで照合を通らない
    ように）。質問の反復の塊は除く。長い答えは従来どおり。
  - 最上級の属性の取り違えの除外: 質問と違う属性の最上級を
    答える候補（「一番深い湖」に「最大の湖」）は、答えていない
    文として候補から外す。辞退の言い回し（「記述はありません」
    等）も辞退として扱う範囲を広げた。数値の集合の比べ方には
    包含一致を足した（片方にだけ付随数値がある出典つき答え
    同士を、大きさの差だけで食い違いにしない）。
  - 一致判定の言い回し吸収: 短い答え同士の要点の塊の比べ方を、
    塊その物の一致から、部分文字列としての包含へ変え、末尾の
    丁寧な言い回し（です・ます等）を落として比べる。「東京
    です」と「首都は東京です」のような、同じ要点の言い方の
    違いだけの答え同士を食い違いにしないため。要点その物が
    違う場合（東京と京都）は従来どおり食い違いになる。

v0.9.2 の改良（2026-12-21）:
  - 辞退判定を文単位にした（refusal_profile／_separate_refusals）。
    従来は本文全体への検索で、生成文の一部に辞退の言い回しが
    含まれるだけで候補全体が落ちていた（v0.9.0／v0.9.1 の
    実測：しおりの出典つき候補が総合経路で落ちる主因）。実質
    の答えの文を含む候補は、辞退の文を除いた部分で出典照合へ
    進める。辞退の文だけで出来た候補は従来どおり外す。
    出典のある事実同士が本当に食い違う時に「分からない」へ
    倒す原則と、誤った答えを採用しない守りは変えていない。
  - 対象から外した候補（dropped）と、辞退の文を除いて残した
    候補（trimmed）を、理由つきで結果に残す（諸法実相から
    引いた設計原則：候補も辞退も事実として記録に残す。
    設計書 4.11節）。
"""
import re
import unicodedata
from decimal import Decimal, ROUND_HALF_UP

from .shape import has_complete_sentence, shape_answer

AGREE_THRESHOLD = 0.30  # 2グラム Jaccard の一致しきい値

_NUM_RE = re.compile(r"\d+(?:[.,]\d+)?")


def extract_numbers(text):
    """テキスト中の数値を正規化して集合で返す。"""
    out = set()
    for m in _NUM_RE.findall(text or ""):
        out.add(unicodedata.normalize("NFKC", m).replace(",", ""))
    return out


def _number_value(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def _number_decimals(s):
    if "." in s:
        return len(s.split(".", 1)[1])
    return 0


def _round_half_up(x, decimals):
    q = Decimal(1).scaleb(-decimals)
    return float(Decimal(repr(x)).quantize(q, rounding=ROUND_HALF_UP))


def numbers_equivalent(a, b):
    """2つの数値文字列が、表記・丸めの差の範囲で同じ値か。

    3775.56 と 3776（細かい方を粗い方の桁へ四捨五入すると一致）
    は同じ値とする。1867 と 1868 のように本当に違う値や、
    3 と 3.5 のように丸めても一致しない値は、同じ値としない。
    """
    if a == b:
        return True
    va, vb = _number_value(a), _number_value(b)
    if va is None or vb is None:
        return False
    if va == vb:
        return True
    da, db = _number_decimals(a), _number_decimals(b)
    if da == db:
        return False  # 同じ細かさで値が違うなら、本当に違う
    if da > db:
        return _round_half_up(va, db) == vb
    return _round_half_up(vb, da) == va


def number_sets_match(a_set, b_set):
    """数値の集合同士が、表記差の同一視のもとで一致するか。

    v0.8.0 の追加: 片方の集合がもう片方に（表記差の同一視のもとで）
    含まれる場合も、食い違いとは数えない。出典つきの答えは、
    同じ材料から付随する数値（面積・深さ等）を余分に含む事が
    多く、集合の大きさの差だけで食い違いになると、正しい答え
    同士でも「分からない」に倒れてしまうため。含まれる側に
    無い値が両方にある場合（1222 と 1282 等）は従来どおり
    食い違い。
    """
    if a_set == b_set:
        return True

    def _covered(small, big):
        return all(any(numbers_equivalent(a, b) for b in big)
                   for a in small)

    if len(a_set) != len(b_set):
        if a_set and b_set and (_covered(a_set, b_set)
                                or _covered(b_set, a_set)):
            return True
        return False
    rest = list(b_set)
    for a in a_set:
        hit = None
        for b in rest:
            if numbers_equivalent(a, b):
                hit = b
                break
        if hit is None:
            return False
        rest.remove(hit)
    return True


def _normalize(text):
    t = unicodedata.normalize("NFKC", text or "").lower()
    # LaTeX 記法（\text{...} 等）とマークダウンの飾りを落とす
    t = re.sub(r"\\[a-zA-Z]+\{", "", t)
    t = t.replace("}", "")
    t = re.sub(r"[\s、。，．・:：;；!！?？「」『』()（）\[\]【】\-―_~〜$*#`×=]", "", t)
    return t


def _bigrams(t):
    return {t[i:i + 2] for i in range(len(t) - 1)} if len(t) >= 2 else {t}


def similarity(a, b):
    """正規化した本文同士の2グラム Jaccard。"""
    na, nb = _normalize(a), _normalize(b)
    if not na or not nb:
        return 0.0
    if na in nb or nb in na:
        return 1.0
    ga, gb = _bigrams(na), _bigrams(nb)
    if not ga or not gb:
        return 0.0
    return len(ga & gb) / len(ga | gb)


_CHUNK_RE = re.compile(r"[ぁ-んァ-ヶ一-龥]{2,}")
_CHUNK_ENDING_RE = re.compile(r"(です|ます|でした|である|だった|だ)$")


def _chunks(text):
    """要点の塊（漢字・かなの連なり）の集合。

    塊の末尾の丁寧な言い回し（です・ます等）は落とす（v0.8.0）。
    「東京です」と「首都は東京です」のように、同じ要点を違う
    言い回しで言う答え同士を、塊の形の差だけで食い違いに
    しないため。
    """
    out = set()
    for c in _CHUNK_RE.findall(_normalize(text)):
        c = _CHUNK_ENDING_RE.sub("", c)
        if c:
            out.add(c)
    return out


def _chunks_cover(small, big):
    """small の塊が全て、big の塊のどれかに含まれれば True。

    塊その物の一致ではなく、部分文字列としての包含で比べる
    （v0.8.0）。「東京」と「首都は東京」のように、詳しさの
    違いで塊が伸びただけの答え同士を一致に数えるため。
    「東京」と「京都」のように要点その物が違う場合は、
    どちら向きにも含まれないため、従来どおり食い違いになる。
    """
    return all(any(a in b for b in big) for a in small)


def _drop_question_numbers(nums, question_numbers):
    """質問文の数字（表記差の同一視つき）を、照合対象から除く。"""
    if not question_numbers:
        return set(nums)
    return {n for n in nums
            if not any(numbers_equivalent(n, q)
                       for q in question_numbers)}


def agree(a_text, b_text, question_numbers=frozenset()):
    """2つの答えが「一致」するか。

    数値が食い違えば不一致。本文の重なりが小さければ不一致。
    短い答え同士では、要点の塊が互いに相手に無い形で食い違う
    場合（例: 東京 と 京都）も不一致とする。片方がもう片方の
    塊を全て含む場合は、詳しさの違いとして一致に数える。

    質問文に含まれる数字は、答えが反復しても主張の食い違い
    には数えない（question_numbers として照合から除く）。
    数字が一致している時は、数字を除いた残りでも比べる
    （「92」と「23かける4は92です」を一致として扱うため）。
    """
    na = _drop_question_numbers(extract_numbers(a_text),
                                question_numbers)
    nb = _drop_question_numbers(extract_numbers(b_text),
                                question_numbers)
    if na and nb and not number_sets_match(na, nb):
        return False
    if na and nb and number_sets_match(na, nb):
        ra = re.sub(r"[0-9]", "", _normalize(a_text))
        rb = re.sub(r"[0-9]", "", _normalize(b_text))
        if not ra or not rb:
            return True
        # 数字が一致している時は、残りの文章の重なりだけで見る
        # （要点の塊の判定は、数字のない短い答え同士の経路で使う）
        return similarity(ra, rb) >= 0.25
    if similarity(a_text, b_text) < AGREE_THRESHOLD:
        return False
    if len(_normalize(a_text)) <= 24 and len(_normalize(b_text)) <= 24:
        ca, cb = _chunks(a_text), _chunks(b_text)
        if ca and cb and not (_chunks_cover(ca, cb)
                              or _chunks_cover(cb, ca)):
            return False
    return True


_ENTITY_SPLIT_RE = re.compile(r"[はが、,]")
_ENTITY_END_RE = re.compile(
    r"(です|ます|でした|である|だった|だ|です。|。)$")

# 最上級の答えが名指しする対象の形（〜湖・〜山・〜川・〜島・
# 〜海・〜岳で終わる固有名）。v0.9.3 の照合の追加で使う。
_SUPERLATIVE_ENTITY_RE = re.compile(
    r"[\u4e00-\u9fffァ-ヶー・]{1,12}?(?:湖|山|川|島|海|岳)")


def _answer_entity(text):
    """短い答えの中心の名詞（最後の「は」の先の、最長の名詞の
    連なり）。「日本の首都は東京です」→「東京」。
    取れなければ空文字（その場合は追加の照合をしない）。
    """
    t = _ENTITY_END_RE.sub("", (text or "").strip())
    parts = [p for p in _ENTITY_SPLIT_RE.split(t) if p.strip()]
    if not parts:
        return ""
    runs = _CHUNK_RE.findall(parts[-1])
    if not runs:
        return ""
    return max(runs, key=len)


def superlative_entity_mismatch(candidate, question):
    """最上級の質問で、答えが名指しした対象が出典に無いか。

    答えの最初の文の最後の名指し（〜湖・〜山 等で終わる
    固有名）が、候補の出典本文のどこにも無ければ True。
    最上級でない質問、出典が無い候補、名前が取れない答え
    では False（=この理由では落とさない）。v0.9.3 の追加。
    """
    if not question or not _families_in(question):
        return False
    sources = candidate.get("sources", [])
    pool = "\n".join(s.get("text", "") for s in sources
                     if s.get("text"))
    if not pool:
        return False
    text = (candidate.get("text", "") or "").strip()
    if not text:
        return False
    first = re.split(r"[。\n]", text)[0]
    named = _SUPERLATIVE_ENTITY_RE.findall(first)
    # 最初の文の最後の名指しが、答えの対象のはず
    # （「日本で一番大きい湖は〜湖です」の形）。
    return bool(named) and named[-1] not in pool


def passes_grounding(candidate, question_numbers=frozenset(),
                     question=""):
    """出典との照合: 答えの数値が全て出典本文に在るか。

    出典本文が無い（題だけ）候補は照合できないため、照合対象外
    として False を返す（=照合で確定はできない）。
    質問文の数字の反復は照合の対象から除く。
    数値を含まない答えは、出典本文との内容の重なりが少しでも
    あれば照合を通ったものとする。

    question が渡された時は、主題の確認もする（v0.7.0）:
    候補の出典のどれも質問の主題に合っていなければ、主題を
    取り違えた材料による答えとして、照合を通ったものとしない。
    材料を使う側（capsule_source／routes）の歯止めと合わせた
    二重の備え。主題が定まらない質問では従来どおり。
    """
    sources = candidate.get("sources", [])
    if question and sources:
        from .fields import source_on_topic
        if not any(source_on_topic(question, s) for s in sources):
            return False
    texts = [s.get("text", "") for s in sources]
    pool = "\n".join(t for t in texts if t)
    if not pool:
        return False
    nums = _drop_question_numbers(
        extract_numbers(candidate.get("text", "")), question_numbers)
    if nums:
        pool_nums = extract_numbers(pool)
        # 数値の表記差（3776 対 3775.56 等）は、出典に在るものとする
        if not all(any(numbers_equivalent(n, p) for p in pool_nums)
                   for n in nums):
            return False
        # v0.9.3 の追加: 最上級の質問では、答えの最初の文が
        # 名指しする対象（〜湖・〜山 等の固有名）が出典本文に
        # 在る事も確かめる。数値だけ出典と一致していても、
        # 名前が作り話の答えがあった（材料の数値を借りて、
        # 実在しない湖の名前を名指しした実測）。名前が取れない
        # 答え・最上級でない質問では従来どおり数値だけを見る。
        if superlative_entity_mismatch(candidate, question):
            return False
        return True
    if similarity(candidate.get("text", ""), pool) <= 0.0:
        return False
    # v0.8.0 の追加: 短い事実の答えでは、答えの中心の名詞
    # （最後の「は」で切った先の名詞）が、質問の主題・属性の
    # 語を含む出典の一文の中に在る事まで確かめる。似た語彙を
    # 使った作り話（「日本の最も深い湖は琵琶湖です」のような、
    # 主題の記事の語彙で組み立てた偽の主張。琵琶湖は出典に
    # 在るが「深い」と結び付いた文には無い）が、重なりが少し
    # あるだけで照合を通ってしまう事への対策。長い答え
    # （説明調の物）は従来どおり重なりで見る。
    text = candidate.get("text", "")
    if question and len(_normalize(text)) <= 24:
        entity = _answer_entity(text)
        if entity:
            from .fields import question_focus
            fam = _families_in(question)
            if fam:
                # 最上級の質問では、結び付ける語は属性の側だけに
                # する（主題の名詞「湖」は、どの文にも現れるため
                # 結び付けの証拠にならない）
                focus_words = set()
                for family in fam:
                    focus_words.update(_SUPERLATIVE_FAMILIES[family])
                    focus_words.update(
                        m for m, f in _MARKER_FAMILY.items()
                        if f == family)
            else:
                focus_words = set(question_focus(question))
            sentences = [s for s in re.split(r"[。\n]", pool) if s]
            hit = any(entity in s
                      and (not focus_words
                           or any(w in s for w in focus_words))
                      for s in sentences)
            if not hit:
                return False
    return True


def _disagreement(kind, cands):
    return {
        "kind": kind,
        "routes": [c["route"] for c in cands],
        "texts": {c["route"]: (c.get("text", "") or "")[:300]
                  for c in cands},
    }


# 「答えになっていない」候補の文面（材料が無い旨の辞退など）。
# 出典不要の種類（guard="relaxed"）では、辞退の文を候補から
# 外す（出典つきで辞退が返ると、従来の規則ではそれが採用されて
# しまっていた。12コア試行・開発第1段の実測）。
_REFUSAL_RE = re.compile(
    r"(分かりません|わかりません|分からない|知りません|"
    r"材料に(は)?(書かれて)?(い)?(ない|無い)|材料が(ありません|ない)|"
    r"記述はありません|記載はありません|書かれていません|"
    r"含まれていません|言及されていません|情報はありません|"
    r"お答え(できません|しかねます)|回答できません)")


# v0.8.0 の追加: 最上級の「属性の取り違え」の検出。
# 質問が「一番深い湖」と聞いているのに、材料にある別の最上級
# （「日本最大の湖」）を写しただけの文は、その質問への答えに
# なっていない。辞退と同じく「答えていない文」として、候補
# から外すための判定。属性の語と、その最上級の言い回しの対応。
_SUPERLATIVE_FAMILIES = {
    "深": ("深い", "浅い"), "大": ("大きい", "小さい"),
    "高": ("高い", "低い"), "広": ("広い", "狭い"),
    "長": ("長い", "短い"), "重": ("重い", "軽い"),
    "速": ("速い", "遅い"), "多": ("多い", "少ない"),
    "新": ("新しい", "古い"), "強": ("強い", "弱い"),
}
_SUPERLATIVE_MARKER_RE = re.compile(
    r"(最も|一番|第一位|最大|最高|最深|最長|最小|最低|最速|最遅|"
    r"最重|最軽|最広|最狭|最古|最新)")
_MARKER_FAMILY = {"最大": "大", "最高": "高", "最深": "深",
                  "最長": "長", "最小": "大", "最低": "高",
                  "最速": "速", "最遅": "速", "最重": "重",
                  "最軽": "重", "最広": "広", "最狭": "広",
                  "最古": "新", "最新": "新"}


def _families_in(text, window_after=6):
    """文中の最上級の言い回しが、どの属性の物かを返す。"""
    families = set()
    for m in _SUPERLATIVE_MARKER_RE.finditer(text or ""):
        marker = m.group(1)
        if marker in _MARKER_FAMILY:
            families.add(_MARKER_FAMILY[marker])
            continue
        window = (text or "")[m.end():m.end() + window_after]
        for family, words in _SUPERLATIVE_FAMILIES.items():
            if any(w in window for w in words):
                families.add(family)
    return families


_SCOPE_RE = re.compile(
    r"(世界|日本|国内)(?:で)?(?:最も|一番|最大|最高|最深|最長|第一位)"
    r"|(世界|日本)一(?=[ぁ-んァ-ヶ一-龥])")


def _scopes_in(text):
    """文中の最上級に付く範囲（世界／日本／国内）の集合。"""
    out = set()
    for m in _SCOPE_RE.finditer(text or ""):
        out.add(m.group(1) or m.group(2))
    return out


def answer_superlative_mismatch(text, question):
    """答えが、質問と違う属性・範囲の最上級を述べているか。

    質問が最上級で聞いていない場合、答えに最上級の言い回しが
    無い場合、属性・範囲が重なる場合は、取り違えとはしない。
    範囲の取り違え（「世界で一番大きい湖」に「日本最大の湖」）
    も、属性の取り違えと同じく、質問への答えになっていない
    文として扱う（v0.8.0 の追加実測から）。
    """
    if not question:
        return False
    asked = _families_in(question)
    if not asked:
        return False
    answered = _families_in(text)
    if answered and not (answered & asked):
        return True
    asked_scope = _scopes_in(question)
    answered_scope = _scopes_in(text)
    if asked_scope and answered_scope and not (answered_scope & asked_scope):
        return True
    return False


def is_refusal(text):
    """候補の本文が「答えられなかった」旨の辞退かどうか。

    本文全体への検索（従来の判定）。文単位の判定は
    refusal_profile を使う（v0.9.2）。
    """
    t = (text or "").strip()
    if not t:
        return True
    return bool(_REFUSAL_RE.search(t))


_SENTENCE_SPLIT_RE = re.compile(r"[^。！？\n]*[。！？\n]|[^。！？\n]+$")


def split_sentences(text):
    """本文を文（。！？と改行で区切る）へ分ける。"""
    t = (text or "").strip()
    if not t:
        return []
    parts = []
    for m in _SENTENCE_SPLIT_RE.finditer(t):
        s = m.group(0).strip()
        if s:
            parts.append(s)
    return parts or [t]


def refusal_profile(text):
    """文単位の辞退判定（v0.9.2）。

    候補の本文を文に分け、辞退の言い回しを含む文と、実質の
    答えの文を仕分ける。戻り値:
      {"pure": 辞退の文だけで出来ているか,
       "substantive": 辞退の文を除いた実質の部分,
       "refusal_sentences": 辞退の文の列,
       "kept_sentences": 実質の文の列}

    v0.9.0／v0.9.1 の実測で、生成文の一部（留保や「正確には
    分かりません」のような文）に辞退の言い回しが含まれるだけ
    で、出典つきの正しい候補全体が辞退として落ちる例が繰り返し
    確認された。全文への一括判定では、実質の答えを含む候補まで
    落としてしまうため、文単位に分けた。辞退の文だけで出来た
    候補は、従来どおり純粋な辞退として扱う。
    """
    sentences = split_sentences(text)
    refusal = [s for s in sentences if _REFUSAL_RE.search(s)]
    kept = [s for s in sentences if not _REFUSAL_RE.search(s)]
    substantive = "".join(kept).strip()
    return {"pure": not substantive, "substantive": substantive,
            "refusal_sentences": refusal, "kept_sentences": kept}


def _candidate_note(route, reason, text):
    return {"route": route, "reason": reason,
            "text": (text or "")[:200]}


def _separate_refusals(ok, result):
    """辞退の候補の仕分け（v0.9.2、文単位）。

    - 辞退の文だけで出来た候補（純粋な辞退）は、従来どおり
      対象から外す。
    - 実質の答えの文と辞退の文が混ざった候補は、辞退の文を
      除いた実質の部分を本文として残し、出典照合へ進める。
    外した候補も、本文を整えた候補も、理由つきで結果の
    dropped／trimmed と checks へ残す（消したり、無かった
    事にしたりしない。諸法実相から引いた設計原則、設計書
    4.11節）。
    """
    effective, refused, trimmed = [], [], []
    for c in ok:
        prof = refusal_profile(c.get("text"))
        if prof["pure"]:
            refused.append(c)
            result["dropped"].append(_candidate_note(
                c["route"], "辞退（答えていない文のみの候補）",
                c.get("text")))
        elif prof["refusal_sentences"]:
            c2 = dict(c)
            c2["text"] = prof["substantive"]
            effective.append(c2)
            trimmed.append(c)
            result["trimmed"].append(_candidate_note(
                c["route"],
                "辞退の文 %d 件を除き、実質の答えの部分で照合する"
                % len(prof["refusal_sentences"]), c.get("text")))
        else:
            effective.append(c)
    if refused:
        result["checks"].append(
            "辞退の候補 %d 件を対象から外した" % len(refused))
    if trimmed:
        result["checks"].append(
            "辞退の文を含む候補 %d 件は、実質の答えの部分で照合する"
            % len(trimmed))
    return effective


def _clusters(cands, question_numbers):
    """候補を「一致」の塊（クラスタ）に分ける。

    先頭の候補と一致する物を同じ塊にする貪欲な分け方。塊の中の
    代表（最初の候補）との一致で判定するため、意味の完全な
    同一は保証しない（agree と同じ限界）。
    """
    clusters = []
    for cand in cands:
        placed = False
        for cluster in clusters:
            if agree(cluster[0]["text"], cand["text"],
                     question_numbers):
                cluster.append(cand)
                placed = True
                break
        if not placed:
            clusters.append([cand])
    return clusters


def _integrate_relaxed(ok, result, kind, question_numbers, choose):
    """出典が要らない種類の質問への統合（経路の一致で答える）。

    進め方:
      1. 辞退の文（材料が無い等）は候補から外す。
      2. 出典のある候補同士が一致すれば、従来どおり出典側を採る。
      3. 定まらなければ、出典の有無を問わず「一致の塊」を作り、
         一番大きい塊（2件以上）の代表を採る。同数なら出典の
         ある候補を含む塊、次に経路の順序で決める。
      4. 塊が作れない時は、あいさつ等（greeting）だけ最初の
         候補を採る（会話の入口は、どの応答でも成り立つため）。
         計算・基礎常識で塊が無いのは本当の食い違いなので、
         「分からない」に倒す。
    """
    effective = _separate_refusals(ok, result)
    if not effective:
        result["basis"] = ("全ての経路が答えられなかった"
                           "（出典不要の種類でも、辞退のみ）")
        return result
    sourced = [c for c in effective if c.get("sources")]
    if len(sourced) >= 2 and all(
            agree(sourced[0]["text"], c["text"], question_numbers)
            for c in sourced[1:]):
        result["checks"].append(
            "守り（出典不要の種類）: 出典のある候補が一致")
        return choose(sourced[0], "出典あり（複数が一致）")
    if len(effective) == 1:
        return choose(effective[0],
                      "出典不要の種類（単独の経路の答え）")
    clusters = _clusters(effective, question_numbers)
    clusters.sort(key=lambda cl: (
        -len(cl), 0 if any(c.get("sources") for c in cl) else 1))
    best = clusters[0]
    if len(best) >= 2:
        result["checks"].append(
            "守り（出典不要の種類）: 経路の一致 %d 件で採用" % len(best))
        return choose(best[0],
                      "出典不要の種類（経路の一致 %d 件）" % len(best))
    result["disagreements"].append(_disagreement(
        "出典不要の種類での経路の食い違い", effective))
    if kind == "greeting":
        result["checks"].append(
            "守り（出典不要の種類）: あいさつのため最初の応答を採用")
        return choose(effective[0],
                      "出典不要の種類（あいさつ。最初の応答）")
    result["basis"] = ("出典不要の種類でも、経路の答えが一致しない"
                       "ため分からない")
    return result


def integrate(candidates, route_order=None, question_numbers=frozenset(),
              guard="strict", kind=None, question=""):
    """候補の列を1つの答えへ統合する。

    返す辞書:
      {"answer": 本文 or None, "basis": 根拠の説明,
       "chosen_route": 採用した経路 or None,
       "sources": 採用した候補の出典,
       "disagreements": [食い違いの記録],
       "checks": 点検の記録}
    answer が None の時は「分からない」に倒れた事を表す。

    guard: "strict"（既定。出典確認が要る質問への従来の規則）か
           "relaxed"（出典が要らない種類の質問。経路の一致で
           答える）。kind は fields.question_kind の種類キー。
    question: 採用の整え（shape）に使う質問文。
    """
    order = list(route_order or [c["route"] for c in candidates])
    ok = [c for c in candidates
          if c.get("status") == "ok" and (c.get("text") or "").strip()]
    ok.sort(key=lambda c: order.index(c["route"])
            if c["route"] in order else 99)
    result = {"answer": None, "basis": "", "chosen_route": None,
              "sources": [], "disagreements": [], "checks": [],
              "dropped": [], "trimmed": []}
    if not ok:
        result["basis"] = "全ての経路が答えられませんでした"
        return result

    def choose(cand, basis):
        shaped, note = shape_answer(cand["text"], question)
        notes = [note] if note else []
        if not has_complete_sentence(shaped):
            # 採用文が断片のまま（完結した文が無い）なら、その
            # 候補自身の出典本文から、質問に関係する完結した文を
            # 取り出して整える。出典の範囲の抽出であり、新しい
            # 内容は作らない。取り出せなければ元の断片のまま。
            pool = "\n".join(s.get("text", "")
                             for s in cand.get("sources", [])
                             if s.get("text"))
            if pool:
                alt, _ = shape_answer(pool, question, extract=True)
                if alt != pool and has_complete_sentence(alt):
                    shaped = alt
                    notes.append("採用文が断片のため、出典本文から"
                                 "完結した文を抽出")
        if notes:
            result["checks"].append("採用の整え: %s" % "／".join(notes))
        result["answer"] = shaped
        result["basis"] = basis
        result["chosen_route"] = cand["route"]
        result["sources"] = cand.get("sources", [])
        return result

    if guard == "relaxed":
        return _integrate_relaxed(ok, result, kind,
                                  question_numbers, choose)

    # 辞退の候補は答えとして扱わない（v0.8.0）。材料が無い旨の
    # 辞退（「材料に記載はありません」等）が出典つきで返ると、
    # 従来は出典照合を通った扱いでその文がそのまま採用され、
    # 実質的に答えていない文が答えになっていた（フランスの
    # 首都の実測）。辞退は候補から外し、残りの候補で従来どおり
    # 統合する。全て辞退なら「分からない」に倒す。
    # v0.9.2: 判定を文単位にした（_separate_refusals）。実質の
    # 答えの文を含む候補は、辞退の文を除いた部分で照合へ進める。
    ok = _separate_refusals(ok, result)
    if not ok:
        result["basis"] = ("全ての経路が答えられなかった"
                           "（辞退のみ）")
        return result

    # 最上級の属性を取り違えた答えも、答えていない文として
    # 候補から外す（v0.8.0 の追加。「一番深い湖」に「最大の湖」
    # を返す実測への対策。属性が重なる答えは従来どおり扱う）
    mismatched = [c for c in ok
                  if answer_superlative_mismatch(c.get("text"),
                                                  question)]
    if mismatched:
        result["checks"].append(
            "最上級の属性が質問と違う候補 %d 件を対象から外した"
            % len(mismatched))
        for c in mismatched:
            result["dropped"].append(_candidate_note(
                c["route"], "最上級の属性・範囲が質問と違う",
                c.get("text")))
        ok = [c for c in ok if c not in mismatched]
        if not ok:
            result["basis"] = ("全ての経路が、質問と違う属性の"
                               "最上級を答えたため分からない")
            return result

    sourced = [c for c in ok if c.get("sources")]
    plain = [c for c in ok if not c.get("sources")]

    if sourced:
        # 出典なし側と食い違う場合は記録（採用は出典側）
        for p in plain:
            if not any(agree(p["text"], s["text"], question_numbers) for s in sourced):
                result["disagreements"].append(_disagreement(
                    "出典のある答えと出典の無い答えの食い違い", sourced + [p]))
        if len(sourced) == 1:
            cand = sourced[0]
            if passes_grounding(cand, question_numbers, question):
                result["checks"].append("出典照合: 数値・内容が出典と一致")
                return choose(cand, "出典あり（照合済み）")
            if superlative_entity_mismatch(cand, question):
                # v0.9.3: 名指しした対象が出典に無い事が
                # はっきりした候補は、「照合は未確定」の
                # 扱いでも採用しない（作り話の名前の実測
                # への対策）。照合が「確かめられなかった」
                # だけの候補は、従来どおり未確定と明記して
                # 採用する（断片の整え等の既存の働きを保つ）。
                result["checks"].append(
                    "出典照合: 名指しした対象が出典に無い")
                result["basis"] = ("出典のある答えが名指しする"
                                   "対象が出典に無いため分からない")
                return result
            result["checks"].append("出典照合: 出典本文で照合できず")
            return choose(cand, "出典あり（単独の出典。照合は未確定）")
        # 出典あり同士
        if all(agree(sourced[0]["text"], c["text"], question_numbers)
               for c in sourced[1:]):
            if not question:
                return choose(sourced[0], "出典あり（複数が一致）")
            # 質問が分かる時は、一致した候補にも出典照合を通す
            # （v0.7.0）。全経路が同じ材料を共有する形では、
            # 主題を取り違えた材料でも「一致」してしまうため。
            grounded_agree = [c for c in sourced
                              if passes_grounding(c, question_numbers,
                                                  question)]
            if grounded_agree:
                return choose(grounded_agree[0],
                              "出典あり（複数が一致）")
            result["checks"].append(
                "出典照合: 一致した出典つき候補が照合を通らなかった")
            result["basis"] = ("出典のある答え同士は一致したが、"
                               "出典照合を通らないため分からない")
            return result
        result["disagreements"].append(_disagreement(
            "出典のある答え同士の食い違い", sourced))
        grounded = [c for c in sourced
                    if passes_grounding(c, question_numbers, question)]
        result["checks"].append(
            "出典照合: 通った候補 %d 件" % len(grounded))
        if len(grounded) == 1:
            return choose(grounded[0],
                          "出典あり（食い違いの中で照合を通った1件）")
        result["basis"] = ("出典のある答え同士が食い違い、"
                           "照合でも1つに定まらないため分からない")
        return result

    # 出典なし同士: 全一致の時だけ出す（多数決にしない）
    if len(ok) == 1:
        return choose(ok[0], "出典なし（単独の経路。照合の相手なし）")
    if all(agree(ok[0]["text"], c["text"], question_numbers) for c in ok[1:]):
        return choose(ok[0], "出典なし（全ての経路が一致）")
    result["disagreements"].append(_disagreement(
        "出典の無い答え同士の食い違い", ok))
    result["basis"] = ("出典の無い答え同士が食い違うため分からない"
                       "（多数決では決めない）")
    return result


__all__ = ["integrate", "agree", "similarity", "extract_numbers",
           "passes_grounding", "AGREE_THRESHOLD",
           "numbers_equivalent", "number_sets_match", "is_refusal",
           "refusal_profile", "split_sentences"]
