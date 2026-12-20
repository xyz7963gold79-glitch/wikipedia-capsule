# -*- coding: utf-8 -*-
"""
中央管理システム（十諦論アーキテクチャエンジン多連装モジュール型、
v0.9.0、2026-12-20、代表の補足指示。v0.9.1 で記録へ Z方程式を
適用：台帳のハッシュチェーン照合と Vault 証明を追加）。

代表の補足（2026-12-20 23:25）：中央部は「十諦論アーキテクチャ
エンジン多連装モジュール型」として、管理システムとして機能
させる。つまり中心核は、答えの統合と点検だけでなく、総合
システム全体の管理を担う:

  1. 振り分けの決定（plan）   : 質問の種類を見て担当モジュール
                                を決める。根拠を記録に残す。
  2. 連装の組み立て（assemble）: 計画から、呼ぶモジュールの
                                段取り（主担当→補い→中心核の
                                点検）を組み立てる。
  3. 統合と点検（supervise）   : 候補を出典優先で統合し、思考
                                推論エンジン（十諦論エンジン）の
                                点検を重ねる。採用・取り消しを
                                決める。
  4. 状態の把握（state）       : 各モジュールの稼働・役割・版と、
                                直近の呼び出しの集計を持つ。
  5. 記録（record）            : 呼び出しの台帳を残す。

各専門モジュール（しおり・あかり・ハルカ・エリカ等）は、この
中央の管理の下で働く。総合システムの入口（system.py）は、
質問の受け取りと各モジュールの実行だけを担い、管理の判断は
全てここへ寄せる。

管理の判断の土台は、思考推論エンジンの多連装モジュール
（JutaiIntegrator）であり、統合と点検の決定はその規則と
推論エンジンの点検で担う。振り分けの判定は規則ベース
（fields／question_kind／意見判定）で、根拠を残す。
"""
import hashlib
import json
import os
import re
from datetime import datetime, timedelta, timezone

from . import modules as modreg
from .fields import classify, question_kind
from .integrate import extract_numbers
from .jutai_integrator import JutaiIntegrator

JST = timezone(timedelta(hours=9))
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LEDGER_PATH = os.path.join(ROOT, "data", "system-ledger.jsonl")
LEDGER_VAULT_DIR = os.path.join(ROOT, "data", "ledger-vault")
_CHAIN_DOMAIN = "vl-system-ledger/1"

# 意見を聞く形（振り分け用。判定の本体はあかり内部）
_OPINION_PATTERNS = [
    re.compile(r"意見"),
    re.compile(r"どう思(います|う)"),
    re.compile(r"あなたの考え"),
    re.compile(r"なりたいのですが"),
    re.compile(r"について.*(考え|意見)"),
]


def looks_opinion(question):
    q = str(question or "")
    return any(p.search(q) for p in _OPINION_PATTERNS)


