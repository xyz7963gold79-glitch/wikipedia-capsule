#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ログ読み係（logyomi-tool）v0.1.0

1つの対象ログを深読みして、デバッグの材料を出典つきで出す道具です。

できること（全て読み取り専用。対象ログは変更しません）:
- 形式の揺れを吸収して読む。時刻つきテキスト、JSON行（JSON Lines）、
  Python logging の定型、syslog、Apache 形式などを、行ごとに判定して
  「時刻・レベル・本文」の項目にそろえる。複数行にわたる例外
  （トレースバック等）は、直前の項目へつなげる。
- エラー・警告・例外を、出典（ファイル名＋行番号）つきで抽出する。
- 同じ失敗の繰り返しを束ねて、件数・最初の発生・最後の発生・頻度
  （1時間あたり）で示す。項目は時系列に並べる。
- 異常のパターンの要約（レベル別の件数、時間の範囲、繰り返しの
  上位）を出す。

中央監査ビューアとの違い:
- 中央監査ビューアは、AISの各道具が出す台帳・ログを横断して集め、
  単一の時系列へ統合し、異常を種類別に集計する道具です。
- ログ読み係は、1つの対象ログだけを相手に、その中身を深く読む
  デバッグ支援の道具です。他の道具の台帳は集めません。

個人情報ガード（検印係・記録つなぎ係と同じ線引き）:
- メールアドレス・電話番号らしい内容を含む項目は guarded として扱い、
  報告書には内容も題も出さず、件数だけを示す。

AIその物の知能は入っていません。入っているのは「形式の揺れを吸収
して項目にそろえる」「出典つきで抽出する」「繰り返しを束ねる」と
いう役割の手順です。失敗の原因が何か、どう直すかの判断は、外の
モデルや人が担います。

使い方:
  python3 logyomi.py read ログファイル [--json] [--out report.md]
                         [--min-level error|warn] [--max-groups N]

終了コード:
  0 = エラー級の発見なし（警告のみ、または発見なし）
  1 = エラー級の発見あり
  2 = 使い方・読み取りの失敗
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone

for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None and (_s.encoding or "").replace("-", "").lower() != "utf8":
            _s.reconfigure(encoding="utf-8")
    except Exception:
        pass

VERSION = "0.1.0"
TOOL_ID = "logyomi"

# ---------------------------------------------------------------- 個人情報ガード

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(
    r"(?:0\d{1,4}-\d{1,4}-\d{4}|0\d{9,10}|\+\d[\d \-]{8,}\d)")


def is_guarded(text):
    """メールアドレス・電話番号らしい内容を含むか。"""
    if not text:
        return False
    return bool(EMAIL_RE.search(text) or PHONE_RE.search(text))


# ---------------------------------------------------------------- 時刻の解釈

