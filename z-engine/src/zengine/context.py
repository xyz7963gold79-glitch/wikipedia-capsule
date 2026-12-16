# -*- coding: utf-8 -*-
"""
文脈 Χ（カイ）: 変換に添える条件の束。

Z方程式の読み直し（多重多層圧縮処理技術工学としての再解釈）では、
Χ は「各単位が全体と切り離されず、全体への関わりを同時に含む形」
に対応する。本エンジンでは、変換の単位が孤立したバイト列ではなく、
出典・条件・制限を伴ったまま扱われる形として具体化する。

拡張形（2026-11-17）【(0~∞)+(制限の有数、条件による有数)】の
「制限」と「条件」は、ここでは restrictions（制限の文字列の並び）と
conditions（条件の名前と値）として入力側に明示し、封印の対象である
マニフェストへそのまま記録する。条件を後から変えたマニフェストは
封印の照合を通らない。
"""
import json

from .errors import ZEngineError


class Context:
    """変換の文脈。source=出典、conditions=条件、restrictions=制限。"""

    def __init__(self, source: str = "", conditions: dict = None,
                 restrictions=None):
        self.source = source or ""
        self.conditions = dict(conditions or {})
        self.restrictions = [str(r) for r in (restrictions or [])]
        try:
            json.dumps(self.conditions, ensure_ascii=False)
        except (TypeError, ValueError) as e:
            raise ZEngineError(
                "conditions は JSON にできる値だけで構成してください") from e

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "conditions": self.conditions,
            "restrictions": list(self.restrictions),
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Context":
        d = d or {}
        return cls(source=d.get("source", ""),
                   conditions=d.get("conditions") or {},
                   restrictions=d.get("restrictions") or [])

    def __eq__(self, other):
        return isinstance(other, Context) and self.to_dict() == other.to_dict()

    def __repr__(self):
        return f"Context({self.to_dict()!r})"
