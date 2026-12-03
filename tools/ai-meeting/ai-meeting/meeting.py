#!/usr/bin/env python3
"""AI連携会議システム: subcontractor AIs hold a text meeting chaired by this program.

The chair (this program) passes the floor in order. Each participant reads the
agenda, an optional base document, and the transcript so far, then states an
opinion. During a turn a participant may use the `ask_colleague` tool from the
AIS peer bridge to consult one colleague privately (one level only, provided
by peer_ask.call_colleague, so no loop can form).

After the rounds, the chair asks one provider to draft the minutes in a fixed
format: decisions / points of disagreement / next actions (owner + content) /
points that need the representative's judgement. The chair never lets the
meeting itself decide prices, contracts or other representative-only matters;
such items must be listed under the representative section.

Usage:
  meeting.py run --agenda "議題" --participants gemini,groq,nvidia \
      [--doc <file>] [--rounds 2] [--summarizer gemini]
  meeting.py list

Participants: gemini | groq | openrouter | nvidia | cloudflare
(Mistral is unavailable: no billing is registered for its API.)
Credentials come from the registered connectors via the peer bridge;
no key is read, printed or stored here.
Minutes are saved under meetings/ and indexed in meetings/index.json.
"""
import argparse
import json
import os
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
MEETINGS_DIR = os.path.join(HERE, "meetings")
LEDGER_PATH = os.path.join(MEETINGS_DIR, "index.json")

sys.path.insert(0, os.path.join(HERE, "..", "ais-peer-bridge"))
import peer_ask  # noqa: E402
try:
    from dynamic_credentials import add_surrogate_to_request, read_json_response  # noqa: E402
except ImportError:  # 販売パッケージ版：橋渡し側の資格情報の仕組みを使う
    add_surrogate_to_request = peer_ask.add_surrogate_to_request  # noqa: E402
    read_json_response = peer_ask.read_json_response  # noqa: E402

PROVIDERS = peer_ask.PROVIDERS
LABELS = peer_ask.LABELS
ais_ask = peer_ask.ais_ask

MAX_TOOL_ROUNDS = 3


# ---------------------------------------------------------------- plain calls

def plain_openai(provider, system, user, max_tokens=1600):
    cfg = PROVIDERS[provider]
    body = {
        "model": cfg["model"],
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": user}],
        "temperature": 0.3, "max_tokens": max_tokens,
    }
    result = ais_ask.http_json(cfg["url"], cfg["connector"], cfg["hosts"], body)
    choices = result.get("choices") or []
    if not choices:
        raise RuntimeError("no choices: " + json.dumps(result, ensure_ascii=False)[:300])
    msg = choices[0].get("message", {})
    return (msg.get("content") or msg.get("reasoning_content") or "").strip()


def plain_gemini(system, user, max_tokens=1600):
    body = {
        "system_instruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0.3},
    }
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        f"{peer_ask.GEMINI_BASE}/v1beta/models/{peer_ask.GEMINI_MODEL}:generateContent",
        data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    add_surrogate_to_request(req, "custom.gemini", allowed_hosts=peer_ask.GEMINI_HOSTS)
    with urllib.request.build_opener(ais_ask.NoRedirect()).open(req, timeout=120) as resp:
        result = read_json_response(resp)
    candidates = result.get("candidates", [])
    if not candidates:
        raise RuntimeError("no candidates: " + json.dumps(result, ensure_ascii=False)[:300])
    parts = candidates[0].get("content", {}).get("parts", [])
    return "".join(p.get("text", "") for p in parts).strip()


def plain_call(provider, system, user, max_tokens=1600):
    if PROVIDERS[provider]["kind"] == "gemini":
        return plain_gemini(system, user, max_tokens)
    return plain_openai(provider, system, user, max_tokens)


# ---------------------------------------------------------------- participant turns

