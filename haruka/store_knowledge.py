#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""知識一式を多連装（メガクラウドソフトウェアエンジン×4）へ格納し直す。
実行すると storage-record.json へ記録を残す。"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from knowledge_engine import KnowledgeEngines  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))

if __name__ == "__main__":
    ke = KnowledgeEngines()
    record = ke.store_all()
    with open(os.path.join(HERE, "storage-record.json"), "w",
              encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=1)
    print("TOTALS:", json.dumps(record["totals"], ensure_ascii=False))
    print("engines:", json.dumps(record["engines"], ensure_ascii=False))
