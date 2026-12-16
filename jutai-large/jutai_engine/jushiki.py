# -*- coding: utf-8 -*-
"""十識エンジン：十諦論の十層（九識＋第十識）に基づく演算モジュール。

経緯：
- 2026-12-16、代表の「10識論による演算エンジン」の指示を受けて棚卸しを
  したところ、十識論の独立した文書・実装は無く、実在するのは十諦論の
  十層＝九識＋第十識（無限識＝宇宙識）の記述と実装だけだった。
- 同日、代表が「十諦論の事です」と確認したため、その十層に基づいて
  実装した物が本モジュールである。

十層の役割（原文から写した物。原文に無い役割は作っていない）：

  第1〜5識  入力層  相手の言葉を、決めつけず、そのまま受け取る
             （layers/input_layer.py。原文では第1〜5識を一つの入力層
               として扱うため、本モジュールでも個別の役割は作らず、
               五識で一つの受け取りとして記録する。五識の名
               ――眼・耳・鼻・舌・身――は五蘊モジュール設計書
               4節に基づく）
  第6識    処理層  三諦（空・仮・中）の推論で考え、下書きを作る
             （layers/reason.py）
  第7識    点検層  末那識。自我の偏りを点検し、外す。空観の働き
    （末那識）（layers/check.py）
  第8識    蔵層    阿頼耶識。知識と記録を蓄え、必要な時に取り出す
    （阿頼耶識）（layers/kura.py）
  第9識    清浄層  阿摩羅識。すべての存在に尊厳がある物差しで、
    （阿摩羅識）答える前に最後の確かめをする（layers/purify.py）
  第10識   根本層  無限識＝宇宙識。根本基盤は「宇宙である事」と
    （無限識＝宇宙識）「事実である事」。答えが全体とつながっている
             事を保ち、仕上げる（layers/root.py、knowledge.md の
             宇宙識論：「第十識＝無限識は宇宙識であり、真の根本浄識
             である」）

実行順は既存の pipeline／演算エンジンの STAGES と同じ：
  入力（第1〜5識）→ 蔵（第8識）→ 三諦（第6識）→ 点検（第7識）
  → 清浄（第9識）→ 根本（第10識）→ 回答
（五蘊の段は識の層ではないため、トレースでは別枠で示す）

流儀（演算エンジン設計書の決めと同じ）：
- 処理の中身は二重に作らない。本モジュールは既存の演算エンジン
  （JutaiEngine）の perceive／answer／compute を回し、その層の記録
  （ctx の log）から「十層トレース」を組み立てる統一した呼び出し口
  である。トレースの組み立ては記録の写しであり、生成は呼ばない
  （速度への影響は記録処理のみ）。
- 各層の記録は抜粋（既定300字まで）で、全文は従来どおり ctx の log
  に残る。

利用側との分担（ハルカの構成）：
- 十識エンジン（本モジュール）：知覚・受け止めの側。質問が十層を
  通る流れその物と、その追跡（トレース）を担う。
- 十諦論演算エンジン（JutaiEngine）：判断・根拠の側。三諦の推論、
  蔵の根拠引きと「分からない」の線引きの実計算を担う。
"""
import json
import time
from dataclasses import dataclass, field

try:
    from .engine import JutaiEngine
except ImportError:  # jutai-large を道に入れて直接読む場合
    from jutai_engine.engine import JutaiEngine

VERSION = "0.1.0"

_INPUT_ROLE = "相手の言葉を、決めつけず、そのまま受け取る（加工はしない）"
_INPUT_SOURCE = "layers/input_layer.py／五蘊モジュール設計書 4節（五識の名）"

