#!/usr/bin/env python3
"""下請けエージェント（第1版）

仕事を受けると、自分で段取りを組み、無料のAI達（振り分け係経由）へ
順に仕事を回し、点検して、成果物をまとめる、小さなエージェント。
頭脳は無料API（Gemini/Groq/OpenRouter/NVIDIA）、手順がこのプログラム。

使い方: python3 agent.py "仕事の内容"
流れ: 計画 -> 実行（段取りごとに1回ずつ下請け） -> 点検 -> まとめ
"""
import json, os, sys, time

sys.path.insert(0, os.path.expanduser("~/workspace/ai-file-link"))
import dispatch  # noqa: E402
import run_job  # noqa: E402

BASE = os.path.dirname(os.path.abspath(__file__))


def ask(prompt, kind="draft"):
    text, used_to, model, attempts = dispatch.execute(
        prompt, kind, None, run_job.call_ai, run_job.HELPERS)
    return text.strip(), f"{used_to}/{model}"


def run(task, knowledge=""):
    log = {"task": task, "stages": []}
    kblock = ("\n知識（これが正しい内容です。これと違う事を書かないでください）：\n" + knowledge) if knowledge else ""
    plan, who = ask(
        "次の仕事の段取りを、3〜5つの手順に分けて、番号つきで短く書いてください。"
        "手順だけを書いてください。\n仕事：" + task + kblock)
    log["stages"].append({"stage": "計画", "by": who, "out": plan})
    steps = [ln.strip() for ln in plan.splitlines()
             if ln.strip() and (ln.strip()[0].isdigit() or ln.strip().startswith("-"))]
    if not steps:
        steps = [plan]
    context = ""
    for i, step in enumerate(steps[:5], 1):
        out, who = ask(
            f"仕事：{task}{kblock}\n段取り全体：\n{plan}\n\n今やる手順（{i}）：{step}\n"
            f"これまでの成果：\n{context if context else '（なし）'}\n\n"
            "この手順を実行し、成果だけを書いてください。")
        context += f"\n【手順{i}の成果】\n{out}"
        log["stages"].append({"stage": f"実行{i}", "by": who, "out": out})
    check, who = ask(
        f"仕事：{task}{kblock}\n成果：\n{context}\n\n"
        "この成果を点検してください。知識と違う所がないか、足りない所、間違い、仕事とずれている所があれば、"
        "具体的に書いてください。問題がなければ「問題なし」と書いてください。")
    log["stages"].append({"stage": "点検", "by": who, "out": check})
    final, who = ask(
        f"仕事：{task}{kblock}\n成果：\n{context}\n点検の結果：\n{check}\n\n"
        "点検を踏まえて直し、最終の成果物だけを書いてください。")
    log["stages"].append({"stage": "まとめ", "by": who, "out": final})
    log["final"] = final
    return log


def main(argv):
    rest = argv[1:]
    knowledge = ""
    if "--knowledge" in rest:
        i = rest.index("--knowledge")
        knowledge = open(rest[i + 1], encoding="utf-8").read()
        rest = rest[:i] + rest[i + 2:]
    args = [a for a in rest if not a.startswith("--")]
    if len(args) != 1:
        print(__doc__)
        return 2
    log = run(args[0], knowledge)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    jpath = os.path.join(BASE, "results", f"agent-{stamp}.json")
    json.dump(log, open(jpath, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    mpath = os.path.join(BASE, "results", f"agent-{stamp}.md")
    with open(mpath, "w", encoding="utf-8") as f:
        f.write(f"# エージェントの仕事記録\n\n仕事：{log['task']}\n\n")
        for s in log["stages"]:
            f.write(f"## {s['stage']}（担当：{s['by']}）\n\n{s['out']}\n\n")
        f.write(f"## 最終成果物\n\n{log['final']}\n")
    print("[完了] 最終成果物:")
    print(log["final"])
    print(f"\n記録: {mpath}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
