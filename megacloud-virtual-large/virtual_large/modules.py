# -*- coding: utf-8 -*-
"""
複数システムモジュールの台帳と受け口（v0.9.0、2026-12-20、代表の指示）。

「複数システムモジュール型」：各モジュールに役目と専門を持たせ、
総合システム（system.VirtualLargeSystem）が振り分けと連装を担う。
役割の定義は モジュール役割定義.md が正本で、このファイルは
その実物側の台帳（稼働・役割・版の一覧）と、各モジュールの
実体への受け口（アダプタ）を束ねる。

アダプタの決め:
  - 実体への呼び出しは遅延読み込み（import は初回の呼び出し時）。
    読み込めない・失敗した時は、例外を外へ出さず、状態つきの
    候補（status="error"）として返す（総合システム側が補いへ
    回せるようにするため）。
  - 戻り値は候補の形にそろえる:
      {"module": キー, "status": "ok"/"unknown"/"error"/"draft"/...,
       "answer": 本文 or None, "sources": [出典...],
       "note": 記録用の注記, "raw_status": 実体側の状態}
  - テストでは差し替え可能（System の modules 引数、または
    register_adapter で偽物に入れ替える）。

エリカは実体（Replit 上の Discord ボット）を本システムから
呼び出せないため、受け口のみ：外向きの文の下書きを作り、事実の
裏付けが要る部分はしおりへ取り次ぐ。送信は一切しない。
"""
import os
import sys

WS = os.path.expanduser("~/workspace")

# ---------------------------------------------------------------------------
# 台帳（役割の定義。モジュール役割定義.md と対応）
# ---------------------------------------------------------------------------

MODULES = {
    "shiori": {
        "name": "しおり",
        "role": "出典と資料の専門",
        "scope": ["fact"],
        "scope_note": "事実の質問。世界カプセルから根拠を引き、出典つきで答える",
        "version": "0.2.0",
        "home": "capsule-ai",
        "kind": "ai",
    },
    "akari": {
        "name": "あかり",
        "role": "家庭の窓口と統合",
        "scope": ["opinion", "conversation", "personal"],
        "scope_note": "会話・意見・個人的な事。答えの最終形を作る。数値の守りと個人的な事実の守りの担い手",
        "version": "0.11.0",
        "home": "ais-agent",
        "kind": "ai",
    },
    "haruka": {
        "name": "ハルカ",
        "role": "教育の専門",
        "scope": ["education"],
        "scope_note": "教科の事実と学びの質問。教科書群と学習の段階に沿って答える",
        "version": "0.1.0 (haruka_vlm)",
        "home": "haruka-server",
        "kind": "ai",
    },
    "erika": {
        "name": "エリカ",
        "role": "外部対応の専門",
        "scope": ["external"],
        "scope_note": "外の場での受け答えと取り次ぎ。本システムでは下書きと取り次ぎの受け口のみ（送信しない）",
        "version": "―（実体は Replit）",
        "home": "discord-ai-bot (Replit)",
        "kind": "external",
    },
    "core": {
        "name": "中央（中心核）",
        "role": "管理システム",
        "scope": ["*"],
        "scope_note": "総合システム全体の管理（振り分けの決定・連装の組み立て・統合と点検・状態の把握・記録）。統合は出典優先（多数決なし）",
        "version": "十諦論アーキテクチャエンジン多連装モジュール型（center.py＋JutaiIntegrator）",
        "home": "megacloud-virtual-large",
        "kind": "core",
    },
    "basedb": {
        "name": "基盤DB",
        "role": "知識の置き場",
        "scope": ["*"],
        "scope_note": "世界カプセル・要点層・教科書群・世界辞書の集約検索",
        "version": "0.2.0",
        "home": "megacloud-virtual-large",
        "kind": "store",
    },
    "routes": {
        "name": "経路群",
        "role": "一般の生成",
        "scope": ["summary", "general"],
        "scope_note": "整理・要約とその他の一般の質問。無料APIと手元モデルの多連装（従来の仮想大規模モデル）",
        "version": "0.9.3",
        "home": "megacloud-virtual-large",
        "kind": "engine",
    },
}


