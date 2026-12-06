#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""run_tests.py — 進行係のテスト（標準ライブラリだけ）

使い方：python3 run_tests.py
一時フォルダの台帳で CLI を実際に動かし、既存コマンドの回帰と
0.2.0 で足した段階・占有・引き継ぎを確認する。本番の jobs.json は触らない。
"""
import json
import os
import subprocess
import sys
import tempfile
import time

BASE = os.path.dirname(os.path.abspath(__file__))
PROGRESS = os.path.join(BASE, "progress.py")

passed = 0
failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"  ok: {name}")
    else:
        failed += 1
        print(f"  NG: {name} {detail}")


class Tool:
    def __init__(self, tmp):
        self.data = os.path.join(tmp, "jobs.json")

    def run(self, *args):
        r = subprocess.run(
            [sys.executable, PROGRESS, "--data", self.data, *args],
            capture_output=True, text=True)
        return r.returncode, (r.stdout or "") + (r.stderr or "")

    def load(self):
        with open(self.data, encoding="utf-8") as f:
            return json.load(f)

    def save_raw(self, data):
        with open(self.data, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)


def add_sample(tool):
    return tool.run("add", "--title", "点検作業", "--assignee", "検査部",
                    "--due", "2099-12-31", "--priority", "中",
                    "--steps", "受付,処理,照合", "--memo", "試験用")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        tool = Tool(tmp)

        # --- 既存コマンドの回帰 ---
        rc, out = add_sample(tool)
        check("add で登録できる", rc == 0 and "J-0001" in out, out)
        data = tool.load()
        check("台帳の version が 0.2.0", data.get("version") == "0.2.0",
              str(data.get("version")))
        step0 = data["jobs"][0]["steps"][0]
        check("新規手順に claim=None と history=[] が付く",
              step0.get("claim") is None and step0.get("history") == [])
        check("台帳の仕事の項目が ALLOWED_KEYS の範囲",
              set(data["jobs"][0].keys()) <=
              {"id", "title", "assignee", "due", "priority", "steps",
               "created", "status", "memo"})
        check("手順の項目が ALLOWED_STEP_KEYS の範囲",
              set(step0.keys()) <=
              {"title", "done", "completed_date", "claim", "history"})

        rc, out = tool.run("add", "--title", "悪い例", "--assignee",
                           "someone@example.com", "--due", "2099-01-01",
                           "--priority", "低", "--steps", "手順")
        check("メールアドレスらしい担当は登録を止める", rc == 1, out)

        rc, out = tool.run("list")
        check("list に仕事と手順が出る", rc == 0 and "点検作業" in out
              and "受付" in out, out)
        rc, out = tool.run("today")
        check("today が動く", rc == 0 and "J-0001" in out, out)
        rc, out = tool.run("check")
        check("check が動く", rc == 0, out)
        rc, out = tool.run("pace")
        check("pace が動く", rc == 0 and "仕事の総数" in out, out)
        rc, out = tool.run("step", "J-0001", "1")
        check("step で手順を完了にできる", rc == 0, out)
        rc, out = tool.run("step", "J-0001", "1")
        check("完了済み手順の再完了はエラー", rc == 1, out)
        rc, out = tool.run("step", "J-0001", "1", "--undo")
        check("step --undo で取り消せる", rc == 0, out)
        rc, out = tool.run("step", "J-9999", "1")
        check("無い仕事への step はエラー", rc == 1, out)

        # --- flow ---
        rc, out = tool.run("flow", "J-0001")
        check("flow に段階（未着手）が出る", rc == 0 and "未着手" in out, out)
        rc, out = tool.run("flow", "J-9999")
        check("無い仕事への flow はエラー", rc == 1, out)

        # --- claim / release ---
        rc, out = tool.run("claim", "J-0001", "2", "--worker", "係A")
        check("claim で占有できる", rc == 0 and "係A" in out, out)
        data = tool.load()
        claim = data["jobs"][0]["steps"][1].get("claim") or {}
        check("占有が台帳に記録される（worker／期限）",
              claim.get("worker") == "係A"
              and float(claim.get("until_epoch", 0)) > time.time()
              and bool(claim.get("until_text")))
        hist = data["jobs"][0]["steps"][1].get("history") or []
        check("占有が履歴に残る",
              any(h.get("action") == "claim" and h.get("worker") == "係A"
                  for h in hist))
        rc, out = tool.run("claim", "J-0001", "2", "--worker", "係B")
        check("占有中は他の担当が取れない", rc == 1 and "占有中" in out, out)
        rc, out = tool.run("claim", "J-0001", "2", "--worker", "係A")
        check("占有者本人は占有を更新できる", rc == 0, out)
        rc, out = tool.run("claim", "J-0001", "2", "--worker",
                           "bad@example.com")
        check("メールアドレスらしい担当の claim は止める", rc == 1, out)
        rc, out = tool.run("claim", "J-0001", "9", "--worker", "係A")
        check("無い手順への claim はエラー", rc == 1, out)
        rc, out = tool.run("flow", "J-0001")
        check("flow に占有中と占有者が出る",
              rc == 0 and "占有中" in out and "係A" in out, out)
        rc, out = tool.run("release", "J-0001", "2", "--worker", "係B")
        check("占有者以外は解放できない", rc == 1, out)
        rc, out = tool.run("release", "J-0001", "2", "--worker", "係A")
        check("占有者本人は解放できる", rc == 0, out)
        data = tool.load()
        check("解放後は claim が None",
              data["jobs"][0]["steps"][1].get("claim") is None)
        rc, out = tool.run("release", "J-0001", "2")
        check("占有が無い手順の release はエラー", rc == 1, out)

        # --- handoff（期限切れの引き継ぎ） ---
        rc, out = tool.run("handoff")
        check("期限切れが無ければ handoff 一覧は空の知らせ",
              rc == 0 and "引き継げる手順はありません" in out, out)
        rc, out = tool.run("claim", "J-0001", "3", "--worker", "係A",
                           "--ttl-minutes", "60")
        check("引き継ぎ準備の claim", rc == 0, out)
        # 台帳を直接書き換えて、占有を期限切れにする
        data = tool.load()
        past = time.time() - 10
        c = data["jobs"][0]["steps"][2]["claim"]
        c["until_epoch"] = past
        from datetime import datetime
        c["until_text"] = datetime.fromtimestamp(past).strftime(
            "%Y-%m-%d %H:%M:%S")
        tool.save_raw(data)
        rc, out = tool.run("flow", "J-0001")
        check("flow に期限切れ（引き継ぎ可）が出る",
              rc == 0 and "期限切れ" in out, out)
        rc, out = tool.run("handoff")
        check("handoff 一覧に期限切れの手順が出る",
              rc == 0 and "J-0001" in out and "係A" in out, out)
        rc, out = tool.run("claim", "J-0001", "3", "--worker", "係B")
        check("期限切れの占有は claim でも引き継げる", rc == 0, out)
        # もう一度期限切れにして handoff 実行形を試す
        data = tool.load()
        c = data["jobs"][0]["steps"][2]["claim"]
        c["until_epoch"] = time.time() - 10
        tool.save_raw(data)
        rc, out = tool.run("handoff", "J-0001", "3", "--worker", "係C")
        check("handoff で引き継げる", rc == 0 and "係C" in out, out)
        data = tool.load()
        step3 = data["jobs"][0]["steps"][2]
        check("引き継ぎ後は新しい担当が占有者",
              (step3.get("claim") or {}).get("worker") == "係C")
        check("引き継ぎが履歴に残る",
              any(h.get("action") == "handoff" and h.get("worker") == "係C"
                  for h in step3.get("history", [])))
        rc, out = tool.run("handoff", "J-0001", "3", "--worker", "係D")
        check("期限が切れていない占有は handoff できない", rc == 1, out)

        # --- 完了と占有の関係 ---
        rc, out = tool.run("step", "J-0001", "3")
        check("占有中の手順を完了にできる", rc == 0, out)
        data = tool.load()
        check("手順の完了で占有は解放される",
              data["jobs"][0]["steps"][2].get("claim") is None)
        rc, out = tool.run("claim", "J-0001", "3", "--worker", "係A")
        check("完了した手順は占有できない", rc == 1, out)
        rc, out = tool.run("done", "J-0001")
        check("done で仕事全体を完了にできる", rc == 0, out)
        rc, out = tool.run("claim", "J-0001", "2", "--worker", "係A")
        check("完了した仕事の手順は占有できない", rc == 1, out)

    # --- 後方互換：0.1.0 形式（claim／history 無し）の台帳が読める ---
    with tempfile.TemporaryDirectory() as tmp:
        tool = Tool(tmp)
        old = {"name": "仕事の台帳（進行係）", "version": "0.1.0",
               "jobs": [{"id": "J-0001", "title": "旧版の仕事",
                         "assignee": "総務部", "due": "2099-01-01",
                         "priority": "高",
                         "steps": [{"title": "旧手順", "done": False,
                                    "completed_date": ""}],
                         "created": "2026-12-02", "status": "進行中",
                         "memo": ""}]}
        tool.save_raw(old)
        rc, out = tool.run("list")
        check("旧版台帳を list で読める", rc == 0 and "旧版の仕事" in out, out)
        rc, out = tool.run("flow", "J-0001")
        check("旧版台帳を flow で読める", rc == 0 and "未着手" in out, out)
        rc, out = tool.run("claim", "J-0001", "1", "--worker", "係A")
        check("旧版台帳の手順も占有できる", rc == 0, out)
        data = tool.load()
        check("保存時に台帳の version が 0.2.0 になる",
              data.get("version") == "0.2.0", str(data.get("version")))

    print(f"\n合格 {passed} 件／失敗 {failed} 件")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
