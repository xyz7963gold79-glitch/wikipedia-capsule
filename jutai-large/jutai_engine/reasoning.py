# -*- coding: utf-8 -*-
"""思考推論エンジン：十諦論演算エンジンの上に「段階を踏んで考える」
進め方を置く層。

経緯：
- 第1段（2026-12-17）：代表の指示「思考推論エンジンとして、十諦論
  アーキテクチャエンジン関連他を開発しましょう」を受け、既存の演算
  エンジン（JutaiEngine v0.5.0）と十識エンジン（jushiki v0.1.0）の
  上に実装した。設計は 思考推論エンジン設計書.md。
- 第2段（2026-12-17）：第1段の「改善を求める点」への対応として、
  世界カプセル併用の前提集め／小問いの自動分解／点検層の指摘による
  段のやり直し／台帳の抜粋形、を足した。
- 第3段（2026-12-17）：第2段の「改善を求める点」への対応として、
  小問いの重なり寄せ／カプセル引きの問い全体で1回化／軽い土台の
  設定（点検・清浄）／最終結論の完結性の仕上げ／点検の指摘を次の
  試行へ渡すやり直し、を足した。新規パーツは「新規パーツ」の節。
- 第4段（2026-12-17）：代表の方針「メガクラウドソフトウェア
  エンジン関連として、多連装型思考推論エンジンとして、速度アップ
  を図る」を受け、多連装型へ構成し直した。段ごとの土台の振り分け
  （stage_providers）と、独立に進められる処理の並列実行（世界
  カプセル引き∥自動分解、受け取り∥前提集め）である。連装の構成
  は、代表の指定により6コア（五蘊・蔵・三諦・点検・清浄・根本。
  CORES を参照）とする。
- 第5段（2026-12-17）：第4段の「改善を求める点」への対応として、
  コアごとの所要時間の記録（結果の timings）／複数社の無料枠への
  振り分けの既定の組（fleet_stage_providers）／世界カプセル引き
  （AIS API）への再試行（間を置いて1回）を足した。
- 第6段（2026-12-17）：代表の決定「振り分け直しと明朝の測り直し」
  を受け、既定の組で Gemini に寄っていた3コア（五蘊・蔵・根本）を
  他社の無料枠へ振り分け直した。既定の組から Gemini を外し、
  Groq・OpenRouter・NVIDIA の3社へ各2コアずつ分散させる形に
  した。実モデルでの測定は行わず、明朝に別途実施する。
- 第7段（2026-12-17）：代表の指示「自分達で土台を賄う設計」と
  「その上で、試験しましょう」を受け、自前土台設計書
  （~/workspace/your_files/思考推論エンジン・自前土台設計-2026-12-17/）
  の第4節に沿って、フェイルオーバー（土台が制限・接続不能・
  時間超過で失敗した時に、段の試行を次の候補の土台で回し直す
  切り替え）を実装した。候補の列は土台の名前ごとに定め、
  最後は手元の小さなモデル（local）へ逃がす。切り替えの事実は
  結果の fleet["failover"] に必ず残す。既定では無効で、
  reason(failover=True) または生成時の failover=True で有効に
  する（既存の動きを壊さないため）。

位置づけ：本エンジンの開発は、クウタル技術工学（多重多層圧縮処理
技術工学）による開発として位置づける。分類は多重多層圧縮処理技術
工学（情報処理工学の一分野）。あわせて本エンジンは、クウタル・
メガクラウドの多連装型の考え方で構成する「メガクラウドソフト
ウェアエンジン関連」の一員である。

進め方（設計書の定義。新しい層の役割は作っていない）：
- 前提は蔵（第8識）から引く。出どころは、蔵の材料（内の蔵／世界
  カプセル）／呼び出し側の材料／前段の結論。引いた前提はすべて
  「前提の台帳」に記録し、台帳に無い事を根拠として示さない。
  世界カプセルから引いた前提には、出典（記事名／データベース／
  DOI）を台帳に明記する。
- 推論は「段」の列で進む。1段＝既存エンジンの一巡
  （perceive→answer）。段の結論は、次の段の前提になる。
- 小問いの自動分解（decompose=True）は、推論層の段立ての手続きで
  ある。五蘊の「行」（答えの向きの形成）を手がかりとして土台に
  小問いへの分解を委ね、取れた小問いだけを段にする。分解できな
  ければ、問い全体を1段として扱う（無理に段は作らない）。
- 点検（第7識）の指摘が出た段は、段をやり直す（retry_on_check）。
  第3段から、やり直しは上限2回で、指摘の内容を次の試行の材料と
  して渡し、同じ指摘が繰り返されたらその時点で止める。やり直して
  も指摘が残れば、その事を段の記録に残す。
- 前提が一つも引けない問いには推論を始めず「分からない」を返す
  （蔵層と pipeline の従来の線引きと同じ）。
- 途中で段の結論が出なければ、そこで止めて incomplete と記録し、
  それまでの結論は「途中までの結論」として区別する。
- 結論には根拠（前提の台帳と段ごとの記録）を必ず添える。出典は
  最終の結論にだけ付ける（中間の段の結論には混ぜない）。出典は、
  呼び出し側が渡した物か、世界カプセルの前提から得た物を使う。

根本式は代表の定式 {(0~∞)×Χ}≦∞ = Ζ、Ζ=(0~∞) に従う。推論全体は、
問いと前提の全体（0~∞）を段の列で変換し、結論 Ζ として閉じる形
として読む。
"""
import copy
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

try:
    from .engine import JutaiEngine
    from .jushiki import build_trace
except ImportError:  # jutai-large を道に入れて直接読む場合
    from jutai_engine.engine import JutaiEngine
    from jutai_engine.jushiki import build_trace

import pipeline as _pipeline
import providers as _providers
from layers import capsule as _capsule_layer
from layers import kura as _kura_layer

VERSION = "0.8.0"

UNKNOWN_ANSWER = "分からない"
DEFAULT_MAX_STEPS = 8
DEFAULT_LEDGER_EXCERPT_CHARS = 300
# 点検の指摘によるやり直しの上限（第3段で1回から2回へ広げた。
# ただし同じ指摘が繰り返されたら、その時点で止める）
DEFAULT_MAX_CHECK_RETRIES = 2
# 小問いの重なり寄せ：文字2-gramの重なり（Jaccard）がこの値以上か、
# 一方が他方を含む時、重なりとみなして寄せる。閾値は、短い小問い
# （例：「小問いA」「小問いB」）では共通の言い回しだけで重なりが
# 過大に出るため、0.6 とした（実測で調整）
MERGE_SIMILARITY_THRESHOLD = 0.6
# 文の終わりとみなす末尾の文字（最終結論の完結性の判定に使う）
SENTENCE_ENDERS = "。．.!！?？」』）】…"
# 世界カプセル引き（AIS API）が取得エラーで引けなかった時、再試行
# までに置く間（秒）と、再試行の上限（1回）。第5段で入れた。
CAPSULE_RETRY_DELAY = 2.0
CAPSULE_MAX_RETRIES = 1

