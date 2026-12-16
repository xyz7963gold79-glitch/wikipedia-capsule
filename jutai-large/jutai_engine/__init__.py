# -*- coding: utf-8 -*-
"""十諦論・演算エンジン（jutai-large 第4段）。

十諦論アーキテクチャの処理（十層と三諦の推論）を、再利用できる
演算エンジンとして束ねたパッケージ。処理の中身は既存の pipeline／
layers が担い、このパッケージは統一した呼び出し口を提供する。
設計は 演算エンジン設計書.md を参照。
"""
import os
import sys

# 同じ置き場所（jutai-large/）にある pipeline／providers／layers を
# どの場所から import されても引けるよう、親フォルダを道に入れる。
_PARENT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PARENT not in sys.path:
    sys.path.insert(0, _PARENT)

from jutai_engine.engine import (  # noqa: E402
    ENGINE_VERSION,
    STAGES,
    EngineResult,
    JutaiEngine,
)
from jutai_engine.jushiki import (  # noqa: E402
    VERSION as JUSHIKI_VERSION,
    JushikiEngine,
    JushikiResult,
)
from jutai_engine.reasoning import (  # noqa: E402
    FLEET_STAGE_PROVIDERS,
    VERSION as REASONING_VERSION,
    ReasoningEngine,
    ReasoningResult,
    ReasoningStep,
    fleet_stage_providers,
)
from providers import (  # noqa: E402
    ProviderError,
    ProviderUnavailable,
    RateLimited,
)

__version__ = ENGINE_VERSION

__all__ = [
    "ENGINE_VERSION",
    "STAGES",
    "EngineResult",
    "JutaiEngine",
    "JUSHIKI_VERSION",
    "JushikiEngine",
    "JushikiResult",
    "REASONING_VERSION",
    "ReasoningEngine",
    "ReasoningResult",
    "ReasoningStep",
    "FLEET_STAGE_PROVIDERS",
    "fleet_stage_providers",
    "ProviderError",
    "ProviderUnavailable",
    "RateLimited",
]
