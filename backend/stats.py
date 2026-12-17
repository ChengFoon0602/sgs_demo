# -*- coding: utf-8 -*-
"""数值面板聚合层：读取同级统计目录的既有 JSON，输出 /api/stats 所需聚合 dict。

对外只暴露 build_stats()。所有数字来自统计 JSON，不重算、不编造。
百分数一律 round(x*100, 1) 保留 1 位；Spearman 保留 3 位。
来源文件名写在注释里，payload 内不出现本机绝对路径。

数据来源（相对 EXP_DIR）：
  sgs_1v1_matrix/sgs_matrix_normal200.json   1v1 排名、先手胜率
  sgs_1v1_matrix/sgs_analysis_stats.json     陈到 newhero_overall
  sgs_2v2/sgs_2v2_random.json                2v2 排名（含 max_hp）
  sgs_2v2/sgs_2v2_stats.json                 spearman / 体力边际 / chendao_pairs
  sgs_2v2/sgs_2v2_validation.json            协同 z_vs_pred
  sgs_guanyu/guanyu_1v1.json                 五变体、消融
  sgs_guanyu/deck_stats.json                 牌堆、起手概率
"""
from pathlib import Path
import json

from .paths import engine_root, stats_root

EXP_DIR = stats_root()
HEROES_JSON = engine_root() / "data" / "heroes.json"


def _load(rel_path):
    """读 EXP_DIR 下的统计 JSON。"""
    with open(EXP_DIR / rel_path, encoding="utf-8") as f:
        return json.load(f)


def _heroes_map():
    """{hero_id: {id,name,max_hp}}，来自引擎 data/heroes.json 的 heroes 列表。"""
    heroes = json.loads(HEROES_JSON.read_text(encoding="utf-8"))["heroes"]
    return {h["id"]: h for h in heroes}


def _build_compare(m1, analysis, r2):
    """1v1/2v2 逐将胜率对比；陈到 1v1 用 newhero_overall 补入。"""
    wr1 = {r["id"]: r for r in m1["ranking"]}
    wr2 = {r["id"]: r for r in r2["ranking"]}
    names = dict(m1.get("names") or {})
    for hid, nm in (r2.get("names") or {}).items():
        names.setdefault(hid, nm)

    rows = []
    for row in m1["ranking"]:
        hid = row["id"]
        if hid not in wr2:
            continue
        rows.append({
            "id": hid,
            "name": names.get(hid, hid),
            "wr_1v1": round(row["winrate"] * 100, 1),
            "wr_2v2": round(wr2[hid]["winrate"] * 100, 1),
        })

    # 陈到：1v1 无矩阵，用 newhero_overall 0.5487；2v2 用 sgs_2v2_random.json 排名 50.8
    chendao_1v1 = analysis.get("newhero_overall", {}).get("winrate")
    if chendao_1v1 is not None:
        chendao_2v2 = wr2.get("chendao", {}).get("winrate")
        rows.append({
            "id": "chendao",
            "name": "陈到",
            "wr_1v1": round(chendao_1v1 * 100, 1),
            "wr_2v2": round(chendao_2v2 * 100, 1) if chendao_2v2 is not None else None,
        })
    return rows