def module_table():
    """台帳の一覧（辞書の列）を返す。"""
    return [dict(key=k, **v) for k, v in MODULES.items()]


def render_ledger(statuses=None):
    """台帳を Markdown の表で描く（モジュール台帳.md の生成用）。"""
    statuses = statuses or {}
    lines = ["| モジュール | 役目 | 専門の範囲 | 版 | 置き場 | 稼働 |",
             "|---|---|---|---|---|---|"]
    for row in module_table():
        st = statuses.get(row["key"], "―")
        lines.append("| %s | %s | %s | %s | %s | %s |"
                     % (row["name"], row["role"], row["scope_note"],
                        row["version"], row["home"], st))
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# アダプタ（実体への受け口）
# ---------------------------------------------------------------------------

def _candidate(module, status, answer=None, sources=None, note="",
               raw_status=None):
    return {"module": module, "status": status, "answer": answer,
            "sources": sources or [], "note": note,
            "raw_status": raw_status}


def _strip_citation_footer(text):
    """答え本文の末尾に付いた出典表記（「出典: …」の行）を取り除く。

    しおり・ハルカの答えは、本文の末尾に出典表記を付けた形で
    返ってくる。出典その物は候補の sources へ別に載せるため、
    本文に残す必要はない。v0.9.1 の実測では、出典表記の中の
    DOI の数字（10.5281 や登録番号）が答えの数値として数えられ、
    出典本文との照合（passes_grounding）が「答えの数値が全て
    出典に在るか」で落ち、正しい候補の照合が未確定に倒れた。
    そのため、受け口の境界で出典表記を本文から分ける
    （v0.9.2）。出典表記だけの本文にはならない（本文が空に
    なる場合は元の本文をそのまま返す）。
    """
    lines = (text or "").rstrip().split("\n")
    while lines and lines[-1].strip().startswith("出典"):
        lines.pop()
        while lines and not lines[-1].strip():
            lines.pop()
    out = "\n".join(lines).strip()
    return out if out else (text or "")


def _load(path, modname):
    if path not in sys.path:
        sys.path.insert(0, path)
    import importlib
    return importlib.import_module(modname)


class ShioriAdapter:
    """しおり（capsule-ai/ask.py の ask）への受け口。"""

    key = "shiori"
    _mod = None

    def probe(self):
        try:
            self._get()
            return "ready"
        except Exception as e:  # noqa: BLE001
            return "unavailable: %s" % str(e)[:80]

    def _get(self):
        if ShioriAdapter._mod is None:
            ShioriAdapter._mod = _load(os.path.join(WS, "capsule-ai"),
                                       "ask")
        return ShioriAdapter._mod

    def answer(self, question, **_kw):
        try:
            mod = self._get()
        except Exception as e:  # noqa: BLE001
            return _candidate(self.key, "error",
                              note="読み込み失敗: %s" % str(e)[:160])
        try:
            res = mod.ask(question)
        except Exception as e:  # noqa: BLE001
            # RateLimited 等も含め、補いへ回せる形で返す
            return _candidate(self.key, "error",
                              note="%s: %s" % (type(e).__name__,
                                               str(e)[:160]))
        ans = (res or {}).get("answer")
        status = (res or {}).get("status")
        if not ans or ans.strip() == "分からない":
            return _candidate(self.key, "unknown", answer=None,
                              note="しおり: 材料が定まらなかった",
                              raw_status=status)
        ans = _strip_citation_footer(ans)
        sources = []
        cap = (res or {}).get("capsule_result") or {}
        src = cap.get("source") if isinstance(cap, dict) else None
        if isinstance(src, dict) and src.get("article_title"):
            sources.append({"title": src["article_title"],
                            "citation": "記事「%s」" % src["article_title"],
                            "text": cap.get("excerpt", "")})
        return _candidate(self.key, "ok", answer=ans, sources=sources,
                          note="しおり: 出典引き", raw_status=status)


