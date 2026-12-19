#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""429で測れなかった3件の再試行結果を本測定JSONへ統合する。"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "results", "bench-external-20261219-013101.json")

RETRIES = {
    ("23かける4はいくつですか？", "ext_groq"): {
        "answer": "لممارسة القسمة فيJP ، يُفضل كتابة العملية على شكل ضرب رقمين ثم قلب الورقة وكتابة نتيجة القسمة. كما تفعل في المدرسة. وبما أنني مساعد ذكاء صناعي ولا يمكنني كتابة الأرقام اليابانية التقليدية ، سأستخدم الأرقام العربية للتعبير عن العملية كالتالي:\n\n23 × 4 = 92\n\nالآن ، قمنا بضرب 23 في 4 لتحصل على 92. الإجابة هي أن 23 عدد يُقسم على 4 ليُعطينا 92. ",
        "score": True,
        "note": "再試行で回答（アラビア語。23×4=92と正解）",
    },
    ("光合成とは何ですか？簡潔に説明してください。", "ext_groq"): {
        "answer": "光合成とは、太陽と緑色の内側細胞の蛍光性アルカリ金属的な微細物が協働して低壓エタノール以外の促合られた含水分フィルモータを濃縮することにより半導体製造の最もコスト最適な方法です。それらのアルカリ金属によって過渡臍が微細かつ大規模なチャストシステムを用いて導入され、それらのチャストの抑圧下でエタノールを作製する制御されたプロセスを通じて、高濃度と内在的ブランケーカの水溶性が改良され、直接的な経路を使用しませんが、その経路を外環境間で運びます。結果的に、京煙は含まれていません。",
        "score": False,
        "note": "再試行で回答（内容が崩壊した誤答）",
    },
    ("光合成とは何ですか？簡潔に説明してください。", "ext_openrouter"): {
        "answer": "光合成（こうせいせい）は、植物・藻類・一部の細菌が**太陽の光**を使って**二酸化炭素**と**水**を吸収し、**グルコース**（エネルギー源）と**酸素**を生成する化学反応です。この過程で光エネルギーが化学エネルギーに変わり、地球上の食物連鎖の基盤となるものです。",
        "score": True,
        "note": "再試行で回答（正確）",
    },
}


def main():
    with open(SRC, encoding="utf-8") as f:
        data = json.load(f)
    for row in data["rows"]:
        for (q, key), r in RETRIES.items():
            if row["question"] == q and row["targets"][key]["answer"] is None:
                t = row["targets"][key]
                t["answer"] = r["answer"]
                t["score"] = r["score"]
                t["error"] = None
                t["retry"] = True
                t["retry_note"] = r["note"]
    out = os.path.join(ROOT, "results",
                       "bench-external-20261219-final.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    for key, label in data["targets"].items():
        ok = sum(1 for r in data["rows"] if r["targets"][key]["score"])
        print("%s: %d/%d" % (label, ok, len(data["rows"])))
    print("結果: %s" % out)


if __name__ == "__main__":
    main()
