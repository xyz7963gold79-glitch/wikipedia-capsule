#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自動テストの入口。"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "tests"))
import test_basedb  # noqa: E402
import test_capsules_v091  # noqa: E402
import test_center_v090  # noqa: E402
import test_system_v090  # noqa: E402
import test_capsule_grounding  # noqa: E402
import test_capsule_routes  # noqa: E402
import test_improvements  # noqa: E402
import test_improvements_v070  # noqa: E402
import test_improvements_v080  # noqa: E402
import test_jutai_integrator  # noqa: E402
import test_topic_expand  # noqa: E402
import test_v092  # noqa: E402
import test_v093  # noqa: E402
import test_v094  # noqa: E402
import test_v095  # noqa: E402
import test_v096  # noqa: E402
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
    print("--- improvements v0.8.0（候補生成・順位付け・辞退の除外） ---")
    rc |= test_improvements_v080.main()
    print("--- basedb（基盤DB 第1段） ---")
    rc |= test_basedb.main()
    print("--- topic expand（主題の言い換え吸収） ---")
    rc |= test_topic_expand.main()
    print("--- system v0.9.0（複数システムモジュール型） ---")
    rc |= test_system_v090.main()
    print("--- center v0.9.0（中央管理システム） ---")
    rc |= test_center_v090.main()
    print("--- capsules v0.9.1（Z方程式の適用） ---")
    rc |= test_capsules_v091.main()
    print("--- v0.9.2（辞退の文単位化・処遇の記録・根本の確認） ---")
    rc |= test_v092.main()
    print("--- v0.9.3（言い換え拡充・物差しの統一・常駐モード） ---")
    rc |= test_v093.main()
    print("--- v0.9.4（冗長性・ファジー性） ---")
    rc |= test_v094.main()
    print("--- v0.9.5（湖の最上級の類題・名指しの裏付け） ---")
    rc |= test_v095.main()
    print("--- v0.9.6（教科書群を常識の層として使う） ---")
    rc |= test_v096.main()
    sys.exit(rc)
