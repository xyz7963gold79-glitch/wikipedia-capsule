# -*- coding: utf-8 -*-
"""
連装カプセル ― 複数システムモジュール型への Z方程式（クウタル技術）
の適用（v0.9.1、2026-12-20、代表の指示「Z方程式を適用してください」）。

v0.9.0 では、モジュール（しおり・あかり・ハルカ・エリカ）から
中央管理システムへの受け渡しは、素の辞書のままだった。本モジュール
は、その受け渡しをクウタル技術の経路カプセル（kuutaru.relay の
要求・材料・応答の3種カプセル）に統一する:

  1. 呼び出しの前に、質問を「要求カプセル」として Vault へ格納
     する（出典＝中央管理システム）。
  2. モジュールの候補が返ったら、出典を「材料カプセル」、候補を
     「応答カプセル」として格納する（応答カプセルは材料・要求への
     参照を持つ）。
  3. 中央は、応答カプセルを Vault から複製照合つきで取り直し
     （Vault.get は複製ごとの Merkle 照合と全体 SHA-256 の照合を
     通す）、格納した中身と一致する事を確かめてから候補として
     受け取る。途中で中身が変われば、照合で分かる形になる。

カプセル化の価値は圧縮ではない（2026-12-20 の応用実証の結論
どおり）。証明・照合・複製配置にある。テキストの受け渡しでは
Vault 側の圧縮が多少効く事もあるが、それは副次的な物として
実測で扱う。

線引き（record.py／capsule_routes.py と同じ流儀）:
  - カプセルの格納・照合に失敗しても、本体の受け渡しは止めない。
    その場合は素の候補をそのまま返し、記録（note と refs）に
    理由を残す。
  - 候補の中身（本文・状態・出典）は変えない。取り直した中身が
    格納した中身と一致しない場合は、元の候補を返して不一致を
    記録する。
  - 統合の規則と「分からない」へ倒す原則には触らない。ここは
    受け渡しの形だけを担う。
"""
import json
import os

from .capsule_routes import SOURCE_LABEL, load_kuutaru

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_VAULT_DIR = os.path.join(ROOT, "data", "system-vault")

CENTER_SOURCE = "中央管理システム（center.py）／" + SOURCE_LABEL