class AkariAdapter:
    """あかり（ais-agent の AisAgent.ask）への受け口。

    あかりの答えは最終形として扱い、総合システム側では生成で
    書き換えない（数値の守り等はあかり内部の点検が担う）。
    """

    key = "akari"
    _agent = None

    def probe(self):
        try:
            self._get()
            return "ready"
        except Exception as e:  # noqa: BLE001
            return "unavailable: %s" % str(e)[:80]

    def _get(self):
        if AkariAdapter._agent is None:
            mod = _load(os.path.join(WS, "ais-agent"), "ais_agent")
            AkariAdapter._agent = mod.AisAgent()
        return AkariAdapter._agent

    def answer(self, question, **_kw):
        try:
            agent = self._get()
        except Exception as e:  # noqa: BLE001
            return _candidate(self.key, "error",
                              note="読み込み失敗: %s" % str(e)[:160])
        try:
            rec = agent.ask(question)
        except Exception as e:  # noqa: BLE001
            return _candidate(self.key, "error",
                              note="%s: %s" % (type(e).__name__,
                                               str(e)[:160]))
        rec = rec or {}
        ans = rec.get("answer")
        if not rec.get("ok") or not ans:
            return _candidate(self.key, "unknown", answer=None,
                              note="あかり: 答えが定まらなかった（%s）"
                                   % str(rec.get("error", ""))[:120],
                              raw_status=rec.get("outcome"))
        sources = []
        kn = rec.get("knowledge") or {}
        if kn.get("status") == "found" and kn.get("title"):
            sources.append({"title": kn["title"], "citation": "",
                            "text": ""})
        status = "unknown" if rec.get("outcome") == "unknown" else "ok"
        if status == "unknown":
            ans = None
        return _candidate(self.key, status, answer=ans, sources=sources,
                          note="あかり: %s" % rec.get("outcome", ""),
                          raw_status=rec.get("outcome"))


class HarukaAdapter:
    """ハルカ（haruka-server の HarukaService.ask）への受け口。

    連装（HARUKA_VLM=1）を有効にして呼ぶ。ハルカ内部で基盤DBの
    材料引きと中心核の点検まで通る形（haruka_vlm）。
    """

    key = "haruka"
    _svc = None

    def probe(self):
        try:
            self._get()
            return "ready"
        except Exception as e:  # noqa: BLE001
            return "unavailable: %s" % str(e)[:80]

    def _get(self):
        if HarukaAdapter._svc is None:
            os.environ.setdefault("HARUKA_VLM", "1")
            mod = _load(os.path.join(WS, "haruka-server"),
                        "haruka_server")
            HarukaAdapter._svc = mod.HarukaService()
        return HarukaAdapter._svc

    def answer(self, question, level="こうがくねん", **_kw):
        try:
            svc = self._get()
        except Exception as e:  # noqa: BLE001
            return _candidate(self.key, "error",
                              note="読み込み失敗: %s" % str(e)[:160])
        try:
            res = svc.ask(question, level)
        except Exception as e:  # noqa: BLE001
            return _candidate(self.key, "error",
                              note="%s: %s" % (type(e).__name__,
                                               str(e)[:160]))
        res = res or {}
        ans = res.get("answer")
        if ans:
            ans = _strip_citation_footer(ans)
        status = res.get("status")
        sources = []
        if res.get("source"):
            sources.append({"title": str(res["source"]), "citation": "",
                            "text": ""})
        if status == "found" and ans:
            return _candidate(self.key, "ok", answer=ans,
                              sources=sources, note="ハルカ: 教科書群から",
                              raw_status=status)
        if status in ("opinion", "personal") and ans:
            return _candidate(self.key, "ok", answer=ans,
                              sources=[], note="ハルカ: 種類別の答え",
                              raw_status=status)
        return _candidate(self.key, "unknown", answer=None,
                          note="ハルカ: 根拠が定まらなかった",
                          raw_status=status)


