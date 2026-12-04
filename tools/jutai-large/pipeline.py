# -*- coding: utf-8 -*-
"""十諦論パイプライン：層別モジュールを実行順に束ねる。

実行順（設計書どおり）：
  入力（第1〜5識）→ 蔵（第8識）→ 三諦（第6識）→ 点検（第7識）
  → 清浄（第9識）→ 根本（第10識）→ 回答

各段には別々の土台（プロバイダ）を割り当てられる（多段構成）。
設定は dict または JSON ファイルで渡す。形は config.example.json を参照。

第2段：
- 蔵層は、設定で有効にすると世界カプセル（AIS API）を併用して引く
  （stages.kura の土台でタイトル候補を作り、出典つきの材料を取る）
- どちらの蔵からも材料が引けない質問には、モデルに推測させず
  プログラム側で「分からない」と返す（しおりの形）
- カプセルから引けた材料の出典は、プログラム側で回答の末尾に必ず付ける
"""
import json
import os

from providers import get_provider
from layers import input_layer, kura, reason, check, purify, root

BASE = os.path.dirname(os.path.abspath(__file__))

STAGES = ("kura", "reason", "check", "purify", "root")
DEFAULT_CONFIG = {
    "default_provider": "gemini",
    "stages": {},  # 例: {"check": {"provider": "groq", "model": "..."}}
    # 第2段: 世界カプセルの併用。"enabled": true で有効になる。
    "capsule": {"enabled": False},
}

UNKNOWN_ANSWER = "分からない"


def load_config(path=None, overrides=None):
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    if path:
        with open(path, encoding="utf-8") as f:
            file_cfg = json.load(f)
        cfg.update({k: v for k, v in file_cfg.items() if k != "stages"})
        cfg["stages"].update(file_cfg.get("stages", {}))
    if overrides:
        cfg["stages"].update(overrides)
    return cfg


def _stage_provider(cfg, stage, provider_factory):
    spec = cfg.get("stages", {}).get(stage, {})
    name = spec.get("provider") or cfg.get("default_provider", "gemini")
    return provider_factory(name), spec.get("model")


def run(question, config=None, provider_factory=get_provider, kura_source=None,
        capsule_fetch=None):
    """質問を一巡させ、文脈（回答と層の記録を含む）を返す。"""
    cfg = config or json.loads(json.dumps(DEFAULT_CONFIG))
    ctx = input_layer.receive(question)
    cap_cfg = cfg.get("capsule") or {}
    if kura_source is not None:
        # 第1段の差し替え口（テスト等）は従来どおり優先する
        ctx = kura.search(ctx, source=kura_source)
    elif cap_cfg.get("enabled"):
        kura_provider, kura_model = _stage_provider(cfg, "kura", provider_factory)
        ctx = kura.search_with_capsule(
            ctx, provider=kura_provider, model=kura_model,
            fetch=capsule_fetch,
            api_base=cap_cfg.get("api_base", "https://ais-api.xyz7963gold79.workers.dev"),
            use_local=cap_cfg.get("use_local", True))
    else:
        ctx = kura.search(ctx)
    if ctx.get("unknown"):
        # 材料が引けなかった質問には、モデルに推測させず「分からない」と返す
        ctx["answer"] = UNKNOWN_ANSWER
        ctx["log"]["回答"] = UNKNOWN_ANSWER
        ctx["log"]["分からない理由"] = "内の蔵にも世界カプセルにも、関係する材料がありませんでした"
        ctx["config"] = cfg
        return ctx
    for stage, fn in (("reason", reason.draft), ("check", check.check),
                      ("purify", purify.purify), ("root", root.finalize)):
        provider, model = _stage_provider(cfg, stage, provider_factory)
        ctx = fn(ctx, provider, model=model)
    # カプセルの出典は、プログラム側で回答の末尾に必ず付ける
    citation = ctx.get("citation")
    if citation and citation not in ctx.get("answer", ""):
        ctx["answer"] = ctx["answer"].rstrip() + "\n\n" + citation
        ctx["log"]["回答"] = ctx["answer"]
        ctx["log"]["出典"] = citation
    ctx["config"] = cfg
    return ctx
