# -*- coding: utf-8 -*-
"""Replit等のホスティングで起動するための入口ファイル（拡張版）。
このファイルを Run すると、わいわいチャット（拡張版）が始まります。
ポートは環境変数 CHAT_PORT（無ければ8080）です。
"""
import os

import api_server

if __name__ == "__main__":
    api_server.run(int(os.environ.get("CHAT_PORT", "8080")))
