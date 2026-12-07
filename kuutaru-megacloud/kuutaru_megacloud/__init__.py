# -*- coding: utf-8 -*-
"""クウタル・メガクラウド: クウタル・ブロック形式による分散カプセル蓄積ソフトウェア。"""

from .megacloud import MegaCloud, MegaCloudError
from .compute import ComputeFleet, ComputeError, EngineModule

__all__ = ["MegaCloud", "MegaCloudError",
           "ComputeFleet", "ComputeError", "EngineModule"]
__version__ = "0.2.0"