def participant_system(self_id, others):
    names = "、".join(LABELS[o] for o in others)
    return (
        "あなたはAISの下請けAIネットワークの一員（" + LABELS[self_id] + "）で、"
        "AI同士の会議に参加しています。司会はプログラムが務めます。"
        "他の参加者は " + names + " です。"
        "自分の番では、これまでの発言をよく読んだ上で、自分の意見を日本語で簡潔に述べてください"
        "（目安は200〜400字）。必要なら ask_colleague 道具で同僚1人に個別に聞いてから述べても構いません。"
        "値段の変更や契約の確定など、代表だけが決められる事柄は、会議では決めず、"
        "「代表の判断が要る点」として挙げるに留めてください。"
    )


def turn_user(agenda, doc_text, transcript, round_no, rounds):
    parts = ["【議題】\n" + agenda]
    if doc_text:
        parts.append("【土台文書】\n" + doc_text)
    if transcript:
        lines = []
        for t in transcript:
            lines.append("― " + LABELS[t["speaker"]] + "（第" + str(t["round"]) + "ラウンド）\n" + t["text"])
        parts.append("【これまでの発言】\n" + "\n\n".join(lines))
    else:
        parts.append("【これまでの発言】\n（あなたが最初の発言者です）")
    if round_no == 1:
        parts.append("第1ラウンドです。議題について、あなたの意見を述べてください。")
    else:
        parts.append("第" + str(round_no) + "ラウンド（全" + str(rounds) + "ラウンド）です。"
                     "他の参加者の意見を踏まえて、賛成・反対・補足・修正案を述べてください。"
                     "新しい論点が無ければ、賛成する点と残る懸念だけを短く述べてください。")
    return "\n\n".join(parts)


def run_turn_openai(provider, system, user, others):
    cfg = PROVIDERS[provider]
    messages = [{"role": "system", "content": system},
                {"role": "user", "content": user}]
    for _ in range(MAX_TOOL_ROUNDS):
        body = {"model": cfg["model"], "messages": messages,
                "tools": [peer_ask.openai_tool(others)], "tool_choice": "auto",
                "temperature": 0.3, "max_tokens": 2000}
        result = ais_ask.http_json(cfg["url"], cfg["connector"], cfg["hosts"], body)
        choices = result.get("choices") or []
        if not choices:
            raise RuntimeError("no choices: " + json.dumps(result, ensure_ascii=False)[:300])
        msg = choices[0].get("message", {})
        tool_calls = msg.get("tool_calls") or []
        if not tool_calls:
            text = (msg.get("content") or msg.get("reasoning_content") or "").strip()
            if text:
                return text
            messages.append({"role": "user",
                             "content": "発言が空でした。意見を文章で述べてください。"})
            continue
        messages.append({"role": "assistant", "content": msg.get("content") or "",
                         "tool_calls": tool_calls})
        for tc in tool_calls:
            fn = tc.get("function", {})
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            colleague = args.get("colleague", "")
            sub_q = args.get("question", "")
            if colleague not in PROVIDERS or colleague == provider or not sub_q:
                tool_result = json.dumps({"error": "その相手・内容では聞けません"},
                                         ensure_ascii=False)
            else:
                tool_result, _entry = peer_ask.call_colleague(provider, colleague, sub_q)
            messages.append({"role": "tool", "tool_call_id": tc.get("id"),
                             "name": fn.get("name", "ask_colleague"),
                             "content": tool_result})
    # Tools kept being used: ask once more without tools for the statement.
    for _ in range(2):
        text = plain_openai(provider, system,
                            user + "\n\n（道具は使わず、発言だけを文章で述べてください）")
        if text:
            return text
    raise RuntimeError("empty statement from " + provider)