class SystemCapsuleBus:
    """モジュール⇔中央の受け渡しを経路カプセルで担うバス。

    base_dir: カプセルの置き場（Vault のディレクトリ）。
    store: RouteCapsuleStore の差し替え（テスト用）。
    """

    def __init__(self, base_dir=DEFAULT_VAULT_DIR, store=None):
        self.base_dir = base_dir
        self.available = False
        self.unavailable_reason = ""
        if store is not None:
            self.store = store
            self.available = True
            return
        try:
            kuutaru = load_kuutaru()
            self.store = kuutaru.RouteCapsuleStore(base_dir)
            self.available = True
        except Exception as e:  # noqa: BLE001 - 無ければ素通しにする
            self.store = None
            self.unavailable_reason = "%s: %s" % (type(e).__name__,
                                                  str(e)[:160])

    # -- 要求カプセル -------------------------------------------------
    def begin(self, route, question, field=None, mode=None):
        """質問を要求カプセルとして格納し、名前を返す（失敗時は None）。"""
        if not self.available:
            return None
        try:
            messages = [{"role": "user", "content": str(question)}]
            return self.store.put_request(
                route, messages, CENTER_SOURCE, field=field,
                mode=mode or "system-handoff")
        except Exception:  # noqa: BLE001 - 記録の都合で本体は止めない
            return None

    # -- 材料カプセル -------------------------------------------------
    def store_materials(self, route, sources):
        """出典の列を材料カプセルとして格納し、名前の列を返す。

        格納できなかった材料は None を入れる（順序は保つ）。
        """
        names = []
        if not self.available:
            return [None] * len(sources or [])
        for s in sources or []:
            try:
                names.append(self.store.put_material(route, s))
            except Exception:  # noqa: BLE001
                names.append(None)
        return names

    # -- 応答カプセル（候補の受け渡し） --------------------------------
    def complete(self, route, cand, request_name=None):
        """候補を応答カプセルへ格納し、照合つきで取り直して返す。

        戻り値: (候補, refs, verified)
          refs = {"request": 名前 or None, "response": 名前 or None,
                  "materials": [名前 or None, ...]}
          verified = 取り直した中身が格納した中身と一致したか。
        候補の中身は変えない（一致しない・失敗した時は元の候補を
        そのまま返し、note に理由を追記する）。
        """
        refs = {"request": request_name, "response": None,
                "materials": []}
        if not self.available:
            return cand, refs, False
        sources = list(cand.get("sources") or [])
        refs["materials"] = self.store_materials(route, sources)
        payload = {"text": cand.get("answer") or "",
                   "model": cand.get("module") or route,
                   "status": cand.get("status") or "",
                   "sources": sources,
                   "note": cand.get("note") or "",
                   "raw_status": cand.get("raw_status")}
        try:
            resp_name = self.store.put_response(
                route, payload,
                material_names=[n for n in refs["materials"] if n],
                request_name=request_name)
        except Exception as e:  # noqa: BLE001
            return self._note(cand, "カプセル格納に失敗: %s"
                              % str(e)[:120]), refs, False
        refs["response"] = resp_name
        # 複製照合つきの取り直し（Vault.get が Merkle 照合と全体
        # ハッシュ照合を通す）。ここで例外が出れば中身が壊れて
        # いるという事なので、元の候補へ理由を残して返す。
        try:
            body = self.store.get_response(resp_name)
        except Exception as e:  # noqa: BLE001
            return self._note(cand, "カプセルの取り直しで照合に失敗: "
                              "%s: %s" % (type(e).__name__,
                                          str(e)[:120])), refs, False
        got = body.get("payload") or {}
        same = (got.get("text") == payload["text"]
                and got.get("status") == payload["status"]
                and got.get("sources") == payload["sources"])
        if not same:
            return self._note(cand, "カプセルの中身が格納時と一致しない"
                              ), refs, False
        return cand, refs, True

    def complete_payload(self, route, payload, sources=None,
                         request_name=None):
        """候補以外の受け渡し（エリカの下書き等）の汎用形。

        payload（辞書）を応答カプセルへ格納し、照合つきで取り直す。
        戻り値: (payload, refs, verified)。payload の中身は変えない。
        """
        refs = {"request": request_name, "response": None,
                "materials": []}
        if not self.available:
            return payload, refs, False
        refs["materials"] = self.store_materials(route,
                                                  sources or [])
        body_payload = dict(payload)
        body_payload.setdefault("text", "")
        body_payload.setdefault("status", "")
        body_payload.setdefault("model", route)
        try:
            resp_name = self.store.put_response(
                route, body_payload,
                material_names=[n for n in refs["materials"] if n],
                request_name=request_name)
            refs["response"] = resp_name
            body = self.store.get_response(resp_name)
        except Exception:  # noqa: BLE001
            return payload, refs, False
        got = body.get("payload") or {}
        same = all(got.get(k) == body_payload.get(k)
                   for k in body_payload)
        return payload, refs, bool(same)

    # -- 照合・証明 -----------------------------------------------------
    def verify(self, name):
        if not self.available:
            return None
        return self.store.verify(name)

    def prove(self, name):
        if not self.available:
            return None
        return self.store.prove(name)

    @staticmethod
    def _note(cand, extra):
        cand = dict(cand)
        note = cand.get("note") or ""
        cand["note"] = (note + "／" if note else "") + extra
        return cand


def make_bus(base_dir=DEFAULT_VAULT_DIR):
    """連装カプセルのバスを作る（作れなければ None）。"""
    bus = SystemCapsuleBus(base_dir)
    return bus if bus.available else None


__all__ = ["SystemCapsuleBus", "make_bus", "DEFAULT_VAULT_DIR",
           "CENTER_SOURCE"]
