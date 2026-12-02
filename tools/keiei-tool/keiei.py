#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""keiei.py — 経営係（経営の見取り図を作る係）

小さな事業の経営に関わる台帳（売上・目標・期限・予算）を、読み取り専門で
横断して読み、「今月の経営報告」を1枚にまとめる道具です。各係
（目標係・期限係・予算係など）は自分の台帳しか見ていないので、それらを
束ねて「経営全体はどうなっているか」を見る役です。マネージャー
（職場全体を見る係）の上に立つ、経営専用の見取り図担当として作りました。

【絶対の決め：読み取り専門】
他の道具の台帳は、読み取るだけで、絶対に書き換えません。
この道具が書き出すのは、自分の reports/ フォルダの経営報告書だけです。

【正直な線引き】
- 税務・法務・会計の専門助言はしません。税金や法律や帳簿の付け方の判断は、
  税理士・弁護士・会計士など専門家の仕事です。
- 台帳に無い数字は出しません。数字は作りません。台帳が無い分野は
  「まだありません」と正直に出します。
- 読み取り専門です。他の台帳を書き換えたり、仕事を進めたりはしません。
- 経営の判断そのものはしません。材料を1枚に揃えるまでが仕事で、
  決めるのは人とAI（経営者と、その相棒）です。
- 知らせる機能（通知）はありません。動かした時に表示し、報告書を残すだけです。
- 個人データは扱いません。読む台帳自体が個人データを持たない設計の物だけを
  対象にしています。

使い方：
  python3 keiei.py report    今月の経営報告（Markdown）を reports/ に生成し、画面にも出す
  python3 keiei.py status    各台帳の有無と件数の一覧
  python3 keiei.py sources   読む対象の設定を表示

