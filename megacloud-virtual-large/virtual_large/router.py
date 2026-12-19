# -*- coding: utf-8 -*-
"""
振り分けモジュール（ルーター）。

質問をどの経路へ・どの方式で出すかを決める、独立した部品。
決めるのは「計画」だけで、実際の呼び出しはしない（並列分担モジュール
と逐次連装の仕事）。

方式:
  - parallel   : 選んだ経路へ同時に投げ、答えを統合する（既定）。
  - sequential : 順に試し、最初に成功した経路の答えを使う
                 （従来の会話エンジンのフェイルオーバーと同じ）。

分野毎の振り分け（2026-12-19、代表の決定）:
  - plan(field=...) を渡すと、分野の方針（fields.FIELD_POLICIES）で
    経路と方式を決める。分野ごとに経路を絞るため、全部の経路へ
    投げる無駄（サブプロセス起動と無料枠の消費）が減る。
  - field を渡さない場合は従来どおり（routes と mode の指定）。

回線の有無:
  - offline=True（または環境変数 VLM_OFFLINE=1）の時は、kind が
    "local" の経路だけに絞る。絞った結果が空になる分野では
    手元経路（local）を1つ補う。回線のない所でも手元の連装で
    動く形。
"""
import os

from .fields import policy_for
from .routes import DEFAULT_ROUTES, ROUTES


class Router:
    """振り分けの計画を立てる。

    routes: 経路キーの列（省略時は DEFAULT_ROUTES）。
            分野の方針より優先される（明示指定として扱う）。
    offline: True なら手元経路だけにする。
    """

    def __init__(self, routes=None, offline=False):
        explicit = routes is not None
        routes = list(routes) if routes else list(DEFAULT_ROUTES)
        unknown = [r for r in routes if r not in ROUTES]
        if unknown:
            raise ValueError("未知の経路: %s" % ", ".join(unknown))
        self.routes = routes
        self.explicit_routes = explicit
        self.offline = bool(offline) or os.environ.get("VLM_OFFLINE") == "1"

    def plan(self, mode="parallel", field=None):
        """実行計画を返す。

        {"mode": ..., "routes": [...], "field": 分野 or None,
         "require_sources": bool}
        field を渡し、かつ routes の明示指定が無い場合は、分野の
        方針で経路と方式を決める（mode 引数より分野の方針が優先）。
        """
        require_sources = False
        if field is not None and not self.explicit_routes:
            policy = policy_for(field)
            routes = policy["routes"] or list(self.routes)
            mode = policy["mode"]
            require_sources = bool(policy["require_sources"])
        else:
            if mode not in ("parallel", "sequential"):
                raise ValueError("未知の方式: %s" % mode)
            routes = list(self.routes)
        if mode not in ("parallel", "sequential"):
            raise ValueError("未知の方式: %s" % mode)
        if self.offline:
            routes = [r for r in routes if ROUTES[r]["kind"] == "local"]
            if not routes:
                routes = ["local"]
        if not routes:
            raise ValueError("使える経路がありません（offline の絞り込み後）")
        return {"mode": mode, "routes": list(routes), "field": field,
                "require_sources": require_sources}


__all__ = ["Router"]
