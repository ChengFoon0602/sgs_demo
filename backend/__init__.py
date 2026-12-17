# -*- coding: utf-8 -*-
"""三国杀 1v1 数值实验室后端核心。

导入本包会经 rules_patch 注入引擎仓库 sys.path 并关闭引擎 logger。
"""

from . import rules_patch  # noqa: F401  确保引擎路径先建立
from .game_session import GameSession

__all__ = ["GameSession", "rules_patch"]
