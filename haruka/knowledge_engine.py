#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""メガクラウドソフトウェアエンジン（多連装型）― ハルカの知識層の中核。

代表決定（2026-12-16）：
- クウタル・メガクラウドは単なる保管先ではなく「メガクラウドソフトウェア
  エンジン」として知識層の中核に置き、複数を連ねた多連装型にする。
- 知識の領域ごとにエンジンを分ける：
    第1連装 textbook   ：内蔵教科書（全19冊・375章の一式）
    第2連装 ebooks     ：電子書籍（本ごとに分けた教科書群）
    第3連装 curriculum ：カリキュラム地図（231項目、教科書群の目次）
    第4連装 capsule    ：世界カプセルの参照層（参照資料と窓口の登録）
- 十諦論エンジンの根拠引きは、この順に連装へ当たり、各段で検証
  （ハッシュ・マークル照合）を通した物だけを使う。
- 相互検証：教科書エンジン（全一式）と電子書籍エンジン（本ごと）の
  中身が一致する事（章ごとのハッシュ集合の一致）を、連装全体の
  点検として確かめる。
- 多重多層圧縮処理は各段で働く：本文を xz(LZMA2) で圧縮してから、
  各エンジンの多重多層構造（ブロック→カプセル→マークル）へ格納する。
  正直な切り分け：クウタルの四値詰め込み自体はデータ量を減らさない
  保持形であり、小さくなる寄与は層の中の xz 圧縮による。
- 暗号化：全エンジン共通の鍵で AES-256-GCM（ブロック単位）。