_MONTHS = {m: i + 1 for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
     "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])}

_TS_PATTERNS = [
    # ISO 8601（T区切り・空白区切り、ミリ秒・タイムゾーンつき可）
    (re.compile(r"(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})"
                r"(?:[.,](\d+))?(Z|[+-]\d{2}:?\d{2})?"), "iso"),
    # 日付だけ＋時刻（スラッシュ区切り）
    (re.compile(r"(\d{4})/(\d{2})/(\d{2})[ ](\d{2}):(\d{2}):(\d{2})"), "slash"),
    # Apache 形式 13/Dec/2026:06:15:30
    (re.compile(r"(\d{2})/([A-Za-z]{3})/(\d{4}):(\d{2}):(\d{2}):(\d{2})"), "apache"),
    # syslog 形式 Dec 13 06:15:30（年なし）
    (re.compile(r"([A-Za-z]{3})\s+(\d{1,2}) (\d{2}):(\d{2}):(\d{2})"), "syslog"),
]


def _iso_dt(y, mo, d, h, mi, s, frac=None, tz=None):
    try:
        micro = 0
        if frac:
            micro = int((frac + "000000")[:6])
        # タイムゾーン表記があっても、ログに書かれた壁時計の時刻のまま
        # 扱う（1つのログの中での前後関係と頻度を見るため）。
        return datetime(int(y), int(mo), int(d), int(h), int(mi), int(s), micro)
    except Exception:
        return None


def parse_timestamp_at(text, current_year=None):
    """文字列の先頭付近にある時刻を解釈する。

    戻り値: (datetime|None, 表示用の原文, 消費した文字数)
    """
    head = text[:40]
    for pat, kind in _TS_PATTERNS:
        m = pat.search(head)
        if not m:
            continue
        g = m.groups()
        dt = None
        if kind == "iso":
            dt = _iso_dt(g[0], g[1], g[2], g[3], g[4], g[5], g[6], g[7])
        elif kind == "slash":
            dt = _iso_dt(g[0], g[1], g[2], g[3], g[4], g[5])
        elif kind == "apache":
            mo = _MONTHS.get(g[1][:3].title())
            if mo:
                dt = _iso_dt(g[2], mo, g[0], g[3], g[4], g[5])
        elif kind == "syslog":
            mo = _MONTHS.get(g[0][:3].title())
            if mo:
                year = current_year or datetime.now().year
                dt = _iso_dt(year, mo, g[1], g[2], g[3], g[4])
        if dt is not None:
            return dt, m.group(0), m.end()
    return None, None, 0


_EPOCH_RE = re.compile(r"^\d{10}(\.\d+)?$|^\d{13}$")


def epoch_to_dt(value):
    """エポック秒・ミリ秒を datetime へ。範囲外は None。"""
    try:
        v = float(value)
    except Exception:
        return None
    if v > 1e12:  # ミリ秒
        v = v / 1000.0
    if not (1e8 < v < 4.2e9):  # 1973年〜2103年の範囲だけを時刻とみなす
        return None
    try:
        return datetime.fromtimestamp(v, tz=timezone.utc).replace(tzinfo=None)
    except Exception:
        return None


# ---------------------------------------------------------------- レベルの判定

_LEVEL_MAP = [
    ("ERROR", ["EMERGENCY", "EMERG", "ALERT", "CRITICAL", "CRIT",
               "FATAL", "SEVERE", "ERROR", "ERR"]),
    ("WARN", ["WARNING", "WARN"]),
    ("INFO", ["INFO", "NOTICE"]),
    ("DEBUG", ["DEBUG", "TRACE", "VERBOSE"]),
]
_LEVEL_TOKEN_RE = re.compile(
    r"(?<![A-Za-z])(EMERGENCY|EMERG|ALERT|CRITICAL|CRIT|FATAL|SEVERE|"
    r"ERROR|ERR|WARNING|WARN|INFO|NOTICE|DEBUG|TRACE|VERBOSE)(?![A-Za-z])")
_LEVEL_EQ_RE = re.compile(
    r"level\s*[=:]\s*[\"']?([A-Za-z]+)", re.IGNORECASE)


def normalize_level(token):
    if not token:
        return None
    t = token.upper()
    for cls, names in _LEVEL_MAP:
        if t in names:
            return cls
    return None


def detect_level(text):
    """本文中のレベル表記を探す。"""
    m = _LEVEL_EQ_RE.search(text)
    if m:
        lv = normalize_level(m.group(1))
        if lv:
            return lv
    m = _LEVEL_TOKEN_RE.search(text)
    if m:
        return normalize_level(m.group(1))
    return None


# ---------------------------------------------------------------- 例外の検出

_EXC_RE = re.compile(
    r"([A-Za-z_][\w.]*?(?:Exception|Error|Fault|Interrupt|Exit))\s*:")
_EXC_BARE_RE = re.compile(
    r"(?:^|[\s\[])([A-Za-z_][\w.]*?(?:Exception|Error|Fault|Interrupt|Exit))"
    r"(?:[\s\]:]|$)")
_TRACEBACK_HEAD = "Traceback (most recent call last):"


def detect_exception_type(text):
    """例外型らしい名前を拾う。無ければ None。"""
    if not text:
        return None
    m = _EXC_RE.search(text)
    if m:
        return m.group(1).split(".")[-1] if "." not in m.group(1)[:-1] else m.group(1)
    m = _EXC_BARE_RE.search(text)
    if m:
        return m.group(1)
    return None


# ---------------------------------------------------------------- 項目の組み立て

class Entry:
    __slots__ = ("line_no", "dt", "time_str", "level", "source", "message",
                 "detail_lines", "guarded", "raw_first", "exc_text")

    def __init__(self, line_no):
        self.line_no = line_no
        self.dt = None
        self.time_str = None
        self.level = None
        self.source = None
        self.message = ""
        self.detail_lines = 0
        self.guarded = False
        self.raw_first = ""
        self.exc_text = ""


_JSON_TS_KEYS = ("timestamp", "time", "ts", "@timestamp", "datetime",
                 "date_time", "created_at")
_JSON_LV_KEYS = ("level", "severity", "lvl", "priority")
_JSON_MSG_KEYS = ("message", "msg", "event", "text", "body")
_JSON_SRC_KEYS = ("logger", "source", "name", "module", "component", "app")


def _entry_from_json(obj, line_no, raw):
    e = Entry(line_no)
    e.raw_first = raw
    for k in _JSON_TS_KEYS:
        if k in obj and obj[k] is not None:
            v = obj[k]
            if isinstance(v, (int, float)) or (isinstance(v, str)
                                               and _EPOCH_RE.match(v.strip())):
                e.dt = epoch_to_dt(v)
                e.time_str = str(v)
            elif isinstance(v, str):
                dt, shown, _ = parse_timestamp_at(v)
                e.dt = dt
                e.time_str = shown or v
            break
    for k in _JSON_LV_KEYS:
        if k in obj and obj[k] is not None:
            e.level = normalize_level(str(obj[k]))
            if e.level:
                break
    for k in _JSON_MSG_KEYS:
        if k in obj and obj[k] is not None:
            e.message = str(obj[k])
            break
    if not e.message:
        # 本文らしいキーが無い場合は、例外・スタック等のキーを拾う
        for k in ("error", "exception", "stack", "stacktrace", "detail"):
            if k in obj and obj[k]:
                e.message = str(obj[k])[:500]
                break
    if not e.message:
        e.message = raw[:500]
    for k in _JSON_SRC_KEYS:
        if k in obj and obj[k] is not None:
            e.source = str(obj[k])
            break
    if e.level is None:
        e.level = detect_level(e.message)
    return e


_CONT_HINTS = ("Traceback", "Caused by:", "... ", "at ", "File \"")
_PY_LOG_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}(?:,\d+)?)\s+"
    r"(?P<lv>[A-Z]+)\s+(?P<src>[A-Za-z0-9_.\-]+)[:\s]\s*(?P<msg>.*)$")
