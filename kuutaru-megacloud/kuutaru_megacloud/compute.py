# -*- coding: utf-8 -*-
"""
多連装メガモジュール（演算リソース層）

クウタル・メガクラウドのノード群に、十諦論アーキテクチャの演算エンジン
（jutai-large の jutai_engine）を「モジュール」として複数搭載し、
演算の仕事を振り分けて並行に回すための層。

搭載の形:
  - モジュール = エンジンの serve モード（標準入出力の JSON 行 API）を
    常駐させた子プロセス。エンジン側の呼び出し口は既存の物をそのまま使い、
    エンジン本体には手を入れない（二重開発を避ける）。
  - モジュール i はノード nodes[i % ノード数] に「搭載」される
    （モジュールとノードの対応は台帳として status() で見える）。
  - ノードは本実装ではローカルディレクトリであり、モジュールも同じ機械の
    子プロセスである。対応表を持つ形にしてあるので、将来ノードが実在の
    機械になった時は、モジュールの置き場所を差し替えられる。

仕事の振り分けと集約:
  - compute(question)      : 1件の演算。健全なモジュールへ順に回す。
  - compute_many(questions): 複数件をモジュール群へ並行に流し、入力順に
                             集約して返す（FleetBatch）。
  - compute_and_store(...) : 結果をメガクラウド自身へカプセルとして格納し、
                             出典と証明つきで取り出せる形にする。

モジュールが落ちた時の扱い:
  - 応答が無い／プロセスが死んだ／provider_error が返った場合は、その
    モジュールを「down」にし、仕事は別のモジュールへ回し直す
    （max_attempts 回まで）。
  - rate_limited は土台（モデル）側の制限であり、モジュールを替えても
    変わらないため、回し直さずそのまま結果として返す（正直な線引き）。
  - 予期せず死んだモジュールは、次に選ばれた時に自動で再起動を試みる。
    stop_module() で意図的に止めたモジュールは、restart_module() まで
    自動では戻さない。
"""
import json
import os
import selectors
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

DEFAULT_ENGINE_HOME = os.path.expanduser("~/workspace/jutai-large")


class ComputeError(Exception):
    """演算リソース層の失敗（全モジュール停止など）。"""


class _ModuleDown(Exception):
    """このモジュールでは仕事ができなかった（回し直しの対象）。"""


class EngineModule:
    """ノードに搭載された演算エンジン1基（serve モードの常駐プロセス）。"""

    def __init__(self, module_id: str, node_id: str, engine_home: str,
                 provider=None, config_path=None, timeout: float = 300.0):
        self.module_id = module_id
        self.node_id = node_id
        self.engine_home = engine_home
        self.provider = provider
        self.config_path = config_path
        self.timeout = timeout
        self.state = "down"        # up / down / stopped
        self.stopped_by_operator = False
        self.jobs_done = 0
        self.jobs_failed = 0
        self.last_error = None
        self._proc = None
        self._buf = b""
        self._lock = threading.Lock()

    # ---------- プロセス管理 ----------
    def start(self) -> bool:
        if self._proc is not None and self._proc.poll() is None:
            self.state = "up"
            return True
        cmd = [sys.executable, "-m", "jutai_engine", "serve"]
        if self.config_path:
            cmd += ["--config", self.config_path]
        if self.provider:
            cmd += ["--provider", self.provider]
        try:
            self._proc = subprocess.Popen(
                cmd, cwd=self.engine_home,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL)
        except OSError as e:
            self.state = "down"
            self.last_error = f"start failed: {e}"
            return False
        self._buf = b""
        self.state = "up"
        self.stopped_by_operator = False
        return True

    def stop(self, by_operator: bool = False):
        if self._proc is not None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=5)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            self._proc = None
        self.state = "stopped" if by_operator else "down"
        self.stopped_by_operator = by_operator

    def alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    # ---------- 1件の演算 ----------
    def _read_line(self, timeout: float) -> bytes:
        """stdout から改行までを timeout 秒以内に読む。失敗時は _ModuleDown。"""
        deadline = time.monotonic() + timeout
        sel = selectors.DefaultSelector()
        try:
            sel.register(self._proc.stdout, selectors.EVENT_READ)
            while b"\n" not in self._buf:
                remain = deadline - time.monotonic()
                if remain <= 0:
                    raise _ModuleDown(f"timeout after {timeout}s")
                if not sel.select(remain):
                    raise _ModuleDown(f"timeout after {timeout}s")
                chunk = os.read(self._proc.stdout.fileno(), 65536)
                if not chunk:
                    raise _ModuleDown("engine process closed stdout (died?)")
                self._buf += chunk
            line, self._buf = self._buf.split(b"\n", 1)
            return line
        finally:
            sel.close()

    def request(self, payload: dict) -> dict:
        """serve モードへ1行投げ、1行の応答（dict）を返す。

        プロセスの異常は _ModuleDown、エンジン側の応答（status つき）は
        そのまま返す。
        """
        with self._lock:
            if not self.alive():
                if self.stopped_by_operator:
                    raise _ModuleDown("stopped by operator")
                if not self.start():
                    raise _ModuleDown(self.last_error or "cannot start")
            try:
                line = json.dumps(payload, ensure_ascii=False) + "\n"
                self._proc.stdin.write(line.encode("utf-8"))
                self._proc.stdin.flush()
            except (BrokenPipeError, OSError) as e:
                self.stop()
                raise _ModuleDown(f"write failed: {e}")
            try:
                raw = self._read_line(self.timeout)
            except _ModuleDown:
                self.stop()
                raise
            try:
                return json.loads(raw.decode("utf-8"))
            except Exception as e:
                self.stop()
                raise _ModuleDown(f"unparsable engine response: {e}")

    def status(self) -> dict:
        alive = self.alive()
        # プロセスが死んでいるのに state が "up" のまま残らないようにする
        state = "up" if alive else ("down" if self.state == "up" else self.state)
        return {
            "module_id": self.module_id,
            "node_id": self.node_id,
            "state": state,
            "pid": self._proc.pid if self.alive() else None,
            "jobs_done": self.jobs_done,
            "jobs_failed": self.jobs_failed,
            "last_error": self.last_error,
        }