世界カプセルの記事その物は第4連装には入っていない（66,298,103記事を
ここへ複製はしない）。記事は従来どおりカプセル窓口（capsule_window.py、
AIS API と同じ蔵）から出典つきで引く。第4連装の役割は、参照資料
（世界人権宣言）と、窓口・出典（DOI）の登録と証明の保持である。
"""
import base64
import hashlib
import json
import lzma
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINES_DIR = os.path.join(HERE, "engines")
KEYFILE = os.path.join(HERE, "megacloud-enc.key")
CAPSULE_AI = "/home/hatch/workspace/capsule-ai"
MEGACLOUD = "/home/hatch/workspace/kuutaru-megacloud"

sys.path.insert(0, MEGACLOUD)
sys.path.insert(0, CAPSULE_AI)

from kuutaru_megacloud import MegaCloud  # noqa: E402
from kuutaru_megacloud import crypto as crypto_mod  # noqa: E402

TEXTBOOK_OBJ = "haruka-textbook-2026-12-16"
CURRICULUM_OBJ = "haruka-curriculum-map-2026-12-16"
UDHR_OBJ = "haruka-udhr-reference-2026-12-16"
CAPSULE_REGISTRY_OBJ = "haruka-capsule-registry-2026-12-16"
EBOOK_PREFIX = "haruka-ebook-"

CAPSULE_DB_NAME = "Zカプセル日本語版（jawiki）"
CAPSULE_DOI = "10.5281/zenodo.24330325"


def sha(b):
    return hashlib.sha256(b).hexdigest()


def load_or_make_key():
    if os.path.exists(KEYFILE):
        with open(KEYFILE, "rb") as f:
            return base64.b64decode(f.read().strip())
    key = crypto_mod.generate_key()
    fd = os.open(KEYFILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(base64.b64encode(key))
    return key


class KnowledgeEngines:
    """多連装の束。4つの MegaCloud を領域ごとに持ち、順に当たる。"""

    ORDER = ("textbook", "ebooks", "curriculum", "capsule")

    def __init__(self, key=None):
        self.key = key or load_or_make_key()
        self.engines = {
            name: MegaCloud(os.path.join(ENGINES_DIR, name),
                            encryption_key=self.key)
            for name in self.ORDER
        }

    # ---------- 格納（圧縮→暗号化つき多層格納） ----------
    def _put(self, engine_name, obj_name, data, source):
        comp = lzma.compress(data, preset=6)
        meta = (f"{source} 圧縮=xz(LZMA2,preset6); 原形sha256={sha(data)}; "
                f"原形bytes={len(data)}")
        m = self.engines[engine_name].put(obj_name, comp, source=meta)
        return m, len(comp)

    def store_all(self):
        """知識一式を4連装へ格納し直し、検証と相互検証まで行う。
        戻り値：記録（storage-record と同じ形の辞書）。"""
        with open(os.path.join(CAPSULE_AI, "haruka-textbook.json"), "rb") as f:
            textbook_bytes = f.read()
        textbook = json.loads(textbook_bytes.decode("utf-8"))

        import curriculum_map as cm
        cmap = {"ITEMS": cm.ITEMS, "COARSE": cm.COARSE,
                "GRADE_LABEL": cm.GRADE_LABEL}
        cmap_bytes = json.dumps(cmap, ensure_ascii=False, indent=1).encode("utf-8")

        with open(os.path.join(CAPSULE_AI, "udhr_reference.md"), "rb") as f:
            udhr_bytes = f.read()

        books = {}
        for item in textbook:
            books.setdefault(item["bookTitle"], []).append(item)

        registry = {
            "db_name": CAPSULE_DB_NAME,
            "doi": CAPSULE_DOI,
            "window": "capsule_window.py（AIS API の /capsule/lookup と同じ蔵）",
            "note": ("世界カプセルの記事その物はこの連装には複製しない。"
                     "記事は窓口から出典つきで引く。ここには参照資料と"
                     "窓口・出典の登録を、証明つきで保持する。"),
            "textbook_sha256": sha(textbook_bytes),
            "curriculum_items": len(cm.ITEMS),
        }
        registry_bytes = json.dumps(registry, ensure_ascii=False,
                                    indent=1).encode("utf-8")

        plan = [
            ("textbook", TEXTBOOK_OBJ, textbook_bytes,
             "AIS独自編集の教科書群（全19冊・375章）。材料は世界カプセル"
             "（Zカプセル日本語版、DOI 10.5281/zenodo.24330325）ほか手作りの章を含む。"),
            ("curriculum", CURRICULUM_OBJ, cmap_bytes,
             "カリキュラム地図（231項目）。教科書群の目次。"),
            ("capsule", CAPSULE_REGISTRY_OBJ, registry_bytes,
             "世界カプセルの窓口・出典の登録（参照層）。"),
            ("capsule", UDHR_OBJ, udhr_bytes,
             "世界人権宣言・参照資料（2026-12-15に整えた参照集）。"),
        ]
        for title, chapters in books.items():
            data = json.dumps(chapters, ensure_ascii=False,
                              indent=1).encode("utf-8")
            plan.append((
                "ebooks", f"{EBOOK_PREFIX}{title}-2026-12-16", data,
                f"AIS独自編集の電子書籍『{title}』（{len(chapters)}章）。"
                "材料は世界カプセル（Zカプセル日本語版、"
                "DOI 10.5281/zenodo.24330325）ほか手作りの章を含む。"))

        record = {"engines": {}, "objects": [], "cross_check": {}}
        total_orig = total_comp = 0
        for engine_name, obj_name, data, source in plan:
            m, comp_len = self._put(engine_name, obj_name, data, source)
            v = self.engines[engine_name].verify(obj_name)
            got, report = self.engines[engine_name].get(obj_name)
            back = lzma.decompress(got)
            ok = back == data and report.get("verified") is True
            row = {
                "engine": engine_name, "name": obj_name,
                "orig_bytes": len(data), "orig_sha256": sha(data),
                "compressed_bytes": comp_len,
                "ratio": round(comp_len / len(data), 4) if data else None,
                "capsules": len(m["capsules"]),
                "stored_bytes_on_nodes": sum(
                    c["stored_bytes"] for c in m["capsules"]),
                "verify_grand_total_ok": v.get("grand_total_ok"),
                "verify_all_replicas_ok": v.get("all_replicas_ok"),
                "roundtrip_ok": ok,
                "encryption": m.get("encryption"),
                "grand_total": m.get("grand_total"),
            }
            record["objects"].append(row)
            total_orig += len(data)
            total_comp += comp_len
            print(f"[{engine_name}] {obj_name}: orig={len(data)} "
                  f"comp={comp_len} ratio={row['ratio']} "
                  f"verify={v.get('grand_total_ok')}/{v.get('all_replicas_ok')} "
                  f"roundtrip={ok}")

        # 相互検証：教科書（全一式）と電子書籍（本ごと）の章ハッシュ集合の一致
        tb_hashes = sorted(
            sha(json.dumps(ch, ensure_ascii=False, sort_keys=True).encode("utf-8"))
            for ch in textbook)
        eb_hashes = []
        for title in books:
            data, _rep = self.engines["ebooks"].get(
                f"{EBOOK_PREFIX}{title}-2026-12-16")
            for ch in json.loads(lzma.decompress(data).decode("utf-8")):
                eb_hashes.append(sha(json.dumps(
                    ch, ensure_ascii=False, sort_keys=True).encode("utf-8")))
        eb_hashes.sort()
        record["cross_check"] = {
            "textbook_chapters": len(tb_hashes),
            "ebook_chapters": len(eb_hashes),
            "chapter_hash_sets_equal": tb_hashes == eb_hashes,
            "curriculum_items": len(cm.ITEMS),
            "registry_textbook_sha_matches":
                registry["textbook_sha256"] == sha(textbook_bytes),
        }
        print("cross_check:", json.dumps(record["cross_check"],
                                         ensure_ascii=False))

        for name in self.ORDER:
            objs = self.engines[name].list_objects()
            record["engines"][name] = {"objects": len(objs),
                                       "names": [o["name"] for o in objs]}
        record["totals"] = {
            "orig_bytes": total_orig, "compressed_bytes": total_comp,
            "ratio": round(total_comp / total_orig, 4) if total_orig else None,
            "objects": len(plan),
            "note": ("圧縮率＝xz圧縮後のバイト数÷原形バイト数。クウタルの"
                     "四値詰め込み自体はデータ量を減らさない保持形であり、"
                     "小さくなる寄与は多重多層構造の中に入れた xz 圧縮による。"
                     "ノード上の実量は複製（2重）とカプセルの控えを含むため、"
                     "stored_bytes_on_nodes を別に記録した。"),
        }
        record["certificates"] = {
            TEXTBOOK_OBJ: self.engines["textbook"].prove(TEXTBOOK_OBJ),
            CURRICULUM_OBJ: self.engines["curriculum"].prove(CURRICULUM_OBJ),
        }
        return record

    # ---------- DB内部エンジン（多連装メガモジュール） ----------
    # 代表決定（2026-12-16）：DBの中に思考エンジンを組み込む。DBは受け身の
    # 保管庫ではなく、取り出しの時にエンジンが中に入って働く形にする。
    # 実装はメガクラウド自身の演算層（attach_compute＝多連装メガモジュール、
    # v0.2.0〜）を使い、世界カプセル参照層エンジンのノード群へ十諦論演算
    # エンジンを2基搭載する。役割：世界カプセル領域の根拠引き（蔵）と
    # 判断（三諦→点検→清浄→根本）、出典の付与をDB内部で行う。
    _fleet = None

    def attach_db_engine(self, n_modules=2):
        """DB内部エンジンを搭載して起動する。戻り値は状態（status）。"""
        if self._fleet is None:
            self._fleet = self.engines["capsule"].attach_compute(
                provider="local", n_modules=n_modules)
            self._fleet.start()
        return self._fleet.status()

    def db_engine_status(self):
        if self._fleet is None:
            return {"attached": False}
        st = self._fleet.status()
        st["attached"] = True
        return st

    def db_engine_ask(self, question):
        """世界カプセル領域の質問を、DB内部エンジンへ回す。
        戻り値：ComputeFleet.compute の結果（status/answer/citation/
        unknown/module_id/node_id）。失敗時は {"status": "error", ...}。"""
        try:
            if self._fleet is None:
                self.attach_db_engine()
            return self._fleet.compute(question, capsule=True)
        except Exception as e:
            return {"status": "error", "reason": str(e)[:300]}

    # ---------- 取り出し（検証つき） ----------
    def _get(self, engine_name, obj_name):
        data, report = self.engines[engine_name].get(obj_name)
        return lzma.decompress(data), report

    def load_all(self):
        """受け口の起動時に、4連装から検証つきで知識を取り出す。
        戻り値：(textbook, books, cmap, registry, ledger)
        ledger は各オブジェクトの検証記録（verified・sha256）。"""
        ledger = []
        textbook_raw, rep = self._get("textbook", TEXTBOOK_OBJ)
        ledger.append({"engine": "textbook", "name": TEXTBOOK_OBJ,
                       "verified": rep.get("verified"),
                       "sha256": rep.get("sha256")})
        textbook = json.loads(textbook_raw.decode("utf-8"))

        cmap_raw, rep = self._get("curriculum", CURRICULUM_OBJ)
        ledger.append({"engine": "curriculum", "name": CURRICULUM_OBJ,
                       "verified": rep.get("verified"),
                       "sha256": rep.get("sha256")})
        cmap = json.loads(cmap_raw.decode("utf-8"))

        reg_raw, rep = self._get("capsule", CAPSULE_REGISTRY_OBJ)
        ledger.append({"engine": "capsule", "name": CAPSULE_REGISTRY_OBJ,
                       "verified": rep.get("verified"),
                       "sha256": rep.get("sha256")})
        registry = json.loads(reg_raw.decode("utf-8"))

        books = {}
        titles = sorted({item["bookTitle"] for item in textbook})
        for title in titles:
            raw, rep = self._get("ebooks", f"{EBOOK_PREFIX}{title}-2026-12-16")
            ledger.append({"engine": "ebooks",
                           "name": f"{EBOOK_PREFIX}{title}-2026-12-16",
                           "verified": rep.get("verified"),
                           "sha256": rep.get("sha256")})
            books[title] = json.loads(raw.decode("utf-8"))

        # 起動時の相互検証（章ハッシュ集合の一致）
        tb = sorted(sha(json.dumps(ch, ensure_ascii=False,
                                   sort_keys=True).encode("utf-8"))
                    for ch in textbook)
        eb = sorted(sha(json.dumps(ch, ensure_ascii=False,
                                   sort_keys=True).encode("utf-8"))
                    for chapters in books.values() for ch in chapters)
        cross = {"chapter_hash_sets_equal": tb == eb,
                 "chapters": len(tb)}
        return textbook, books, cmap, registry, {"objects": ledger,
                                                 "cross_check": cross}