_BRACKET_LV_RE = re.compile(r"\[\s*([A-Za-z]+)\s*\]")


def _entry_from_text(line, line_no, current_year=None):
    e = Entry(line_no)
    e.raw_first = line
    rest = line

    # Python logging の定型（時刻・レベル・ロガー名）
    m = _PY_LOG_RE.match(line)
    if m:
        dt, shown, _ = parse_timestamp_at(m.group("ts"))
        e.dt, e.time_str = dt, shown or m.group("ts")
        e.level = normalize_level(m.group("lv"))
        e.source = m.group("src")
        e.message = m.group("msg")
        return e

    # 先頭の時刻
    dt, shown, used = parse_timestamp_at(line, current_year=current_year)
    if dt is not None:
        e.dt, e.time_str = dt, shown
        rest = line[used:].lstrip(" -|:\t")
    # 行頭のレベル表記は、レベルとして取り込んで本文からは外す
    mhead = re.match(r"\[?\s*([A-Za-z]+)\s*\]?\s*[:\-]?\s+", rest)
    if mhead:
        lv = normalize_level(mhead.group(1))
        if lv:
            e.level = lv
            rest = rest[mhead.end():]
    # レベル表記（角括弧・level=・素のトークン）
    if e.level is None:
        # Apache 形式の [モジュール名:レベル]
        mm = re.search(r"\[[A-Za-z0-9_.\-]+:([A-Za-z]+)\]", rest[:80])
        if mm:
            lv = normalize_level(mm.group(1))
            if lv:
                e.level = lv
    if e.level is None:
        mb = _BRACKET_LV_RE.search(rest[:60])
        if mb:
            lv = normalize_level(mb.group(1))
            if lv:
                e.level = lv
    if e.level is None:
        e.level = detect_level(rest)
    e.message = rest if dt is not None else line
    return e


def _looks_like_continuation(line):
    if not line:
        return False
    if line[0] in (" ", "\t"):
        return True
    s = line.lstrip()
    return (s.startswith(_TRACEBACK_HEAD) or s.startswith("Caused by:")
            or s.startswith("File \"") or s.startswith("at ")
            or s.startswith("... "))


def _starts_with_timestamp(line):
    """行頭に時刻があるか（新しい項目の始まりの目安）。"""
    head = line[:40]
    for pat, _kind in _TS_PATTERNS:
        m = pat.match(head)
        if m:
            return True
    return False


