# -*- coding: utf-8 -*-
"""生成 GitHub Pages 静态演示页数据：docs/stats.json。

复用 backend.stats.build_stats()（与 Demo 数值面板同源），不改动任何统计 JSON。
额外补充 guanyu_1v1.json variants[*].stats_per_game 的技能发动频次（次/局）。

用法（项目 venv python，在 sgs_demo 根目录）：
    python tools/build_static.py
"""
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.stats import build_stats, _load  # noqa: E402


def main():
    stats = build_stats()
    gy = _load("sgs_guanyu/guanyu_1v1.json")
    freq = {}
    for key, variant in gy["variants"].items():
        spg = variant.get("stats_per_game") or {}
        freq[key] = {
            name: spg[name]
            for name in ("wusheng_active_converts", "zhengjun_uses", "diamond_range_bypass")
            if name in spg
        }
    stats["guanyu"]["skill_freq"] = freq

    out = ROOT / "docs" / "stats.json"
    out.write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote", out, out.stat().st_size)


if __name__ == "__main__":
    main()
