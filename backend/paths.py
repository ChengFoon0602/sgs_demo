# -*- coding: utf-8 -*-
"""资源路径解析：开发态用源码目录，PyInstaller 打包态用 sys._MEIPASS。

打包布局（onefile 解包后 _MEIPASS 根目录）：
    _MEIPASS/
      backend/  frontend/  engine/   <- 原引擎仓库的 ai/data/game/i18n/...
      stats/sgs_1v1_matrix/*.json ... <- 统计 JSON（原样平铺）
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _base() -> Path:
    """返回资源根：打包态是 _MEIPASS，开发态是 sgs_demo 目录。"""
    meipass = getattr(sys, "_MEIPASS", None)
    return Path(meipass) if meipass else Path(__file__).resolve().parent.parent


BASE = _base()


def engine_root() -> Path:
    """引擎仓库根：打包态 _MEIPASS/engine，开发态从相对路径解析。"""
    if getattr(sys, "_MEIPASS", None):
        return BASE / "engine"
    env = os.environ.get("SGS_ENGINE_DIR")
    if env:
        return Path(env)
    vendor = BASE / "vendor" / "engine"
    if vendor.is_dir():
        return vendor
    # 开发态旧布局：BASE=sgs_demo；parents[3]=简历层，其下有 构建缓存/spike_sgs_repo/仓库
    return BASE.parents[3] / "构建缓存" / "spike_sgs_repo" / "sanguosha-zhongduanban-main"


def stats_root() -> Path:
    """统计 JSON 根：打包态 _MEIPASS/stats，开发态优先仓库内副本，回退实验目录。"""
    if getattr(sys, "_MEIPASS", None):
        return BASE / "stats"
    # 仓库内已随附 sgs_1v1_matrix 等目录，优先用它
    if (BASE / "sgs_1v1_matrix").is_dir():
        return BASE
    return BASE.parent  # 旧开发布局：统计目录在上一级实验目录
