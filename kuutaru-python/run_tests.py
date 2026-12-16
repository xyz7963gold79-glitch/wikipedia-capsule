# -*- coding: utf-8 -*-
"""テスト一式の実行: python3 run_tests.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "tests"))
import test_kuutaru  # noqa: E402

if __name__ == "__main__":
    sys.exit(test_kuutaru.main())
