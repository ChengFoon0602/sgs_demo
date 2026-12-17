# -*- coding: utf-8 -*-
"""阶段 1 验收：脚本策略驱动 GameSession 打 3 局，逐条断言覆盖并验证复现性。

运行（cwd=sgs_demo）：
  D:\\桌面文件\\简历\\构建缓存\\spike_sgs_repo\\.venv\\Scripts\\python.exe backend\\test_session.py

失败抛 AssertionError 并以退出码 1 结束；全部通过打印汇总 + PASS。
"""
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.game_session import GameSession  # noqa: E402

MATCHES = [
    ("zhouyu", "lvbu", 1001),
    ("zhangliao", "zhangfei", 2002),
    ("guanyu", "zhugeliang", 3003),
]

# 覆盖标记，由脚本策略在产生动作 / 观察日志时设置
SEEN = Counter()


def first_option(pending):
    opts = pending.get("options") or []
    if not opts:
        return None
    if isinstance(opts[0], dict):
        return opts[0].get("id", opts[0].get("value"))
    return opts[0]


def pick_play(pending, legal):
    cards = legal.get("cards") or {}
    skills = legal.get("skills") or []
    # 0) 整军等无需牌/目标的主动技，优先用掉（技能覆盖）
    for s in skills:
        e = dict(s)
        e.pop("id", None)
        if (not e.get("needs_card") and not e.get("needs_target") and s.get("usable")):
            return {"type": "use_skill", "skill_id": s["id"], "card_ids": [], "target_ids": []}
    # 1) 优先普通杀（非武圣）
    for cid, info in cards.items():
        if info.get("usable") and info.get("target_mode") == "single" \
                and info.get("card_name") == "杀" and info.get("target_sets"):
            return {"type": "play_card", "card_id": cid,
                    "target_ids": list(info["target_sets"][0])}
    # 2) 武圣红牌当杀
    for cid, info in cards.items():
        w = info.get("via_wusheng")
        if w and w.get("usable") and w.get("target_sets"):
            SEEN["skill_wusheng"] += 1
            return {"type": "play_card", "card_id": cid,
                    "target_ids": list(w["target_sets"][0]), "via": "wusheng"}
    # 3) 制衡（任意 ≥1 张牌）——弃低价值牌换牌
    for s in skills:
        if s["id"] == "zhiheng" and s.get("usable"):
            candidates = [cid for cid, info in cards.items() if info.get("usable")]
            if candidates:
                return {"type": "use_skill", "skill_id": "zhiheng",
                        "card_ids": [candidates[-1]], "target_ids": []}
    # 4) 反间（1 牌 1 目标）
    for s in skills:
        if s["id"] == "fanjian" and s.get("usable"):
            candidates = [cid for cid, info in cards.items() if info.get("usable")]
            if candidates and s.get("target_sets"):
                return {"type": "use_skill", "skill_id": "fanjian",
                        "card_ids": [candidates[-1]],
                        "target_ids": list(s["target_sets"][0])}
    # 5) 装备
    for cid, info in cards.items():
        if info.get("usable") and info.get("type") == "equipment":
            return {"type": "play_card", "card_id": cid, "target_ids": []}
    # 6) 其余可用牌（锦囊/桃/酒），目标取第一个 target_set
    for cid, info in cards.items():
        if info.get("usable"):
            ts = info.get("target_sets") or []
            targets = list(ts[0]) if ts else []
            return {"type": "play_card", "card_id": cid, "target_ids": targets}
    return {"type": "end_play"}


def scripted_action(session, pending):
    t = pending.get("type")

    if t == "play":
        return pick_play(pending, pending.get("legal") or {})

    if t == "discard":
        opts = pending.get("options") or []  # hand cards
        count = int(pending.get("count") or 0)
        # 确定性：优先弃非杀/非桃，其次按手牌顺序
        def low_value(c):
            return (1 if c.get("card_name") in ("杀", "桃") else 0, str(c.get("id")))
        ordered = sorted(opts, key=low_value)
        return {"type": "discard", "card_ids": [c["id"] for c in ordered[:count]]}

    if t == "respond":
        kind = pending.get("kind")
        opts = pending.get("options") or []
        cid = first_option(pending)
        if kind == "shan":
            SEEN["respond_shan"] += 1
            return {"type": "respond", "card_id": cid} if cid is not None else {"type": "respond"}
        if kind == "sha":
            return {"type": "respond", "card_id": cid} if cid is not None else {"type": "respond"}
        if kind == "tao":
            SEEN["dying_tao"] += 1
            # 濒死时若能救则救（dying_hp <= 0）
            return {"type": "respond", "card_id": cid} if cid is not None else {"type": "respond"}
        if kind == "wuxie":
            return {"type": "respond", "card_id": cid} if cid is not None else {"type": "respond"}
        return {"type": "respond"}

    if t == "choose_card":
        cid = first_option(pending)
        return {"type": "choose_card", "card_id": cid}
    if t == "show_card":
        cid = first_option(pending)
        return {"type": "show_card", "card_id": cid}
    if t == "huogong_discard":
        cid = first_option(pending)
        return {"type": "huogong_discard", "card_id": cid}
    if t == "suit":
        return {"type": "suit", "value": "spade"}
    if t == "guanxing":
        opts = pending.get("options") or []
        ids = [c["id"] for c in opts]
        mid = len(ids) // 2
        return {"type": "guanxing", "top_ids": ids[:mid], "bottom_ids": ids[mid:]}
    if t == "confirm":
        return {"type": "confirm", "value": True}
    if t == "skill_card":
        cid = first_option(pending)
        return {"type": "skill_card", "card_id": cid}

    # 未知 pending：取消，避免 worker 永久阻塞
    return {"type": "cancel"}


