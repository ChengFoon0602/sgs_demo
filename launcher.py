# -*- coding: utf-8 -*-
"""启动引导：纯 ASCII 的 run_demo.bat 调用本脚本，由 Python 解析中文路径并拉起 venv 里的服务。

Python 3 源码默认 UTF-8，可安全写入中文路径；cmd.exe 的 bat 文件不行。
"""
import os
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent          # sgs_demo
RESUME = BASE.parents[3]                        # 简历目录
VENV_PY = RESUME / "构建缓存" / "spike_sgs_repo" / ".venv" / "Scripts" / "python.exe"
APP = BASE / "backend" / "app.py"

if not VENV_PY.is_file():
    sys.stderr.write("[ERROR] venv python not found: {}\n".format(VENV_PY))
    sys.exit(1)

print("[launcher] using:", VENV_PY, flush=True)
sys.exit(subprocess.call([str(VENV_PY), str(APP)]))
