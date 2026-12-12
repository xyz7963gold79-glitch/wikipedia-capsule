# -*- coding: utf-8 -*-
"""Replit等のホスティングで起動するための入口ファイル。
このファイルを Run すると、わいわいチャット（基本版）が始まります。
"""
import chat_server

if __name__ == "__main__":
    chat_server.run_server()