def parse_log(path):
    """ログファイルを読み、項目のリストと数え上げを返す。"""
    entries = []
    total_lines = 0
    unparsed = 0
    in_traceback = False
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for raw in f:
            total_lines += 1
            line = raw.rstrip("\r\n")
            if not line.strip():
                continue
            stripped = line.lstrip()
            # JSON行
            if stripped.startswith("{"):
                try:
                    obj = json.loads(stripped)
                except Exception:
                    obj = None
                if isinstance(obj, dict):
                    e = _entry_from_json(obj, total_lines, line)
                    e.guarded = is_guarded(e.message)
                    entries.append(e)
                    in_traceback = False
                    continue
            # 継続行（例外の続き等）は直前の項目へつなげる。
            # トレースバックの途中は、行頭に時刻のある行が来るまで継続とみなす
            # （例外型の行は行頭から始まるため）。
            cont = _looks_like_continuation(line)
            if not cont and in_traceback and not _starts_with_timestamp(line):
                cont = True
            if entries and cont:
                prev = entries[-1]
                prev.detail_lines += 1
                if _TRACEBACK_HEAD in line:
                    in_traceback = True
                    if prev.level is None:
                        prev.level = "ERROR"
                if not prev.exc_text and detect_exception_type(line):
                    prev.exc_text = line.strip()[:200]
                if not prev.guarded and is_guarded(line):
                    prev.guarded = True
                continue
            in_traceback = False
            e = _entry_from_text(line, total_lines)
            e.guarded = is_guarded(e.message)
            if e.dt is None and e.level is None:
                unparsed += 1
            entries.append(e)
    return entries, total_lines, unparsed


# ---------------------------------------------------------------- 束ねと要約

_UUID_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_HEX_RE = re.compile(r"0x[0-9a-fA-F]+|\b[0-9a-fA-F]{16,}\b")
_IP_RE = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
_NUM_RE = re.compile(r"\d+(?:\.\d+)?")
_QUOTED_RE = re.compile(r"'[^']*'|\"[^\"]*\"")
_WS_RE = re.compile(r"\s+")

MAX_OCCURRENCES = 200          # 束ごとに保持する発生記録の上限
MAX_TIMELINE = 500             # 時系列に載せる発生の上限


def make_signature(entry):
    """同じ失敗を束ねるための署名を作る。"""
    exc = detect_exception_type(entry.message)
    base = entry.message.strip().split("\n")[0]
    if entry.exc_text:
        # トレースバック末尾の例外行がある場合は、そちらを署名の主に使う
        base = entry.exc_text
        exc = detect_exception_type(entry.exc_text) or exc
    if exc and not base.startswith(exc):
        base = exc + ": " + base
    s = _UUID_RE.sub("<uuid>", base)
    s = _IP_RE.sub("<ip>", s)
    s = _HEX_RE.sub("<hex>", s)
    s = _QUOTED_RE.sub("<str>", s)
    s = _NUM_RE.sub("#", s)
    s = _WS_RE.sub(" ", s).strip()
    return s[:200]


def is_finding(entry, min_level="warn"):
    """エラー・警告・例外を「発見」とする。"""
    if entry.level == "ERROR":
        return True
    if detect_exception_type(entry.message) or _TRACEBACK_HEAD in entry.message:
        return True
    if min_level == "warn" and entry.level == "WARN":
        return True
    return False


