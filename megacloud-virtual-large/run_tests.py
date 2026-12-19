#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自動テストの入口。"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "tests"))
import test_virtual_large  # noqa: E402

if __name__ == "__main__":
    sys.exit(test_virtual_large.main())