class ComputeFleet:
    """多連装メガモジュール全体（モジュール群と振り分け・集約）。

    cloud に MegaCloud を渡すと、そのノード群へモジュールを搭載する。
    nodes だけを渡した単独利用もできる（格納はできない）。
    """

    def __init__(self, cloud=None, *, nodes=None, engine_home=None,
                 provider=None, config_path=None, n_modules=None,
                 timeout: float = 300.0, max_attempts: int = 3):
        if nodes is None:
            if cloud is None:
                raise ComputeError("cloud か nodes のどちらかが必要です")
            nodes = [n.node_id for n in cloud.nodes]
        if not nodes:
            raise ComputeError("ノードがありません")
        self.cloud = cloud
        self.nodes = list(nodes)
        self.engine_home = engine_home or DEFAULT_ENGINE_HOME
        self.max_attempts = max(1, max_attempts)
        n = n_modules if n_modules is not None else len(self.nodes)
        self.modules = [
            EngineModule(f"engine-{i:02d}", self.nodes[i % len(self.nodes)],
                         self.engine_home, provider=provider,
                         config_path=config_path, timeout=timeout)
            for i in range(n)
        ]
        self._rr = 0
        self._rr_lock = threading.Lock()

    # ---------- 運用 ----------
    def start(self):
        for m in self.modules:
            m.start()
        return self.status()

    def close(self):
        for m in self.modules:
            m.stop()

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.close()

    def stop_module(self, module_id: str):
        self._module(module_id).stop(by_operator=True)

    def restart_module(self, module_id: str):
        m = self._module(module_id)
        m.stop()
        return m.start()

    def _module(self, module_id: str) -> EngineModule:
        for m in self.modules:
            if m.module_id == module_id:
                return m
        raise ComputeError(f"unknown module: {module_id}")

    def status(self) -> dict:
        mods = [m.status() for m in self.modules]
        return {
            "fleet": "kuutaru-megacloud-compute/1",
            "engine_home": self.engine_home,
            "modules": mods,
            "up": sum(1 for m in mods if m["state"] == "up"),
            "total": len(mods),
        }

    # ---------- 振り分け ----------
    def _pick(self, exclude):
        """回し直しの対象外を除き、次のモジュールを順番に1つ選ぶ。"""
        with self._rr_lock:
            n = len(self.modules)
            for k in range(n):
                m = self.modules[(self._rr + k) % n]
                if m.module_id in exclude:
                    continue
                if m.stopped_by_operator:
                    continue
                self._rr = (self._rr + k + 1) % n
                return m
            return None

    def compute(self, question: str, *, capsule=None, goun=None,
                job_id: str = None) -> dict:
        """1件の演算。モジュールが落ちたら別のモジュールへ回し直す。"""
        job_id = job_id or ("job-" + uuid.uuid4().hex[:12])
        payload = {"question": question}
        if capsule is not None:
            payload["capsule"] = bool(capsule)
        if goun is not None:
            payload["goun"] = bool(goun)
        attempts = []
        tried = set()
        for _ in range(self.max_attempts):
            m = self._pick(tried)
            if m is None:
                break
            tried.add(m.module_id)
            try:
                resp = m.request(payload)
            except _ModuleDown as e:
                m.jobs_failed += 1
                m.last_error = str(e)
                attempts.append({"module_id": m.module_id,
                                 "node_id": m.node_id,
                                 "status": "module_down", "reason": str(e)})
                continue
            status = resp.get("status")
            if status == "ok":
                m.jobs_done += 1
                attempts.append({"module_id": m.module_id,
                                 "node_id": m.node_id, "status": "ok"})
                return {
                    "job_id": job_id, "question": question, "status": "ok",
                    "answer": resp.get("answer"),
                    "unknown": bool(resp.get("unknown")),
                    "citation": resp.get("citation"),
                    "log": resp.get("log", {}),
                    "module_id": m.module_id, "node_id": m.node_id,
                    "attempts": attempts,
                }
            if status == "rate_limited":
                # 土台側の制限。モジュールを替えても変わらないので回し直さない。
                m.jobs_failed += 1
                attempts.append({"module_id": m.module_id,
                                 "node_id": m.node_id, "status": status,
                                 "reason": resp.get("reason")})
                return {
                    "job_id": job_id, "question": question,
                    "status": "rate_limited", "answer": None,
                    "reason": resp.get("reason"),
                    "module_id": m.module_id, "node_id": m.node_id,
                    "attempts": attempts,
                }
            # provider_error / bad_request などは、このモジュールでの失敗として
            # 記録し、別のモジュールへ回し直す。
            m.jobs_failed += 1
            m.last_error = resp.get("reason")
            attempts.append({"module_id": m.module_id,
                             "node_id": m.node_id, "status": status,
                             "reason": resp.get("reason")})
        return {
            "job_id": job_id, "question": question, "status": "failed",
            "answer": None,
            "reason": "no module could complete the job",
            "module_id": None, "node_id": None,
            "attempts": attempts,
        }

    def compute_many(self, questions, *, capsule=None, goun=None,
                     max_workers: int = None) -> dict:
        """複数件を並行に流し、入力順に集約して返す。"""
        questions = list(questions)
        workers = max_workers or len(self.modules)
        results = [None] * len(questions)
        with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            futs = {
                ex.submit(self.compute, q, capsule=capsule, goun=goun): i
                for i, q in enumerate(questions)
            }
            for fut, i in futs.items():
                results[i] = fut.result()
        per_module = {}
        for r in results:
            if r.get("module_id"):
                per_module[r["module_id"]] = per_module.get(r["module_id"], 0) + 1
        return {
            "batch": "kuutaru-megacloud-compute-batch/1",
            "count": len(results),
            "ok": sum(1 for r in results if r["status"] == "ok"),
            "failed": sum(1 for r in results if r["status"] != "ok"),
            "per_module": per_module,
            "results": results,
            "fleet_status": self.status(),
        }

    def compute_and_store(self, questions, *, capsule=None, goun=None,
                          source: str = "jutai-engine-fleet") -> dict:
        """演算して、結果をメガクラウド自身へ格納する（出典・証明つき）。

        結果は compute/<job_id> という名前のオブジェクトとして格納され、
        MegaCloud.get で照合つきで取り出せる。
        """
        if self.cloud is None:
            raise ComputeError("格納には cloud（MegaCloud）が必要です")
        batch = self.compute_many(questions, capsule=capsule, goun=goun)
        stored = []
        for r in batch["results"]:
            if r["status"] != "ok":
                stored.append({"job_id": r["job_id"], "stored": False,
                               "reason": f"status={r['status']}"})
                continue
            name = f"compute/{r['job_id']}"
            body = json.dumps(r, ensure_ascii=False, indent=1).encode("utf-8")
            m = self.cloud.put(name, body,
                               source=f"{source}:{r['module_id']}@{r['node_id']}")
            stored.append({"job_id": r["job_id"], "stored": True,
                           "name": name, "sha256": m["sha256"],
                           "capsules": len(m["capsules"])})
        batch["stored"] = stored
        return batch
