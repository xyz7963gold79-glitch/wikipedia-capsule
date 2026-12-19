# -*- coding: utf-8 -*-
"""
経路カプセル（relay）― 経路の呼び出しと受け渡しの再解釈（0.4.0）。

2026-12-19、代表の指示「Qwen他もクウタルPythonコードに再解釈
して下さい」による。設計は docs/経路の再解釈.md。

考え方:
  あかりと仮想大規模モデルが使う各経路（無料API経路＝Gemini／
  Groq／OpenRouter／Cloudflare、手元の出典引き＝Zカプセル引き・
  要点層・教科書群、手元の小モデル）の呼び出しと受け渡しを、
  クウタルのカプセルとして扱う形に読み直す。

  経路ごとに、3種類のカプセルで受け渡す:
    - 要求カプセル (request) : 経路への入力（質問・messages・
                               分野・方式）。出典＝呼び出し側。
    - 材料カプセル (material): 出典引きが引いた材料（題名・引用・
                               本文）。出典＝引用その物。
    - 応答カプセル (response): 経路の出力（本文・モデル名・状態と、
                               材料カプセルへの参照）。出典＝経路名
                               とモデル名。
  経路の違いは、カプセルの中身の違い（種類・出典・材料の有無）
  として表れる。API経路は材料を持たず、出典引き経路は材料
  カプセルを伴う。

  カプセルは Vault に格納され、取り出しは複製照合つき（Vault.get）、
  証明は Vault.prove で行う。受け渡しの途中で中身が変われば、
  照合で分かる形になる。

正直な線引き:
  再解釈は「呼び出し方の統一」であって、各経路の先にあるモデル
  その物の中身を作り替える事ではない。各社のAPIの利用条件は
  従来どおり呼び出し側が守る。本モジュールは文章の受け渡しと
  記録・照合だけを行う。
"""
import json
import time

from .vault import Vault

KIND_REQUEST = "request"
KIND_MATERIAL = "material"
KIND_RESPONSE = "response"
_KINDS = (KIND_REQUEST, KIND_MATERIAL, KIND_RESPONSE)

_FORMAT = "kuutaru-relay/1"


def _now_tag():
    """名前と中身に使う時刻タグ（秒まで、UTC）。"""
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())


