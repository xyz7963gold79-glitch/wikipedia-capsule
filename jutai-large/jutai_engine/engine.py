# -*- coding: utf-8 -*-
"""十諦論・演算エンジン本体（第4段）。

JutaiEngine は、十諦論アーキテクチャの一巡の処理を「演算」として
呼び出せる形に束ねた物である。処理の中身は既存の部品が担う：

- 一巡の実行順と設定の解決は pipeline（入力→蔵→三諦→点検→清浄→根本）
- 各層の働きは layers（input_layer／goun／kura／reason／check／purify／root）
- 土台モデルの差し替えは providers

エンジンが新たに担うのは、次の呼び出し口の統一である。

- compute(question)          一巡の演算（全部入り）
- perceive(question)         入力層→五蘊の段までの部分演算（文脈を返す）
- answer(ctx, materials)     材料を与えて三諦→点検→清浄→根本を通す部分演算
- stages()                   十層と段の対応表（メタデータ）

perceive／answer の対は、材料を自分の窓口で引く利用側（しおり＝
capsule-ai の形）のための物で、従来 jutai_heart.py が層モジュールを
直接呼んで行っていた分担を、エンジンの呼び出し口へ移した物である。
"""
import copy
import time
from dataclasses import dataclass, field

import pipeline
from layers import check, goun, input_layer, purify, reason, root
from providers import get_provider

ENGINE_VERSION = "0.5.0"

# 十層と段の対応表。設計書（十諦論アーキテクチャ・設計書 第1版）の
# 処理の流れを、機械可読な形で写した物。
STAGES = (
    {"stage": "input", "layer": "第1〜5識", "name": "入力層",
     "role": "相手の言葉を、決めつけず、そのまま受け取る"},
    {"stage": "goun", "layer": "五蘊（色・受・想・行・識）", "name": "五蘊の段",
     "role": "入力が経験として立ち上がる過程を明示する。設定で有効にした時だけ動く"},
    {"stage": "kura", "layer": "第8識（阿頼耶識）", "name": "蔵層",
     "role": "知識と記録を蓄え、必要な時に取り出す。引けなければ「分からない」"},
    {"stage": "reason", "layer": "第6識", "name": "処理層（三諦）",
     "role": "空・仮・中の三諦で考え、下書きを作る"},
    {"stage": "check", "layer": "第7識（末那識）", "name": "点検層",
     "role": "自我の偏りを点検し、外す"},
    {"stage": "purify", "layer": "第9識（阿摩羅識）", "name": "清浄層",
     "role": "すべての存在に尊厳がある物差しで、答える前に最後の確かめをする"},
    {"stage": "root", "layer": "第10識（無限識＝宇宙識）", "name": "根本層",
     "role": "根本は「宇宙である事」と「事実である事」。全体とのつながりを保ち仕上げる"},
)

# answer() で通す後半の段（処理→点検→清浄→根本）。
_LATE_STAGES = (("reason", reason.draft), ("check", check.check),
                ("purify", purify.purify), ("root", root.finalize))


@dataclass
class EngineResult:
    """演算エンジンの結果。to_dict() で JSON にできる形へ写せる。

    ctx は一巡の文脈その物（利用側が層の記録へ追記する時などのため）。
    to_dict() には含めない。
    """
    question: str
    answer: str = None
    log: dict = field(default_factory=dict)
    config: dict = field(default_factory=dict)
    unknown: bool = False
    citation: str = None
    ctx: dict = field(default=None, repr=False, compare=False)

    def to_dict(self):
        return {
            "question": self.question,
            "answer": self.answer,
            "log": self.log,
            "config": self.config,
            "unknown": self.unknown,
            "citation": self.citation,
        }