def run_turn_gemini(system, user, others):
    contents = [{"role": "user", "parts": [{"text": user}]}]
    for _ in range(MAX_TOOL_ROUNDS):
        body = {
            "system_instruction": {"parts": [{"text": system}]},
            "contents": contents,
            "tools": peer_ask.gemini_tool(others),
            "tool_config": {"function_calling_config": {"mode": "AUTO"}},
            "generationConfig": {"maxOutputTokens": 2000, "temperature": 0.3},
        }
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            f"{peer_ask.GEMINI_BASE}/v1beta/models/{peer_ask.GEMINI_MODEL}:generateContent",
            data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        add_surrogate_to_request(req, "custom.gemini", allowed_hosts=peer_ask.GEMINI_HOSTS)
        with urllib.request.build_opener(ais_ask.NoRedirect()).open(req, timeout=120) as resp:
            result = read_json_response(resp)
        candidates = result.get("candidates", [])
        if not candidates:
            raise RuntimeError("no candidates: " + json.dumps(result, ensure_ascii=False)[:300])
        content = candidates[0].get("content", {})
        parts = content.get("parts", [])
        calls = [p["functionCall"] for p in parts if "functionCall" in p]
        if not calls:
            text = "".join(p.get("text", "") for p in parts).strip()
            if text:
                return text
            contents.append({"role": "user",
                             "parts": [{"text": "発言が空でした。意見を文章で述べてください。"}]})
            continue
        contents.append({"role": "model", "parts": parts})
        response_parts = []
        for call in calls:
            args = call.get("args", {}) or {}
            colleague = args.get("colleague", "")
            sub_q = args.get("question", "")
            if colleague not in PROVIDERS or colleague == "gemini" or not sub_q:
                tool_result = {"error": "その相手・内容では聞けません"}
            else:
                tool_str, _entry = peer_ask.call_colleague("gemini", colleague, sub_q)
                tool_result = json.loads(tool_str)
            response_parts.append({"functionResponse": {
                "name": call.get("name", "ask_colleague"), "response": tool_result}})
        contents.append({"role": "user", "parts": response_parts})
    for _ in range(2):
        text = plain_gemini(system, user + "\n\n（道具は使わず、発言だけを文章で述べてください）")
        if text:
            return text
    raise RuntimeError("empty statement from gemini")


def run_turn(provider, agenda, doc_text, transcript, round_no, rounds, participants):
    others = [p for p in participants if p != provider]
    system = participant_system(provider, others)
    user = turn_user(agenda, doc_text, transcript, round_no, rounds)
    if PROVIDERS[provider]["kind"] == "gemini":
        return run_turn_gemini(system, user, others)
    return run_turn_openai(provider, system, user, others)


# ---------------------------------------------------------------- chair summary

CHAIR_SYSTEM = (
    "あなたはAI連携会議の司会役です。会議の発言録を読み、議事録を作成してください。"
    "出力はMarkdownで、次の見出しを必ずこの順で使ってください："
    "「## 決定事項」「## 意見が分かれた点」「## 次の行動」「## 代表の判断が要る点」。"
    "決定事項は、複数の参加者が賛成し反対の無い事を書くこと（会議内の合意であり、対外的な確定は軍師・代表の確認後である旨を、決定事項の末尾に1行添えること）。1人だけの提案は決定事項に入れないこと。"
    "次の行動は、各行を「担当：内容」の形で書くこと。"
    "値段の変更・契約の確定・お金が動く操作など、代表だけが決められる事柄は、"
    "決定事項には絶対に入れず、「代表の判断が要る点」に挙げること。"
    "合意が無い項目は決定事項に入れないこと。簡潔に書くこと。"
)


def chair_summary(summarizer, agenda, transcript):
    lines = []
    for t in transcript:
        lines.append("― " + LABELS[t["speaker"]] + "（第" + str(t["round"]) + "ラウンド）\n" + t["text"])
    user = ("【議題】\n" + agenda + "\n\n【発言録】\n" + "\n\n".join(lines)
            + "\n\n上記の発言録から議事録を作成してください。")
    return plain_call(summarizer, CHAIR_SYSTEM, user, max_tokens=2000)


# ---------------------------------------------------------------- ledger & files

