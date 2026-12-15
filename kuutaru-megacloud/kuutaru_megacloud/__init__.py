# -*- coding: utf-8 -*-
"""クウタル・メガクラウド: クウタル・ブロック形式による分散カプセル蓄積ソフトウェア。"""

from .megacloud import MegaCloud, MegaCloudError
from .compute import ComputeFleet, ComputeError, EngineModule
from .store import DirNode, S3Node, StoreError, make_node
from .auth import KeyStore, PresentedKey
from .crypto import CryptoError

__all__ = ["MegaCloud", "MegaCloudError",
           "ComputeFleet", "ComputeError", "EngineModule",
           "DirNode", "S3Node", "StoreError", "make_node",
           "KeyStore", "PresentedKey", "CryptoError"]
__version__ = "0.4.0"