SOURCE_KURA = "蔵（第8識）"
SOURCE_CAPSULE = "世界カプセル（第8識）"
SOURCE_CALLER = "呼び出し側"
SOURCE_CHECK_FEEDBACK = "点検（第7識）の指摘"

LEDGER_FULL = "full"
LEDGER_EXCERPT = "excerpt"

# 推論の段取り（メタデータ）。役割は既存の層の原文（engine の
# STAGES、jushiki の LAYERS）から写した物で、新しい役割は作らない。
# 最後の「結論と根拠」だけは識の層ではなく、推論層の記録の段取り
# である（設計書 3節）。
PROTOCOL = (
    {"step": "receive", "layer": "第1〜5識（入力層）", "name": "受け取り",
     "role": "相手の言葉を、決めつけず、そのまま受け取る"},
    {"step": "premises", "layer": "第8識（阿頼耶識・蔵層）", "name": "前提集め",
     "role": "知識と記録を蓄え、必要な時に取り出す。引けなければ「分からない」"},
    {"step": "reason", "layer": "第6識（処理層・三諦）", "name": "段の推論",
     "role": "空・仮・中の三諦で考え、下書きを作る"},
    {"step": "check", "layer": "第7識（末那識・点検層）", "name": "段の点検",
     "role": "自我の偏りを点検し、外す"},
    {"step": "purify", "layer": "第9識（阿摩羅識・清浄層）", "name": "清浄",
     "role": "すべての存在に尊厳がある物差しで、答える前に最後の確かめをする"},
    {"step": "conclude", "layer": "第10識（無限識＝宇宙識・根本層）",
     "name": "段の結論",
     "role": "根本は「宇宙である事」と「事実である事」。段の結論として仕上げ、次の段の前提になる"},
    {"step": "grounds", "layer": "推論層の記録", "name": "結論と根拠",
     "role": "最後の段の結論を全体の結論とし、前提の台帳を根拠として添える"},
)


def protocol():
    """推論の段取り（メタデータ）を返す。"""
    return [dict(p) for p in PROTOCOL]


# 多連装型の構成（第4段、代表の指定で6コア）。
# コアは、土台を呼ぶ段（pipeline の STAGES と同じ6つ）に1つずつ
# 対応する。各コアの役割は、既存の枠組み（engine の STAGES と
# PROTOCOL）にある言葉の範囲で決めた物で、新しい役割は作らない。
# 入力層（第1〜5識）は土台を呼ばないため、五蘊コアの受け取りに
# 含める。推論層その物（段のつなぎ・前提の台帳・連装の統括）は
# コアではなく、連装全体の統括である（クウタル・メガクラウドの
# Fleet が Vault 群を束ねる形と同じ）。
CORES = (
    {"core": 1, "stage": "goun", "name": "五蘊コア",
     "layer": "第1〜5識（入力層）＋五蘊",
     "role": "相手の言葉を、決めつけず、そのまま受け取り、入力が経験として立ち上がる過程を明示する"},
    {"core": 2, "stage": "kura", "name": "蔵コア",
     "layer": "第8識（阿頼耶識・蔵層）",
     "role": "知識と記録を蓄え、必要な時に取り出す。引けなければ「分からない」。世界カプセルのタイトル候補も担う"},
    {"core": 3, "stage": "reason", "name": "三諦コア",
     "layer": "第6識（処理層・三諦）",
     "role": "空・仮・中の三諦で考え、下書きを作る。小問いの自動分解の段立ても担う"},
    {"core": 4, "stage": "check", "name": "点検コア",
     "layer": "第7識（末那識・点検層）",
     "role": "自我の偏りを点検し、外す"},
    {"core": 5, "stage": "purify", "name": "清浄コア",
     "layer": "第9識（阿摩羅識・清浄層）",
     "role": "すべての存在に尊厳がある物差しで、答える前に最後の確かめをする"},
    {"core": 6, "stage": "root", "name": "根本コア",
     "layer": "第10識（無限識＝宇宙識・根本層）",
     "role": "根本は「宇宙である事」と「事実である事」。全体とのつながりを保ち仕上げる。最終結論の完結性の仕上げも担う"},
)


def cores():
    """多連装型の6コア構成（メタデータ）を返す。"""
    return [dict(c) for c in CORES]


# 複数社の無料枠への振り分けの既定の組（第5段で新設、第6段で改訂）。
# 1社の無料枠の制限（429）に当たりにくくするため、段（＝コア）を
# 既存の接続で使える土台へ分散させる。
# 第5段の組は受け取り・蔵・根本の3コアが Gemini に寄っており、
# 第5段の実モデル測定では、Gemini の枠が尽きた状態で連装全体が
# 止まった。そのため第6段（代表の決定「振り分け直し」）では、
# 既定の組から Gemini を外し、Groq・OpenRouter・NVIDIA の3社へ
# 各2コアずつに振り分け直した。1社の枠が尽きても、残り2社の
# コアは進める形である（全段が1社に依存しない）。
# 割り当ての考え方：
# - 蔵・三諦は Groq（gpt-oss-20b）。前提集めのタイトル候補と
#   三諦の下書きは、応答の速さが効く段であるため。
# - 点検・根本は OpenRouter（gemma-4-31b-it:free）。この組で
#   使える無料モデルの中で最も大きいモデルであり、答えの仕上げ
#   （根本）を担わせる根拠はそこに置く。ただし、Gemini
#   （gemini-3.5-flash-lite）との仕上げの質の優劣は未確認であり、
#   無料枠は混雑時に遅くなりやすい点も含め、実測は明朝の
#   測り直しで確かめる事とする（第6段では測定を行っていない）。
# - 五蘊・清浄は NVIDIA（既定モデルは providers 側で定める）。
#   受け取りと清浄は比較的軽い段であるため。当初の
#   gemma-3-12b-it は 2026-12-17 の測り直しで chat が 404 を
#   返す事が判明し、providers の既定を qwen/qwen4-35b-a3b へ
#   変更した。
# Cloudflare は、本エンジンの土台登録では生成用ヘルパーが無く
# 未接続のままである（providers の正直な線引き）ため、この組には
# 含めない。
FLEET_STAGE_PROVIDERS = {
    "goun": "nvidia",
    "kura": "groq",
    "reason": "groq",
    "check": "openrouter",
    "purify": "nvidia",
    "root": "openrouter",
}


def fleet_stage_providers():
    """複数社の無料枠への振り分けの既定の組を返す。

    reason(stage_providers=fleet_stage_providers()) の形で使う。
    """
    return dict(FLEET_STAGE_PROVIDERS)