def _fmt_dt(dt):
    if dt is None:
        return None
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def analyze(entries, total_lines, unparsed, min_level="warn"):
    """項目リストから、束ね・要約・時系列を作る。"""
    counts = {"ERROR": 0, "WARN": 0, "INFO": 0, "DEBUG": 0, "UNKNOWN": 0}
    guarded_lines = 0
    first_dt = None
    last_dt = None
    for e in entries:
        counts[e.level or "UNKNOWN"] += 1
        if e.guarded:
            guarded_lines += 1 + e.detail_lines
        if e.dt is not None:
            if first_dt is None or e.dt < first_dt:
                first_dt = e.dt
            if last_dt is None or e.dt > last_dt:
                last_dt = e.dt

    groups = {}
    order = []
    timeline = []
    n_error = 0
    n_warn = 0
    for e in entries:
        if not is_finding(e, min_level):
            continue
        cls = "ERROR" if (e.level == "ERROR" or detect_exception_type(e.message)
                          or _TRACEBACK_HEAD in e.message) else "WARN"
        if cls == "ERROR":
            n_error += 1
        else:
            n_warn += 1
        if e.guarded:
            key = ("__guarded__", cls, e.line_no)
            g = {"signature": None, "level": cls,
                 "exception_type": None, "guarded": True,
                 "count": 1, "first": None, "last": None,
                 "per_hour": None, "lines": [], "example": None,
                 "_first_key": (e.dt, e.line_no)}
            groups[key] = g
            order.append(key)
            continue
        sig = make_signature(e)
        key = (cls, sig)
        g = groups.get(key)
        if g is None:
            g = {"signature": sig, "level": cls,
                 "exception_type": detect_exception_type(e.exc_text)
                 or detect_exception_type(e.message),
                 "guarded": False, "count": 0,
                 "first": None, "last": None, "per_hour": None,
                 "lines": [], "example": e.message.strip().split("\n")[0][:300],
                 "_first_key": (e.dt, e.line_no)}
            groups[key] = g
            order.append(key)
        g["count"] += 1
        occ = {"line": e.line_no, "time": e.time_str or _fmt_dt(e.dt),
               "_dt": e.dt}
        if len(g["lines"]) < MAX_OCCURRENCES:
            g["lines"].append(occ)
        cur_first = g["first"]
        if cur_first is None or (e.dt, e.line_no) < (cur_first["_dt"], cur_first["line"]):
            g["first"] = occ
        cur_last = g["last"]
        if cur_last is None or (e.dt, e.line_no) > (cur_last["_dt"], cur_last["line"]):
            g["last"] = occ
        timeline.append({"line": e.line_no, "time": e.time_str or _fmt_dt(e.dt),
                         "level": cls, "signature": sig, "_dt": e.dt})

    # 頻度（最初の発生〜最後の発生の時間幅から、1時間あたりを出す）
    for g in groups.values():
        f, l = g["first"], g["last"]
        if f and l and f["_dt"] and l["_dt"] and g["count"] > 1:
            span_h = (l["_dt"] - f["_dt"]).total_seconds() / 3600.0
            if span_h > 0:
                g["per_hour"] = round(g["count"] / span_h, 2)

    group_list = [groups[k] for k in order]
    # 時系列（最初の発生の早い順）に並べる。時刻が無い物は行番号で代用
    group_list.sort(key=lambda g: (g["_first_key"][0] is None,
                                   g["_first_key"][0] or datetime.min,
                                   g["_first_key"][1]))
    timeline.sort(key=lambda t: (t["_dt"] is None, t["_dt"] or datetime.min,
                                 t["line"]))
    timeline_total = len(timeline)
    timeline = timeline[:MAX_TIMELINE]

    summary = {
        "total_lines": total_lines,
        "entries": len(entries),
        "unparsed_lines": unparsed,
        "counts": counts,
        "guarded_lines": guarded_lines,
        "time_range": {"first": _fmt_dt(first_dt), "last": _fmt_dt(last_dt)},
        "findings": {"errors": n_error, "warnings": n_warn,
                     "groups": len(group_list)},
    }
    return summary, group_list, timeline, timeline_total


def to_public(obj):
    """内部キー（_ で始まる）を取り除いた公開用に整える。"""
    if isinstance(obj, dict):
        return {k: to_public(v) for k, v in obj.items()
                if not k.startswith("_")}
    if isinstance(obj, list):
        return [to_public(v) for v in obj]
    return obj


def build_result(path, entries, total_lines, unparsed, min_level="warn"):
    summary, groups, timeline, timeline_total = analyze(
        entries, total_lines, unparsed, min_level)
    result = {
        "tool": TOOL_ID,
        "version": VERSION,
        "file": os.path.basename(path),
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "summary": summary,
        "groups": groups,
        "timeline": timeline,
        "timeline_total": timeline_total,
        "timeline_truncated": timeline_total > len(timeline),
    }
    return to_public(result)


# ---------------------------------------------------------------- 報告書（Markdown）

