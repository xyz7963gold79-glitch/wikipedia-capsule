#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自動テストの入口。"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "tests"))
import test_capsule_grounding  # noqa: E402
import test_capsule_routes  # noqa: E402
import test_improvements  # noqa: E402
import test_improvements_v070  # noqa: E402
import test_jutai_integrator  # noqa: E402
import test_virtual_large  # noqa: E402

if __name__ == "__main__":
    rc = test_virtual_large.main()
    print("--- capsule routes（経路の再解釈） ---")
    rc |= test_capsule_routes.main()
    print("--- jutai integrator（思考推論エンジン接続） ---")
    rc |= test_jutai_integrator.main()
    print("--- capsule grounding（カプセル材料の標準化） ---")
    rc |= test_capsule_grounding.main()
    print("--- improvements（v0.6.0 改良） ---")
    rc |= test_improvements.main()
    print("--- improvements v0.7.0（主題・点検の仕分け・全体の上限） ---")
    rc |= test_improvements_v070.main()
    sys.exit(rc)