def scan_log(session, snapshot=None):
    """从已发生日志中统计覆盖事件。"""
    for entry in session.engine.log_entries:
        text = entry.get("text") or ""
        et = entry.get("type")
        extra = entry.get("extra") or {}
        if "闪避" in text or "打出【闪】" in text or et == "dodge":
            SEEN["dodged"] += 1
            # 区分来源：玩家1(seat0)=人类，AI_2(seat1)=AI
            src = entry.get("source")
            if "玩家1" in text or src == 0:
                SEEN["ai_dodged_my_sha"] += 1
            if "AI_2" in text or src == 1:
                SEEN["i_dodged_ai_sha"] += 1
        if "武圣" in text:
            SEEN["skill_wusheng"] += 1
        if "突袭" in text:
            SEEN["skill_tuxi"] += 1
        if "整军" in text or "制衡" in text or "反间" in text or "英姿" in text \
                or "咆哮" in text or "无双" in text or "空城" in text or "观星" in text:
            SEEN["skill_any"] += 1
        if "濒死" in text or et == "dying":
            SEEN["dying"] += 1
        if "伤害" in text or et == "damage":
            SEEN["damage"] += 1
        if et == "use_card":
            SEEN["use_card"] += 1
        if "装备" in text or "weapon" in text:
            SEEN["equip"] += 1
        for kw, key in (
            ("过河拆桥", "trick"), ("顺手牵羊", "trick"), ("无中生有", "trick"),
            ("南蛮入侵", "trick"), ("万箭齐发", "trick"), ("决斗", "trick"),
            ("火攻", "trick"), ("借刀杀人", "trick"), ("无懈可击", "trick"),
        ):
            if kw in text:
                SEEN["trick"] += 1
                break


def run_one(hero_id, enemy_id, seed):
    SEEN["games"] += 1
    session = GameSession(hero_id, enemy_id, seed=seed).start()
    pending_types = Counter()
    steps = 0
    while not session.finished and steps < 4000:
        steps += 1
        snap = session.snapshot()
        pending = snap.get("pending")
        if pending is None:
            # worker 正在跑 AI 回合；给一点时间推进
            import time
            time.sleep(0.002)
            continue
        pending_types[pending.get("type")] += 1
        action = scripted_action(session, pending)
        action["pending_id"] = pending["id"]
        session.submit(action)

    snap = session.snapshot()
    scan_log(session, snap)
    # 装备覆盖：看最终装备区
    for p in snap["players"]:
        if any(p["equipment"][s] for s in ("weapon", "armor", "horse_minus", "horse_plus")):
            SEEN["equip"] += 1

    assert snap["finished"], (
        f"对局未结束 {hero_id} vs {enemy_id} seed={seed} error={snap.get('error')}"
    )
    assert snap["winner_seat"] in (0, 1), (
        f"胜者座位异常 {snap['winner_seat']} {hero_id} vs {enemy_id} seed={seed}"
    )
    assert snap["round"] >= 1, f"回合数异常 {snap['round']}"
    return session, snap, pending_types, steps


def test_determinism():
    """同 (hero0, hero1, seed) 两次结果一致。"""
    hero0, hero1, seed = MATCHES[0]
    a = GameSession(hero0, hero1, seed=seed).start()
    while not a.finished:
        snap = a.snapshot()
        if snap.get("pending"):
            act = scripted_action(a, snap["pending"])
            act["pending_id"] = snap["pending"]["id"]
            a.submit(act)
        else:
            import time
            time.sleep(0.002)
    b = GameSession(hero0, hero1, seed=seed).start()
    while not b.finished:
        snap = b.snapshot()
        if snap.get("pending"):
            act = scripted_action(b, snap["pending"])
            act["pending_id"] = snap["pending"]["id"]
            b.submit(act)
        else:
            import time
            time.sleep(0.002)
    assert a.state_hash() == b.state_hash(), "同 seed 两次 state_hash 不一致"
    assert a.snapshot()["winner_seat"] == b.snapshot()["winner_seat"], "同 seed 胜者不一致"
    return a.state_hash()


def main():
    results = []
    for hero0, hero1, seed in MATCHES:
        session, snap, pending_types, steps = run_one(hero0, hero1, seed)
        results.append((hero0, hero1, seed, snap, pending_types, steps))
        print(
            f"[局 {hero0} vs {hero1} seed={seed}] "
            f"winner={snap['winner_seat']} rounds={snap['round']} "
            f"finished={snap['finished']} steps={steps} "
            f"pending={dict(pending_types)}"
        )

    digest = test_determinism()
    print(f"[复现] 同 seed state_hash={digest}")

    # ---- 逐条验收断言 ----
    assert SEEN["games"] == 3
    assert SEEN["ai_dodged_my_sha"] >= 1, "未覆盖人类主动出杀 → AI 出闪"
    assert SEEN["i_dodged_ai_sha"] >= 1, "未覆盖 AI 出杀 → 人类出闪"
    assert SEEN["trick"] >= 1, "未覆盖锦囊"
    assert SEEN["equip"] >= 1, "未覆盖装备"
    assert SEEN["dying"] >= 1 or SEEN["dying_tao"] >= 1, "未覆盖濒死求桃"
    assert SEEN["skill_any"] >= 1 or SEEN["skill_wusheng"] >= 1 or SEEN["skill_tuxi"] >= 1, \
        "未覆盖技能"

    print("[覆盖] " + ", ".join(f"{k}={v}" for k, v in sorted(SEEN.items())))
    print("PASS")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"FAIL: {exc}")
        raise