def render_markdown(result):
    s = result["summary"]
    out = []
    out.append(f"# ログ読み係 報告書 ― {result['file']}")
    out.append("")
    out.append(f"- 対象ファイル：{result['file']}")
    out.append(f"- 作成：{result['generated_at']}（ログ読み係 v{result['version']}）")
    out.append(f"- 全行数：{s['total_lines']}／項目数：{s['entries']}"
               f"／時刻もレベルも拾えなかった行：{s['unparsed_lines']}")
    tr = s["time_range"]
    if tr["first"]:
        out.append(f"- 時刻の範囲：{tr['first']} 〜 {tr['last']}")
    c = s["counts"]
    out.append(f"- レベル別の件数：エラー {c['ERROR']}／警告 {c['WARN']}"
               f"／情報 {c['INFO']}／デバッグ {c['DEBUG']}／不明 {c['UNKNOWN']}")
    f = s["findings"]
    out.append(f"- 発見：エラー {f['errors']}件／警告 {f['warnings']}件"
               f"（{f['groups']}つの束に整理）")
    if s["guarded_lines"]:
        out.append(f"- 個人情報らしい内容を含む行：{s['guarded_lines']}行"
                   "（内容は出さず、件数だけを示します）")
    out.append("")
    out.append("## 異常のパターン（時系列順）")
    out.append("")
    if not result["groups"]:
        out.append("エラー・警告・例外は見つかりませんでした。")
    for i, g in enumerate(result["groups"], 1):
        if g["guarded"]:
            out.append(f"### {i}. （個人情報らしい内容を含む項目："
                       f"{g['level']} {g['count']}件）")
            out.append("")
            out.append("内容は伏せます。件数だけを示します。")
            out.append("")
            continue
        head = g["signature"] or g["example"] or ""
        out.append(f"### {i}. [{g['level']}] {head}")
        out.append("")
        out.append(f"- 件数：{g['count']}件")
        fr, la = g["first"], g["last"]
        if fr:
            out.append(f"- 最初の発生：{fr['time'] or '時刻なし'}"
                       f"（{result['file']}:{fr['line']}）")
        if la and la is not fr:
            out.append(f"- 最後の発生：{la['time'] or '時刻なし'}"
                       f"（{result['file']}:{la['line']}）")
        if g["per_hour"] is not None:
            out.append(f"- 頻度：1時間あたり約{g['per_hour']}件")
        lines = [o["line"] for o in g["lines"]]
        if lines:
            shown = "、".join(str(n) for n in lines[:20])
            if len(lines) > 20:
                shown += f" ほか{len(lines) - 20}件"
            out.append(f"- 出典の行番号：{shown}")
        if g["example"]:
            out.append(f"- 例：{g['example']}")
        out.append("")
    out.append("## 時系列（エラー・警告の発生順）")
    out.append("")
    if not result["timeline"]:
        out.append("（なし）")
    for t in result["timeline"]:
        out.append(f"- {t['time'] or '時刻なし'} [{t['level']}] "
                   f"{result['file']}:{t['line']} ― {t['signature']}")
    if result["timeline_truncated"]:
        out.append(f"- （ほか {result['timeline_total'] - len(result['timeline'])}"
                   "件は省略。全体の件数は上の束の合計を見てください）")
    out.append("")
    out.append("---")
    out.append("この報告書は読み取り専用の手順で作りました。対象ログは"
               "変更していません。失敗の原因の判断は、使う人やAIが担います。")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- CLI

def cmd_read(args):
    path = args.logfile
    if not os.path.isfile(path):
        print(f"ファイルがありません: {path}", file=sys.stderr)
        return 2
    try:
        entries, total_lines, unparsed = parse_log(path)
    except OSError as e:
        print(f"読み取りに失敗しました: {e}", file=sys.stderr)
        return 2
    result = build_result(path, entries, total_lines, unparsed,
                          min_level=args.min_level)
    if args.json:
        text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    else:
        text = render_markdown(result)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        sys.stdout.write(text)
    return 1 if result["summary"]["findings"]["errors"] > 0 else 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="logyomi.py",
                                 description="ログ読み係 ― 1つの対象ログを"
                                             "出典つきで深読みする道具")
    sub = ap.add_subparsers(dest="cmd")
    pr = sub.add_parser("read", help="ログを読んで報告書を出す")
    pr.add_argument("logfile")
    pr.add_argument("--json", action="store_true", help="JSONで出す")
    pr.add_argument("--out", help="報告書の書き出し先")
    pr.add_argument("--min-level", choices=["error", "warn"], default="warn",
                    help="発見とする下限（既定 warn＝警告以上）")
    args = ap.parse_args(argv)
    if args.cmd == "read":
        return cmd_read(args)
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