def load_ledger():
    if os.path.exists(LEDGER_PATH):
        with open(LEDGER_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    return []


def save_ledger(entries):
    with open(LEDGER_PATH, "w", encoding="utf-8") as fh:
        json.dump(entries, fh, ensure_ascii=False, indent=2)


def run_meeting(agenda, participants, doc_text, rounds, summarizer):
    os.makedirs(MEETINGS_DIR, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d-%H%M")
    meeting_id = "M" + time.strftime("%Y%m%d-%H%M%S")
    transcript = []
    for round_no in range(1, rounds + 1):
        for provider in participants:
            try:
                text = run_turn(provider, agenda, doc_text, transcript,
                                round_no, rounds, participants)
            except Exception as exc:
                text = "（発言を取得できませんでした：" + str(exc)[:200] + "）"
            transcript.append({"round": round_no, "speaker": provider, "text": text})
            print("  [第" + str(round_no) + "ラウンド] " + LABELS[provider] + " 発言済み",
                  flush=True)
    summary = chair_summary(summarizer, agenda, transcript)
    names = "、".join(LABELS[p] for p in participants)
    doc_lines = [
        "# 会議議事録 " + meeting_id,
        "",
        "- 日時：" + time.strftime("%Y-%m-%d %H:%M"),
        "- 議題：" + agenda,
        "- 参加者：" + names,
        "- 司会：プログラム（AI連携会議システム）",
        "- 議事録作成：" + LABELS[summarizer],
        "",
        "## 発言録",
        "",
    ]
    for t in transcript:
        doc_lines.append("### " + LABELS[t["speaker"]] + "（第" + str(t["round"]) + "ラウンド）")
        doc_lines.append("")
        doc_lines.append(t["text"])
        doc_lines.append("")
    doc_lines.append("## 議事録（司会まとめ）")
    doc_lines.append("")
    doc_lines.append(summary)
    doc_lines.append("")
    filename = stamp + "-" + meeting_id + ".md"
    path = os.path.join(MEETINGS_DIR, filename)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(doc_lines))
    entries = load_ledger()
    entries.append({
        "id": meeting_id,
        "date": time.strftime("%Y-%m-%d %H:%M"),
        "agenda": agenda,
        "participants": participants,
        "rounds": rounds,
        "file": filename,
    })
    save_ledger(entries)
    return {"id": meeting_id, "file": path, "transcript": transcript, "summary": summary}


def main(argv):
    parser = argparse.ArgumentParser(description="AI連携会議システム")
    sub = parser.add_subparsers(dest="cmd")
    p_run = sub.add_parser("run")
    p_run.add_argument("--agenda", required=True)
    p_run.add_argument("--participants", required=True,
                       help="comma separated: gemini,groq,openrouter,nvidia,cloudflare")
    p_run.add_argument("--doc", default=None, help="土台文書のファイルパス（任意）")
    p_run.add_argument("--rounds", type=int, default=2)
    p_run.add_argument("--summarizer", default="gemini")
    sub.add_parser("list")
    args = parser.parse_args(argv[1:])

    if args.cmd == "list":
        entries = load_ledger()
        if not entries:
            print("会議の履歴はまだありません。")
            return 0
        for e in entries:
            names = "、".join(LABELS.get(p, p) for p in e["participants"])
            print(e["date"] + " | " + e["id"] + " | " + e["agenda"]
                  + " | 参加：" + names + " | meetings/" + e["file"])
        return 0

    if args.cmd == "run":
        participants = [p.strip() for p in args.participants.split(",") if p.strip()]
        for p in participants + [args.summarizer]:
            if p not in PROVIDERS:
                print(json.dumps({"error": "unknown provider: " + p}, ensure_ascii=False))
                return 2
        doc_text = None
        if args.doc:
            with open(args.doc, encoding="utf-8") as fh:
                doc_text = fh.read()
        result = run_meeting(args.agenda, participants, doc_text,
                             args.rounds, args.summarizer)
        print(json.dumps({"id": result["id"], "minutes": result["file"],
                          "speakers": [t["speaker"] for t in result["transcript"]]},
                         ensure_ascii=False))
        return 0

    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