# フェイルオーバーの候補の列（第7段、自前土台設計書 第4節）。
# 土台の名前ごとに、最初に使う土台→逃がし先→最終の逃がし先
# （local＝手元の小さなモデル。枠の制限が無く外部の都合で止まら
# ないため、自前で賄う設計の要として全ての列の最後に置く）を
# 定める。設計書 第3.1節の表はコアごとの列だが、実装では土台の
# 工場（名前→土台）が段を知らないため、土台の名前ごとの列として
# 実装した（設計との違いは設計書の第7段の節に明記する）。
FAILOVER_CHAINS = {
    "groq": ("groq", "openrouter", "nvidia", "local"),
    "openrouter": ("openrouter", "groq", "nvidia", "local"),
    "nvidia": ("nvidia", "groq", "openrouter", "local"),
    "gemini": ("gemini", "groq", "openrouter", "local"),
    "mistral": ("mistral", "groq", "openrouter", "local"),
    "local": ("local",),
}

# 尽きた土台を候補から外す時間（秒）の既定。設計書では「枠の回復が
# 見込める翌日まで」としたが、実装の第1歩では実行中のエンジンに
# 残る記録＋6時間の冷却として実装した（改善を求める点に記録）。
DEFAULT_FAILOVER_COOLDOWN = 6 * 3600


class FailoverProvider:
    """候補の列を持つ土台。失敗したら次の候補へ切り替える（第7段）。

    切り替えの発動条件は、土台の呼び出しの失敗（制限 RateLimited／
    接続不能 ProviderUnavailable／時間超過 TimeoutExpired 等の
    ProviderError 系）に限る。内容の質の問題では切り替えない
    （質は点検層と進化の仕組みの領分であり、切り替えで隠さない）。
    切り替えは生成1回（段の試行）単位で、途中で土台を混ぜない。
    切り替えた事実は shared の "switches" に残す。尽きた土台は
    shared の "exhausted"（名前→尽きた時刻）に記録し、冷却時間の
    間は候補から外す。候補が全て尽きている時は、列全体を試す
    （止まるよりは回す方を取る）。
    """

    def __init__(self, chain, factory, shared):
        self.chain = tuple(chain)
        self.name = self.chain[0]
        self._factory = factory
        self._shared = shared
        self._instances = {}
        first = self._instance(self.chain[0])
        self.default_model = getattr(first, "default_model", None)

    def _instance(self, name):
        if name not in self._instances:
            self._instances[name] = self._factory(name)
        return self._instances[name]

    def _is_exhausted(self, name):
        exhausted = self._shared.get("exhausted") or {}
        when = exhausted.get(name)
        if when is None:
            return False
        return (time.time() - when) < self._shared.get(
            "cooldown", DEFAULT_FAILOVER_COOLDOWN)

    def generate(self, prompt, model=None):
        candidates = [n for n in self.chain if not self._is_exhausted(n)]
        if not candidates:
            candidates = list(self.chain)
        last_error = None
        attempted = []
        for name in candidates:
            provider = self._instance(name)
            # モデルの指定は最初の土台への物として扱い、切り替え先
            # ではその土台の既定のモデルを使う
            use_model = model if name == self.chain[0] else None
            try:
                out = provider.generate(prompt, model=use_model)
            except (_providers.ProviderError, subprocess.TimeoutExpired,
                    TimeoutError) as e:
                last_error = e
                attempted.append(name)
                self._shared.setdefault("exhausted", {})[name] = time.time()
                nxt = (candidates[candidates.index(name) + 1]
                       if candidates.index(name) + 1 < len(candidates)
                       else None)
                self._shared.setdefault("switches", []).append({
                    "from": name, "to": nxt,
                    "reason": f"{type(e).__name__}: {e}"[:300],
                })
                continue
            if attempted:
                self._shared.setdefault("switches", []).append({
                    "from": attempted[-1], "to": name,
                    "reason": "切り替え先で生成できました",
                })
            return out
        raise last_error


def _shape_entry(entry, mode, excerpt_chars):
    """台帳の1件を、保持の形（全文／抜粋）に合わせて写す。

    抜粋形でも、段の推論に渡す材料その物は全文のままである（台帳は
    記録の形であり、材料を削る物ではない）。全文の字数は full_chars
    に残す。
    """
    shaped = dict(entry)
    text = shaped.get("text") or ""
    if mode == LEDGER_EXCERPT and len(text) > excerpt_chars:
        shaped["full_chars"] = len(text)
        shaped["text"] = text[:excerpt_chars] + "…"
        shaped["excerpt"] = True
    return shaped


def _check_issues_of(result):
    """一巡の結果から、点検層（第7識）の指摘の一覧を取り出す。"""
    ctx = getattr(result, "ctx", None) or {}
    return list(ctx.get("check_issues") or [])


# ---------- 新規パーツ（第3段、既存の枠組みの範囲で新規開発） ----------
#
# 1. 小問いの重なり寄せ（_merge_overlapping_steps とその部品）：
#    推論層の段立ての手続き。内の蔵が使う文字2-gramの一致の考え方を
#    段立てへ転用した物で、新しい層の役割は作っていない。
# 2. 最終結論の完結性の判定（_looks_truncated）：根本層（第10識）の
#    「仕上げる」働きの手続きとして、文の終わり方だけを見る物。
#    仕上げその物は _finish_conclusion が根本層の土台へ委ねる。

_COMPARE_STRIP = " \t\r\n、。,.？?！!・「」『』（）()【】"


def _normalize_for_compare(text):
    """重なり判定用に、空白と句読点を落とした形にする。"""
    return "".join(ch for ch in (text or "") if ch not in _COMPARE_STRIP)


def _bigrams(text):
    """文字2-gramの集合（内の蔵の文字2-gram一致と同じ考え方）。"""
    t = _normalize_for_compare(text)
    return {t[i:i + 2] for i in range(len(t) - 1)}


def _step_similarity(a, b):
    """2つの小問いの重なりの度合い（0.0〜1.0）。

    一方が他方を含む時は 1.0。そうでなければ文字2-gramの
    Jaccard（共通部分÷全体）。
    """
    na, nb = _normalize_for_compare(a), _normalize_for_compare(b)
    if not na or not nb:
        return 0.0
    if na in nb or nb in na:
        return 1.0
    ga, gb = _bigrams(a), _bigrams(b)
    if not ga or not gb:
        return 0.0
    return len(ga & gb) / len(ga | gb)


def _merge_overlapping_steps(steps, threshold=MERGE_SIMILARITY_THRESHOLD):
    """重なりの大きい小問いを寄せ、段を整える。(小問い, 記録) を返す。

    先に出た小問いを残し、重なる後の小問いは落とす。落とした分は
    記録（{"dropped", "kept", "similarity"}）に残す。
    """
    kept = []
    merged = []
    for step in steps:
        hit = None
        for other in kept:
            sim = _step_similarity(step, other)
            if sim >= threshold:
                hit = (other, sim)
                break
        if hit is None:
            kept.append(step)
        else:
            merged.append({"dropped": step, "kept": hit[0],
                           "similarity": round(hit[1], 3)})
    return kept, merged