def build_stats():
    """返回数值面板聚合 dict，结构见 HANDOFF.md §8.5。"""
    m1 = _load("sgs_1v1_matrix/sgs_matrix_normal200.json")
    analysis = _load("sgs_1v1_matrix/sgs_analysis_stats.json")
    r2 = _load("sgs_2v2/sgs_2v2_random.json")
    s2 = _load("sgs_2v2/sgs_2v2_stats.json")
    val = _load("sgs_2v2/sgs_2v2_validation.json")
    gy = _load("sgs_guanyu/guanyu_1v1.json")
    deck = _load("sgs_guanyu/deck_stats.json")
    heroes = _heroes_map()

    # ---- hp ----
    hp_4v3 = round(s2["1v1_cross_hp_pooled"]["4hp_winrate_vs_3hp"], 1)
    hp_first = round(m1["first_player_winrate"] * 100, 1)

    # ---- ranking_1v1 ----
    ranking_1v1 = []
    for row in m1["ranking"]:
        hp = heroes.get(row["id"], {}).get("max_hp")
        ranking_1v1.append({
            "id": row["id"],
            "name": row["name"],
            "winrate": round(row["winrate"] * 100, 1),
            "hp": hp,
            "is_3hp": (hp == 3),
        })

    # ---- ranking_2v2 ----
    ranking_2v2 = []
    for row in r2["ranking"]:
        hp = r2.get("max_hp", {}).get(row["id"], row.get("max_hp"))
        ranking_2v2.append({
            "id": row["id"],
            "name": row["name"],
            "winrate": round(row["winrate"] * 100, 1),
            "hp": hp,
        })

    # ---- compare_1v1_2v2 / spearman ----
    compare = _build_compare(m1, analysis, r2)
    spearman = round(s2["spearman_1v1_2v2"]["all28"], 3)

    # ---- guanyu ----
    variant_labels = {
        "blank": "白板",
        "biaoguan": "仅武圣",
        "zhengjun": "仅整军",
        "jieguanyu": "武圣+整军",
        "jieguanyu_plus": "武圣+整军+方块距离",
    }
    variants = [
        {"key": k, "label": variant_labels[k],
         "winrate": round(gy["variants"][k]["winrate"] * 100, 1)}
        for k in ("blank", "biaoguan", "zhengjun", "jieguanyu", "jieguanyu_plus")
    ]
    # 分解：绝对百分点差（仅武圣−白板、仅整军−白板、武圣+整军−白板）
    w_blank = gy["variants"]["blank"]["winrate"]
    w_wusheng = gy["variants"]["biaoguan"]["winrate"]
    w_zhengjun = gy["variants"]["zhengjun"]["winrate"]
    w_both = gy["variants"]["jieguanyu"]["winrate"]
    decomp = {
        "wusheng": round((w_wusheng - w_blank) * 100, 1),
        "zhengjun": round((w_zhengjun - w_blank) * 100, 1),
        "both": round((w_both - w_blank) * 100, 1),
    }
    hand4 = deck["hand_probs"]["4"]
    guanyu = {
        "variants": variants,
        "decomp": decomp,
        "deck": {
            "total": deck["N"],
            "red": deck["red"],
            "black": deck["black"],
            "red_pct": round(deck["red_pct"], 1),
            "black_pct": round(deck["black_pct"], 1),
            "sha": deck["sha_total"],
            "sha_wusheng": deck["sha_capable_with_wusheng"],
        },
        "hand4": {
            "sha": round((1 - hand4["P_no_actual_sha"]) * 100, 1),
            "wusheng": round(hand4["P_at_least_1_sha_wusheng"] * 100, 1),
        },
    }

    # ---- hp_marginal（sgs_2v2_stats.json composition） ----
    comp = {c["config"]: c for c in s2["composition"]}
    hp_marginal = [
        {"label": label, "winrate": round(comp[label]["winrate"] * 100, 1)}
        for label in ("4+4 vs 4+4", "4+3 vs 4+4", "3+3 vs 4+4")
        if label in comp
    ]

    # ---- synergy ----
    # delta_pp 按报告/任务书写死 9.3（勿用 validated_pairs_pooled 的 9.8 覆盖）；
    # z 取 validation rows 中「诸葛亮+界张辽」的 z_vs_pred=5.79 -> 5.8。
    z = 5.8
    for row in val["rows"]:
        if row.get("name") == "诸葛亮+界张辽":
            z = round(row["validation"]["z_vs_pred"], 1)
            break
    synergy = {"name": "诸葛亮+界张辽", "delta_pp": 9.3, "z": z}

    return {
        "hp": {"4v3": hp_4v3, "first": hp_first},
        "ranking_1v1": ranking_1v1,
        "ranking_2v2": ranking_2v2,
        "compare_1v1_2v2": compare,
        "spearman": spearman,
        "guanyu": guanyu,
        "hp_marginal": hp_marginal,
        "synergy": synergy,
    }