class ErikaAdapter:
    """エリカの受け口（下書きと取り次ぎのみ。送信はしない）。

    実体は Replit 上の Discord ボットで、本システムからは呼び
    出せない。外向きの依頼を受けたら:
      1. 依頼文の中の事実の質問を取り出し、しおりへ取り次いで
         出典つきの材料を得る（取り次ぎ先は差し替え可能）。
      2. 返信の下書きを作って返す（status="draft",
         will_send=False を必ず付ける）。
    """

    key = "erika"

    def __init__(self, delegate=None):
        # delegate: 質問文 → しおり候補（テスト差し替え用）
        self._delegate = delegate

    def probe(self):
        return "interface-only（実体は Replit、送信なし）"

    def _ask_shiori(self, question):
        if self._delegate is not None:
            return self._delegate(question)
        return ShioriAdapter().answer(question)

    def handle(self, text, **_kw):
        """外部対応の依頼文から、下書きを作る。"""
        text = (text or "").strip()
        if not text:
            return {"module": self.key, "status": "error",
                    "answer": None, "draft": None, "will_send": False,
                    "delegated": [], "note": "依頼文が空です"}
        delegated = []
        body = text
        cand = self._ask_shiori(text)
        if cand.get("status") == "ok" and cand.get("answer"):
            delegated.append({"to": "shiori", "status": "ok",
                              "answer": cand["answer"],
                              "sources": cand.get("sources", [])})
            body = cand["answer"]
        else:
            delegated.append({"to": "shiori",
                              "status": cand.get("status", "unknown"),
                              "answer": None, "sources": []})
        draft = ("【返信の下書き（未送信）】\n%s" % body)
        return {"module": self.key, "status": "draft",
                "answer": None, "draft": draft, "will_send": False,
                "delegated": delegated,
                "note": "エリカ受け口: 下書きまで（実送信はしない）"}


class BaseDBAdapter:
    """基盤DB（basedb.search）への受け口。材料置き場。"""

    key = "basedb"

    def probe(self):
        try:
            from . import basedb
            st = basedb.status()
            return "ready（%s）" % st.get("status", "ok")
        except Exception as e:  # noqa: BLE001
            return "unavailable: %s" % str(e)[:80]

    def search(self, question, **_kw):
        from . import basedb
        return basedb.search(question)


def default_adapters():
    return {"shiori": ShioriAdapter(), "akari": AkariAdapter(),
            "haruka": HarukaAdapter(), "erika": ErikaAdapter(),
            "basedb": BaseDBAdapter()}


def probe_all(adapters=None):
    """各モジュールの稼働状態を返す（台帳・--status 用）。

    core と routes は本パッケージ内部のため、読み込みの成否で
    判定する。重い実呼び出しはしない。
    """
    adapters = adapters or default_adapters()
    out = {}
    for key in MODULES:
        if key in adapters and hasattr(adapters[key], "probe"):
            try:
                out[key] = adapters[key].probe()
            except Exception as e:  # noqa: BLE001
                out[key] = "unavailable: %s" % str(e)[:80]
        elif key == "core":
            try:
                from .jutai_integrator import JutaiIntegrator  # noqa
                out[key] = "ready"
            except Exception as e:  # noqa: BLE001
                out[key] = "unavailable: %s" % str(e)[:80]
        elif key == "routes":
            try:
                from .routes import ROUTES  # noqa
                out[key] = "ready（経路 %d）" % len(ROUTES)
            except Exception as e:  # noqa: BLE001
                out[key] = "unavailable: %s" % str(e)[:80]
        else:
            out[key] = "―"
    return out


__all__ = ["MODULES", "module_table", "render_ledger",
           "ShioriAdapter", "AkariAdapter", "HarukaAdapter",
           "ErikaAdapter", "BaseDBAdapter", "default_adapters",
           "probe_all"]