class RouteCapsuleStore:
    """経路カプセルの置き場。Vault の上に、3種類のカプセルの
    入れ方・取り方を定める薄い層。

    base_dir: Vault の置き場所（無ければ作る）。
    vault: テスト用などの差し替え口（Vault 互換）。
    """

    def __init__(self, base_dir, vault=None):
        self.vault = vault if vault is not None else Vault(base_dir)
        self.base_dir = base_dir
        self._seq = 0

    # -- 名前 -------------------------------------------------------------
    def _new_name(self, kind, route):
        self._seq += 1
        safe_route = "".join(
            c if (c.isalnum() or c in "-_") else "-"
            for c in str(route or "unknown"))
        return "relay-%s-%s-%s-%04d" % (
            kind, safe_route, _now_tag(), self._seq)

    # -- 共通 -------------------------------------------------------------
    def _put(self, kind, route, payload, source):
        name = self._new_name(kind, route)
        body = {"format": _FORMAT, "kind": kind, "route": route,
                "stored_at": _now_tag(), "payload": payload}
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.vault.put(name, data, source=source)
        return name

    def _get(self, name, kind=None):
        data, _report = self.vault.get(name)  # 複製照合つきの取り出し
        body = json.loads(data.decode("utf-8"))
        if body.get("format") != _FORMAT:
            raise ValueError("経路カプセルの形式が違います: %s" % name)
        if kind is not None and body.get("kind") != kind:
            raise ValueError("経路カプセルの種類が違います: %s は %s"
                             % (name, body.get("kind")))
        return body

    # -- 要求カプセル -------------------------------------------------------
    def put_request(self, route, messages, source, field=None, mode=None):
        """経路への入力を要求カプセルとして格納し、名前を返す。

        messages: {\"role\": ..., \"content\": ...} の列。
        source: 呼び出し側の名乗り（例: 「あかり（ais-agent）」）。
        """
        payload = {"messages": list(messages), "field": field,
                   "mode": mode}
        return self._put(KIND_REQUEST, route, payload, source)

    def get_request(self, name):
        return self._get(name, KIND_REQUEST)

    # -- 材料カプセル -------------------------------------------------------
    def put_material(self, route, material, source=None):
        """出典引きの材料を材料カプセルとして格納し、名前を返す。

        material: {\"title\", \"citation\", \"text\"} の辞書。
        source: 省略時は材料の引用（citation）を出典にする。
        """
        payload = {"title": material.get("title", ""),
                   "citation": material.get("citation", ""),
                   "text": material.get("text", "")}
        return self._put(KIND_MATERIAL, route, payload,
                         source if source is not None
                         else payload["citation"])

    def get_material(self, name):
        return self._get(name, KIND_MATERIAL)

    # -- 応答カプセル -------------------------------------------------------
    def put_response(self, route, response, source=None,
                     material_names=None, request_name=None):
        """経路の出力を応答カプセルとして格納し、名前を返す。

        response: {\"text\", \"model\", \"status\"} を中心とした辞書。
                  sources（材料の列）があれば、そのまま中身にも残す。
        material_names: 対応する材料カプセルの名前の列（参照）。
        request_name: 対応する要求カプセルの名前（参照）。
        source: 省略時は「経路名／モデル名」。
        """
        payload = dict(response)
        payload["materials"] = list(material_names or [])
        payload["request"] = request_name
        if source is None:
            source = "%s／%s" % (route, response.get("model", ""))
        return self._put(KIND_RESPONSE, route, payload, source)

    def get_response(self, name):
        return self._get(name, KIND_RESPONSE)

    # -- 照合・証明・一覧 ---------------------------------------------------
    def verify(self, name):
        return self.vault.verify(name)

    def prove(self, name):
        return self.vault.prove(name)

    def list(self, kind=None):
        """格納済みの経路カプセルの名前の列（種類で絞れる）。"""
        names = [entry["name"] for entry in self.vault.list()
                 if entry["name"].startswith("relay-")]
        if kind is not None:
            if kind not in _KINDS:
                raise ValueError("未知の種類: %s" % kind)
            names = [n for n in names
                     if n.startswith("relay-%s-" % kind)]
        return sorted(names)


def wrap_backend(backend, store, source):
    """経路バックエンドを、経路カプセルで受け渡す形に包む。

    backend: (route_key, messages) -> (本文, モデル名, 出典の列)
             の署名を持つ呼び出し口（仮想大規模モデルの
             routes.default_backend と同じ署名）。
    戻り値: 同じ呼び出し口。ただし戻りは4要素
             (本文, モデル名, 出典の列, {\"capsules\": {...}}) で、
             4番目に要求・材料・応答カプセルの名前が入る。
             受け側が3要素しか見ない作りでも壊れないよう、
             包む前の結果（本文・モデル名・出典）は変えない。
    例外（上限・経路の失敗）は、応答カプセルへ状態だけを記録して
    から、そのまま送り直す（振る舞いは包む前と同じ）。
    """

    def wrapped(route_key, messages):
        req_name = None
        try:
            req_name = store.put_request(route_key, messages, source)
        except Exception:  # noqa: BLE001 - 記録の都合で本体は止めない
            req_name = None
        try:
            text, model, sources = backend(route_key, messages)
        except Exception as e:  # noqa: BLE001 - 状態を残して送り直す
            try:
                store.put_response(
                    route_key,
                    {"text": "", "model": "",
                     "status": type(e).__name__,
                     "detail": str(e)[:200]},
                    request_name=req_name)
            except Exception:  # noqa: BLE001
                pass
            raise
        mat_names = []
        for s in sources or []:
            try:
                mat_names.append(store.put_material(route_key, s))
            except Exception:  # noqa: BLE001
                mat_names.append(None)
        resp_name = None
        try:
            resp_name = store.put_response(
                route_key,
                {"text": text or "", "model": model or "",
                 "status": "ok", "sources": list(sources or [])},
                material_names=[n for n in mat_names if n],
                request_name=req_name)
        except Exception:  # noqa: BLE001
            resp_name = None
        extra = {"capsules": {"request": req_name,
                              "response": resp_name,
                              "materials": mat_names}}
        return text, model, sources, extra

    return wrapped


__all__ = ["RouteCapsuleStore", "wrap_backend",
           "KIND_REQUEST", "KIND_MATERIAL", "KIND_RESPONSE"]
