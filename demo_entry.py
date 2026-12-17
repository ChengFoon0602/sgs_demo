# -*- coding: utf-8 -*-
"""单 exe 运行入口：启动本地 HTTP 服务并自动打开浏览器。

开发态也可直接 `python demo_entry.py` 使用。
"""
import os
import sys
import threading
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from backend.app import PORT, main  # noqa: E402


def _open_browser():
    url = f"http://127.0.0.1:{PORT}"
    # 稍等服务起来再开
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()


if __name__ == "__main__":
    print("三国杀 1v1 数值实验室 正在启动…", flush=True)
    _open_browser()
    print(f"浏览器未自动打开时，请手动访问 http://127.0.0.1:{PORT}", flush=True)
    main()
