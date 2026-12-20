# -*- coding: utf-8 -*-
"""
極大メガクラウドソフトウェアエンジン多連装型
―「仮想大規模モデル」の受け口と、多連装モジュール群。

構成（各モジュールは単体で差し替え可能）:
  routes    : 経路（答えの出し手）の定義と呼び出し
  router    : 振り分け（どの経路へ・どの方式で出すか）
  parallel  : 並列分担（同時に投げて候補を集める）
  integrate : 統合・点検（出典優先で1つの答えにする。多数決なし）
  jutai_integrator : 思考推論エンジン接続（十諦論。統合の決定へ
              推論エンジンの点検を重ねる多連装モジュール）
  record    : 記録（kuutaruカプセルへ出典つきで残す）
  model     : 仮想大規模モデルの入口（VirtualLargeModel）
"""

from .engine_adapter import PROVIDER_NAME, VirtualLargeEngine
from .fields import FIELD_NAMES, FIELD_POLICIES, classify, policy_for
from .integrate import integrate
from .jutai_integrator import JutaiIntegrator
from .model import MODEL_NAME, MODEL_VERSION, VirtualLargeModel
from .parallel import run_parallel, run_sequential
from .record import Recorder
from .router import Router
from .routes import DEFAULT_ROUTES, ROUTES, ProviderError, RateLimited
from .center import CenterManager
from .system import VirtualLargeSystem

__version__ = MODEL_VERSION
__all__ = ["VirtualLargeModel", "MODEL_NAME", "MODEL_VERSION",
           "VirtualLargeEngine", "PROVIDER_NAME",
           "Router", "Recorder", "integrate", "JutaiIntegrator",
           "run_parallel", "run_sequential",
           "ROUTES", "DEFAULT_ROUTES", "RateLimited", "ProviderError",
           "classify", "policy_for", "FIELD_NAMES", "FIELD_POLICIES",
           "VirtualLargeSystem", "CenterManager"]