# 十層の対応表。役割は原文（各 layers モジュールの docstring、
# knowledge.md、jutai_engine/engine.py の STAGES）から写した。
LAYERS = (
    {"index": 1, "shiki": "第1識（眼識）", "layer": "入力層",
     "role": _INPUT_ROLE, "source": _INPUT_SOURCE},
    {"index": 2, "shiki": "第2識（耳識）", "layer": "入力層",
     "role": _INPUT_ROLE, "source": _INPUT_SOURCE},
    {"index": 3, "shiki": "第3識（鼻識）", "layer": "入力層",
     "role": _INPUT_ROLE, "source": _INPUT_SOURCE},
    {"index": 4, "shiki": "第4識（舌識）", "layer": "入力層",
     "role": _INPUT_ROLE, "source": _INPUT_SOURCE},
    {"index": 5, "shiki": "第5識（身識）", "layer": "入力層",
     "role": _INPUT_ROLE, "source": _INPUT_SOURCE},
    {"index": 6, "shiki": "第6識", "layer": "処理層（三諦）",
     "role": "三諦（空・仮・中）の推論で考え、下書きを作る",
     "source": "layers/reason.py"},
    {"index": 7, "shiki": "第7識（末那識）", "layer": "点検層",
     "role": "自我の偏りを点検し、外す（空観の働き）",
     "source": "layers/check.py"},
    {"index": 8, "shiki": "第8識（阿頼耶識）", "layer": "蔵層",
     "role": "知識と記録を蓄え、必要な時に取り出す。引けなければ「分からない」",
     "source": "layers/kura.py"},
    {"index": 9, "shiki": "第9識（阿摩羅識）", "layer": "清浄層",
     "role": "すべての存在に尊厳がある物差しで、答える前に最後の確かめをする",
     "source": "layers/purify.py"},
    {"index": 10, "shiki": "第10識（無限識＝宇宙識）", "layer": "根本層",
     "role": "根本は「宇宙である事」と「事実である事」。答えが全体とつながっている事を保ち、仕上げる",
     "source": "layers/root.py／knowledge.md（宇宙識論）"},
)

# 実行順（pipeline の実行順・engine の STAGES と一致）。
RUN_ORDER = (1, 2, 3, 4, 5, 8, 6, 7, 9, 10)

# 識の番号 → ctx の log のキー（第1〜5識と第8識は別扱い）。
_LOG_KEYS = {
    6: ("三諦（第6識）",),
    7: ("点検（第7識）の結果", "点検（第7識）"),
    9: ("清浄（第9識）",),
    10: ("根本（第10識）",),
}
_INPUT_LOG_KEY = "入力（第1〜5識）"
_KURA_LOG_PREFIX = "蔵（第8識）"


def layers_table():
    """十層の対応表（メタデータ）を返す。実行順の情報つき。"""
    order = {idx: i for i, idx in enumerate(RUN_ORDER)}
    return [dict(layer, run_order=order[layer["index"]])
            for layer in LAYERS]


def _excerpt(value, limit=300):
    """記録の値を、トレース用の短い抜粋（文字列）へ写す。"""
    if value is None:
        return None
    if isinstance(value, str):
        text = value
    elif isinstance(value, (list, tuple)):
        text = "\n".join(str(v) for v in value)
    elif isinstance(value, dict):
        try:
            text = json.dumps(value, ensure_ascii=False)
        except (TypeError, ValueError):
            text = str(value)
    else:
        text = str(value)
    text = text.strip()
    if not text:
        return None
    if len(text) > limit:
        return text[:limit] + "…"
    return text


def build_trace(log, excerpt_limit=300):
    """一巡の層の記録（ctx の log）から、十層トレースを組み立てる。

    戻り値は実行順に並んだ記録の一覧。各記録は LAYERS の項目に
    ran（その層が実際に働いたか）と log（記録の抜粋）を足した物。
    第1〜5識は原文で一つの入力層として扱われるため、五識とも
    同じ入力の記録を示し、その旨を note に書く。
    材料が引けず「分からない」で終わった一巡では、第6・7・9・10識は
    ran=False になる（実際に通っていない事を、そのまま示す）。
    """
    log = log or {}
    input_excerpt = _excerpt(log.get(_INPUT_LOG_KEY), excerpt_limit)
    kura_keys = [k for k in log if k.startswith(_KURA_LOG_PREFIX)]
    kura_excerpt = None
    if kura_keys:
        kura_excerpt = _excerpt(
            {k: log[k] for k in kura_keys}, excerpt_limit)
    records = []
    for layer in LAYERS:
        rec = dict(layer)
        idx = layer["index"]
        if idx <= 5:
            rec["ran"] = input_excerpt is not None
            rec["log"] = input_excerpt
            rec["note"] = "第1〜5識は入力層として一括で働く（原文の扱い）"
        elif idx == 8:
            rec["ran"] = bool(kura_keys)
            rec["log"] = kura_excerpt
        else:
            value = None
            for key in _LOG_KEYS[idx]:
                if key in log:
                    value = log[key]
                    break
            rec["ran"] = value is not None
            rec["log"] = _excerpt(value, excerpt_limit)
        records.append(rec)
    order = {idx: i for i, idx in enumerate(RUN_ORDER)}
    records.sort(key=lambda r: order[r["index"]])
    return records


# 呼び出し側（ハルカ受け口等）が短い名前で使える別名。
trace_from_log = build_trace