def _looks_truncated(text):
    """文の途中で終わっているように見えるかを、末尾だけで判定する。

    文末の符号（。．.!！?？や閉じ括弧）で終わっていなければ、
    途中で切れた可能性があるとして True を返す。空文は対象外。
    """
    t = (text or "").strip()
    if not t:
        return False
    return t[-1] not in SENTENCE_ENDERS


@dataclass
class ReasoningStep:
    """推論の1段の記録。

    premises は前提の台帳の当該段の分（{"step", "source", "text"}、
    世界カプセルの前提には "citation" も付く）。
    trace はその段の一巡の十層トレース（jushiki.build_trace の形）。
    conclusion が None の段は、結論が出なかった段である。
    check_issues は最終試行の点検の指摘、check_retries は点検の
    指摘によるやり直しの回数、first_check_issues はやり直し前の
    指摘（やり直した場合のみ）。check_history は試行ごとの指摘の
    履歴（最初の試行を含む）、check_repeated_stop は同じ指摘が
    繰り返されたためやり直しを止めた時に True。
    timings は段ごとの所要時間（ミリ秒）の内訳（第5段）で、段の
    名前（goun／kura／reason／check／purify／root）から所要への対応。
    """
    index: int
    question: str
    premises: list = field(default_factory=list)
    conclusion: str = None
    unknown: bool = False
    trace: list = field(default_factory=list)
    check_issues: list = field(default_factory=list)
    check_retries: int = 0
    first_check_issues: list = None
    check_history: list = None
    check_repeated_stop: bool = False
    timings: dict = None

    def to_dict(self):
        return {
            "index": self.index,
            "question": self.question,
            "premises": self.premises,
            "conclusion": self.conclusion,
            "unknown": self.unknown,
            "trace": self.trace,
            "check_issues": self.check_issues,
            "check_retries": self.check_retries,
            "first_check_issues": self.first_check_issues,
            "check_history": self.check_history,
            "check_repeated_stop": self.check_repeated_stop,
            "timings": self.timings,
        }


@dataclass
class ReasoningResult:
    """思考推論エンジンの結果。to_dict() で JSON にできる形へ写せる。

    conclusion は完走した時だけ入る。unknown の時は「分からない」。
    incomplete の時は None で、途中までの結論は last_conclusion に
    区別して入る。premises は前提の台帳（全段分）。
    decomposition は段立ての出どころの記録（呼び出し側／自動／1段）。
    capsule は世界カプセル引きの記録（第3段から、問い全体で1回）。
    completion は最終結論の完結性の記録（判定したか／途中で終わって
    いたか／仕上げで直ったか）。stage_overrides は土台の振り分けが
    効いた段と土台名の記録（効いていない時は None）。
    fleet は多連装型の記録（第4段）：並列で回した処理の組と、
    段ごとの土台の振り分け（stage_providers）。
    timings は所要時間の記録（第5段）：全体（total_ms）、6コア
    ごとの合計（cores。各コアの段・名前・担った土台・所要）、
    推論の段ごとの内訳（steps）を持つ。
    """
    question: str
    conclusion: str = None
    steps: list = field(default_factory=list)
    premises: list = field(default_factory=list)
    unknown: bool = False
    incomplete: bool = False
    stop_reason: str = None
    last_conclusion: str = None
    citation: str = None
    elapsed_ms: int = None
    decomposition: dict = None
    capsule: dict = None
    completion: dict = None
    stage_overrides: dict = None
    fleet: dict = None
    timings: dict = None

    def to_dict(self):
        return {
            "question": self.question,
            "conclusion": self.conclusion,
            "steps": [s.to_dict() for s in self.steps],
            "premises": self.premises,
            "unknown": self.unknown,
            "incomplete": self.incomplete,
            "stop_reason": self.stop_reason,
            "last_conclusion": self.last_conclusion,
            "citation": self.citation,
            "elapsed_ms": self.elapsed_ms,
            "decomposition": self.decomposition,
            "capsule": self.capsule,
            "completion": self.completion,
            "stage_overrides": self.stage_overrides,
            "fleet": self.fleet,
            "timings": self.timings,
        }


