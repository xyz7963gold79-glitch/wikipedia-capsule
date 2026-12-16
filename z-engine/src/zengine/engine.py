# -*- coding: utf-8 -*-
"""
Z変換エンジン: Z方程式を「変換アーキテクチャ」として実装した中心。

定式 【{(0~∞)×Χ}≦∞】=Ζ、Ζ=(0~∞) との対応（設計の詳細は docs/設計.md）:
  (0~∞)  変換の対象となる入力全体。
  Χ      Context（出典・条件・制限）。入力に添えて明示し、封印の
         対象に含める。
  ×      層の重なり。変換は層の列（順序つき）として組み、復路は
         逆順に解く。
  ≦∞    封印（閉じ）。マニフェストと出力のハッシュから封印を作り、
         復路では照合を通った時だけ閉じが成り立つ。照合に落ちれば
         データは返さない。
  Ζ      復元された全体。往復の末に元の全体と一致する事
         （Ζ=(0~∞)）を、全体ハッシュの照合で確かめる。
  入れ子 パッケージの直列化バイト列を次の変換の入力にする事で、
         M(n+1) = 変換（M(n)）の段を重ねられる。各段とも封印で
         閉じ、復路は段を逆にたどる。

正直な線引き: 封印は SHA-256 に基づく破損・改変の検出であり、
電子署名ではない。マニフェストと封印を丸ごと作り替えられる相手
への対抗は、暗号化層と Vault の証明の側に拠る（設計文書に明記）。
"""
import hashlib
import json
import time

from .context import Context
from .errors import SealError, ZEngineError
from .package import ZPackage

ENGINE_VERSION = "0.1.0"
PACKAGE_FORMAT = "z-engine-package/1"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical(manifest_without_seal: dict) -> bytes:
    return json.dumps(manifest_without_seal, ensure_ascii=False,
                      sort_keys=True, separators=(",", ":")).encode("utf-8")


def _seal_of(manifest: dict) -> str:
    body = {k: v for k, v in manifest.items() if k != "seal"}
    return _sha256(_canonical(body)
                   + bytes.fromhex(manifest["output"]["sha256"]))


class ZEngine:
    """層の列と文脈を持ち、変換（封印つき）と復元を行う。"""

    def __init__(self, layers=(), context: Context = None):
        self.layers = list(layers)
        self.context = context or Context()

    # ---------- 往路 ----------
    def transform(self, data: bytes, context: Context = None) -> ZPackage:
        ctx = context or self.context
        data = bytes(data)
        cur = data
        for layer in self.layers:
            cur = layer.forward(cur)
        manifest = {
            "format": PACKAGE_FORMAT,
            "engine_version": ENGINE_VERSION,
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "context": ctx.to_dict(),
            "layers": [layer.describe() for layer in self.layers],
            "input": {"size": len(data), "sha256": _sha256(data)},
            "output": {"size": len(cur), "sha256": _sha256(cur)},
        }
        manifest["seal"] = _seal_of(manifest)
        return ZPackage(manifest, cur)

    # ---------- 復路 ----------
    def untransform(self, package: ZPackage) -> bytes:
        m = package.manifest or {}
        if m.get("format") != PACKAGE_FORMAT:
            raise ZEngineError("パッケージの形式が合いません")
        # 閉じの照合（1）: 出力がマニフェストの記録と合うか。
        out = m.get("output") or {}
        if len(package.payload) != out.get("size") \
                or _sha256(package.payload) != out.get("sha256"):
            raise SealError("封印の照合に失敗しました（出力が記録と合いません）")
        # 閉じの照合（2）: 封印その物がマニフェストから作り直せるか。
        if not m.get("seal") or _seal_of(m) != m["seal"]:
            raise SealError("封印の照合に失敗しました（封印が合いません）")
        # 層構成が封印時と合うエンジンでなければ解かない。
        mine = [layer.describe() for layer in self.layers]
        if mine != m.get("layers"):
            raise ZEngineError(
                "層構成が封印時と合いません"
                "（層の並び・鍵の控えまで含めて一致が必要です）")
        cur = package.payload
        for layer in reversed(self.layers):
            cur = layer.inverse(cur)
        # Ζ=(0~∞): 復元した全体が、元の全体と一致する事を確かめる。
        inp = m.get("input") or {}
        if len(cur) != inp.get("size") or _sha256(cur) != inp.get("sha256"):
            raise SealError("復元結果が元の全体と一致しません")
        return cur

    # ---------- 入れ子 ----------
    def wrap(self, package: ZPackage, context: Context = None) -> ZPackage:
        """パッケージを直列化し、次の段の入力として変換する（M(n+1)）。"""
        return self.transform(package.to_bytes(), context=context)

    def unwrap(self, package: ZPackage) -> ZPackage:
        """入れ子の1段を解き、内側のパッケージを返す。"""
        return ZPackage.from_bytes(self.untransform(package))
