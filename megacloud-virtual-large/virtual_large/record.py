# -*- coding: utf-8 -*-
"""
記録モジュール。

質問・各経路の候補・統合の結果・食い違いを、出典つきで残す部品。
正本は kuutaru（v0.3.0）の Vault（カプセル格納・ハッシュ検証つき）。
kuutaru が見つからない環境では、手元の JSONL ファイルへ落とす
（記録を欠かさないための受け皿。その旨は結果に明記する）。

kuutaru の探し方（エージェント調整係と同じ流儀）:
  1. 環境変数 VLM_KUUTARU_SRC の指定
  2. 導入済みの kuutaru（import）
  3. ~/workspace/kuutaru-python/src
"""
import hashlib
import json
import os
import time

HOME = os.path.expanduser("~")
DEFAULT_LOCAL_LOG = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data", "records.jsonl")


def load_kuutaru():
    """kuutaru モジュールを読み込んで返す。無ければ None。"""
    import sys
    explicit = os.environ.get("VLM_KUUTARU_SRC") or ""
    candidates = []
    if explicit:
        candidates.append(explicit)
    candidates.append(os.path.join(HOME, "workspace", "kuutaru-python", "src"))
    try:
        import kuutaru  # noqa: F401
        return kuutaru
    except Exception:
        pass
    for cand in candidates:
        if os.path.isdir(os.path.join(cand, "kuutaru")):
            if cand not in sys.path:
                sys.path.insert(0, cand)
            try:
                import kuutaru
                return kuutaru
            except Exception:
                continue
    return None


class Recorder:
    """記録係。vault を差し替え可能にする（テスト用）。

    vault_dir: kuutaru Vault の置き場（省略時は data/vault）。
    vault: テスト等で直接渡す Vault 互換オブジェクト（put_text を持つ）。
    local_log: フォールバックの JSONL の置き場。
    """

    def __init__(self, vault_dir=None, vault=None, local_log=None):
        self._vault = vault
        self._vault_dir = vault_dir or os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "data", "vault")
        self._local_log = local_log or DEFAULT_LOCAL_LOG
        self._kuutaru = None
        self._tried = False

    def _get_vault(self):
        if self._vault is not None:
            return self._vault
        if not self._tried:
            self._tried = True
            self._kuutaru = load_kuutaru()
            if self._kuutaru is not None:
                os.makedirs(self._vault_dir, exist_ok=True)
                self._vault = self._kuutaru.Vault(self._vault_dir)
        return self._vault

    def record(self, entry):
        """記録を1件残す。結果を辞書で返す。

        {"recorded": True/False, "via": "kuutaru-vault"/"local-jsonl",
         "name": カプセル名 or "", "detail": ...}
        """
        text = json.dumps(entry, ensure_ascii=False, indent=1)
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
        name = "vlarge-%s-%s" % (
            time.strftime("%Y%m%d-%H%M%S"), digest)
        vault = self._get_vault()
        if vault is not None:
            try:
                manifest = vault.put_text(
                    name, text,
                    source="megacloud-virtual-large（極大メガクラウド多連装）")
                return {"recorded": True, "via": "kuutaru-vault",
                        "name": name, "detail": manifest}
            except Exception as e:
                return {"recorded": False, "via": "kuutaru-vault",
                        "name": name, "detail": "格納失敗: %s" % e}
        try:
            os.makedirs(os.path.dirname(self._local_log), exist_ok=True)
            with open(self._local_log, "a", encoding="utf-8") as f:
                f.write(json.dumps(
                    {"name": name, "entry": entry},
                    ensure_ascii=False) + "\n")
            return {"recorded": True, "via": "local-jsonl",
                    "name": name,
                    "detail": "kuutaru が見つからないため手元記録に代替"}
        except Exception as e:
            return {"recorded": False, "via": "local-jsonl",
                    "name": name, "detail": "記録失敗: %s" % e}


__all__ = ["Recorder", "load_kuutaru"]
