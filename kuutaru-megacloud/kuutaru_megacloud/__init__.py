# -*- coding: utf-8 -*-
"""クウタル・メガクラウド: クウタル・ブロック形式による分散カプセル蓄積ソフトウェア。"""

from .megacloud import MegaCloud, MegaCloudError
from .compute import ComputeFleet, ComputeError, EngineModule
from .store import DirNode, S3Node, StoreError, make_node

__all__ = ["MegaCloud", "MegaCloudError",
           "ComputeFleet", "ComputeError", "EngineModule",
           "DirNode", "S3Node", "StoreError", "make_node"]
__version__ = "0.3.0"