読む対象は keiei.json で設定できます（--data で別の設定も指定可）。
設定の1件は「種類（売上／目標／期限／予算）・名前・置き場所」の形です。
日付の扱いは、実行した日（この機械のローカルの日付）で行います。
"""
import argparse
import json
import os
import sys
from collections import Counter
from datetime import date, datetime

# アンドロイド対応：標準出力の文字コードが UTF-8 でない環境でも、
# 日本語の表示で落ちないようにする（UTF-8 の環境では何もしない）。
for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

BASE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DATA = os.path.join(BASE, "keiei.json")
DATA_PATH = DEFAULT_DATA

KINDS = ["売上", "目標", "期限", "予算"]  # 経営報告に出す種類と、その順番
LIST_KEYS = {
    "売上": ["sales", "entries", "records"],
    "目標": ["goals"],
    "期限": ["deadlines"],
    "予算": ["budgets"],
}
DONE_DEADLINE_STATES = {"完了", "対応済み"}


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


def expand(p):
    return os.path.abspath(os.path.expanduser(p))


def load_json(path):
    """台帳を読む。戻り値は (状態, 中身)。状態は ok／missing／unreadable。

    開くのは読み取り（"r"）だけです。書き込みは一切しません。
    """
    p = expand(path)
    if not os.path.exists(p):
        return "missing", None
    try:
        with open(p, encoding="utf-8") as f:
            return "ok", json.load(f)
    except Exception:
        return "unreadable", None


def load_config():
    st, data = load_json(DATA_PATH)
    if st == "missing":
        print(f"エラー：設定ファイルが見当たりません：{DATA_PATH}")
        sys.exit(1)
    if st != "ok" or not isinstance(data, dict):
        print(f"エラー：設定ファイルを読めませんでした：{DATA_PATH}")
        sys.exit(1)
    return data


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


def sources_of(config, kind):
    return [s for s in config.get("sources", []) if s.get("kind") == kind]


def fmt_num(n):
    """数字を見やすい形に。整数はそのまま、小数は不要な 0 を落とす。"""
    if isinstance(n, float) and n == int(n):
        n = int(n)
    if isinstance(n, int):
        return f"{n:,}"
    return f"{n:,.2f}".rstrip("0").rstrip(".")


# ---------- 種類ごとの読み取りと要約 ----------
# 各 analyze_* は (要約の行, 明細の行) を返す。台帳が読めない場合は None を返し、
# 呼び出し側が正直な表示に差し替える。

def analyze_sales(data):
    """売上の台帳：今月の合計、月ごとの合計、月の目標との差。
    台帳の形：{"sales": [{"date": "YYYY-MM-DD", "amount": 数値, ...}, ...],
              "monthly_goal": 数値（任意）／"goals": {"YYYY-MM": 数値}（任意）}"""
    entries = as_list(data, LIST_KEYS["売上"])
    t = today()
    ym = t.strftime("%Y-%m")
    monthly = Counter()
    monthly_count = Counter()
    counted = 0
    skipped = 0
    for e in entries:
        if not isinstance(e, dict):
            skipped += 1
            continue
        d = parse_day(e.get("date"))
        a = e.get("amount")
        if d is None or not isinstance(a, (int, float)):
            skipped += 1
            continue
        monthly[d.strftime("%Y-%m")] += a
        monthly_count[d.strftime("%Y-%m")] += 1
        counted += 1
    summary = []
    details = []
    this_month = monthly.get(ym, 0)
    summary.append(f"今月（{t.year}年{t.month}月）の売上：{fmt_num(this_month)}円（{monthly_count.get(ym, 0)}件）")
    goal = None
    if isinstance(data, dict):
        goals = data.get("goals")
        if isinstance(goals, dict) and isinstance(goals.get(ym), (int, float)):
            goal = goals[ym]
        elif isinstance(data.get("monthly_goal"), (int, float)):
            goal = data["monthly_goal"]
    if goal is not None:
        diff = this_month - goal
        if diff >= 0:
            summary.append(f"月の目標 {fmt_num(goal)}円との差：+{fmt_num(diff)}円（目標に達しています）")
        else:
            summary.append(f"月の目標 {fmt_num(goal)}円との差：-{fmt_num(-diff)}円（あと{fmt_num(-diff)}円）")
    else:
        summary.append("月の目標：台帳に記録がありません（差は出せません）")
    for key in sorted(monthly):
        details.append(f"{key}：{fmt_num(monthly[key])}円")
    if skipped:
        details.append(f"（日付や金額が読めず、数えなかった記録が{skipped}件あります）")
    if counted == 0 and not skipped:
        details.append("（数えられる売上の記録は、まだありません）")
    return summary, details


def analyze_goals(data):
    """目標の台帳：件数と状態の内訳、挑戦中の進み具合。"""
    goals = as_list(data, LIST_KEYS["目標"])
    counts = Counter(g.get("status", "") for g in goals if isinstance(g, dict))

    def pct(g):
        ms = g.get("milestones") or []
        if not ms:
            return None
        return round(100 * sum(1 for s in ms if s.get("done")) / len(ms))

    active = [g for g in goals if isinstance(g, dict) and g.get("status") == "挑戦中"]
    pcts = [pct(g) for g in active if pct(g) is not None]
    summary = [f"目標 {len(goals)}件"]
    if goals:
        summary.append("状態の内訳：" + "／".join(f"{k} {v}件" for k, v in counts.items()))
    if pcts:
        summary.append(f"挑戦中の平均の進み具合：{round(sum(pcts) / len(pcts))}%")
    details = []
    for g in goals:
        if not isinstance(g, dict):
            continue
        ms = g.get("milestones") or []
        done_n = sum(1 for s in ms if s.get("done"))
        p = pct(g)
        p_str = f"{p}%" if p is not None else "―"
        details.append(
            f"{g.get('id', '')}｜{g.get('title', '')}｜期限 {g.get('due', '')}"
            f"｜進み具合 {p_str}（節目 {done_n}/{len(ms)}）｜{g.get('status', '')}")
    return summary, details


def analyze_deadlines(data):
    """期限の台帳：近い期限と、過ぎた期限。"""
    items = as_list(data, LIST_KEYS["期限"])
    t = today()
    near = []
    over = []
    active = 0
    details = []
    for d in items:
        if not isinstance(d, dict):
            continue
        if d.get("status") in DONE_DEADLINE_STATES:
            continue
        active += 1
        due = parse_day(d.get("due"))
        if due is None:
            continue
        rest = (due - t).days
        warn = d.get("warn_days")
        if not isinstance(warn, (int, float)):
            warn = 7
        label = f"{d.get('id', '')}｜{d.get('name', '')}｜期限 {d.get('due', '')}"
        if rest < 0:
            over.append(f"{label}｜{-rest}日過ぎています")
        elif rest <= warn:
            near.append(f"{label}｜あと{rest}日です")
    summary = [f"期限 {len(items)}件（未完了 {active}件）",
               f"過ぎた期限：{len(over)}件／近い期限：{len(near)}件"]
    for line in over:
        details.append("⚠ 過ぎた期限：" + line)
    for line in near:
        details.append("近い期限：" + line)
    if not over and not near:
        details.append("過ぎた期限も、近い期限もありません")
    return summary, details


def analyze_budgets(data):
    """予算の台帳：残りと、警告線の状態。"""
    budgets = as_list(data, LIST_KEYS["予算"])
    summary = [f"予算 {len(budgets)}件"]
    details = []
    for b in budgets:
        if not isinstance(b, dict):
            continue
        unit = b.get("unit", "")
        total = b.get("total")
        used = sum(h.get("amount") for h in (b.get("history") or [])
                   if isinstance(h, dict) and isinstance(h.get("amount"), (int, float)))
        name = f"{b.get('id', '')}｜{b.get('name', '')}"
        if not isinstance(total, (int, float)) or total == 0:
            details.append(f"{name}｜上限の記録が無いため、残りは出せません（使った分 {fmt_num(used)}{unit}）")
            continue
        rest = total - used
        pct = round(100 * used / total)
        warn = b.get("warn") or [70, 90]
        w1 = warn[0] if len(warn) > 0 else 70
        w2 = warn[1] if len(warn) > 1 else 90
        if pct >= 100:
            state = f"⚠ 上限に達しています（{pct}%）"
        elif pct >= w2:
            state = f"⚠ {w2}%の警告線を超えています（{pct}%）"
        elif pct >= w1:
            state = f"{w1}%の警告線を超えています（{pct}%）"
        else:
            state = f"警告線（{w1}%）には達していません（{pct}%）"
        details.append(
            f"{name}｜上限 {fmt_num(total)}{unit}／使った分 {fmt_num(used)}{unit}"
            f"／残り {fmt_num(rest)}{unit}｜{state}")
    return summary, details


ANALYZERS = {
    "売上": analyze_sales,
    "目標": analyze_goals,
    "期限": analyze_deadlines,
    "予算": analyze_budgets,
}


def collect(config):
    """設定の全種類を読み取り、種類ごとの結果の一覧を返す。
    戻り値の1件は {"kind", "state", "summary", "details", "sources"}。
    state は ok／not_registered／missing／unreadable。"""
    results = []
    for kind in KINDS:
        srcs = sources_of(config, kind)
        r = {"kind": kind, "state": "ok", "summary": [], "details": [], "sources": srcs}
        if not srcs:
            r["state"] = "not_registered"
            r["summary"].append("まだありません（この種類の台帳は、設定に登録されていません）")
            results.append(r)
            continue
        states = []
        for src in srcs:
            st, data = load_json(src.get("path", ""))
            states.append(st)
            if st == "missing":
                r["summary"].append(f"まだありません（台帳が見当たりません：{src.get('name', '')}／{src.get('path', '')}）")
            elif st == "unreadable":
                r["summary"].append(f"台帳を読めませんでした（{src.get('name', '')}／{src.get('path', '')}）")
            else:
                s, d = ANALYZERS[kind](data)
                r["summary"].extend(s)
                r["details"].extend(d)
        if all(s != "ok" for s in states):
            r["state"] = "missing" if "missing" in states else "unreadable"
        results.append(r)
    return results


def count_of(kind, data):
    return len(as_list(data, LIST_KEYS.get(kind, [])))


# ---------- 命令 ----------

def cmd_sources(args):
    config = load_config()
    print("経営係が読む対象の設定")
    srcs = config.get("sources", [])
    if not srcs:
        print("登録されている対象は、まだありません。")
    for s in srcs:
        print(f"  種類：{s.get('kind', '')}｜名前：{s.get('name', '')}｜置き場所：{s.get('path', '')}")
    unreg = [k for k in KINDS if not sources_of(config, k)]
    if unreg:
        print("登録が無い種類：" + "、".join(unreg) + "（報告では「まだありません」と出ます）")
    print("※対象は読み取るだけで、書き換えません。")


def cmd_status(args):
    config = load_config()
    print(f"経営係：台帳の有無と件数（{today().isoformat()}）")
    for kind in KINDS:
        srcs = sources_of(config, kind)
        if not srcs:
            print(f"■ {kind}：まだありません（登録されていません）")
            continue
        for src in srcs:
            st, data = load_json(src.get("path", ""))
            if st == "missing":
                state = "見当たりません"
            elif st == "unreadable":
                state = "読めませんでした"
            else:
                state = f"あります（{count_of(kind, data)}件）"
            print(f"■ {kind}：{src.get('name', '')}｜{expand(src.get('path', ''))}｜{state}")
    others = [s for s in config.get("sources", []) if s.get("kind") not in KINDS]
    for s in others:
        print(f"■ {s.get('kind', '')}：{s.get('name', '')}（経営報告の対象外の種類です）")


def build_report(results):
    t = today()
    lines = []
    lines.append(f"# 経営報告書（{t.year}年{t.month}月）")
    lines.append("")
    lines.append("作成：経営係（keiei.py）")
    lines.append("※読み取り専門です。他の道具の台帳は書き換えていません。"
                 "数字は台帳にある物だけを使っています。判断はしません。"
                 "決めるのは人とAI（経営者と、その相棒）です。")
    lines.append("")
    for r in results:
        lines.append(f"## {r['kind']}")
        lines.append("")
        for s in r["summary"]:
            lines.append(f"- {s}")
        for d in r["details"]:
            lines.append(f"- {d}")
        lines.append("")
    lines.append("## 正直な線引き")
    lines.append("")
    lines.append("- 税務・法務・会計の専門助言はしません。税金や法律や帳簿の付け方の判断は、税理士・弁護士・会計士など専門家の仕事です。")
    lines.append("- 台帳に無い数字は出しません。数字は作りません。台帳が無い分野は「まだありません」と出します。")
    lines.append("- 読み取り専門です。他の台帳を書き換えたり、仕事を進めたりはしません。")
    lines.append("- 経営の判断そのものはしません。材料を1枚に揃えるまでが仕事で、決めるのは人とAI（経営者と、その相棒）です。")
    lines.append("")
    return "\n".join(lines)


def cmd_report(args):
    config = load_config()
    results = collect(config)
    text = build_report(results)
    reports_dir = os.path.join(os.path.dirname(expand(DATA_PATH)), "reports")
    os.makedirs(reports_dir, exist_ok=True)
    name = f"経営報告書-{today().isoformat()}.md"
    path = os.path.join(reports_dir, name)
    if os.path.exists(path):
        name = f"経営報告書-{today().isoformat()}-{datetime.now().strftime('%H%M%S')}.md"
        path = os.path.join(reports_dir, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)
    print(f"報告書を保存しました：{path}")
    return 0


def main(argv=None):
    global DATA_PATH
    p = argparse.ArgumentParser(description="経営係：経営に関わる台帳を読み取り専門で横断し、今月の経営報告を1枚にまとめる（専門助言はしません）")
    p.add_argument("--data", default=DEFAULT_DATA, help="設定ファイルの場所（既定：keiei.json）")
    sub = p.add_subparsers(dest="cmd")

    pr = sub.add_parser("report", help="今月の経営報告を reports/ へ書き出し、画面にも出す")
    pr.set_defaults(func=cmd_report)

    pst = sub.add_parser("status", help="各台帳の有無と件数の一覧")
    pst.set_defaults(func=cmd_status)

    pso = sub.add_parser("sources", help="読む対象の設定を表示")
    pso.set_defaults(func=cmd_sources)

    args = p.parse_args(argv)
    DATA_PATH = args.data
    if not getattr(args, "func", None):
        p.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