@dataclass
class JushikiResult:
    """十識エンジンの一巡の結果。to_dict() で JSON にできる形へ写せる。"""
    question: str
    answer: str = None
    unknown: bool = False
    citation: str = None
    layers: list = field(default_factory=list)
    log: dict = field(default_factory=dict)
    elapsed_ms: int = None

    def to_dict(self):
        return {
            "question": self.question,
            "answer": self.answer,
            "unknown": self.unknown,
            "citation": self.citation,
            "layers": self.layers,
            "elapsed_ms": self.elapsed_ms,
        }


class JushikiEngine:
    """十識エンジン：質問が十層を通る流れと、その追跡を担う。

    engine には既存の演算エンジン（JutaiEngine）を渡す。渡さなければ、
    JutaiEngine と同じ引数（config／config_path／provider_factory／
    kura_source／capsule_fetch）で内部に作る。
    """

    def __init__(self, engine=None, *, config=None, config_path=None,
                 provider_factory=None, kura_source=None,
                 capsule_fetch=None):
        if engine is not None:
            self._engine = engine
        else:
            self._engine = JutaiEngine(
                config=config, config_path=config_path,
                provider_factory=provider_factory,
                kura_source=kura_source, capsule_fetch=capsule_fetch)

    @staticmethod
    def layers():
        """十層の対応表（メタデータ）を返す。"""
        return layers_table()

    def perceive(self, question):
        """受け止めの部分演算：第1〜5識（入力層）→五蘊の段までを回す。

        戻り値: (ctx, trace) trace は現時点までの十層トレース。
        判断・根拠の続きは answer() で回す（材料は呼び出し側が引く）。
        """
        ctx = self._engine.perceive(question)
        return ctx, build_trace(ctx.get("log", {}))

    def answer(self, ctx, materials, *, citation=None, capsule_info=None):
        """判断の部分演算：材料を第8識（蔵）に置き、第6→7→9→10識を通す。

        戻り値: (EngineResult, trace) trace は十層すべての一覧。
        """
        result = self._engine.answer(
            ctx, materials, citation=citation, capsule_info=capsule_info)
        return result, build_trace(result.log)

    def run(self, question, *, materials=None, citation=None,
            capsule_info=None, capsule=None, goun=None):
        """一巡の演算。戻り値は JushikiResult（十層トレースつき）。

        materials を渡すと perceive→answer の対で回す（材料を自分の
        窓口で引く利用側＝しおり／ハルカの形）。渡さなければ演算
        エンジンの compute で回す（蔵は内の蔵、カプセル併用は設定と
        capsule 引数に従う）。材料が引けない質問には、compute の
        従来どおり「分からない」が返る（unknown=True）。
        """
        t0 = time.time()
        if materials is not None:
            ctx, _trace = self.perceive(question)
            result, trace = self.answer(
                ctx, materials, citation=citation,
                capsule_info=capsule_info)
            answer = result.answer
            log = result.log
            cit = result.citation
            unknown = bool(result.unknown) or (
                (answer or "").strip() == "分からない") or (
                "分からない理由" in log)
        else:
            result = self._engine.compute(
                question, capsule=capsule, goun=goun)
            answer = result.answer
            log = result.log
            cit = result.citation
            trace = build_trace(log)
            unknown = bool(result.unknown)
        return JushikiResult(
            question=question, answer=answer, unknown=unknown,
            citation=cit, layers=trace, log=log,
            elapsed_ms=int((time.time() - t0) * 1000))


# ----------------------------------------------------------------------
# 反応の枠組み：十如是論と五蘊世間論（2026-12-16、代表の定め）
#
# 代表が「反応は、十如是論によります。五蘊世間論によります」と
# 定めた事を受け、エンジンの反応（入力の受け止めと応答の組み立て）
# を、一念三千の読み方で構造化して記録する枠組みをここに置く。
# 読み方の対応は、五蘊モジュール設計書 2.1節・2.2節に基づく
# （原文に無い解釈は足していない）：
#
#   十如是 ↔ 一巡の出来事の読み方（設計書 2.1節）：
#     相＝下書きの姿、性＝問いの性質、体＝蔵の材料、力＝各層の働き、
#     作＝行の向きと三諦の働き、因＝問い、縁＝蔵とカプセルの材料、
#     果＝下書き、報＝最終の回答、本末究竟等＝入力から回答までの一貫
#   三世間（五蘊世間論）↔ 担い手（設計書 2.2節）：
#     五陰世間＝五蘊の段（色・受・想・行・識）、
#     衆生世間＝清浄層（第9識）の尊厳の点検、
#     国土世間＝蔵層（第8識）と世界カプセル
#
# これは、長く代表の判断待ちだった「一巡の記録の十如是構造化」
# （演算エンジン設計書「現状維持のまま進める点」3点目）への、
# 代表の決定による実施である。層の記録その物の形は従来どおりで、
# 本枠組みはその読みを別枠で添える（記録を組み替えない）。
# ----------------------------------------------------------------------

