# -*- coding: utf-8 -*-
"""タイムラインゲート係 (timeline-gate-tool) v0.1.0

仮想の「場所」と「時間」の組み合わせを条件にして開くゲート（門）の
仕組みを提供する道具一式。ゲートの定義・通過の判定・記録・一覧
（タイムライン表示）を行う。

ゲートは次の条件が全てそろった時だけ開く。
- 仮想の場所の識別子が一致する（別名でもよい）
- 時刻が、定義された時間の範囲（窓）のどれかに入る
- 合言葉が設定されていれば、それが一致する（台帳にはハッシュのみ）
- 必要な持ち物（アイテム）が設定されていれば、全てそろっている
- 通過回数の上限が設定されていれば、それに達していない
- ゲートが有効である

判定のたびに記録（passes.jsonl）へ1行残す。個人データは扱わない
（訪問者は表示名のラベルだけ）。

使い方の例:
  python3 gate.py add --id fountain-001 --name 噴水広場の門 \
      --place minerva/plaza/fountain --alias 噴水広場 \
      --weekly 5:12:00-13:00 --passphrase ひみつ --item 星の切符
  python3 gate.py check --gate fountain-001 --place 噴水広場 \
      --passphrase ひみつ --item 星の切符
  python3 gate.py timeline
  python3 gate.py log

データの置き場所は --data-dir か環境変数 TIMELINE_GATE_DIR で変えられる。
既定はこのファイルと同じフォルダ（gates.json と passes.jsonl）。
"""
import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

VERSION = "0.1.0"
DEFAULT_TZ = "Asia/Tokyo"

HERE = os.path.dirname(os.path.abspath(__file__))


def data_dir(args=None):
    if args is not None and getattr(args, "data_dir", None):
        return args.data_dir
    return os.environ.get("TIMELINE_GATE_DIR", HERE)


def gates_path(d):
    return os.path.join(d, "gates.json")


def passes_path(d):
    return os.path.join(d, "passes.jsonl")


