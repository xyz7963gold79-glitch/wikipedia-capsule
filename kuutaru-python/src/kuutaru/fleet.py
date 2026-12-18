# -*- coding: utf-8 -*-
"""
Fleet（多連装）: 領域（ドメイン）ごとの Vault への振り分け。

ハルカの多連装（領域ごとのエンジンへ知識を分けて格納する形）と同じ
考え方を、ライブラリのAPIとして一般化したもの。各領域は独立した
Vault（独立した索引・ノード群・鍵を持てる）で、Fleet が名前と領域を
見て振り分ける。

- 領域を指定した put/get: その領域の Vault が担当する。
- 領域を指定しない put: 名前のハッシュで領域を決める（決定的な振り分け。
  同じ名前は常に同じ領域へ行く）。get も同じ決めで探す。
- 領域をまたいだ list / verify_all も提供する。
"""
import hashlib
import os

from .errors import KuutaruError, NotFoundError
from .vault import Vault


class Fleet:
    def __init__(self, base_dir: str, domains, **vault_kw):
        if not domains:
            raise KuutaruError("Fleet には少なくとも1つの領域が必要です")
        self.base_dir = base_dir
        self.domains = list(domains)
        self._vault_kw = vault_kw
        self._vaults = {}

    def vault(self, domain: str) -> Vault:
        if domain not in self.domains:
            raise KuutaruError(f"unknown domain: {domain}")
        if domain not in self._vaults:
            safe = hashlib.sha256(domain.encode()).hexdigest()[:12]
            path = os.path.join(self.base_dir, f"domain-{safe}")
            self._vaults[domain] = Vault(path, **self._vault_kw)
        return self._vaults[domain]

    def route(self, name: str) -> str:
        """名前から決定的に領域を選ぶ。"""
        h = int.from_bytes(hashlib.sha256(name.encode()).digest()[:8], "big")
        return self.domains[h % len(self.domains)]

    def put(self, name: str, data: bytes, source: str = "",
            domain: str = None) -> dict:
        d = domain or self.route(name)
        receipt = self.vault(d).put(name, data, source=source)
        receipt["domain"] = d
        return receipt

    def get(self, name: str, domain: str = None):
        if domain is not None:
            data, report = self.vault(domain).get(name)
            report["domain"] = domain
            return data, report
        # 領域が分からない場合は、決定的な振り分け先を先に試し、
        # 無ければ全領域を探す（領域指定で put された物も拾える）。
        order = [self.route(name)] + [d for d in self.domains
                                      if d != self.route(name)]
        for d in order:
            try:
                data, report = self.vault(d).get(name)
                report["domain"] = d
                return data, report
            except NotFoundError:
                continue
        raise NotFoundError(f"not found in any domain: {name}")

    def get_data(self, name: str, domain: str = None) -> bytes:
        data, _ = self.get(name, domain=domain)
        return data

    def delete(self, name: str, domain: str = None) -> dict:
        """担当領域の Vault で delete する。領域無指定の場合は
        振り分け先を先に試し、無ければ全領域を探す。"""
        if domain is not None:
            r = self.vault(domain).delete(name)
            r["domain"] = domain
            return r
        order = [self.route(name)] + [d for d in self.domains
                                      if d != self.route(name)]
        for d in order:
            try:
                r = self.vault(d).delete(name)
                r["domain"] = d
                return r
            except NotFoundError:
                continue
        raise NotFoundError(f"not found in any domain: {name}")

    def verify(self, name: str, domain: str = None) -> dict:
        if domain is not None:
            v = self.vault(domain).verify(name)
            v["domain"] = domain
            return v
        _, report = self.get(name)
        return self.vault(report["domain"]).verify(name) | {
            "domain": report["domain"]}

    def prove(self, name: str, domain: str = None) -> dict:
        if domain is not None:
            cert = self.vault(domain).prove(name)
            cert["domain"] = domain
            return cert
        _, report = self.get(name)
        cert = self.vault(report["domain"]).prove(name)
        cert["domain"] = report["domain"]
        return cert

    def list(self):
        out = []
        for d in self.domains:
            for item in self.vault(d).list():
                out.append(item | {"domain": d})
        return out