# 十如是と一巡の出来事の対応（五蘊モジュール設計書 2.1節）。
JUUNYOZE = (
    {"factor": "如是相", "reading": "下書きの姿"},
    {"factor": "如是性", "reading": "問いの性質"},
    {"factor": "如是体", "reading": "蔵の材料"},
    {"factor": "如是力", "reading": "各層の働き"},
    {"factor": "如是作", "reading": "行の向きと三諦の働き"},
    {"factor": "如是因", "reading": "問い"},
    {"factor": "如是縁", "reading": "蔵とカプセルの材料"},
    {"factor": "如是果", "reading": "下書き"},
    {"factor": "如是報", "reading": "最終の回答"},
    {"factor": "如是本末究竟等", "reading": "入力から回答までの一貫"},
)

_GOUN_LOG_KEY = "五蘊（色・受・想・行・識）"


def build_reaction_frame(log, *, question=None, answer=None,
                         unknown=False, excerpt_limit=200):
    """一巡の層の記録から、反応の枠組み（十如是・三世間）を組み立てる。

    十如是の各観点と、三世間（五陰・衆生・国土）の担い手の働きを、
    実際の層の記録の抜粋で示す。働かなかった観点は log=None で
    そのまま示す（推測で埋めない）。
    """
    log = log or {}
    trace = build_trace(log, excerpt_limit=excerpt_limit)
    goun_log = log.get(_GOUN_LOG_KEY)
    kura_main = log.get("蔵（第8識）")
    kura_sub = {k: v for k, v in log.items()
                if k.startswith("蔵（第8識）・")}
    reason_log = log.get("三諦（第6識）")
    purify_log = log.get("清浄（第9識）")
    final_answer = answer if answer is not None else log.get("回答")
    q_text = question if question is not None else log.get(_INPUT_LOG_KEY)

    worked = [rec["shiki"] for rec in trace if rec["ran"]]
    power = ("働いた層：" + "、".join(worked)) if worked else "働いた層なし"

    if unknown or (final_answer or "").strip() == "分からない":
        consistency = "材料が引けず「分からない」で一貫（入力→蔵→分からない）"
    elif final_answer:
        consistency = "入力から回答まで一貫"
        if log.get("出典"):
            consistency += "／出典つき"
    else:
        consistency = "回答なし"

    values = {
        "如是相": _excerpt(reason_log, excerpt_limit),
        "如是性": _excerpt(goun_log, excerpt_limit),
        "如是体": _excerpt(kura_main, excerpt_limit),
        "如是力": power,
        "如是作": _excerpt(goun_log or reason_log, excerpt_limit),
        "如是因": _excerpt(q_text, excerpt_limit),
        "如是縁": _excerpt(kura_sub, excerpt_limit)
                  or _excerpt(kura_main, excerpt_limit),
        "如是果": _excerpt(reason_log, excerpt_limit),
        "如是報": _excerpt(final_answer, excerpt_limit),
        "如是本末究竟等": consistency,
    }
    juunyoze = [dict(item, log=values[item["factor"]]) for item in JUUNYOZE]
    sanseken = {
        "五陰世間": {
            "bearer": "五蘊の段（色・受・想・行・識）＝経験の構成の明示",
            "ran": goun_log is not None,
            "log": _excerpt(goun_log, excerpt_limit)},
        "衆生世間": {
            "bearer": "清浄層（第9識）の尊厳の点検＝答えが関わるすべての存在",
            "ran": purify_log is not None,
            "log": _excerpt(purify_log, excerpt_limit)},
        "国土世間": {
            "bearer": "蔵層（第8識）と世界カプセル＝知識と、非情を含む環境の世界",
            "ran": bool(kura_main) or bool(kura_sub),
            "log": _excerpt(kura_sub or kura_main, excerpt_limit)},
    }
    return {
        "basis": ["十如是論", "五蘊世間論（三世間）"],
        "source": "五蘊モジュール設計書 2.1節・2.2節",
        "juunyoze": juunyoze,
        "sanseken": sanseken,
    }
