#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""manager.py — マネージャー（職場全体を見る係）

AISの各道具（係）の台帳を横断して読み、「全体はどうなっているか」
「どこに注意が要るか」を1つの画面と1枚の報告書にまとめる道具です。
各係は自分の台帳しか見ていないので、それらを束ねて見る役です。

【絶対の決め：読み取り専門】
他の道具の台帳は、読み取るだけで、絶対に書き換えません。
この道具が書き出すのは、自分の reports/ フォルダの報告書だけです。

【正直な線引き】
- 読み取り専門です。他の道具の台帳を書き換えたり、仕事を進めたりはしません。
- 判断はしません。全体を見て、注意を集めて、報告書にまとめるまでが仕事で、
  決めるのは人（代表と軍師）です。
- 知らせる機能（通知）はありません。動かした時に表示し、報告書を残すだけです。
- 台帳が無い分野は「見当たりません」と出します。数字は作りません。
- 個人データは扱いません。読む台帳自体が個人データを持たない設計の物だけを
  対象にしています。

使い方：
  python3 manager.py overview   全体表示（各分野の要約と、注意の印）
  python3 manager.py alerts     注意が要る物だけを表示
  python3 manager.py report     マネージャー報告書（Markdown）を reports/ に生成し、画面にも出す
  python3 manager.py areas      見る対象の一覧と、各台帳の有無

