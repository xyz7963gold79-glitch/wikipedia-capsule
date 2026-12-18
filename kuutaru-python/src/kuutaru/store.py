# -*- coding: utf-8 -*-
"""
分散配置層（ノード）

ノードはデータの置き場所1つ。置く・取る・有無だけの小さな interface。
本ライブラリではローカルディレクトリの DirNode のみを同梱する
（S3互換ノードはクウタル・メガクラウド側に実装済みのため、ここでは
重複させない。ノードの差し替えは put/get/has を持つ物を作れば可能）。

配置の方針（メガクラウドと同じ）:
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
        return os.path.join(self.root, "capsules", capsule_id_hex + ".kcp")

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

    def delete(self, capsule_id_hex: str) -> bool:
        """カプセルファイルを消す。消せたら True、元々無ければ False。"""
        p = self._path(capsule_id_hex)
        if not os.path.exists(p):
            return False
        os.remove(p)
        return True

    def list_ids(self):
        """このノードに置かれているカプセルID（16進）の並び。"""
        d = os.path.join(self.root, "capsules")
        if not os.path.isdir(d):
            return []
        return sorted(fn[:-4] for fn in os.listdir(d)
                      if fn.endswith(".kcp"))


def placement(capsule_id: bytes, n_nodes: int, replication: int):
    """カプセルを置くノード番号のリスト（主ノード先頭）。"""
    if n_nodes <= 0:
        raise ValueError("no nodes")
    r = max(1, min(replication, n_nodes))
    start = int.from_bytes(hashlib.sha256(capsule_id).digest()[:8], "big") % n_nodes
    return [(start + k) % n_nodes for k in range(r)]
