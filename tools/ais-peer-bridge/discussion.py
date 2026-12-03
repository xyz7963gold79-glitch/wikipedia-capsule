#!/usr/bin/env python3
"""Subcontractor discussion runner (2026-12-04).

The five connected subcontractor AIs (Gemini / Groq / OpenRouter / NVIDIA /
Cloudflare Workers AI) discuss how AIS can reach the December sales target
of 50,000 yen (currently 0 yen, working window until 12-13).

Common ground: the business plan and the circumstances memo
(your_files/事業書-ミカエラ宛-2026-12-04.md and 事情書-ミカエラ宛-2026-12-04.md)
are passed to every participant in the system prompt.

Each speaker must first ask one designated colleague via the existing peer
bridge (ask_colleague -> peer_ask.call_colleague, which performs the real
API call and logs it to peer_calls.log), then state its own opinion
reflecting the colleague's answer and the previous speakers' opinions.
Colleague calls are one level deep only (the colleague gets no tools).

Finally one participant (Gemini, fallback Groq) writes the structured
summary. The record is written to
your_files/下請け討論・記録-2026-12-04.md and a JSON status is printed.
No key is read, printed or stored here.
"""
import json
import os
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "ais-api-bridge"))
import peer_ask  # noqa: E402
import ask as ais_ask  # noqa: E402

DOCS_DIR = os.path.expanduser("~/workspace/your_files")
OUT_PATH = os.path.join(DOCS_DIR, "下請け討論・記録-2026-12-04.md")

with open(os.path.join(DOCS_DIR, "事業書-ミカエラ宛-2026-12-04.md"), encoding="utf-8") as fh:
    DOC_BIZ = fh.read()
with open(os.path.join(DOCS_DIR, "事情書-ミカエラ宛-2026-12-04.md"), encoding="utf-8") as fh:
    DOC_SIT = fh.read()

THEME = "12月の売上目標50,000円（現在0円、実働は12-13まで）に届くための、具体的な進め方"

CONTEXT_FOR_COLLEAGUE = (
    "討論の前提：AISはAIエージェント向け道具などをBOOTH（出品49件、本体は各20,000円が中心、"
    "無料版3件はダウンロード0回）とココナラ（道具と文章の出品のみ）・クラウドワークスで販売・受託しています。"
    "12月の売上目標は50,000円ですが現在は売上0円・契約0件、返事待ちの提案は10件を超えています。"
    "実働の窓は12-13まで（受ける仕事は12-12までに納品できる物だけ）。"
    "テーマは「12月の目標50,000円に届く具体的な進め方」です。その前提で質問します："
)

ORDER = ["gemini", "groq", "nvidia", "openrouter", "cloudflare"]
ASK = {"gemini": "groq", "groq": "nvidia", "nvidia": "openrouter",
       "openrouter": "cloudflare", "cloudflare": "gemini"}


def speaker_system(self_id):
    return (
        "あなたはAISの下請けAIネットワークの一員（" + peer_ask.LABELS[self_id] + "）です。"
        "いま、下請け同士で討論を行っています。以下は全員共通の土台資料です。\n\n"
        "（事業書）\n" + DOC_BIZ + "\n\n（事情書）\n" + DOC_SIT + "\n\n"
        "進め方：まず ask_colleague 道具で指定された同僚に、テーマの一側面について意見を聞いてください。"
        "同僚の答えが返ったら、それとこれまでの発言を踏まえ、重複を避けてあなたの意見を述べてください。"
        "意見は具体的で実行可能な打ち手に絞り、日本語で500字前後にまとめてください。"
        "値段の変更や契約の確定は代表だけの権限です。あなたは候補として挙げるだけにし、決定はしないでください。"
    )


def speaker_user(provider, history):
    return (
        "討論テーマ：" + THEME + "\n\n"
        "これまでの発言：\n" + (history if history else "（あなたが最初の発言者です）") + "\n\n"
        "あなたの番です。まず ask_colleague で " + peer_ask.LABELS[ASK[provider]] +
        " に意見を聞き、その答えを踏まえてあなたの意見を述べてください。"
    )


# ---------------------------------------------------------------- speakers