class ReasoningEngine:
    """思考推論エンジン：段の列で段階を踏んで考える進め方を担う。

    engine には既存の演算エンジン（JutaiEngine）を渡す。渡さなければ、
    JutaiEngine と同じ引数で内部に作る。
    premise_source は前提の出どころ（質問文→材料の一覧を返す関数）で、
    既定は内の蔵（layers.kura.search_local）。
    capsule_provider は世界カプセル併用時の、タイトル候補を出す土台
    （土台オブジェクト／土台の名前／True＝蔵の段の土台を使う）。
    capsule_fetch はカプセル引きの取得関数の差し替え口。
    decomposer は小問いの自動分解の差し替え口（問い→小問いの一覧）。
    light_provider は、軽く済む段（既定は点検・清浄）に使う軽い土台
    の名前。設定しなければ従来どおり、エンジンの設定の土台を使う
    （既定の動きは壊さない）。light_stages で対象の段を変えられる。
    stage_providers は多連装型の土台の振り分け（第4段）：段の名前
    （goun／kura／reason／check／purify／root）から、土台の名前、
    または {"provider": 名前, "model": モデル} への対応。明示した
    段は light_provider より優先する。
    capsule_retry_delay は、世界カプセル引き（AIS API）が取得
    エラーで引けなかった時に、再試行（1回）までに置く間（秒。
    第5段）。0 にすると間を置かずに再試行する。
    failover は、土台のフェイルオーバー（第7段）の既定の有効／
    無効。reason の引数で呼び出しごとに変えられる。既定は無効
    （既存の動きを壊さないため）。failover_cooldown は、尽きた
    土台を候補から外す時間（秒）。
    """

    def __init__(self, engine=None, *, premise_source=None, config=None,
                 config_path=None, provider_factory=None, kura_source=None,
                 capsule_fetch=None, capsule_provider=None,
                 capsule_model=None, decomposer=None,
                 light_provider=None, light_model=None,
                 light_stages=("check", "purify"),
                 stage_providers=None,
                 capsule_retry_delay=CAPSULE_RETRY_DELAY,
                 failover=False,
                 failover_cooldown=DEFAULT_FAILOVER_COOLDOWN):
        if engine is not None:
            self._engine = engine
        else:
            self._engine = JutaiEngine(
                config=config, config_path=config_path,
                provider_factory=provider_factory,
                kura_source=kura_source, capsule_fetch=capsule_fetch)
        self._premise_source = premise_source or _kura_layer.search_local
        self._capsule_fetch = capsule_fetch
        self._capsule_provider_spec = capsule_provider
        self._capsule_model = capsule_model
        self._capsule_provider_cache = None
        self._decomposer = decomposer
        self._light_provider = light_provider
        self._light_model = light_model
        self._light_stages = tuple(light_stages)
        self._stage_providers = dict(stage_providers) if stage_providers else {}
        self._capsule_retry_delay = capsule_retry_delay
        self._capsule_detail = None
        self._failover = failover
        self._failover_cooldown = failover_cooldown
        # 尽きた土台の記録（名前→尽きた時刻）。同じエンジンでの
        # 呼び出しをまたいで残る（第7段、自前土台設計書 第4.2節-4）
        self._exhausted_providers = {}

    @staticmethod
    def protocol():
        """推論の段取り（メタデータ）を返す。"""
        return protocol()

    @staticmethod
    def cores():
        """多連装型の6コア構成（メタデータ）を返す。"""
        return cores()

    # ---------- 世界カプセル併用 ----------

    def _capsule_provider(self):
        """カプセル併用に使う土台を解決する。未指定なら None。"""
        spec = self._capsule_provider_spec
        if spec is None:
            return None
        if self._capsule_provider_cache is not None:
            return self._capsule_provider_cache
        if spec is True:
            provider, model = _pipeline._stage_provider(
                self._engine.config, "kura", self._engine._factory)
            self._capsule_model = self._capsule_model or model
            provider = provider
        elif isinstance(spec, str):
            provider = self._engine._factory(spec)
        else:
            provider = spec
        self._capsule_provider_cache = provider
        return provider

    def _capsule_premise(self, sub_question):
        """世界カプセルから前提を1件引く。(台帳の1件, 出典) を返す。

        引けなければ (None, None)。引きの流れは layers.capsule の
        既存の物（タイトル候補→AIS API のタイトル引き）を使う。
        第5段：AIS API の取得エラーで引けなかった時は、間を置いて
        1回だけ引き直す（知識の不足＝記事が無い場合は、引き直して
        も結果は変わらないため再試行しない）。試行の記録（回数・
        再試行したか・切り分け・所要）は self._capsule_detail に
        残し、呼び出し側がカプセルの記録へ写す。
        """
        detail = {"attempts": 0, "retried": False, "diagnosis": None,
                  "ms": None}
        self._capsule_detail = detail
        provider = self._capsule_provider()
        if provider is None:
            return None, None
        t0 = time.time()
        result = None
        while True:
            detail["attempts"] += 1
            result = _capsule_layer.search_capsule(
                sub_question, provider, model=self._capsule_model,
                fetch=self._capsule_fetch)
            if result.get("status") == "found":
                break
            diagnosis = result.get("diagnosis") or ""
            detail["diagnosis"] = diagnosis
            if (detail["attempts"] <= CAPSULE_MAX_RETRIES
                    and "取得エラー" in diagnosis):
                # AIS API 側の一時不良の可能性がある時だけ引き直す
                detail["retried"] = True
                if self._capsule_retry_delay > 0:
                    time.sleep(self._capsule_retry_delay)
                continue
            break
        detail["ms"] = int((time.time() - t0) * 1000)
        if result is None or result.get("status") != "found":
            return None, None
        entry = {"source": SOURCE_CAPSULE,
                 "text": _capsule_layer.format_hit(result),
                 "citation": result["citation"]}
        return entry, result["citation"]

    # ---------- 小問いの自動分解 ----------

    def _auto_steps(self, question, max_steps):
        """問いを小問いへ自動で分ける。(小問いの一覧, 記録) を返す。

        分解は推論層の段立ての手続きであり、新しい層の役割は作ら
        ない。手がかりは五蘊の「行」（答えの向きの形成）で、分解
        その物は土台に委ね、「小問い：」の行だけを拾う。2つ以上に
        分けられなければ None を返し、呼び出し側は問い全体を1段
        として扱う。
        第3段：分解の後、重なりの大きい小問いを寄せて段を整える
        （_merge_overlapping_steps）。寄せた結果が1つ以下になれば、
        分けられなかった時と同じく1段として扱う。寄せの記録は
        decomposition の "merged" と "raw_count" に残す。
        第5段：分解にかかった所要（ミリ秒）を記録の "ms" に残す
        （段立ては三諦コアの担いであり、コア別の所要へ積む）。
        """
        t0 = time.time()
        steps_out, record = self._auto_steps_run(question, max_steps)
        record["ms"] = int((time.time() - t0) * 1000)
        return steps_out, record

    def _auto_steps_run(self, question, max_steps):
        if self._decomposer is not None:
            try:
                raw = self._decomposer(question) or []
            except Exception:
                raw = []
            steps = [str(s).strip() for s in raw
                     if str(s).strip() and str(s).strip() != question]
            record = {"mode": "auto",
                      "method": "呼び出し側の分解器（差し替え口）"}
            return self._finish_auto_steps(steps, record, max_steps)

        gyou = None
        try:
            ctx = self._engine.perceive(question)
            gyou = (ctx.get("goun_stages") or {}).get("行")
        except Exception:
            gyou = None
        provider, model = _pipeline._stage_provider(
            self._engine.config, "reason", self._engine._factory)
        hint = (f"五蘊の「行」で形作られた答えの向き：{gyou}\n"
                if gyou else "")
        prompt = (
            "次の問いを、順に答えていけば元の問いに答えられる小問いへ、"
            f"最大{max_steps}個まで分けてください。答えや説明は書かず、"
            "小問いだけを「小問い：」で始まる行で、1行に1つずつ出力"
            "してください。分けられない時は、問いをそのまま1行だけ"
            "出力してください。\n"
            f"{hint}問い：{question}"
        )
        text = provider.generate(prompt, model=model)
        steps = []
        for line in (text or "").splitlines():
            line = line.strip()
            if line.startswith("小問い"):
                sub = line[len("小問い"):].lstrip("：:").strip()
                if sub and sub != question and sub not in steps:
                    steps.append(sub)
        record = {"mode": "auto",
                  "method": "五蘊の「行」を手がかりに、土台へ段立てを委ねた",
                  "goun_gyou": gyou}
        return self._finish_auto_steps(steps, record, max_steps)

    @staticmethod
    def _finish_auto_steps(steps, record, max_steps):
        """分解で得た小問いへ重なり寄せを効かせ、(一覧, 記録) を返す。"""
        merged_steps, merged = _merge_overlapping_steps(steps)
        record = dict(record, raw_count=len(steps), merged=merged,
                      count=len(merged_steps))
        if len(merged_steps) >= 2:
            return merged_steps[:max_steps], record
        return None, record

    # ---------- 前提集め ----------

    def _gather_premises(self, index, sub_question, *, caller_premises,
                         prev_conclusion, capsule_entry=None):
        """1段分の前提を集める。出どころを明示して台帳の形にする。

        戻り値は (台帳の1件の一覧, カプセルの出典または None)。
        台帳の1件の text は全文である（抜粋形への写しは記録の段で
        行い、材料その物は削らない）。
        capsule_entry は、問い全体で1回だけ引いた世界カプセルの前提
        （(台帳の1件, 出典) または None。第3段）。第1段の前提として
        配る（段のつながりで後の段へは前段の結論として伝わる）。
        """
        gathered = []
        if index == 1 and caller_premises:
            for text in caller_premises:
                gathered.append({"step": index, "source": SOURCE_CALLER,
                                 "text": text})
        if prev_conclusion:
            gathered.append({
                "step": index,
                "source": f"前段の結論（第{index - 1}段）",
                "text": prev_conclusion})
        for hit in self._premise_source(sub_question) or []:
            gathered.append({"step": index, "source": SOURCE_KURA,
                             "text": hit})
        capsule_citation = None
        if index == 1 and capsule_entry is not None:
            entry, citation = capsule_entry
            if entry is not None:
                gathered.append(dict(entry, step=index))
                capsule_citation = citation
        return gathered, capsule_citation

    # ---------- 最終結論の完結性（根本層の仕上げ） ----------

    def _finish_conclusion(self, question, text):
        """文の途中で終わった最終結論を、根本層の仕上げで閉じる。

        根本層（第10識）の役割は「全体とのつながりを保ち仕上げる」
        であり、その範囲の手続きである。新しい内容は足させず、
        切れた文を閉じる事だけを土台へ委ねる。土台が空を返した
        時は None を返し、呼び出し側は元の文をそのまま使う。
        """
        provider, model = _pipeline._stage_provider(
            self._engine.config, "root", self._engine._factory)
        prompt = (
            "次は、ある問いへの答えの文ですが、文の途中で終わって"
            "います。根本層の仕上げとして、新しい内容を足さず、"
            "途中で切れた文を閉じて、文として完結させてください。"
            "決まり：根本は「宇宙である事」と「事実である事」で、"
            "あらゆる存在はこの共通項目として同じ／すべての存在に"
            "尊厳がある事を物差しにする／分からない事は、分からない"
            "と正直に言う。\n"
            f"問い：{question}\n答えの文：{text}\n完結させた答え："
        )
        out = provider.generate(prompt, model=model)
        if out and out.strip():
            return out.strip()
        return None

    # ---------- 推論 ----------

    def _build_stage_overrides(self, stage_providers_arg, light_provider_arg):
        """土台の振り分けを確定する。(設定への上書き, 記録) を返す。

        優先順位は、明示の振り分け（stage_providers。生成元→呼び
        出しの順に上書き）＞ 軽い土台の近道（light_provider。振り
        分けで明示されていない段にだけ効く）。どちらも無ければ
        空で、従来どおりエンジンの設定の土台で回す。
        """
        merged = {}
        for src in (self._stage_providers, stage_providers_arg):
            if src:
                for stage, spec in src.items():
                    merged[stage] = spec
        effective_light = (light_provider_arg
                           if light_provider_arg is not None
                           else self._light_provider)
        if effective_light:
            for stage in self._light_stages:
                if stage not in merged:
                    merged[stage] = {"provider": effective_light,
                                     "model": self._light_model}
        overrides = {}
        record = {}
        for stage, spec in merged.items():
            if isinstance(spec, str):
                spec = {"provider": spec}
            entry = {"provider": spec["provider"]}
            if spec.get("model"):
                entry["model"] = spec["model"]
            overrides[stage] = entry
            record[stage] = spec["provider"]
        return overrides, record

    def reason(self, question, *, steps=None, premises=None, citation=None,
               max_steps=DEFAULT_MAX_STEPS, use_capsule=False,
               decompose=False, ledger=LEDGER_FULL,
               ledger_excerpt_chars=DEFAULT_LEDGER_EXCERPT_CHARS,
               retry_on_check=True,
               max_check_retries=DEFAULT_MAX_CHECK_RETRIES,
               light_provider=None, stage_providers=None,
               failover=None):
        """推論の入口。土台の振り分けを効かせてから本体へ渡す。

        stage_providers は多連装型の振り分け（段→土台）。light_
        provider は、その近道（軽く済む段だけ軽い土台へ）。
        どちらも渡さなければ、従来どおりエンジンの設定の土台で
        回す（既定の動きは壊さない）。効かせた振り分けは、結果の
        stage_overrides と fleet に記録する。エンジンの設定その物
        は書き換えず、呼び出しの間だけ差し替えて、終われば戻す。
        failover=True（第7段）で、土台のフェイルオーバーを有効に
        する：土台の工場を、候補の列を持つ土台（FailoverProvider）
        を返す形に呼び出しの間だけ差し替える。切り替えの記録は
        結果の fleet["failover"] に残す。None の時は生成時の設定
        （既定は無効）に従う。
        """
        overrides, record = self._build_stage_overrides(
            stage_providers, light_provider)
        original_config = None
        if overrides:
            original_config = self._engine.config
            cfg = copy.deepcopy(original_config)
            stages = dict(cfg.get("stages") or {})
            stages.update(overrides)
            cfg["stages"] = stages
            self._engine.config = cfg
        # 6コアそれぞれが担う土台（振り分け後の実効値）を記録する
        eff_cfg = self._engine.config
        eff_stages = eff_cfg.get("stages") or {}
        core_assignments = []
        for core in CORES:
            spec = eff_stages.get(core["stage"]) or {}
            core_assignments.append({
                "core": core["core"], "stage": core["stage"],
                "name": core["name"], "layer": core["layer"],
                "provider": (spec.get("provider")
                             or eff_cfg.get("default_provider")),
            })
        effective_failover = (self._failover if failover is None
                              else failover)
        failover_shared = None
        original_factory = None
        if effective_failover:
            failover_shared = {
                "exhausted": self._exhausted_providers,
                "switches": [],
                "cooldown": self._failover_cooldown,
            }
            original_factory = self._engine._factory
            base_factory = original_factory

            def failover_factory(name, _base=base_factory,
                                 _shared=failover_shared):
                if name in FAILOVER_CHAINS:
                    return FailoverProvider(
                        FAILOVER_CHAINS[name], _base, _shared)
                return _base(name)

            self._engine._factory = failover_factory
        try:
            result = self._reason_impl(
                question, steps=steps, premises=premises,
                citation=citation, max_steps=max_steps,
                use_capsule=use_capsule, decompose=decompose,
                ledger=ledger, ledger_excerpt_chars=ledger_excerpt_chars,
                retry_on_check=retry_on_check,
                max_check_retries=max_check_retries)
        finally:
            if original_config is not None:
                self._engine.config = original_config
            if original_factory is not None:
                self._engine._factory = original_factory
        result.stage_overrides = record or None
        fleet = dict(result.fleet or {})
        fleet["stage_providers"] = record
        fleet["cores"] = core_assignments
        if failover_shared is not None:
            fleet["failover"] = {
                "enabled": True,
                "switches": failover_shared["switches"],
                "exhausted": sorted(
                    n for n, t in self._exhausted_providers.items()
                    if (time.time() - t) < self._failover_cooldown),
            }
        result.fleet = fleet
        if result.timings:
            # コアごとの所要へ、担った土台（振り分け後の実効値）を写す
            prov_by_stage = {c["stage"]: c["provider"]
                             for c in core_assignments}
            for c in result.timings.get("cores") or []:
                c["provider"] = prov_by_stage.get(c["stage"])
        return result

    def _reason_impl(self, question, **kwargs):
        """本体の入口。多連装の実行基盤（スレッド連装）を用意する。

        連装の数は6コアと同数とし、独立に進められるコアの処理が
        同時に走れる形にする。
        """
        executor = ThreadPoolExecutor(max_workers=len(CORES))
        try:
            return self._reason_impl_run(
                question, executor=executor, **kwargs)
        finally:
            executor.shutdown(wait=True)

    def _reason_impl_run(self, question, *, executor, steps=None,
                         premises=None, citation=None,
                         max_steps=DEFAULT_MAX_STEPS,
                         use_capsule=False, decompose=False,
                         ledger=LEDGER_FULL,
                         ledger_excerpt_chars=DEFAULT_LEDGER_EXCERPT_CHARS,
                         retry_on_check=True,
                         max_check_retries=DEFAULT_MAX_CHECK_RETRIES):
        """段階を踏む推論を一巡させ、ReasoningResult を返す。

        steps は小問いの一覧（段の切り方）。省略時は問い全体を1段と
        する。decompose=True で、steps が無い時に小問いへ自動で
        分ける（分けられなければ1段）。
        premises は呼び出し側が渡す材料（第1段の前提になる）。
        use_capsule=True で、前提集めに世界カプセルを併用する
        （capsule_provider の指定が前提）。第3段から、カプセル引き
        は問い全体で1回だけ行い、第1段の前提として配る。
        citation は最終の結論にだけ付ける出典。渡されず、カプセル
        の前提が引けた時は、その出典を使う。
        ledger は台帳の保持の形："full"（全文）／"excerpt"（抜粋。
        材料その物は全文のまま段へ渡す）。
        retry_on_check=True で、点検の指摘が出た段をやり直す。
        やり直しの試行には、指摘の内容を材料として渡す（台帳にも
        出どころ「点検（第7識）の指摘」として記録する）。上限は
        max_check_retries 回で、同じ指摘が繰り返されたら、その
        時点でやり直しを止める。
        完走した最終結論が文の途中で終わっているように見える時は、
        根本層の仕上げで文を閉じる（completion に記録する）。
        max_steps は段の上限。超える分は実行せず incomplete と記録する。
        多連装型（第4段）：世界カプセル引きは自動分解と並列に、
        各段の受け取りは前提集めと並列に回す。実際に並列で回した
        組は、結果の fleet["parallel"] に記録する。
        """
        t0 = time.time()
        # 世界カプセル引きは、自動分解や段の処理と独立に進められる
        # ため、先に連装へ載せて並列に走らせる。結果の受け取りは
        # 第1段の前提集めの時点で行う。
        capsule_future = (executor.submit(self._capsule_premise, question)
                          if use_capsule else None)
        parallel_used = []
        decomposition = None
        if steps:
            sub_questions = list(steps)
            decomposition = {"mode": "caller", "count": len(sub_questions)}
        elif decompose:
            auto, decomposition = self._auto_steps(question, max_steps)
            sub_questions = auto if auto else [question]
            if auto is None:
                decomposition = dict(decomposition, mode="single")
        else:
            sub_questions = [question]
            decomposition = {"mode": "single", "count": 1}
        if premises is None:
            caller_premises = []
        elif isinstance(premises, str):
            caller_premises = [premises]
        else:
            caller_premises = list(premises)

        truncated = len(sub_questions) > max_steps
        if truncated:
            sub_questions = sub_questions[:max_steps]

        ledger_entries = []
        records = []
        prev_conclusion = None
        unknown = False
        incomplete = truncated
        stop_reason = (
            f"段の上限（{max_steps}段）に達したため、残りの段は実行しませんでした"
            if truncated else None)
        capsule_citation = None
        capsule_record = None
        capsule_entry = None
        capsule_state = {"resolved": False}
        # コアごとの所要（ミリ秒）の積み上げ（第5段）。段立て
        # （自動分解）の所要は三諦コアの担いとして、ここへ積む。
        core_totals = {c["stage"]: 0 for c in CORES}
        if decomposition and decomposition.get("ms"):
            core_totals["reason"] += decomposition["ms"]
        capsule_timing = {"ms": 0}

        def resolve_capsule():
            """連装で引いた世界カプセルの結果を受け取る（1回だけ）。

            世界カプセルは、問い全体で1回だけ引く（第3段）。引いた
            前提は第1段へ配り、後の段へは段のつながり（前段の結論）
            で伝わる。引きの失敗で推論全体は止めず、失敗は記録に
            残す（カプセルの記録の "error"）。
            第5段：引きの試行の記録（回数・再試行・切り分け・所要）
            もカプセルの記録へ写し、所要は蔵コアの所要へ積む。
            """
            nonlocal capsule_citation, capsule_record, capsule_entry
            if capsule_future is None or capsule_state["resolved"]:
                return
            capsule_state["resolved"] = True
            try:
                entry, cit = capsule_future.result()
                capsule_entry = (entry, cit)
                capsule_citation = cit
                capsule_record = {"fetched_for": "question",
                                  "found": entry is not None,
                                  "citation": cit}
            except Exception as e:
                capsule_entry = (None, None)
                capsule_record = {"fetched_for": "question",
                                  "found": False, "citation": None,
                                  "error": f"{type(e).__name__}: {e}"}
            detail = self._capsule_detail or {}
            for key in ("attempts", "retried", "diagnosis", "ms"):
                if detail.get(key) is not None:
                    capsule_record[key] = detail[key]
            if detail.get("ms") is not None:
                capsule_timing["ms"] = detail["ms"]
                core_totals["kura"] += detail["ms"]

        if capsule_future is not None and decomposition["mode"] == "auto":
            parallel_used.append("世界カプセル引き∥小問いの自動分解")

        def timed_perceive(q):
            """受け取りを回し、(文脈, 所要ミリ秒) を返す（五蘊コア）。"""
            t = time.time()
            c = self._engine.perceive(q)
            return c, int((time.time() - t) * 1000)

        def run_answer(ctx, mats, step_timings):
            """一巡の後半を回し、段ごとの所要を step_timings と
            コア合計へ積む（第5段）。"""
            res = self._engine.answer(ctx, mats)
            late = (getattr(res, "ctx", None) or {}).get(
                "stage_timings") or {}
            for stage in ("reason", "check", "purify", "root"):
                if stage in late:
                    # 0ミリ秒（疑似モデル等で速すぎる場合）でも、
                    # 段が回った事は内訳に残す
                    step_timings[stage] = (
                        step_timings.get(stage, 0) + late[stage])
                    core_totals[stage] += late[stage]
            return res

        for i, sub_question in enumerate(sub_questions):
            index = i + 1
            # 受け取り（perceive）は前提集めと独立に進められるため、
            # 連装で並列に走らせる（pipeline の実行順でも、受け取り
            # は蔵引きより前に置かれている）。前提が引けない段では、
            # 受け取りの結果は使わない。
            fut_ctx = executor.submit(timed_perceive, sub_question)
            if index == 1:
                resolve_capsule()
            t_gather = time.time()
            raw_premises, step_citation = self._gather_premises(
                index, sub_question, caller_premises=caller_premises,
                prev_conclusion=prev_conclusion,
                capsule_entry=capsule_entry)
            gather_ms = int((time.time() - t_gather) * 1000)
            step_timings = {"kura": gather_ms}
            core_totals["kura"] += gather_ms
            if index == 1 and capsule_timing["ms"]:
                # カプセル引きの所要は蔵コアの担い（第1段の内訳に
                # 寄せる。コア合計へは resolve_capsule で積み済み）
                step_timings["kura"] += capsule_timing["ms"]
            if step_citation and capsule_citation is None:
                capsule_citation = step_citation
            if not raw_premises:
                # 前提が引けなければ、その段は推論を始めない
                _, p_ms = fut_ctx.result()
                step_timings["goun"] = p_ms
                core_totals["goun"] += p_ms
                records.append(ReasoningStep(
                    index=index, question=sub_question, premises=[],
                    conclusion=None, unknown=True,
                    trace=build_trace({}), timings=step_timings))
                if index == 1:
                    unknown = True
                incomplete = True
                stop_reason = f"第{index}段：前提が引けませんでした"
                break
            shaped = [_shape_entry(p, ledger, ledger_excerpt_chars)
                      for p in raw_premises]
            ledger_entries.extend(shaped)
            step_premises = list(shaped)
            materials = [p["text"] for p in raw_premises]
            if "受け取り∥前提集め" not in parallel_used:
                parallel_used.append("受け取り∥前提集め")
            ctx, p_ms = fut_ctx.result()
            step_timings["goun"] = p_ms
            core_totals["goun"] += p_ms
            result = run_answer(ctx, materials, step_timings)
            first_issues = _check_issues_of(result)
            issues = first_issues
            check_history = [list(first_issues)]
            repeated_stop = False
            retries = 0
            while (retry_on_check and issues
                   and retries < max_check_retries):
                # 点検（第7識）の指摘が出た段をやり直す。第3段から、
                # 指摘の内容を次の試行の材料として渡す。渡した材料は
                # 台帳にも、出どころを明示して記録する（台帳に無い
                # 事を根拠にしない決めを、やり直しでも守る）。
                retries += 1
                feedback = (
                    f"点検（第7識）からの指摘（第{index}段・"
                    f"やり直し{retries}回目の材料）：\n"
                    + "\n".join(f"指摘：{s}" for s in issues))
                fb_entry = _shape_entry(
                    {"step": index, "source": SOURCE_CHECK_FEEDBACK,
                     "text": feedback}, ledger, ledger_excerpt_chars)
                ledger_entries.append(fb_entry)
                step_premises.append(fb_entry)
                ctx, p_ms = timed_perceive(sub_question)
                step_timings["goun"] += p_ms
                core_totals["goun"] += p_ms
                result = run_answer(ctx, materials + [feedback],
                                    step_timings)
                new_issues = _check_issues_of(result)
                check_history.append(list(new_issues))
                if new_issues and set(new_issues) == set(issues):
                    # 同じ指摘の繰り返しでは、直る見込みが薄い。
                    # 上限を待たず、その時点でやり直しを止める
                    repeated_stop = True
                    issues = new_issues
                    break
                issues = new_issues
            answer = result.answer
            step_unknown = (
                bool(result.unknown) or answer is None
                or not answer.strip()
                or answer.strip() == UNKNOWN_ANSWER)
            records.append(ReasoningStep(
                index=index, question=sub_question, premises=step_premises,
                conclusion=None if step_unknown else answer,
                unknown=step_unknown,
                trace=build_trace(result.log),
                check_issues=issues,
                check_retries=retries,
                first_check_issues=first_issues if retries else None,
                check_history=check_history,
                check_repeated_stop=repeated_stop,
                timings=step_timings))
            if step_unknown:
                incomplete = True
                stop_reason = f"第{index}段：結論が出ませんでした"
                break
            prev_conclusion = answer

        conclusion = None
        final_citation = None
        completion = None
        if unknown:
            conclusion = UNKNOWN_ANSWER
        elif not incomplete:
            conclusion = prev_conclusion
            # 最終結論の完結性（第3段）：文の途中で終わっている
            # ように見える時は、根本層の仕上げで文を閉じる。
            # 仕上げは出典を付ける前に行い、記録に残す。
            completion = {"checked": True,
                          "truncated": _looks_truncated(conclusion),
                          "repaired": False}
            if completion["truncated"]:
                t_fin = time.time()
                try:
                    finished = self._finish_conclusion(question, conclusion)
                except Exception:
                    finished = None
                fin_ms = int((time.time() - t_fin) * 1000)
                # 仕上げは根本コアの担いとして、所要はコア別の
                # 記録へ積む（第5段。completion の形は従来どおり）
                core_totals["root"] += fin_ms
                if finished and not _looks_truncated(finished):
                    conclusion = finished
                    completion["repaired"] = True
        effective_citation = citation or capsule_citation
        if conclusion and conclusion != UNKNOWN_ANSWER and effective_citation:
            # 出典はプログラム側で、最終の結論の末尾に必ず付ける
            # （中間の段の結論には付けない。設計書 4節）
            if effective_citation not in conclusion:
                conclusion = conclusion.rstrip() + "\n\n" + effective_citation
            final_citation = effective_citation

        total_ms = int((time.time() - t0) * 1000)
        # コアごとの所要の記録（第5段）：6コアそれぞれの合計と、
        # 推論の段ごとの内訳。担った土台は reason() が後から写す。
        timings = {
            "total_ms": total_ms,
            "cores": [
                {"core": c["core"], "stage": c["stage"],
                 "name": c["name"], "layer": c["layer"],
                 "ms": int(core_totals.get(c["stage"], 0))}
                for c in CORES],
            "steps": [{"index": s.index, "timings": s.timings}
                      for s in records],
        }
        return ReasoningResult(
            question=question,
            conclusion=conclusion,
            steps=records,
            premises=ledger_entries,
            unknown=unknown,
            incomplete=incomplete,
            stop_reason=stop_reason,
            last_conclusion=prev_conclusion,
            citation=final_citation,
            elapsed_ms=total_ms,
            decomposition=decomposition,
            capsule=capsule_record,
            completion=completion,
            fleet={"parallel": parallel_used},
            timings=timings)