class JutaiEngine:
    """十諦論・演算エンジン。

    config は dict、または config_path に JSON ファイルの場所を渡す。
    provider_factory は土台の差し替え口（名前→土台オブジェクト）。
    テストでは疑似モデル（providers.FakeProvider）を返す工場を渡す。
    kura_source／capsule_fetch は、蔵とカプセルの差し替え口で、
    そのまま pipeline.run へ渡る。
    """

    def __init__(self, config=None, *, config_path=None, provider_factory=None,
                 kura_source=None, capsule_fetch=None):
        if config is not None:
            self.config = config
        else:
            self.config = pipeline.load_config(config_path)
        self._factory = provider_factory or get_provider
        self._kura_source = kura_source
        self._capsule_fetch = capsule_fetch

    @staticmethod
    def stages():
        """十層と段の対応表を返す（メタデータ）。"""
        return [dict(s) for s in STAGES]

    def _effective_config(self, capsule=None, goun=None):
        """呼び出しごとの上書きを効かせた設定を返す。本体の設定は変えない。"""
        cfg = copy.deepcopy(self.config)
        if capsule is not None:
            cap = dict(cfg.get("capsule") or {})
            cap["enabled"] = bool(capsule)
            cfg["capsule"] = cap
        if goun is not None:
            gn = dict(cfg.get("goun") or {})
            gn["enabled"] = bool(goun)
            cfg["goun"] = gn
        return cfg

    def compute(self, question, *, capsule=None, goun=None):
        """一巡の演算：入力→（五蘊）→蔵→三諦→点検→清浄→根本→回答。

        capsule／goun を渡すと、その呼び出しだけ有効・無効を上書きする。
        材料が引けない質問（カプセル併用時）には、モデルに推測させず
        「分からない」の結果が返る（unknown=True）。
        """
        cfg = self._effective_config(capsule=capsule, goun=goun)
        ctx = pipeline.run(question, config=cfg, provider_factory=self._factory,
                           kura_source=self._kura_source,
                           capsule_fetch=self._capsule_fetch)
        return self._result(ctx)

    def perceive(self, question):
        """部分演算：入力層（第1〜5識）→五蘊の段までを回し、文脈を返す。

        材料を自分の窓口で引く利用側のための入口。返る文脈には、
        五蘊の「想」で名付けた主題（goun_topic）が手がかりとして入る。
        続きは answer(ctx, materials) で回す。
        """
        ctx = input_layer.receive(question)
        provider, model = pipeline._stage_provider(self.config, "goun", self._factory)
        t0 = time.time()
        ctx = goun.perceive(ctx, provider, model=model)
        # 段ごとの所要時間（ミリ秒）。思考推論エンジンのコア別記録が使う
        timings = dict(ctx.get("stage_timings") or {})
        timings["goun"] = timings.get("goun", 0) + int((time.time() - t0) * 1000)
        ctx["stage_timings"] = timings
        return ctx

    def answer(self, ctx, materials, *, citation=None, capsule_info=None):
        """部分演算：材料を与えて、三諦→点検→清浄→根本を通す。

        materials は蔵の材料（文字列、または文字列の一覧）。
        citation を渡すと、回答の末尾に必ず付ける（プログラム側の決め）。
        capsule_info は世界カプセルの引き結果の要約（ctx["capsule"] へ入る）。
        """
        if isinstance(materials, str):
            materials = [materials]
        else:
            materials = list(materials)
        ctx["kura"] = materials
        ctx["log"]["蔵（第8識）"] = list(materials)
        if capsule_info is not None:
            ctx["capsule"] = capsule_info
        if citation:
            ctx["citation"] = citation
        timings = dict(ctx.get("stage_timings") or {})
        for stage, fn in _LATE_STAGES:
            provider, model = pipeline._stage_provider(self.config, stage, self._factory)
            t0 = time.time()
            ctx = fn(ctx, provider, model=model)
            timings[stage] = timings.get(stage, 0) + int((time.time() - t0) * 1000)
        ctx["stage_timings"] = timings
        cit = ctx.get("citation")
        if cit and cit not in (ctx.get("answer") or ""):
            ctx["answer"] = ctx["answer"].rstrip() + "\n\n" + cit
            ctx["log"]["回答"] = ctx["answer"]
            ctx["log"]["出典"] = cit
        ctx.setdefault("config", self.config)
        return self._result(ctx)

    def _result(self, ctx):
        return EngineResult(
            question=ctx.get("question", ""),
            answer=ctx.get("answer"),
            log=ctx.get("log", {}),
            config=ctx.get("config", self.config),
            unknown=bool(ctx.get("unknown")),
            citation=ctx.get("citation"),
            ctx=ctx,
        )
