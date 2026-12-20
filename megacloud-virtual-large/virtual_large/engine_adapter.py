# -*- coding: utf-8 -*-
"""
エンジンアダプタ ― 仮想大規模モデルを、従来の会話エンジン
（kuutaru_megacloud.conversation.ConversationEngine）と同じ
受け口で使うための薄い橋渡し。

2026-12-19、代表の決定「仮想大規模モデルを連装の標準の入口に
置き換える」を受けて追加した。あかり（ais-agent）と会話
ソフトウェアは、従来 ConversationEngine を直接呼んでいた。
このアダプタを挟む事で、呼び出し側の作り（chat(messages) の
戻り値の形）を変えずに、連装先だけを仮想大規模モデルへ
切り替えられる。切り替え前の方式へ戻す時は、呼び出し側の
指定（環境変数等）で従来の ConversationEngine に戻せる。

戻り値の対応（ConversationEngine.chat と同じ形に揃える）:
  成功: {"ok": True, "answer", "route"（= 採用した経路）,
         "provider_name", "model", "attempts", "vlm"（元の結果）}
  失敗: {"ok": False, "error", "attempts", "vlm"（元の結果）}
  attempts は候補の列を {route, status, detail} に写した物。

注意（形の違い）:
  仮想大規模モデルの統合は「多数決なし・出典優先」のため、
  経路が答えていても統合で定まらなければ answer=None になり、
  このアダプタでは ok=False（error は統合の根拠の文）になる。
  従来の連装（最初の成功をそのまま使う）とは、この点だけ
  振る舞いが違う。逐次方式（mode="sequential"）では従来どおり
  最初の成功を使う。

中心化の第1段（2026-12-20、v0.4.0、代表の決定）:
  このアダプタ（標準の入口）から使う場合の既定の統合モジュールを
  "jutai"（十諦論の思考推論エンジン多連装モジュール型）へ
  切り替えた。これで、統合と点検の中心は思考推論エンジンに
  なる。採用候補の決定その物は従来どおり出典優先の規則が担い、
  推論エンジン側の文章生成で上書きする事はしない（点検で指摘が
  残れば採用を取り消して「分からない」に倒す）。処理時間は
  規則だけの統合より増える。従来の動きに戻す時は
  integrator="rules" を明示する。VirtualLargeModel を直接作る
  場合と vlm_cli.py の既定は従来どおり "rules" で、明示指定が
  要る。
"""
import os
import sys

from .model import MODEL_NAME, MODEL_VERSION, VirtualLargeModel
from .routes import ROUTES

PROVIDER_NAME = "仮想大規模モデル（極大メガクラウド多連装型）"
_WS = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))


def _route_model_name(route_key):
    """経路の表示用モデル名。土台の会話エンジンの PROVIDERS を引く。"""
    try:
        if os.path.join(_WS, "kuutaru-megacloud") not in sys.path:
            sys.path.insert(0, os.path.join(_WS, "kuutaru-megacloud"))
        from kuutaru_megacloud.conversation import PROVIDERS
        spec = PROVIDERS.get(route_key)
        if spec:
            return spec["model"]
    except Exception:
        pass
    if route_key == "local-grounded":
        try:
            from kuutaru_megacloud.conversation import PROVIDERS
            return PROVIDERS["local"]["model"] + "＋出典引き"
        except Exception:
            return "手元の小モデル＋出典引き（要点層・教科書群）"
    return ROUTES.get(route_key, {}).get("name", route_key)


class VirtualLargeEngine:
    """ConversationEngine 互換の受け口で仮想大規模モデルを使う。

    offline / routes / mode / field_routing / record_enabled /
    integrator / backend / jutai_engine は VirtualLargeModel へ
    渡す。integrator の既定は "jutai"（中心化の第1段、v0.4.0）。
    従来の規則だけの統合に戻す時は integrator="rules" と明示
    する。backend と jutai_engine はテスト用の差し替え口。
    model はテスト用の差し替え口（VirtualLargeModel 互換の
    chat を持つ物）で、外から渡された時は integrator 等の
    指定よりそちらが優先される。
    """

    def __init__(self, offline=False, routes=None, mode="parallel",
                 field_routing=True, record_enabled=True, model=None,
                 capsule_dir=None, integrator="jutai", backend=None,
                 jutai_engine=None, capsule_grounding=True):
        # 経路の再解釈（2026-12-19）: capsule_dir（または環境変数
        # VLM_CAPSULE_DIR）があれば、経路の受け渡しをクウタルの
        # 経路カプセルで包む。model が外から渡された時はそちらを
        # 優先し、カプセル包みはしない。カプセル包みを使う時は
        # backend の差し替えよりカプセル側が優先される。
        if capsule_dir is None:
            capsule_dir = os.environ.get("VLM_CAPSULE_DIR") or None
        self.capsule_store = None
        inner_backend = backend
        if model is None and capsule_dir:
            from .capsule_routes import make_capsule_backend
            inner_backend, self.capsule_store = make_capsule_backend(
                capsule_dir)
        self._model = model if model is not None else VirtualLargeModel(
            routes=routes, offline=offline, mode=mode,
            backend=inner_backend, record_enabled=record_enabled,
            field_routing=field_routing, integrator=integrator,
            jutai_engine=jutai_engine,
            capsule_grounding=capsule_grounding)
        self.integrator = getattr(self._model, "integrator_name",
                                  integrator)
        self.offline = offline
        self.mode = mode

    @property
    def vlm(self):
        """内側の仮想大規模モデル本体。"""
        return self._model

    def status(self):
        return self._model.status()

    def route_info(self):
        """--status 表示用。ConversationEngine.route_info と同じ形。"""
        st = self._model.status()
        out = []
        for r in st["routes"]:
            key = r["route"]
            out.append({"route": key, "name": r["name"],
                        "model": _route_model_name(key),
                        "kind": r["kind"]})
        return out

    def chat(self, messages):
        res = self._model.chat(messages)
        attempts = [
            {"route": c["route"], "status": c["status"],
             "detail": (c.get("detail") or "")[:200]}
            for c in res.get("candidates", [])]
        if res.get("ok"):
            return {"ok": True, "answer": res["answer"],
                    "route": res.get("chosen_route"),
                    "provider_name": PROVIDER_NAME,
                    "model": "%s %s" % (MODEL_NAME, MODEL_VERSION),
                    "attempts": attempts, "vlm": res}
        return {"ok": False,
                "error": res.get("basis") or "答えが定まりませんでした",
                "provider_name": PROVIDER_NAME,
                "model": "%s %s" % (MODEL_NAME, MODEL_VERSION),
                "attempts": attempts, "vlm": res}


__all__ = ["VirtualLargeEngine", "PROVIDER_NAME"]
