#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
12コア試行の煙テスト: 新経路6本を1質問ずつ実際に呼ぶ。

  python3 bench/trial12_smoke.py
"""
import importlib.util
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tb = _load("trial12_backend", os.path.join(HERE, "trial12_backend.py"))
from virtual_large import routes as vlm_routes  # noqa: E402

tb.register_trial_routes()
MSG = [{"role": "user", "content": "日本の首都はどこですか？"}]
NEW = ["nvidia", "groq-alt", "groq-qwen", "capsule", "akari"]

for key in NEW:
    t0 = time.time()
    try:
        text, model, sources = tb.trial_backend(key, MSG)
        print("%-15s OK  %5.1f秒 model=%s sources=%d text=%s"
              % (key, time.time() - t0, model, len(sources),
                 (text or "")[:60].replace("\n", " ")))
    except vlm_routes.RateLimited as e:
        print("%-15s RATE %5.1f秒 %s" % (key, time.time() - t0, e))
    except Exception as e:
        print("%-15s ERR  %5.1f秒 %s" % (key, time.time() - t0, e))
    sys.stdout.flush()
print("smoke done")
