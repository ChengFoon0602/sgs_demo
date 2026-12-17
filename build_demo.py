# -*- coding: utf-8 -*-
"""把 sgs_demo 打包成单文件 exe（方案 A：PyInstaller onefile）。

复用引擎仓库 build.py 的参数思路：add-data 带齐 前端/统计JSON/引擎脚本，
collect-submodules 收全 game/ai/i18n，排除测试与 UI 终端依赖。
运行：  <venv python> build_demo.py
产物：  dist/sgs_demo.exe
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# 引擎仓库：优先环境变量，其次项目内的 vendor/engine，最后旧开发布局
_engine_env = os.environ.get("SGS_ENGINE_DIR")
REPO = (Path(_engine_env) if _engine_env else
        (ROOT / "vendor" / "engine") if (ROOT / "vendor" / "engine").is_dir() else
        ROOT.parents[3] / "构建缓存" / "spike_sgs_repo" / "sanguosha-zhongduanban-main")
STATS = ROOT.parent  # 兼容旧开发布局；统计 JSON 优先从 ROOT 下三个子目录读
DIST = ROOT / "dist"
BUILD = ROOT / "build_pkg"

# 运行必需的引擎 Python 包（终端 UI 不需要，排除以减小体积）
ENGINE_PKGS = ("ai", "data", "game", "i18n")


def sep() -> str:
    return ";" if sys.platform == "win32" else ":"


def add(src: Path, dst: str) -> str:
    return f"--add-data={src}{sep()}{dst}"


def main() -> int:
    py = Path(sys.executable)
    # 确认 PyInstaller 可用
    try:
        subprocess.run([str(py), "-c", "import PyInstaller"], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except subprocess.CalledProcessError:
        print("缺少 PyInstaller，请先： <venv python> -m pip install pyinstaller==6.22.3")
        return 1

    # 收集 add-data
    data = [
        add(ROOT / "frontend", "frontend"),
        add(ROOT / "backend", "backend"),
    ]
    # 统计 JSON：优先项目内随附副本，回退旧开发布局
    for d in ("sgs_1v1_matrix", "sgs_2v2", "sgs_guanyu"):
        src = (ROOT / d) if (ROOT / d).is_dir() else (STATS / d)
        data.append(add(src, f"stats/{d}"))
    # 引擎包：放到 _MEIPASS/engine/<pkg>，保持 engine/game/... 结构
    for pkg in ENGINE_PKGS:
        data.append(add(REPO / pkg, f"engine/{pkg}"))

    hidden = ["backend", "backend.paths"]
    args = [
        str(py), "-m", "PyInstaller",
        str(ROOT / "demo_entry.py"),
        "--name=sgs_demo",
        "--onefile",
        "--noconfirm",
        "--noupx",
        "--console",
        "--clean",
        "--distpath", str(DIST),
        "--workpath", str(BUILD),
        "--specpath", str(BUILD),
        "--paths", str(ROOT),
        "--paths", str(REPO),
        *data,
        *[f"--collect-submodules={p}" for p in ("game", "ai", "i18n", "backend")],
        *[f"--hidden-import={h}" for h in hidden],
        "--exclude-module=pytest",
        "--exclude-module=textual",
        "--exclude-module=rich",
    ]
    if sys.platform == "win32":
        args.append("--python-option=X utf8")

    print("开始打包（onefile，可能需要 1-3 分钟）…", flush=True)
    r = subprocess.run(args)
    if r.returncode != 0:
        print("打包失败")
        return r.returncode

    exe = DIST / ("sgs_demo.exe" if sys.platform == "win32" else "sgs_demo")
    print(f"OK: {exe}  ({exe.stat().st_size/1048576:.1f} MB)")
    shutil.rmtree(BUILD, ignore_errors=True)
    # 清掉构建中间产物，只保留 exe
    spec = DIST / "sgs_demo.spec"
    if spec.exists():
        spec.unlink()
    return 0


if __name__ == "__main__":
    sys.exit(main())