見る対象は manager.json で設定できます（--config で別の設定も指定可）。
日付の扱いは、実行した日（この機械のローカルの日付）で行います。
"""
import argparse
import json
import os
import sys
from collections import Counter
from datetime import date

# アンドロイド対応：標準出力の文字コードが UTF-8 でない環境でも、
# 日本語の表示で落ちないようにする（UTF-8 の環境では何もしない）。
for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.join(BASE, "manager.json")
REPORTS_DIR = os.path.join(BASE, "reports")

NEAR_JOB_DAYS = 3        # 仕事の期限までこの日数以内なら「近い」
PENDING_DELIVERY_DAYS = 3  # 受け取り未確認がこの日数以上なら注意
SUPPORT_NEAR_DAYS = 7    # 無料保守の終了までこの日数以内なら「近い」
SOMU_NEAR_DAYS = 3       # 総務の期限までこの日数以内なら「近い」
ACTION_NEAR_DAYS = 3     # 会議の宿題の期限までこの日数以内なら「近い」（会議係の決めと同じ）
RULE_PENDING_STATES = {"候補", "点検待ち"}  # 経験則で点検を待っている状態


def today():
    return date.today()


def parse_day(s):
    """日付文字列（YYYY-MM-DD）を date にする。読めなければ None。"""
    if not s:
        return None
    try:
        return date.fromisoformat(str(s)[:10])
    except Exception:
        return None


def load_json(path):
    """台帳を読む。戻り値は (状態, 中身)。状態は ok／missing／unreadable。

    開くのは読み取り（"r"）だけです。書き込みは一切しません。
    """
    p = os.path.expanduser(path)
    if not os.path.exists(p):
        return "missing", None
    try:
        with open(p, encoding="utf-8") as f:
            return "ok", json.load(f)
    except Exception:
        return "unreadable", None


def as_list(data, keys):
    """台帳の中身から、対象の一覧（リスト）を取り出す。"""
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for k in keys:
            v = data.get(k)
            if isinstance(v, list):
                return v
    return []


def new_area(cfg):
    return {
        "key": cfg.get("key", ""),
        "label": cfg.get("label", cfg.get("key", "")),
        "state": "ok",       # ok／missing／unreadable／partial
        "summary": [],
        "alerts": [],
        "details": [],
        "files": {},         # 役割 -> (状態, パス)
    }


def load_area_files(cfg):
    """分野の設定にしたがって台帳を読み、分野の状態を決める。"""
    area = new_area(cfg)
    loaded = {}
    statuses = []
    for role, path in (cfg.get("files") or {}).items():
        st, data = load_json(path)
        loaded[role] = (st, data)
        area["files"][role] = (st, os.path.expanduser(path))
        statuses.append(st)
    if statuses and all(s == "ok" for s in statuses):
        area["state"] = "ok"
    elif statuses and all(s == "missing" for s in statuses):
        area["state"] = "missing"
    elif statuses and all(s != "ok" for s in statuses):
        area["state"] = "unreadable"
    else:
        area["state"] = "partial"
    return area, loaded


def area_unavailable(area, cfg, loaded):
    """台帳が無い・読めない分野の、共通の正直な表示を作る。"""
    if area["state"] == "missing":
        note = cfg.get("missing_note") or "台帳は見当たりません"
        area["summary"].append(note)
    elif area["state"] == "unreadable":
        area["summary"].append("台帳を読めませんでした")
    else:  # partial
        area["summary"].append("台帳の一部が見当たらない、または読めませんでした")
    for role, (st, path) in area["files"].items():
        mark = {"ok": "あります", "missing": "見当たりません",
                "unreadable": "読めませんでした"}[st]
        area["details"].append(f"{role}（{path}）：{mark}")
    return area


# ---------- 分野ごとの読み取りと要約 ----------

def analyze_progress(area, cfg, loaded):
    st, data = loaded.get("台帳", ("missing", None))
    if st != "ok":
        return area_unavailable(area, cfg, loaded)
    t = today()
    jobs = as_list(data, ["jobs"])
    active = [j for j in jobs if j.get("status") != "完了"]
    done = [j for j in jobs if j.get("status") == "完了"]

    def pct(j):
        steps = j.get("steps") or []
        if not steps:
            return None
        return round(100 * sum(1 for s in steps if s.get("done")) / len(steps))

    pcts = [pct(j) for j in active if pct(j) is not None]
    area["summary"].append(f"仕事 {len(jobs)}件（進行中 {len(active)}件／完了 {len(done)}件）")
    if pcts:
        area["summary"].append(f"進行中の平均の進み具合：{round(sum(pcts) / len(pcts))}%")
    for j in jobs:
        p = pct(j)
        steps = j.get("steps") or []
        done_n = sum(1 for s in steps if s.get("done"))
        p_str = f"{p}%" if p is not None else "―"
        area["details"].append(
            f"{j.get('id', '')}｜{j.get('title', '')}｜担当 {j.get('assignee', '')}"
            f"｜期限 {j.get('due', '')}｜進み具合 {p_str}（手順 {done_n}/{len(steps)}）"
            f"｜{j.get('status', '')}")
        if j.get("status") == "完了":
            continue
        due = parse_day(j.get("due"))
        if due is None:
            continue
        rest = (due - t).days
        if rest < 0:
            area["alerts"].append(
                f"{j.get('id', '')}｜{j.get('title', '')}｜期限 {j.get('due')} を"
                f"{-rest}日過ぎています（進み具合 {p_str}）")
        elif rest <= NEAR_JOB_DAYS:
            area["alerts"].append(
                f"{j.get('id', '')}｜{j.get('title', '')}｜期限 {j.get('due')} まで"
                f"あと{rest}日です（進み具合 {p_str}）")
    return area


def analyze_customer(area, cfg, loaded):
    st, data = loaded.get("台帳", ("missing", None))
    if st != "ok":
        return area_unavailable(area, cfg, loaded)
    t = today()
    rows = as_list(data, ["orders", "rows"])
    counts = Counter(r.get("status", "") for r in rows)
    area["summary"].append(f"注文 {len(rows)}件")
    if rows:
        area["summary"].append(
            "状態の内訳：" + "／".join(f"{k} {v}件" for k, v in counts.items()))
    for r in rows:
        area["details"].append(
            f"{r.get('order_id', '')}｜{r.get('product', '')}｜納品 {r.get('delivered', '')}"
            f"｜無料保守 〜{r.get('support_end', '')}｜{r.get('status', '')}")
        if r.get("status") == "完了":
            continue
        end = parse_day(r.get("support_end"))
        if end is None:
            continue
        rest = (end - t).days
        if rest < 0:
            area["alerts"].append(
                f"{r.get('order_id', '')}｜{r.get('product', '')}｜無料保守は"
                f"{r.get('support_end')} に終了済みです（{-rest}日経過）")
        elif rest <= SUPPORT_NEAR_DAYS:
            area["alerts"].append(
                f"{r.get('order_id', '')}｜{r.get('product', '')}｜無料保守の終了"
                f"（{r.get('support_end')}）まであと{rest}日です")
    return area


def analyze_delivery(area, cfg, loaded):
    st, data = loaded.get("台帳", ("missing", None))
    if st != "ok":
        return area_unavailable(area, cfg, loaded)
    t = today()
    rows = as_list(data, ["deliveries", "rows"])
    pending = [r for r in rows if r.get("status") == "発送済み"]
    received = [r for r in rows if r.get("status") == "受け取り確認済み"]
    area["summary"].append(
        f"渡し {len(rows)}件（受け取り未確認 {len(pending)}件／確認済み {len(received)}件）")
    for r in rows:
        dest = r.get("to", "") + (f"（{r.get('dept')}）" if r.get("dept") else "")
        area["details"].append(
            f"{r.get('delivery_id', '')}｜{dest}へ｜{r.get('item', '')}"
            f"｜経路 {r.get('route', '')}｜渡した日 {r.get('sent_date', '')}"
            f"｜{r.get('status', '')}")
        if r.get("status") != "発送済み":
            continue
        sent = parse_day(r.get("sent_date"))
        if sent is None:
            continue
        days = (t - sent).days
        if days >= PENDING_DELIVERY_DAYS:
            area["alerts"].append(
                f"{r.get('delivery_id', '')}｜{dest}へ｜{r.get('item', '')}"
                f"｜渡した日 {r.get('sent_date')} から{days}日、受け取り未確認です")
    return area


def analyze_versions(area, cfg, loaded):
    st, data = loaded.get("台帳", ("missing", None))
    if st != "ok":
        return area_unavailable(area, cfg, loaded)
    targets = as_list(data, ["targets"])
    mismatch = 0
    for tg in targets:
        faces = []
        for face_key, face_label in (("internal", "社内版"), ("sales", "販売版"),
                                     ("zenodo", "Zenodo")):
            face = tg.get(face_key) or {}
            faces.append((face_label, face.get("version")))
        recorded = [v for _, v in faces if v]
        is_mismatch = len(set(recorded)) > 1
        if is_mismatch:
            mismatch += 1
        face_str = "／".join(
            f"{label} {v if v else '（記録なし）'}" for label, v in faces)
        area["details"].append(
            f"{tg.get('name', tg.get('id', ''))}｜{face_str}"
            f"｜{'版のずれがあります' if is_mismatch else '記録のある面では一致'}")
        if is_mismatch:
            area["alerts"].append(
                f"{tg.get('name', tg.get('id', ''))}｜版のずれ：{face_str}")
    area["summary"].append(
        f"対象 {len(targets)}件（版のずれ {mismatch}件／ずれなし {len(targets) - mismatch}件）")
    return area


def analyze_experience(area, cfg, loaded):
    exp_st, exp_data = loaded.get("経験", ("missing", None))
    rule_st, rule_data = loaded.get("経験則", ("missing", None))
    if exp_st != "ok" and rule_st != "ok":
        return area_unavailable(area, cfg, loaded)
    if exp_st == "ok":
        exps = as_list(exp_data, ["experiences"])
        results = Counter(e.get("result", "") for e in exps)
        area["summary"].append(
            f"経験 {len(exps)}件（" +
            "／".join(f"{k} {v}件" for k, v in results.items()) + "）")
        for e in exps:
            area["details"].append(
                f"経験 {e.get('id', '')}｜{e.get('date', '')}｜{e.get('category', '')}"
                f"｜結果：{e.get('result', '')}")
    else:
        area["summary"].append("経験の台帳は" +
                               ("見当たりません" if exp_st == "missing" else "読めませんでした"))
    if rule_st == "ok":
        rules = as_list(rule_data, ["rules"])
        statuses = Counter(r.get("status", "") for r in rules)
        area["summary"].append(
            f"経験則 {len(rules)}件（" +
            "／".join(f"{k} {v}件" for k, v in statuses.items()) + "）")
        for r in rules:
            area["details"].append(
                f"経験則 {r.get('id', '')}｜{r.get('category', '')}｜状態：{r.get('status', '')}"
                f"｜{(r.get('text') or '')[:50]}")
            if r.get("status") in RULE_PENDING_STATES:
                area["alerts"].append(
                    f"{r.get('id', '')}｜{r.get('category', '')}｜経験則の候補が"
                    f"「{r.get('status')}」のまま点検を待っています")
    else:
        area["summary"].append("経験則の台帳は" +
                               ("見当たりません" if rule_st == "missing" else "読めませんでした"))
    return area


def analyze_sales(area, cfg, loaded):
    st, data = loaded.get("台帳", ("missing", None))
    if st != "ok":
        return area_unavailable(area, cfg, loaded)
    items = as_list(data, ["items"])
    counts = Counter(i.get("stage", "") for i in items)
    stages = data.get("stages") if isinstance(data, dict) else None
    order = stages if isinstance(stages, list) else list(counts.keys())
    parts = [f"{s} {counts.get(s, 0)}件" for s in order if counts.get(s, 0)]
    area["summary"].append(f"案件 {len(items)}件")
    if parts:
        area["summary"].append("段階の内訳：" + "／".join(parts))
    for i in items:
        area["details"].append(
            f"{i.get('name', '')}（{i.get('kind', '')}）｜段階：{i.get('stage', '')}"
            f"｜{i.get('status', '')}")
    return area


def analyze_somu(area, cfg, loaded):
    st, data = loaded.get("台帳", ("missing", None))
    if st != "ok":
        return area_unavailable(area, cfg, loaded)
    t = today()
    deadlines = as_list(data, ["deadlines"])
    handovers = as_list(data, ["handovers"])
    unhandled = [h for h in handovers if h.get("state") == "未対応"]
    area["summary"].append(
        f"期限 {len(deadlines)}件／申し送り {len(handovers)}件（未対応 {len(unhandled)}件）")
    for d in deadlines:
        area["details"].append(
            f"期限｜{d.get('name', '')}｜{d.get('date', '')}｜状態：{d.get('state', '')}")
        if d.get("state") in ("完了", "対応済み"):
            continue
        day = parse_day(d.get("date"))
        if day is None:
            continue
        rest = (day - t).days
        if rest < 0:
            area["alerts"].append(
                f"期限｜{d.get('name', '')}｜{d.get('date')} を{-rest}日過ぎています"
                f"（状態：{d.get('state', '')}）")
        elif rest <= SOMU_NEAR_DAYS:
            area["alerts"].append(
                f"期限｜{d.get('name', '')}｜{d.get('date')} まであと{rest}日です"
                f"（状態：{d.get('state', '')}）")
    for h in handovers:
        area["details"].append(
            f"申し送り｜{h.get('name', '')}｜状態：{h.get('state', '')}")
        if h.get("state") == "未対応":
            area["alerts"].append(
                f"申し送り｜{h.get('name', '')}｜未対応のまま残っています")
    return area


def analyze_goal(area, cfg, loaded):
    st, data = loaded.get("台帳", ("missing", None))
    if st != "ok":
        return area_unavailable(area, cfg, loaded)
    t = today()
    goals = as_list(data, ["goals"])
    counts = Counter(g.get("status", "") for g in goals)

    def pct(g):
        ms = g.get("milestones") or []
        if not ms:
            return None
        return round(100 * sum(1 for s in ms if s.get("done")) / len(ms))

    active = [g for g in goals if g.get("status") == "挑戦中"]
    pcts = [pct(g) for g in active if pct(g) is not None]
    area["summary"].append(f"目標 {len(goals)}件")
    if goals:
        area["summary"].append(
            "状態の内訳：" + "／".join(f"{k} {v}件" for k, v in counts.items()))
    if pcts:
        area["summary"].append(
            f"挑戦中の平均の進み具合：{round(sum(pcts) / len(pcts))}%")
    for g in goals:
        ms = g.get("milestones") or []
        done_n = sum(1 for s in ms if s.get("done"))
        p = pct(g)
        p_str = f"{p}%" if p is not None else "―"
        area["details"].append(
            f"{g.get('id', '')}｜{g.get('title', '')}｜期限 {g.get('due', '')}"
            f"｜進み具合 {p_str}（節目 {done_n}/{len(ms)}）｜{g.get('status', '')}")
        if g.get("status") != "挑戦中":
            continue
        due = parse_day(g.get("due"))
        if due is not None:
            rest = (due - t).days
            if rest < 0:
                area["alerts"].append(
                    f"{g.get('id', '')}｜{g.get('title', '')}｜期限 {g.get('due')} を"
                    f"{-rest}日過ぎています（進み具合 {p_str}）")
        if ms and done_n == 0:
            area["alerts"].append(
                f"{g.get('id', '')}｜{g.get('title', '')}｜節目が1つも進んでいません"
                f"（節目が止まっています）")
    return area


def analyze_meeting(area, cfg, loaded):
    st, data = loaded.get("台帳", ("missing", None))
    if st != "ok":
        return area_unavailable(area, cfg, loaded)
    t = today()
    meetings = as_list(data, ["meetings"])
    total_actions = 0
    open_actions = 0
    overdue = 0
    for m in meetings:
        actions = m.get("actions") or []
        remaining = [a for a in actions if a.get("status") != "完了"]
        total_actions += len(actions)
        open_actions += len(remaining)
        area["details"].append(
            f"会議 {m.get('id', '')}｜{m.get('date', '')}｜{m.get('title', '')}"
            f"｜決まった事 {len(m.get('decisions') or [])}件"
            f"／宿題 {len(actions)}件（未完了 {len(remaining)}件）")
        for a in actions:
            state = "完了" if a.get("status") == "完了" else "未完了"
            area["details"].append(
                f"宿題｜{m.get('id', '')}｜{a.get('title', '')}"
                f"｜担当 {a.get('assignee', '')}｜期限 {a.get('due', '')}｜{state}")
            if a.get("status") == "完了":
                continue
            due = parse_day(a.get("due"))
            if due is None:
                continue
            rest = (due - t).days
            if rest < 0:
                overdue += 1
                area["alerts"].append(
                    f"{m.get('id', '')}｜{m.get('title', '')}｜宿題「{a.get('title', '')}」"
                    f"（担当 {a.get('assignee', '')}）｜期限 {a.get('due')} を"
                    f"{-rest}日過ぎています")
            elif rest <= ACTION_NEAR_DAYS:
                area["alerts"].append(
                    f"{m.get('id', '')}｜{m.get('title', '')}｜宿題「{a.get('title', '')}」"
                    f"（担当 {a.get('assignee', '')}）｜期限 {a.get('due')} まで"
                    f"あと{rest}日です")
    area["summary"].append(
        f"会議 {len(meetings)}件／宿題 {total_actions}件"
        f"（未完了 {open_actions}件／期限切れ {overdue}件）")
    return area


def analyze_guide(area, cfg, loaded):
    st, data = loaded.get("台帳", ("missing", None))
    if st != "ok":
        return area_unavailable(area, cfg, loaded)
    guides = as_list(data, ["guides"])
    counts = Counter(g.get("category", "") for g in guides)
    area["summary"].append(f"案内 {len(guides)}件")
    if guides:
        area["summary"].append(
            "分類の内訳：" + "／".join(f"{k} {v}件" for k, v in counts.items()))
    for g in guides:
        area["details"].append(
            f"{g.get('id', '')}｜{g.get('title', '')}｜分類：{g.get('category', '')}"
            f"｜参照先 {g.get('ref', '')}")
    return area


ANALYZERS = {
    "progress": analyze_progress,
    "customer": analyze_customer,
    "delivery": analyze_delivery,
    "versions": analyze_versions,
    "experience": analyze_experience,
    "sales": analyze_sales,
    "somu": analyze_somu,
    "goal": analyze_goal,
    "meeting": analyze_meeting,
    "guide": analyze_guide,
}


def collect(config):
    """設定の全分野を読み取り、分野ごとの結果の一覧を返す。"""
    results = []
    for cfg in config.get("areas", []):
        area, loaded = load_area_files(cfg)
        fn = ANALYZERS.get(cfg.get("kind"))
        if fn is None:
            area["summary"].append("この分野の読み取り方法が分かりません")
            results.append(area)
            continue
        results.append(fn(area, cfg, loaded))
    return results


def load_config(path):
    st, data = load_json(path)
    if st == "missing":
        print(f"エラー：設定ファイルが見当たりません：{path}")
        sys.exit(1)
    if st != "ok" or not isinstance(data, dict):
        print(f"エラー：設定ファイルを読めませんでした：{path}")
        sys.exit(1)
    return data


# ---------- 命令 ----------

def cmd_areas(args):
    config = load_config(args.config)
    print("マネージャーが見る対象の一覧")
    for cfg in config.get("areas", []):
        print(f"■ {cfg.get('label', cfg.get('key', ''))}")
        for role, path in (cfg.get("files") or {}).items():
            st, _ = load_json(path)
            mark = {"ok": "あります", "missing": "見当たりません",
                    "unreadable": "読めませんでした"}[st]
            print(f"  {role}：{os.path.expanduser(path)}｜{mark}")


def print_overview(results):
    total_alerts = sum(len(a["alerts"]) for a in results)
    missing = [a for a in results if a["state"] in ("missing", "unreadable")]
    for a in results:
        head = f"■ {a['label']}"
        if a["alerts"]:
            head += f"　⚠ 注意 {len(a['alerts'])}件"
        print(head)
        for line in a["summary"]:
            print(f"  {line}")
    print(f"注意の合計：{total_alerts}件")
    if missing:
        print("台帳が見当たらない・読めない分野：" +
              "、".join(a["label"] for a in missing))


def cmd_overview(args):
    config = load_config(args.config)
    print(f"マネージャー全体表示（{today().isoformat()}）")
    print_overview(collect(config))


def print_alerts(results):
    total = sum(len(a["alerts"]) for a in results)
    if total == 0:
        print("注意は要りません。")
    else:
        for a in results:
            if not a["alerts"]:
                continue
            print(f"■ {a['label']}（{len(a['alerts'])}件）")
            for line in a["alerts"]:
                print(f"  ⚠ {line}")
        print(f"注意の合計：{total}件")
    missing = [a["label"] for a in results if a["state"] in ("missing", "unreadable")]
    if missing:
        print("（台帳が見当たらない・読めない分野があります：" +
              "、".join(missing) + "）")


def cmd_alerts(args):
    config = load_config(args.config)
    print(f"マネージャー：注意の一覧（{today().isoformat()}）")
    print_alerts(collect(config))


def build_report(results):
    t = today()
    lines = []
    lines.append(f"# マネージャー報告書（{t.isoformat()}）")
    lines.append("")
    lines.append("作成：マネージャー（manager.py）")
    lines.append("※読み取り専門です。他の道具の台帳は書き換えていません。"
                 "判断はしません。決めるのは人（代表と軍師）です。")
    lines.append("")
    lines.append("## 全体の要約")
    lines.append("")
    for a in results:
        head = f"- **{a['label']}**"
        if a["alerts"]:
            head += f"　⚠ 注意 {len(a['alerts'])}件"
        lines.append(head)
        for s in a["summary"]:
            lines.append(f"  - {s}")
    total = sum(len(a["alerts"]) for a in results)
    lines.append(f"- 注意の合計：{total}件")
    lines.append("")
    lines.append("## 注意の一覧")
    lines.append("")
    if total == 0:
        lines.append("注意は要りません。")
    else:
        for a in results:
            if not a["alerts"]:
                continue
            lines.append(f"### {a['label']}")
            lines.append("")
            for line in a["alerts"]:
                lines.append(f"- ⚠ {line}")
            lines.append("")
    lines.append("## 分野ごとの明細")
    lines.append("")
    for a in results:
        lines.append(f"### {a['label']}")
        lines.append("")
        if a["details"]:
            for d in a["details"]:
                lines.append(f"- {d}")
        else:
            lines.append("- （明細はありません）")
        lines.append("")
    lines.append("## 正直な線引き")
    lines.append("")
    lines.append("- 読み取り専門です。他の道具の台帳を書き換えたり、仕事を進めたりはしません。")
    lines.append("- 判断はしません。全体を見て、注意を集めて、報告書にまとめるまでが仕事で、決めるのは人（代表と軍師）です。")
    lines.append("- 知らせる機能（通知）はありません。動かした時に表示し、報告書を残すだけです。")
    lines.append("- 台帳が無い分野は「見当たりません」と出します。数字は作りません。")
    lines.append("- 個人データは扱いません。読む台帳自体が個人データを持たない設計の物だけを対象にしています。")
    lines.append("")
    return "\n".join(lines)


def cmd_report(args):
    config = load_config(args.config)
    results = collect(config)
    text = build_report(results)
    out_dir = args.out or REPORTS_DIR
    os.makedirs(out_dir, exist_ok=True)
    name = f"マネージャー報告書-{today().isoformat()}.md"
    path = os.path.join(out_dir, name)
    if os.path.exists(path):
        from datetime import datetime
        name = f"マネージャー報告書-{today().isoformat()}-{datetime.now().strftime('%H%M%S')}.md"
        path = os.path.join(out_dir, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)
    print(f"報告書を保存しました：{path}")


def main():
    p = argparse.ArgumentParser(description="マネージャー（職場全体を見る係・読み取り専門）")
    p.add_argument("--config", default=DEFAULT_CONFIG, help="見る対象の設定ファイル（既定：manager.json）")
    p.add_argument("--out", default=None, help="報告書の保存先フォルダ（既定：reports/）")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("overview", help="全体表示（各分野の要約と、注意の印）")
    sub.add_parser("alerts", help="注意が要る物だけを表示")
    sub.add_parser("report", help="マネージャー報告書を生成し、画面にも出す")
    sub.add_parser("areas", help="見る対象の一覧と、各台帳の有無")
    args = p.parse_args()
    cmd = args.cmd or "overview"
    {"overview": cmd_overview, "alerts": cmd_alerts,
     "report": cmd_report, "areas": cmd_areas}[cmd](args)


if __name__ == "__main__":
    main()