class CenterManager:
    """中央管理システム。

    integrator: 思考推論エンジン接続（JutaiIntegrator）の差し替え。
    adapters: 状態把握のためのモジュール受け口（probe 用）。
    ledger_path: 記録の台帳の置き場。
    """

    def __init__(self, integrator=None, adapters=None,
                 ledger_path=LEDGER_PATH, ledger_enabled=True):
        self._integrator = integrator
        self._adapters = adapters
        self.ledger_path = ledger_path
        self.ledger_enabled = ledger_enabled

    def _get_integrator(self):
        if self._integrator is None:
            self._integrator = JutaiIntegrator()
        return self._integrator

    # -- 1. 振り分けの決定 -------------------------------------------
    def plan(self, question, context=None):
        """担当モジュールと連装の計画を決め、根拠つきで返す。

        戻り値: {"primary": 主担当キー, "field": 分野,
                 "kind": 種類, "reasons": [根拠],
                 "chain": assemble の結果}
        """
        context = context or {}
        finfo = classify(question)
        field = finfo["field"]
        kind_info = question_kind(question)
        reasons = ["分野=%s（%s）"
                   % (field, "／".join(finfo.get("reasons", []))),
                   "種類=%s" % kind_info.get("kind")]
        if context.get("channel") == "external" or context.get("external"):
            primary = "erika"
            reasons.append("外部対応の文脈")
        elif field == "education":
            primary = "haruka"
        elif field == "personal":
            primary = "akari"
        elif looks_opinion(question):
            primary = "akari"
            reasons.append("意見の質問の形")
        elif field == "conversation":
            primary = "akari"
        elif field == "fact":
            primary = "shiori"
        else:  # summary / general
            primary = "routes"
        plan = {"primary": primary, "field": field,
                "kind": kind_info.get("kind"), "reasons": reasons}
        plan["chain"] = self.assemble(plan)
        # 互具の記録（v0.9.2、一念三千の写し）: 担当は固定で
        # 切り分けず、この質問の中で現れ得るモジュールの働き
        # 全体を、計画の時点で理由つきで示す。主担当の内にも
        # 補い・材料・点検の形で他のモジュールの働きが含まれ
        # 得る、という形を記録に残すための項目。
        plan["mutual"] = {
            "modules": [step["module"] for step in plan["chain"]],
            "note": "主担当は入口であり、補い・材料・点検の段で"
                    "他のモジュールの働きが現れ得る（互具）"}
        return plan

    # -- 2. 連装の組み立て -------------------------------------------
    def assemble(self, plan):
        """計画から、実行の段取り（連装）を組み立てる。

        段は {"module": キー, "step": 役割} の列。入口はこの
        順に実行し、段の結果で次の段へ進むか決める。
        """
        primary = plan["primary"]
        if primary == "erika":
            return [{"module": "erika", "step": "下書きと取り次ぎ"},
                    {"module": "shiori", "step": "事実の裏付け（取り次ぎ先）"}]
        if primary == "akari":
            return [{"module": "akari", "step": "主担当（最終形）"},
                    {"module": "routes", "step": "補い（あかり使用不可の時）"}]
        if primary == "haruka":
            return [{"module": "haruka", "step": "主担当"},
                    {"module": "basedb", "step": "材料の補い"},
                    {"module": "core", "step": "統合と点検"},
                    {"module": "shiori", "step": "補い（ハルカ不発の時）"},
                    {"module": "routes", "step": "補い（最後）"}]
        if primary == "shiori":
            return [{"module": "shiori", "step": "主担当"},
                    {"module": "basedb", "step": "材料の補い"},
                    {"module": "core", "step": "統合と点検"},
                    {"module": "routes", "step": "補い（しおり不発の時）"}]
        return [{"module": "routes", "step": "主担当（一般の生成）"},
                {"module": "core", "step": "統合と点検（経路群の内部）"}]

    # -- 3. 統合と点検 -------------------------------------------------
    def supervise(self, question, cand, extra_sources=None,
                  kind="fact"):
        """候補を統合し、思考推論エンジンの点検を重ねて返す。

        候補は1つでも、基盤DBの出典を根拠として統合してから
        点検する（haruka_vlm.core_check と同じ考え方）。
        戻り値は integrate と同じ形（answer が None なら不採用）。
        最後に、根本の確認（_fundamental_check）を必ず通す。
        """
        sources = list(cand.get("sources") or [])
        seen = {s.get("title") for s in sources}
        for s in extra_sources or []:
            if s.get("title") in seen:
                continue
            seen.add(s.get("title"))
            sources.append({"title": s.get("title", ""),
                            "citation": s.get("citation", ""),
                            "text": s.get("text", "")})
        candidates = [{"route": cand["module"], "status": "ok",
                       "text": cand.get("answer") or "",
                       "sources": sources}]
        qnums = extract_numbers(question)
        integrated = self._get_integrator().integrate_with_jutai(
            question, candidates, question_numbers=qnums,
            guard="strict", kind=kind)
        return self._fundamental_check(question, integrated)

    # -- 3b. 根本の確認（v0.9.2） --------------------------------------
    #
    # 代表の指示（2026-12-21）：南無妙法蓮華経を、総合システム
    # 全体が立ち返る根本（中心の法）として適用する。仕組みへの
    # 写しは、中心管理システムの基本の循環（受け付け→振り分け
    # →連装→統合と点検→記録）の最後に置く、単一の照合点として
    # 実装する。全ての判定は、ここへ立ち返って確かめる:
    #
    #   1. 出典の照合: 採用する答えは、出典の照合（または出典の
    #      無い答え同士の全一致）という共通の物差しで確かめ
    #      られた物か。照合の状態（照合済み／一致／未確定）を
    #      明示して残す。
    #   2. 生命の尊厳: 採用する答えが、存在の尊厳を損なう
    #      表現を含んでいないか。含む場合は採用を取り消し、
    #      理由を記録して「分からない」に倒す。
    #   3. 記録の完全さ: 対象外になった候補・整えられた候補が
    #      理由つきで記録に残っているか（消されていないか）。
    #
    # 既存の点検（統合規則・思考推論エンジンの点検）と重なる
    # 部分は、ここで統合して1つの確認として残す。文言その物を
    # 出力へ繰り返し表示する事はしない（見せかけの適用は
    # しない）。宗教的な効力の主張は、仕組みの説明に混ぜない。
    _DIGNITY_VIOLATION_RE = re.compile(
        r"(死んでしまえ|生きる価値が(ない|無い)|価値のない存在|"
        r"生きる資格が(ない|無い)|人間ではない|劣った存在|"
        r"いらない存在|存在する価値が(ない|無い))")

    def _fundamental_check(self, question, integrated):
        """根本の確認: 統合の結果が最後に立ち返る単一の照合点。

        戻り値は integrated と同じ形に、"fundamental" の記録を
        足した物。尊厳を損なう表現が採用文に含まれる場合だけ、
        採用を取り消す（それ以外は統合の決定を変えない）。
        """
        result = integrated
        answer = result.get("answer")
        basis = result.get("basis") or ""
        if answer is None:
            grounding = "答えなし（分からない）"
        elif "照合済み" in basis or "照合を通った" in basis:
            grounding = "出典照合済み"
        elif "一致" in basis:
            grounding = "出典・経路の一致による"
        elif "未確定" in basis or "単独" in basis:
            grounding = "照合は未確定（根拠の弱さを明記）"
        else:
            grounding = "統合規則による採用"
        fund = {"grounding": grounding,
                "dignity": "確認済み（抵触なし）",
                "records_complete": True,
                "note": "根本の確認（出典の照合・生命の尊厳・"
                        "記録の完全さ）"}
        # 記録の完全さ: 対象外・整えの記録が、件数の申告と
        # 実記録で食い違っていないか（消えていないか）。
        checks_text = "\n".join(result.get("checks") or [])
        if ("対象から外した" in checks_text
                and not result.get("dropped")):
            fund["records_complete"] = False
            fund["note"] += "／対象外の記録に欠けあり"
        if answer is not None and self._DIGNITY_VIOLATION_RE.search(
                answer):
            fund["dignity"] = "抵触（存在の尊厳を損なう表現）"
            result.setdefault("disagreements", []).append({
                "kind": "根本の確認（生命の尊厳）",
                "routes": [result.get("chosen_route")],
                "texts": {result.get("chosen_route"): answer[:300]},
                "issues": ["採用文に、存在の尊厳を損なう表現が"
                           "含まれていた"]})
            result["answer"] = None
            result["chosen_route"] = None
            result["sources"] = []
            result["basis"] = ("根本の確認で、存在の尊厳を損なう"
                               "表現が採用文に含まれていたため"
                               "分からない")
            result.setdefault("checks", []).append(
                "根本の確認: 生命の尊厳に抵触するため採用を取り消し")
        else:
            result.setdefault("checks", []).append(
                "根本の確認: 出典の照合（%s）／生命の尊厳（抵触なし）"
                "／記録の完全さ（%s）"
                % (grounding,
                   "あり" if fund["records_complete"] else "欠けあり"))
        result["fundamental"] = fund
        return result

    # -- 4. 状態の把握 -------------------------------------------------
    def state(self, adapters=None):
        """総合システムの状態（モジュール台帳＋直近の集計）。"""
        adapters = adapters or self._adapters \
            or modreg.default_adapters()
        probes = modreg.probe_all(adapters)
        rows = []
        for row in modreg.module_table():
            row = dict(row)
            row["probe"] = probes.get(row["key"], "―")
            rows.append(row)
        from .jutai_integrator import framework_summary
        return {"system": "virtual-large-system",
                "version": "0.9.3",
                "center": "十諦論アーキテクチャエンジン多連装"
                          "モジュール型（中央管理システム）",
                "framework": framework_summary(),
                "modules": rows,
                "recent": self._recent_summary()}

    def _recent_summary(self, limit=200):
        """台帳の直近の呼び出しの集計（担当別の件数）。"""
        out = {"total": 0, "by_primary": {}, "by_status": {}}
        try:
            with open(self.ledger_path, encoding="utf-8") as f:
                lines = f.readlines()[-limit:]
        except Exception:  # noqa: BLE001
            return out
        for line in lines:
            try:
                rec = json.loads(line)
            except Exception:  # noqa: BLE001
                continue
            out["total"] += 1
            p = rec.get("primary") or "?"
            out["by_primary"][p] = out["by_primary"].get(p, 0) + 1
            s = rec.get("status") or "?"
            out["by_status"][s] = out["by_status"].get(s, 0) + 1
        return out

    # -- 5. 記録 -------------------------------------------------------
    def record(self, result, elapsed_s=None):
        """呼び出しの記録を台帳へ残す。失敗しても本体を止めない。

        v0.9.1（Z方程式の適用）: 各行にハッシュチェーン（chain）を
        付ける。前の行の chain と、この行の中身（chain を除く）の
        連結の SHA-256 で、後からの書き換えや欠けが照合で分かる
        形にする。連装カプセルの参照（応答カプセル名）も行に残す。
        """
        if not self.ledger_enabled:
            return
        rec = {"ts": datetime.now(JST).isoformat(timespec="seconds"),
               "question": result.get("question"),
               "field": result.get("field"),
               "kind": result.get("question_kind"),
               "primary": (result.get("dispatch") or {}).get("primary"),
               "modules_used": result.get("modules_used"),
               "status": result.get("status"),
               "elapsed_s": elapsed_s if elapsed_s is not None
               else result.get("elapsed_s"),
               "answer_head": (result.get("answer") or "")[:80]}
        # 候補の処遇の記録（v0.9.2、諸法実相から引いた設計原則）:
        # 採用されなかった候補・辞退した候補・「分からない」に
        # 倒れた事も、事実として理由つきで台帳に残す。入口が
        # 結果に candidates（候補ごとの処遇）を用意している
        # 場合に、そのまま写す。連装の組み立て（chain）も残す。
        cands = result.get("candidates")
        if cands:
            rec["candidates"] = cands
        chain = (result.get("dispatch") or {}).get("chain")
        if chain:
            rec["chain_plan"] = [step.get("module") for step in chain]
        caps = result.get("capsules")
        if caps:
            rec["capsules"] = _capsule_ref_summary(caps)
        rec["chain"] = self._chain_for(rec, self._last_chain())
        try:
            os.makedirs(os.path.dirname(self.ledger_path),
                        exist_ok=True)
            with open(self.ledger_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except Exception:  # noqa: BLE001
            pass

    # -- 5b. 台帳の照合と証明（v0.9.1、Z方程式の適用） ------------------
    @staticmethod
    def _chain_for(rec, prev_chain):
        """行の chain を計算する（chain 自身は計算に含めない）。"""
        body = {k: v for k, v in rec.items() if k != "chain"}
        canon = json.dumps(body, ensure_ascii=False, sort_keys=True)
        h = hashlib.sha256()
        h.update((_CHAIN_DOMAIN + "\n" + (prev_chain or "") + "\n"
                  + canon).encode("utf-8"))
        return h.hexdigest()

    def _last_chain(self):
        """台帳の最後の行の chain（無ければ None）。末尾だけ読む。"""
        try:
            with open(self.ledger_path, "rb") as f:
                f.seek(0, os.SEEK_END)
                size = f.tell()
                f.seek(max(0, size - 65536))
                tail = f.read().decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            return None
        for line in reversed(tail.splitlines()):
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except Exception:  # noqa: BLE001
                return None
            return rec.get("chain")
        return None

    def verify_ledger(self):
        """台帳のハッシュチェーンを照合する。

        戻り値: {"total": 行数, "chained": chain のある行数,
                 "legacy": chain 導入前の行数, "broken": [壊れた
                 行の番号（1始まり）], "ok": 壊れが無いか}
        chain 導入前の行（legacy）は数えるだけで壊れとはしない。
        chain が始まった後に chain の無い行・合わない行があれば
        壊れとして数える。
        """
        out = {"total": 0, "chained": 0, "legacy": 0, "broken": [],
               "ok": True}
        try:
            with open(self.ledger_path, encoding="utf-8") as f:
                lines = f.readlines()
        except Exception:  # noqa: BLE001
            out["ok"] = False
            out["error"] = "台帳が読めません"
            return out
        prev = None
        started = False
        for i, line in enumerate(lines, 1):
            line = line.strip()
            if not line:
                continue
            out["total"] += 1
            try:
                rec = json.loads(line)
            except Exception:  # noqa: BLE001
                out["broken"].append(i)
                continue
            chain = rec.get("chain")
            if chain is None:
                if started:
                    out["broken"].append(i)
                else:
                    out["legacy"] += 1
                continue
            started = True
            out["chained"] += 1
            if self._chain_for(rec, prev) != chain:
                out["broken"].append(i)
            # 次の行の照合は、記録された chain を前の値として進める
            # （壊れた行が1行だけなら、壊れはその行に局所化する）。
            prev = chain
        out["ok"] = not out["broken"]
        return out

    def prove_ledger(self, vault_dir=LEDGER_VAULT_DIR, name=None):
        """台帳ファイル全体をクウタル Vault へ格納し、証明書を返す。

        大きな記録の運搬・保管へのカプセル化の適用。証明書には
        ブロックハッシュと Merkle ルート（grand_total）、その
        時点の照合結果が入る（Vault.prove）。あわせて、台帳の
        ハッシュチェーンの照合結果と、圧縮の実測（元の大きさと
        格納後のブロック合計の比）を返す。圧縮は副次的な物で、
        効き方は対象で変わる（量子化済みの重みのように、ほぼ
        圧縮できない物もある）。

        戻り値: {"certificate": 証明書, "chain": verify_ledger の
                 結果, "size": 元のバイト数,
                 "stored_payload_bytes": 格納後のブロック合計,
                 "stored_ratio": 格納後／元（1未満なら小さくなった）}
        """
        from .capsule_routes import load_kuutaru
        kuutaru = load_kuutaru()
        vault = kuutaru.Vault(vault_dir)
        if name is None:
            name = "system-ledger-%s" % datetime.now(
                JST).strftime("%Y%m%dT%H%M%S")
        receipt = vault.put_file(name, self.ledger_path,
                                 source="総合システムの呼び出し台帳"
                                        "（system-ledger.jsonl）")
        cert = vault.prove(name)
        size = receipt.get("size") or 0
        stored = receipt.get("stored_payload_bytes") or 0
        return {"certificate": cert, "chain": self.verify_ledger(),
                "size": size, "stored_payload_bytes": stored,
                "stored_ratio": (round(stored / size, 4) if size
                                 else None)}


def _capsule_ref_summary(caps):
    """結果の capsules（モジュールごとの参照）を台帳用に要約する。

    応答カプセル名と材料カプセルの数だけを残す（名前その物が
    Vault 側の証明への手がかりになる）。
    """
    out = {}
    for key, refs in (caps or {}).items():
        if isinstance(refs, dict):
            out[key] = {"response": refs.get("response"),
                        "materials": len([n for n in
                                          refs.get("materials") or []
                                          if n])}
        elif isinstance(refs, list):
            out[key] = {"materials": len([n for n in refs if n])}
    return out


__all__ = ["CenterManager", "looks_opinion", "LEDGER_PATH"]