def run_openai_speaker(provider, user_msg, force_required):
    cfg = peer_ask.PROVIDERS[provider]
    forced = ASK[provider]
    messages = [{"role": "system", "content": speaker_system(provider)},
                {"role": "user", "content": user_msg}]
    peer_calls = []
    asked = False
    for _round in range(4):
        body = {"model": cfg["model"], "messages": messages,
                "temperature": 0.3, "max_tokens": 2500}
        if not asked:
            body["tools"] = [peer_ask.openai_tool([forced])]
            body["tool_choice"] = "required" if force_required else "auto"
        result = ais_ask.http_json(cfg["url"], cfg["connector"], cfg["hosts"], body)
        choices = result.get("choices") or []
        if not choices:
            return None, peer_calls, "no choices in response"
        msg = choices[0].get("message", {})
        tool_calls = msg.get("tool_calls") or []
        if not tool_calls:
            return (msg.get("content") or "").strip(), peer_calls, None
        messages.append({"role": "assistant", "content": msg.get("content") or "",
                         "tool_calls": tool_calls})
        for tc in tool_calls:
            fn = tc.get("function", {})
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            colleague = args.get("colleague", forced)
            if colleague not in peer_ask.PROVIDERS or colleague == provider:
                colleague = forced
            sub_q = CONTEXT_FOR_COLLEAGUE + (args.get("question") or THEME)
            tool_result, entry = peer_ask.call_colleague(provider, colleague, sub_q)
            peer_calls.append(entry)
            asked = True
            messages.append({"role": "tool", "tool_call_id": tc.get("id"),
                             "name": fn.get("name", "ask_colleague"),
                             "content": tool_result})
    return None, peer_calls, "tool loop did not finish"


def run_gemini_speaker(user_msg, force_required):
    forced = ASK["gemini"]
    contents = [{"role": "user", "parts": [{"text": user_msg}]}]
    peer_calls = []
    asked = False
    for _round in range(4):
        body = {
            "system_instruction": {"parts": [{"text": speaker_system("gemini")}]},
            "contents": contents,
            "generationConfig": {"temperature": 0.3, "maxOutputTokens": 2500},
        }
        if not asked:
            body["tools"] = peer_ask.gemini_tool([forced])
            body["tool_config"] = {"function_calling_config":
                                   {"mode": "ANY" if force_required else "AUTO"}}
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            peer_ask.GEMINI_BASE + "/v1beta/models/" + peer_ask.GEMINI_MODEL + ":generateContent",
            data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        peer_ask.add_surrogate_to_request(req, "custom.gemini",
                                          allowed_hosts=peer_ask.GEMINI_HOSTS)
        with urllib.request.build_opener(ais_ask.NoRedirect()).open(req, timeout=180) as resp:
            result = peer_ask.read_json_response(resp)
        candidates = result.get("candidates", [])
        if not candidates:
            return None, peer_calls, "no candidates in response"
        content = candidates[0].get("content", {})
        parts = content.get("parts", [])
        calls = [p["functionCall"] for p in parts if "functionCall" in p]
        if not calls:
            return "".join(p.get("text", "") for p in parts).strip(), peer_calls, None
        contents.append({"role": "model", "parts": parts})
        response_parts = []
        for call in calls:
            args = call.get("args", {}) or {}
            colleague = args.get("colleague", forced)
            if colleague not in peer_ask.PROVIDERS or colleague == "gemini":
                colleague = forced
            sub_q = CONTEXT_FOR_COLLEAGUE + (args.get("question") or THEME)
            tool_result_str, entry = peer_ask.call_colleague("gemini", colleague, sub_q)
            peer_calls.append(entry)
            asked = True
            response_parts.append({"functionResponse": {
                "name": call.get("name", "ask_colleague"),
                "response": json.loads(tool_result_str)}})
        contents.append({"role": "user", "parts": response_parts})
    return None, peer_calls, "tool loop did not finish"


def run_speaker(provider, user_msg, force_required):
    if provider == "gemini":
        return run_gemini_speaker(user_msg, force_required)
    return run_openai_speaker(provider, user_msg, force_required)


# ---------------------------------------------------------------- plain call (for the summary)

def plain_call(provider, system, user, max_tokens=3500):
    if provider == "gemini":
        body = {"system_instruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": user}]}],
                "generationConfig": {"temperature": 0.2, "maxOutputTokens": max_tokens}}
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            peer_ask.GEMINI_BASE + "/v1beta/models/" + peer_ask.GEMINI_MODEL + ":generateContent",
            data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        peer_ask.add_surrogate_to_request(req, "custom.gemini",
                                          allowed_hosts=peer_ask.GEMINI_HOSTS)
        with urllib.request.build_opener(ais_ask.NoRedirect()).open(req, timeout=180) as resp:
            result = peer_ask.read_json_response(resp)
        candidates = result.get("candidates", [])
        if not candidates:
            raise RuntimeError("no candidates in summary response")
        parts = candidates[0].get("content", {}).get("parts", [])
        return "".join(p.get("text", "") for p in parts).strip()
    cfg = peer_ask.PROVIDERS[provider]
    body = {"model": cfg["model"],
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
            "temperature": 0.2, "max_tokens": max_tokens}
    result = ais_ask.http_json(cfg["url"], cfg["connector"], cfg["hosts"], body)
    choices = result.get("choices") or []
    if not choices:
        raise RuntimeError("no choices in summary response")
    return (choices[0].get("message", {}).get("content") or "").strip()