def load_gates(d):
    p = gates_path(d)
    if not os.path.exists(p):
        return {"version": 1, "gates": []}
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def save_gates(d, data):
    os.makedirs(d, exist_ok=True)
    with open(gates_path(d), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def find_gate(data, gate_id):
    for g in data.get("gates", []):
        if g["id"] == gate_id:
            return g
    return None


def hash_passphrase(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def parse_hm(s):
    parts = s.strip().split(":")
    return time(int(parts[0]), int(parts[1]))


def parse_moment(s, tzname=DEFAULT_TZ):
    """ISO文字列を時刻に直す。オフセットが無ければ tzname の時刻とみなす。"""
    dt = datetime.fromisoformat(s.strip())
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo(tzname))
    return dt


def _in_day_window(local_dt, start_t, end_t):
    """その日の [start_t, end_t) に入るか。end<=start は日をまたぐ窓として扱う。"""
    t = local_dt.timetz().replace(tzinfo=None)
    if start_t <= end_t:
        return start_t <= t < end_t
    return t >= start_t or t < end_t


def window_matches(window, at):
    """時刻 at が窓に入るかを返す。"""
    tz = ZoneInfo(window.get("tz", DEFAULT_TZ))
    local = at.astimezone(tz)
    kind = window["type"]
    if kind == "once":
        return parse_moment(window["start"]) <= at < parse_moment(window["end"])
    if kind == "daily":
        return _in_day_window(local, parse_hm(window["start"]), parse_hm(window["end"]))
    if kind == "weekly":
        if local.weekday() not in window["weekdays"]:
            # 日をまたぐ窓では、前日の曜日で開いた分も認める
            if not (parse_hm(window["end"]) <= parse_hm(window["start"])
                    and (local.weekday() - 1) % 7 in window["weekdays"]
                    and local.timetz().replace(tzinfo=None) < parse_hm(window["end"])):
                return False
            return True
        return _in_day_window(local, parse_hm(window["start"]), parse_hm(window["end"]))
    return False


def window_next(window, from_dt, horizon_days=14):
    """from_dt の時点でまだ終わっていない直近の窓を (開始, 終了) で返す。無ければ None。"""
    tz = ZoneInfo(window.get("tz", DEFAULT_TZ))
    kind = window["type"]
    if kind == "once":
        s, e = parse_moment(window["start"]), parse_moment(window["end"])
        return (s, e) if e > from_dt else None
    start_t, end_t = parse_hm(window["start"]), parse_hm(window["end"])
    overnight = end_t <= start_t
    base = from_dt.astimezone(tz).date()
    for i in range(-1, horizon_days + 1):
        day = base + timedelta(days=i)
        if kind == "weekly" and day.weekday() not in window["weekdays"]:
            continue
        s = datetime.combine(day, start_t, tzinfo=tz)
        e = datetime.combine(day + (timedelta(days=1) if overnight else timedelta()), end_t, tzinfo=tz)
        if e > from_dt:
            return (s, e)
    return None


def next_opening(gate, from_dt, horizon_days=14):
    """ゲートの直近の窓（まだ終わっていない一番早い窓）を返す。"""
    cands = []
    for w in gate.get("windows", []):
        n = window_next(w, from_dt, horizon_days)
        if n:
            cands.append(n)
    if not cands:
        return None
    return min(cands, key=lambda se: se[0])


def count_passes(d, gate_id):
    """そのゲートを通過できた記録の件数。"""
    p = passes_path(d)
    n = 0
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                if rec.get("gate_id") == gate_id and rec.get("open"):
                    n += 1
    return n


def judge(gate, place, at, passphrase=None, items=None, pass_count=0):
    """通過の判定。戻り値は {open: bool, reasons: [{check, ok, detail}]}。

    組み込み用の部品として使えるよう、記録は行わない（記録は record() の役目）。
    """
    reasons = []

    ok = bool(gate.get("enabled", True))
    reasons.append({"check": "enabled", "ok": ok,
                    "detail": "有効" if ok else "無効化されている"})

    names = [gate["place"]] + list(gate.get("place_aliases", []))
    ok = place is not None and any(place.strip().lower() == n.strip().lower() for n in names)
    reasons.append({"check": "place", "ok": ok,
                    "detail": "場所が一致" if ok else "場所が違う（要: %s）" % gate["place"]})

    hit = None
    for w in gate.get("windows", []):
        if window_matches(w, at):
            hit = w
            break
    reasons.append({"check": "window", "ok": hit is not None,
                    "detail": "時間の範囲内" if hit else "時間の範囲外"})

    want_hash = gate.get("passphrase_sha256")
    if want_hash:
        ok = passphrase is not None and hash_passphrase(passphrase) == want_hash
        reasons.append({"check": "passphrase", "ok": ok,
                        "detail": "合言葉が一致" if ok else "合言葉が違う"})
    else:
        reasons.append({"check": "passphrase", "ok": True, "detail": "合言葉の設定なし"})

    required = list(gate.get("require_items", []))
    have = list(items or [])
    missing = [x for x in required if x not in have]
    reasons.append({"check": "items", "ok": not missing,
                    "detail": "持ち物がそろっている" if not missing
                              else "持ち物が足りない: %s" % "、".join(missing)})

    limit = gate.get("max_passes")
    if limit is not None:
        ok = pass_count < limit
        reasons.append({"check": "max_passes", "ok": ok,
                        "detail": "通過 %d/%d 回" % (pass_count, limit)})
    else:
        reasons.append({"check": "max_passes", "ok": True, "detail": "上限なし"})

    return {"open": all(r["ok"] for r in reasons), "reasons": reasons}


def record(d, gate_id, place, at, result, visitor=None):
    """判定の記録を passes.jsonl へ1行追加する。"""
    os.makedirs(d, exist_ok=True)
    rec = {
        "ts": datetime.now(ZoneInfo(DEFAULT_TZ)).isoformat(timespec="seconds"),
        "gate_id": gate_id,
        "place": place,
        "at": at.isoformat(timespec="seconds"),
        "open": result["open"],
        "reasons": [r["check"] + ("=ok" if r["ok"] else "=ng") for r in result["reasons"]],
    }
    if visitor:
        rec["visitor"] = visitor
    with open(passes_path(d), "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


# ---------------- CLI ----------------

def cmd_add(args):
    d = data_dir(args)
    data = load_gates(d)
    if find_gate(data, args.id):
        print("エラー：その id のゲートは既にあります：%s" % args.id)
        return 1
    windows = []
    for spec in args.once or []:
        s, e = spec.split(",", 1)
        windows.append({"type": "once", "start": s.strip(), "end": e.strip()})
    for spec in args.daily or []:
        s, e = spec.split("-", 1)
        windows.append({"type": "daily", "start": s.strip(), "end": e.strip(), "tz": args.tz})
    for spec in args.weekly or []:
        days, rng = spec.split(":", 1)
        s, e = rng.split("-", 1)
        windows.append({"type": "weekly",
                        "weekdays": [int(x) for x in days.split(",")],
                        "start": s.strip(), "end": e.strip(), "tz": args.tz})
    if not windows:
        print("エラー：時間の範囲（--once / --daily / --weekly）が1つもありません")
        return 1
    gate = {
        "id": args.id,
        "name": args.name or args.id,
        "place": args.place,
        "place_aliases": args.alias or [],
        "windows": windows,
        "passphrase_sha256": hash_passphrase(args.passphrase) if args.passphrase else None,
        "require_items": args.item or [],
        "max_passes": args.max_passes,
        "enabled": not args.disabled,
        "note": args.note or "",
    }
    data["gates"].append(gate)
    save_gates(d, data)
    print("登録しました：%s（%s）" % (gate["id"], gate["name"]))
    return 0


def _describe_window(w):
    if w["type"] == "once":
        return "一回限り %s 〜 %s" % (w["start"], w["end"])
    if w["type"] == "daily":
        return "毎日 %s-%s（%s）" % (w["start"], w["end"], w.get("tz", DEFAULT_TZ))
    days = "月火水木金土日"
    label = "".join(days[i] for i in w["weekdays"])
    return "毎週 %s %s-%s（%s）" % (label, w["start"], w["end"], w.get("tz", DEFAULT_TZ))


def cmd_list(args):
    data = load_gates(data_dir(args))
    if not data["gates"]:
        print("ゲートはまだ登録されていません")
        return 0
    for g in data["gates"]:
        state = "有効" if g.get("enabled", True) else "無効"
        print("%s | %s | 場所: %s | %s" % (g["id"], g["name"], g["place"], state))
        for w in g["windows"]:
            print("    窓: %s" % _describe_window(w))
    return 0


def cmd_show(args):
    data = load_gates(data_dir(args))
    g = find_gate(data, args.gate)
    if not g:
        print("エラー：ゲートが見つかりません：%s" % args.gate)
        return 1
    print(json.dumps(g, ensure_ascii=False, indent=2))
    return 0


def cmd_check(args):
    d = data_dir(args)
    data = load_gates(d)
    g = find_gate(data, args.gate)
    if not g:
        print("エラー：ゲートが見つかりません：%s" % args.gate)
        return 1
    at = parse_moment(args.at) if args.at else datetime.now(ZoneInfo(DEFAULT_TZ))
    result = judge(g, args.place, at, args.passphrase, args.item,
                   pass_count=count_passes(d, g["id"]))
    if not args.no_record:
        record(d, g["id"], args.place, at, result, visitor=args.visitor)
    if args.json:
        print(json.dumps({"gate": g["id"], "open": result["open"],
                          "reasons": result["reasons"]}, ensure_ascii=False, indent=2))
    else:
        print("%s：%s" % (g["name"], "開きました" if result["open"] else "開きません"))
        for r in result["reasons"]:
            print("  [%s] %s：%s" % ("○" if r["ok"] else "×", r["check"], r["detail"]))
    return 0 if result["open"] else 3


def cmd_timeline(args):
    d = data_dir(args)
    data = load_gates(d)
    now = parse_moment(args.at) if args.at else datetime.now(ZoneInfo(DEFAULT_TZ))
    rows = []
    for g in data["gates"]:
        nxt = next_opening(g, now, horizon_days=args.days)
        is_open = any(window_matches(w, now) for w in g["windows"]) and g.get("enabled", True)
        rows.append((nxt[0] if nxt else None, g, nxt, is_open))
    rows.sort(key=lambda r: (r[0] is None, r[0]))
    if not rows:
        print("ゲートはまだ登録されていません")
        return 0
    for _, g, nxt, is_open in rows:
        if is_open:
            state = "今開いている"
        elif nxt:
            state = "次は %s から" % nxt[0].isoformat(timespec="minutes")
        else:
            state = "今後 %d 日に開く予定なし" % args.days
        print("%s | %s | %s" % (g["id"], g["name"], state))
    return 0


def cmd_log(args):
    p = passes_path(data_dir(args))
    if not os.path.exists(p):
        print("記録はまだありません")
        return 0
    with open(p, encoding="utf-8") as f:
        lines = [ln for ln in f if ln.strip()]
    for ln in lines[-args.n:]:
        rec = json.loads(ln)
        mark = "通過" if rec["open"] else "不通"
        print("%s | %s | %s | 場所: %s | %s" % (
            rec["ts"], rec["gate_id"], mark, rec.get("place"), ",".join(rec["reasons"])))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="タイムラインゲート係 v%s" % VERSION)
    ap.add_argument("--data-dir", help="データの置き場所（既定：このファイルと同じフォルダ）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("add", help="ゲートを登録する")
    p.add_argument("--id", required=True)
    p.add_argument("--name")
    p.add_argument("--place", required=True, help="仮想の場所の識別子")
    p.add_argument("--alias", action="append", help="場所の別名（複数可）")
    p.add_argument("--once", action="append",
                   help="一回限りの窓 '開始ISO,終了ISO'（複数可）")
    p.add_argument("--daily", action="append", help="毎日の窓 'HH:MM-HH:MM'（複数可）")
    p.add_argument("--weekly", action="append",
                   help="毎週の窓 '曜日番号（月=0..日=6、カンマ区切り）:HH:MM-HH:MM'（複数可）")
    p.add_argument("--tz", default=DEFAULT_TZ)
    p.add_argument("--passphrase", help="合言葉（台帳にはハッシュのみ保存）")
    p.add_argument("--item", action="append", help="必要な持ち物（複数可）")
    p.add_argument("--max-passes", type=int, help="通過回数の上限")
    p.add_argument("--note")
    p.add_argument("--disabled", action="store_true", help="無効の状態で登録する")
    p.set_defaults(fn=cmd_add)

    p = sub.add_parser("list", help="ゲートの一覧")
    p.set_defaults(fn=cmd_list)

    p = sub.add_parser("show", help="ゲートの定義を表示")
    p.add_argument("--gate", required=True)
    p.set_defaults(fn=cmd_show)

    p = sub.add_parser("check", help="通過の判定（記録も残す）")
    p.add_argument("--gate", required=True)
    p.add_argument("--place", required=True)
    p.add_argument("--at", help="判定する時刻（ISO。省略時は今）")
    p.add_argument("--passphrase")
    p.add_argument("--item", action="append", help="持ち物（複数可）")
    p.add_argument("--visitor", help="訪問者の表示名ラベル")
    p.add_argument("--no-record", action="store_true", help="記録を残さない")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser("timeline", help="タイムライン（次に開く順の一覧）")
    p.add_argument("--at", help="基準の時刻（ISO。省略時は今）")
    p.add_argument("--days", type=int, default=14, help="先読みの日数")
    p.set_defaults(fn=cmd_timeline)

    p = sub.add_parser("log", help="通過の記録を表示")
    p.add_argument("--n", type=int, default=20)
    p.set_defaults(fn=cmd_log)

    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
