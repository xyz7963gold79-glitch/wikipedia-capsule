# -*- coding: utf-8 -*-
"""
分散配置層（ノード）

「ノード」はデータの置き場所1つを表す。本実装のノードはローカルディレクトリで、
実在のクラウド基盤（S3等）への接続ではない（設計書に明記）。
ノードの差し替えができるよう、置く・取る・有無だけの小さな interface にしてある。

配置の方針:
  カプセル i の主ノード = sha256(capsule_id) をノード数で割った余り。
  複製は続く (replication - 1) 個のノードへ環状に置く。
"""
import hashlib
import os

class DirNode:
    def __init__(self, node_id: str, root: str):
        self.node_id = node_id
        self.root = root
        os.makedirs(os.path.join(root, "capsules"), exist_ok=True)

    def _path(self, capsule_id_hex: str) -> str:
        return os.path.join(self.root, "capsules", capsule_id_hex + ".kcap")

    def put(self, capsule_id_hex: str, blob: bytes):
        tmp = self._path(capsule_id_hex) + ".tmp"
        with open(tmp, "wb") as f:
            f.write(blob)
        os.replace(tmp, self._path(capsule_id_hex))

    def get(self, capsule_id_hex: str):
        p = self._path(capsule_id_hex)
        if not os.path.exists(p):
            return None
        with open(p, "rb") as f:
            return f.read()

    def has(self, capsule_id_hex: str) -> bool:
        return os.path.exists(self._path(capsule_id_hex))

def placement(capsule_id: bytes, n_nodes: int, replication: int):
    """カプセルを置くノード番号のリスト（主ノード先頭）。"""
    if n_nodes <= 0:
        raise ValueError("no nodes")
    r = max(1, min(replication, n_nodes))
    start = int.from_bytes(hashlib.sha256(capsule_id).digest()[:8], "big") % n_nodes
    return [(start + k) % n_nodes for k in range(r)]