SUMMARY_SYSTEM = (
    "あなたはAISの下請けAIネットワークの討論の書記です。渡された各社の発言を読み、"
    "次の見出し構成のMarkdownでまとめを書いてください：\n"
    "「## 各社の発言の要約」（各社1〜2行ずつ）\n"
    "「## 一致した点」\n"
    "「## 分かれた点」\n"
    "「## 具体的な打ち手の候補（優先順）」（番号つき。各打ち手に、12-13までの窓の中でいつ・何をするかを添える）\n"
    "「## 代表の判断が要る点」\n"
    "値段の変更や契約の確定などは決定として書かず、候補または「代表の判断が要る点」に回してください。"
    "発言にない事を創作しないでください。日本語で書いてください。"
)


# ---------------------------------------------------------------- main

def main():
    opinions = {}
    evidence = []
    history = ""
    for provider in ORDER:
        user_msg = speaker_user(provider, history)
        text, calls = None, []
        err = None
        for force_required in (False, True):
            try:
                text, calls, err = run_speaker(provider, user_msg, force_required)
            except Exception as exc:  # provider/network error
                text, calls, err = None, [], str(exc)[:300]
            if text and any(c.get("status") == "ok" for c in calls):
                break
            if text and calls:
                break
        for c in calls:
            evidence.append({"speaker": provider,
                             "colleague": c.get("colleague"),
                             "status": c.get("status")})
        if text:
            opinions[provider] = text
            shown = text
        else:
            opinions[provider] = None
            shown = "（発言を取得できませんでした：" + str(err) + "）"
        history += "\n■ " + peer_ask.LABELS[provider] + " の意見：\n" + shown + "\n"
        print("speaker done:", provider, "ok" if text else "FAILED",
              "peer_calls:", [(c.get("colleague"), c.get("status")) for c in calls],
              flush=True)

    joined = ""
    for provider in ORDER:
        if opinions.get(provider):
            joined += "\n■ " + peer_ask.LABELS[provider] + " の意見：\n" + opinions[provider] + "\n"
    summary = None
    summary_by = None
    for provider in ("gemini", "groq", "nvidia"):
        try:
            summary = plain_call(provider, SUMMARY_SYSTEM,
                                 "討論テーマ：" + THEME + "\n\n各社の発言：\n" + joined)
            if summary:
                summary_by = provider
                break
        except Exception as exc:
            print("summary failed on", provider, str(exc)[:200], flush=True)
    if not summary:
        summary = "（まとめの自動作成に失敗しました。各社の発言をそのまま記録します。）"

    ev_lines = []
    for e in evidence:
        ev_lines.append("- " + peer_ask.LABELS[e["speaker"]] + " → " +
                        peer_ask.LABELS.get(e["colleague"], str(e["colleague"])) +
                        "：" + ("成功" if e["status"] == "ok" else "失敗"))
    if not ev_lines:
        ev_lines.append("- （相互呼び出しの記録なし）")

    record = []
    record.append("# 下請け討論・記録（2026-12-04）")
    record.append("")
    record.append("- テーマ：" + THEME)
    record.append("- 参加者：Gemini／Groq／OpenRouter／NVIDIA／Cloudflare Workers AI"
                  "（Mistralは課金未登録のため不参加）")
    record.append("- 土台資料：事業書・事情書（2026-12-04）を全員に渡して実施")
    record.append("- 進め方：各社が順に発言。発言前に ask_colleague で他の社1社に意見を聞き、"
                  "その答えと前の発言を踏まえて自分の意見を述べた。"
                  "相互呼び出しの実記録は ais-peer-bridge/peer_calls.log に残っている。")
    record.append("- 相互連携の実績：")
    record.extend(ev_lines)
    record.append("")
    record.append("## 各社の発言")
    for i, provider in enumerate(ORDER, 1):
        record.append("")
        record.append("### " + str(i) + ". " + peer_ask.LABELS[provider] +
                      "（発言前に " + peer_ask.LABELS[ASK[provider]] + " へ相談）")
        record.append("")
        record.append(opinions.get(provider) or
                      "（発言を取得できませんでした）")
    record.append("")
    record.append("## まとめ" + ("（書記：" + peer_ask.LABELS[summary_by] + "）" if summary_by else ""))
    record.append("")
    record.append(summary)
    record.append("")
    record.append("（注記：この記録は当方の内側の討論記録です。値段の変更や契約の確定などの決定は"
                  "含まれていません。打ち手は全て候補であり、実施の判断は代表が行います。）")
    record.append("")

    with open(OUT_PATH, "w", encoding="utf-8") as fh:
        fh.write("\n".join(record))

    status = {
        "out": OUT_PATH,
        "speakers_ok": [p for p in ORDER if opinions.get(p)],
        "speakers_failed": [p for p in ORDER if not opinions.get(p)],
        "peer_evidence": evidence,
        "summary_by": summary_by,
    }
    print(json.dumps(status, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
