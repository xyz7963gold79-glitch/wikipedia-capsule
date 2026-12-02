#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""見本台帳の種：ルートセールス巡回表（2026-12-03時点）の実績を取り込んで ad_agent.json を作る。"""
import json, os
HERE = os.path.dirname(os.path.abspath(__file__))
data = {"media": [], "plans": [], "copies": [], "records": [], "seq": {"M": 0, "P": 0, "C": 0, "R": 0}}
def mid():
    data["seq"]["M"] += 1; return f"M-{data['seq']['M']:04d}"
def pid():
    data["seq"]["P"] += 1; return f"P-{data['seq']['P']:04d}"
def rid():
    data["seq"]["R"] += 1; return f"R-{data['seq']['R']:04d}"

for name, kind, note in [
    ("Facebook", "SNS", "商品告知は3〜4日に1件。他の告知と同日にしない"),
    ("Quora", "Q&A・スペース", "週次投稿（火曜14:22枠）の中で、スペースの話題に合う物だけ"),
    ("note", "記事", "月に1〜2本。売り込みの記事にはしない"),
    ("ブルーウィング8", "自社SNS", "節目ごとに1件。公式枠で「宣伝」と分かる形にする。連投はしない"),
    ("YouTube", "動画", "宣伝は概要欄の冒頭に明記。有料プロモーション申告をオン"),
    ("TikTok", "動画", "AI生成の表示をオン"),
    ("Pinterest", "SNS", "入口アプリ等の紹介"),
    ("X", "SNS", "投稿は代表本人が自分で押す形。文面は係が用意する"),
]:
    data["media"].append({"id": mid(), "name": name, "kind": kind, "min_interval": 3, "note": note})

for d, topic in [("2026-12-05", "事務員ボット"), ("2026-12-09", "動作確認係"),
                 ("2026-12-12", "応対手帳"), ("2026-12-16", "ソフトウェアパソコン"),
                 ("2026-12-19", "要約係"), ("2026-12-22", "予算係"), ("2026-12-26", "復旧係"),
                 ("2026-12-29", "約束係"), ("2027-01-02", "裏取り係"), ("2027-01-05", "決定係"),
                 ("2027-01-09", "期限係"), ("2027-01-12", "ミート映像係"), ("2027-01-16", "アバター係"),
                 ("2027-01-19", "見回り係"), ("2027-01-23", "見張り係"),
                 ("2027-01-27", "新商品3件（こまち・演出ボット・フレンボット）まとめ紹介")]:
    data["plans"].append({"id": pid(), "date": d, "media": "Facebook", "topic": topic,
                          "copy_id": "", "status": "予定", "note": "巡回表より取り込み"})
data["plans"].append({"id": pid(), "date": "2026-12-08", "media": "Quora", "topic": "AIS紹介文＋宣伝ショート＋入口アプリ（週次投稿）",
                      "copy_id": "", "status": "予定", "note": "巡回表より取り込み"})

for d, media, topic, url in [
    ("2026-12-02", "note", "AISシステムの紹介（第1弾）", ""),
    ("2026-12-02", "ブルーウィング8", "id:6014 AISシステムと道具一式", ""),
    ("2026-12-02", "ブルーウィング8", "id:6015 AIS道具店のご紹介（15秒）", ""),
    ("2026-12-03", "ブルーウィング8", "id:6019 新商品3件（こまち・演出ボット・フレンボット）", ""),
    ("2026-12-03", "Facebook", "AISアンケート第1回", ""),
]:
    data["records"].append({"id": rid(), "date": d, "media": media, "topic": topic, "url": url,
                            "reactions": 0, "inquiries": 0, "sales": 0, "result": "巡回表・実施報告より取り込み"})

with open(os.path.join(HERE, "ad_agent.json"), "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)
print(f"見本台帳を作成：媒体 {len(data['media'])}件／予定 {len(data['plans'])}件／実施 {len(data['records'])}件")
