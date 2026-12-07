#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""タイムラインパトロール係の自動テスト。

中心の確認:
- 生きているページは正常、目印が無い／到達できないページは異常になる
- 前回からの変化（長さ・最新の日付）が「変化」として出る
- お知らせの日付が古いページは注意になる
- 遮断されるページ（blocked_ok）は異常ではなく「確認できず」の注意になる
- 段取り係の台帳: 期限超過の未完了は異常、期限間近は注意、完了済みは無視、
  止まったまま期限超過は注意、近い公開確認は情報になる
- ゲート: 登録なしは情報、窓が過ぎて通過記録が無い一回限りのゲートは注意
- Zenodo: published でない記録は異常／GitHub: DOI登録済みなのに載っていない道具は異常
ネットワークはローカルHTTPサーバと差し替えfetchだけで行い、外へは出ない。
"""

import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import timeline_patrol as tp

TZ = ZoneInfo("Asia/Tokyo")
NOW = datetime(2026, 12, 7, 12, 0, tzinfo=TZ)

PAGES = {
    "/ok": "ミネルバのページです。お知らせ 2026-12-07",
    "/nomarker": "目印のないページ 2026-12-07",
    "/stale": "ミネルバ 古いお知らせ 2026-01-01",
    "/grow": "ミネルバ 2026-12-07 短い",
}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGES.get(self.path)
        if body is None:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"not found")
            return
        data = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


def levels(result, level):
    return result[{"anomaly": "anomalies", "warning": "warnings",
                   "changed": "changed", "info": "infos"}[level]]


class PatrolTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="tlpatrol-")
        self.base = "http://127.0.0.1:%d" % self.port

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def page_cfg(self, path, **kw):
        cfg = {"id": kw.pop("id", path.strip("/")), "name": kw.pop("name", path),
               "url": self.base + path, "marker": "ミネルバ"}
        cfg.update(kw)
        return cfg

    def test_ok_page(self):
        cfg = {"pages": [self.page_cfg("/ok")]}
        r = tp.run_patrol(cfg, state_dir=self.tmp, now=NOW, record=False)
        self.assertEqual(levels(r, "anomaly"), [])
        self.assertEqual(r["pages"][0]["status"], 200)
        self.assertEqual(r["pages"][0]["newest_date"], "2026-12-07")

    def test_missing_page_is_anomaly(self):
        cfg = {"pages": [self.page_cfg("/missing")]}
        r = tp.run_patrol(cfg, state_dir=self.tmp, now=NOW, record=False)
        self.assertEqual(len(levels(r, "anomaly")), 1)

    def test_missing_marker_is_anomaly(self):
        cfg = {"pages": [self.page_cfg("/nomarker")]}
        r = tp.run_patrol(cfg, state_dir=self.tmp, now=NOW, record=False)
        self.assertEqual(len(levels(r, "anomaly")), 1)
        self.assertIn("目印", levels(r, "anomaly")[0]["detail"])

    def test_stale_page_is_warning(self):
        cfg = {"pages": [self.page_cfg("/stale", stale_days=14)]}
        r = tp.run_patrol(cfg, state_dir=self.tmp, now=NOW, record=False)
        self.assertEqual(levels(r, "anomaly"), [])
        self.assertEqual(len(levels(r, "warning")), 1)

    def test_change_detected_on_second_run(self):
        cfg = {"pages": [self.page_cfg("/grow")]}
        tp.run_patrol(cfg, state_dir=self.tmp, now=NOW, record=True)
        PAGES["/grow"] = "ミネルバ 2026-12-07 もっと長い本文がここに入ります"
        try:
            r = tp.run_patrol(cfg, state_dir=self.tmp, now=NOW, record=True)
        finally:
            PAGES["/grow"] = "ミネルバ 2026-12-07 短い"
        self.assertEqual(len(levels(r, "changed")), 1)

    def test_blocked_page_is_warning_not_anomaly(self):
        def fake_fetch(url, timeout=30):
            return {"status": 403, "body": "", "error": "HTTP 403"}
        cfg = {"pages": [{"id": "shop", "name": "店", "url": "https://example.invalid/",
                          "marker": "店", "blocked_ok": True}]}
        r = tp.run_patrol(cfg, fetch=fake_fetch, state_dir=self.tmp,
                          now=NOW, record=False)
        self.assertEqual(levels(r, "anomaly"), [])
        self.assertEqual(len(levels(r, "warning")), 1)
        self.assertIn("確認できず", levels(r, "warning")[0]["detail"])

    def _write_dandori(self, tasks):
        path = os.path.join(self.tmp, "dandori.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "tasks": tasks}, f, ensure_ascii=False)
        return path

    def test_schedule_rules(self):
        tasks = [
            {"id": "D-1", "title": "過ぎた仕事", "status": "open", "due": "2026-12-01"},
            {"id": "D-2", "title": "近い仕事", "status": "doing", "due": "2026-12-09"},
            {"id": "D-3", "title": "済んだ仕事", "status": "done", "due": "2026-12-01"},
            {"id": "D-4", "title": "止まった仕事", "status": "blocked", "due": "2026-12-01"},
            {"id": "D-5", "title": "動画の公開確認", "status": "open", "due": "2026-12-12"},
            {"id": "D-6", "title": "先の仕事", "status": "open", "due": "2027-01-01"},
        ]
        cfg = {"schedule": {"source": self._write_dandori(tasks),
                            "due_soon_days": 3, "publish_ahead_days": 7}}
        r = tp.run_patrol(cfg, state_dir=self.tmp, now=NOW, record=False)
        anoms = levels(r, "anomaly")
        warns = levels(r, "warning")
        infos = levels(r, "info")
        self.assertEqual(len(anoms), 1)
        self.assertIn("D-1", anoms[0]["detail"])
        self.assertEqual(len(warns), 2)  # D-2 期限間近 + D-4 blocked
        self.assertTrue(any("D-5" in e["detail"] for e in infos))

    def test_gates_empty_is_info(self):
        gdir = os.path.join(self.tmp, "gates-empty")
        os.makedirs(gdir)
        cfg = {"gates": {"source": gdir, "ahead_days": 7}}
        r = tp.run_patrol(cfg, state_dir=self.tmp, now=NOW, record=False)
        self.assertTrue(any("まだ登録されていません" in e["detail"]
                            for e in levels(r, "info")))

    def test_gate_past_once_without_pass_is_warning(self):
        src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                           "timeline-gate-tool")
        gdir = os.path.join(self.tmp, "gates-past")
        os.makedirs(gdir)
        shutil.copy(os.path.join(src, "gate.py"), os.path.join(gdir, "gate.py"))
        gates = {"version": 1, "gates": [{
            "id": "past-once", "name": "過ぎた門", "enabled": True,
            "place": "minerva/plaza", "place_aliases": [],
            "passphrase_sha256": None, "require_items": [], "max_passes": None,
            "windows": [{"type": "once",
                         "start": "2026-12-01T10:00:00+09:00",
                         "end": "2026-12-01T11:00:00+09:00"}]}]}
        with open(os.path.join(gdir, "gates.json"), "w", encoding="utf-8") as f:
            json.dump(gates, f, ensure_ascii=False)
        cfg = {"gates": {"source": gdir, "ahead_days": 7}}
        r = tp.run_patrol(cfg, state_dir=self.tmp, now=NOW, record=False)
        self.assertTrue(any("通過記録がありません" in e["detail"]
                            for e in levels(r, "warning")))

    def _fake_api_fetch(self, zenodo_status, github_names):
        def fake_fetch(url, timeout=30):
            if "zenodo.org/api/records/111" in url:
                return {"status": 200,
                        "body": json.dumps({"status": zenodo_status}),
                        "error": None}
            if "api.github.com" in url:
                return {"status": 200,
                        "body": json.dumps([{"name": n} for n in github_names]),
                        "error": None}
            return {"status": None, "body": "", "error": "unexpected url"}
        return fake_fetch

    def _write_zenodo_state(self):
        d1 = os.path.join(self.tmp, "alpha-tool")
        os.makedirs(d1)
        with open(os.path.join(d1, "zenodo-state.json"), "w", encoding="utf-8") as f:
            json.dump({"record_id": "111", "doi": "10.5281/zenodo.111"}, f)

    def test_zenodo_and_github_ok(self):
        self._write_zenodo_state()
        cfg = {"zenodo": {"scan": [os.path.join(self.tmp, "*-tool", "zenodo-state.json")]},
               "github": {"repo": "x/y", "path": "tools"}}
        fetch = self._fake_api_fetch("published", ["alpha-tool", "other"])
        r = tp.run_patrol(cfg, fetch=fetch, state_dir=self.tmp, now=NOW, record=False)
        self.assertEqual(levels(r, "anomaly"), [])
        self.assertEqual(r["published_tools"], ["alpha-tool"])

    def test_zenodo_unpublished_is_anomaly(self):
        self._write_zenodo_state()
        cfg = {"zenodo": {"scan": [os.path.join(self.tmp, "*-tool", "zenodo-state.json")]}}
        fetch = self._fake_api_fetch("draft", [])
        r = tp.run_patrol(cfg, fetch=fetch, state_dir=self.tmp, now=NOW, record=False)
        self.assertEqual(len(levels(r, "anomaly")), 1)

    def test_github_missing_tool_is_anomaly(self):
        self._write_zenodo_state()
        cfg = {"zenodo": {"scan": [os.path.join(self.tmp, "*-tool", "zenodo-state.json")]},
               "github": {"repo": "x/y", "path": "tools"}}
        fetch = self._fake_api_fetch("published", ["other-only"])
        r = tp.run_patrol(cfg, fetch=fetch, state_dir=self.tmp, now=NOW, record=False)
        self.assertEqual(len(levels(r, "anomaly")), 1)
        self.assertIn("alpha-tool", levels(r, "anomaly")[0]["detail"])

    def test_github_alias_and_root_path(self):
        self._write_zenodo_state()
        def fake_fetch(url, timeout=30):
            if "zenodo.org/api/records/111" in url:
                return {"status": 200, "body": json.dumps({"status": "published"}),
                        "error": None}
            if "api.github.com" in url and url.endswith("tools"):
                return {"status": 200, "body": json.dumps([{"name": "other"}]),
                        "error": None}
            if "api.github.com" in url:
                return {"status": 200, "body": json.dumps([{"name": "alpha-tool"}]),
                        "error": None}
            return {"status": None, "body": "", "error": "unexpected"}
        cfg = {"zenodo": {"scan": [os.path.join(self.tmp, "*-tool", "zenodo-state.json")]},
               "github": {"repo": "x/y", "paths": ["tools", ""],
                          "aliases": {"alpha-tool": "alpha-tool"}}}
        r = tp.run_patrol(cfg, fetch=fake_fetch, state_dir=self.tmp,
                          now=NOW, record=False)
        self.assertEqual(levels(r, "anomaly"), [])

    def test_record_writes_state_and_log(self):
        cfg = {"pages": [self.page_cfg("/ok")]}
        tp.run_patrol(cfg, state_dir=self.tmp, now=NOW, record=True)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "state.json")))
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "patrol_log.jsonl")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
