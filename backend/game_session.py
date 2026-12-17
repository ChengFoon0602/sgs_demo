# -*- coding: utf-8 -*-
"""GameSession：后台线程跑局 + 前端/脚本提交动作 + 快照序列化。

并发模型权威设计见 HANDOFF.md §4 / §8.3：
  - 每局一个 threading.Condition；worker 阻塞在 ask() 等答案；
  - submit() 写答案并 notify，然后等状态版本推进再返回快照；
  - 引擎对象不序列化，快照在锁内构造纯 dict。
"""
from __future__ import annotations

import hashlib
import json
import random
import threading
import time
import traceback
import uuid

# rules_patch 负责把引擎仓库注入 sys.path，必须先于任何 game.* 导入
from .rules_patch import WEAPON_ID_BY_CARD, init_demo_engine


def _is_sha(card):
    return (
        card.name == CardName.SHA
        or card.subtype in (
            CardSubtype.ATTACK, CardSubtype.FIRE_ATTACK, CardSubtype.THUNDER_ATTACK
        )
        or str(card.name) in ("杀", "火杀", "雷杀")
    )

from game.card import CardName, CardSubtype, CardType  # noqa: E402
from game.constants import SkillId  # noqa: E402
from game.enums import GameState  # noqa: E402

from .human_handler import BlockingRequestHandler  # noqa: E402


# _record_log 中纳入 ai_actions / AI pacing 的关键日志类型。
# 只收这些类型，排除 phase/system/game_over 等纯噪声（契约中的 LOG_MESSAGE 噪声）。
# 注：契约写的是 "equip"，但引擎实际同时发出 "equip"（equipment_system）
# 与 "equipment"（combat / rules_patch），两者都收，以源码为准。
_AI_KEY_LOG_TYPES = frozenset({
    "use_card", "damage", "skill", "equip", "equipment", "judge",
    "effect", "draw_cards", "dodge", "weapon", "respond",
})
_AI_ACTIONS_MAX = 60
_AI_PACE_MAX_PER_TURN = 10


def _seat_player(engine, seat):
    for p in engine.players:
        if p.seat == seat:
            return p
    return None


def _card_json(card, *, back=False):
    return {
        "id": card.id,
        "name": card.display_name,
        "card_name": card.name,
        "suit": card.suit.value,
        "suit_symbol": card.suit.symbol,
        "number": card.number,
        "number_str": card.number_str,
        "type": card.card_type.value,
        "subtype": card.subtype.value,
        "description": card.description,
        "range": card.range,
        "back": back,
    }


class GameSession:
    def __init__(self, hero_id, enemy_id, seed=None, difficulty="normal"):
        self.id = uuid.uuid4().hex[:12]
        self.seed = seed if seed is not None else int(time.time() * 1000) % (2 ** 31)
        self.difficulty = difficulty
        self.human_seat = 0

        self.engine = init_demo_engine(self.seed, hero_id, enemy_id, difficulty)
        self.handler = BlockingRequestHandler(self.engine, self)
        self.engine.request_handler = self.handler
        self.engine._on_log_cb = self._record_log

        self.lock = threading.Condition()
        self.ready = threading.Event()
        self.pending = None
        self._pending_seq = 0
        self._answer = None
        self._state_version = 0
        self._finished = False
        self._error = None
        self.winner_seat = -1
        self.events = []
        self.created = time.time()
        self.turn_delay = 0.0
        # 可观察性：自上次人类 pending 以来 AI 座位的关键动作，供快照/前端展示。
        # 不进入 state_hash（snapshot/state_hash 各自读取，见下）。
        self.ai_actions = []
        # AI 分步结算节奏：每条关键动作 sleep 的秒数区间 [pace_min, pace_max]。
        # 0=关闭（默认值，test_session 不受影响）；HTTP 服务开局设为 (2.0, 5.0)。
        self.pace_ai = 0.0            # 兼容旧接口：>0 时作为固定秒数（优先于区间）
        self.pace_ai_min = 0.0
        self.pace_ai_max = 0.0
        self._ai_pace_count = 0
        self._ai_pace_seat = None

    # ------------------------------------------------------------------
    # 生命周期
    # ------------------------------------------------------------------
    def start(self):
        threading.Thread(target=self._run, name=f"game-{self.id}", daemon=True).start()
        self.ready.wait(timeout=10.0)
        return self

    def _run(self):
        try:
            e = self.engine
            max_turns = 400
            while e.state != GameState.FINISHED and max_turns > 0:
                cur = e.current_player
                if cur.is_alive:
                    e.turn_manager.run_turn(
                        cur, play_human=self._play_human, discard_human=self._discard_human
                    )
                if e.state == GameState.FINISHED:
                    break
                e.next_turn()
                max_turns -= 1
                if self.turn_delay:
                    time.sleep(self.turn_delay)
            self.winner_seat = e.winner_seat
        except Exception as ex:  # noqa: BLE001
            self._error = repr(ex)
            traceback.print_exc()
        finally:
            with self.lock:
                self._finished = True
                self.pending = None
                self._state_version += 1
                self.lock.notify_all()
            self.ready.set()

    # ------------------------------------------------------------------
    # 阻塞问答
    # ------------------------------------------------------------------
    def _record_log(self, entry):
        self.events.append(dict(entry))

        actor_seat = entry.get("source")
        cur = self.engine.current_player
        cur_seat = cur.seat if cur is not None else None

        # source 为 None（如 judge.begin / judge.result）时用当前回合座位兜底（契约 A.2）。
        if actor_seat is None:
            actor_seat = cur_seat

        # 只在关键类型且 actor 非人类座位时收集，避免 phase/system 噪声。
        if (
            entry.get("type") in _AI_KEY_LOG_TYPES
            and actor_seat is not None
            and actor_seat != self.human_seat
        ):
            if len(self.ai_actions) >= _AI_ACTIONS_MAX:
                del self.ai_actions[0]
            self.ai_actions.append({
                "seq": entry.get("seq"),
                "type": entry.get("type"),
                "text": entry.get("text"),
                "seat": actor_seat,
            })

        # AI 分步结算：每条关键动作后 sleep 随机秒数，让前端逐步呈现对手决策。
        # pace_ai>0 是旧固定秒数接口（兼容）；pace_ai_min/max>0 时用均匀随机区间。
        # current_player 变化时清零每回合计数。
        pacing_on = self.pace_ai > 0 or self.pace_ai_max > 0
        if pacing_on and actor_seat is not None and actor_seat != self.human_seat:
            if self._ai_pace_seat != cur_seat:
                self._ai_pace_seat = cur_seat
                self._ai_pace_count = 0
            if self._ai_pace_count < _AI_PACE_MAX_PER_TURN:
                self._ai_pace_count += 1
                if self.pace_ai_max > 0:
                    delay = random.uniform(self.pace_ai_min, self.pace_ai_max)
                else:
                    delay = self.pace_ai
                time.sleep(delay)

    def ask(self, payload):
        """worker 线程调用：挂起等待 submit，返回答案 dict。"""
        with self.lock:
            self._pending_seq += 1
            self.pending = {
                "id": f"p{self._pending_seq}",
                "player_seat": payload.get("player_seat"),
                **payload,
            }
            # 不清空 ai_actions：AI 上一步的动作要留到人类看到本次 pending 时仍可见。
            # 清空改在 submit()（人类提交、即将进入 AI 回合时）进行。
            self._state_version += 1
            self.lock.notify_all()
            self.ready.set()

            while self._answer is None and not self._finished:
                self.lock.wait(timeout=0.25)

            ans = self._answer
            self._answer = None
            self.pending = None
            self._state_version += 1
            self.lock.notify_all()

        if ans is None:
            return {"cancel": True}
        return ans

    def submit(self, action):
        """外部线程调用：把答案交给 worker，等它推进到下一个 pending/终局。"""
        with self.lock:
            if self._finished:
                return False, "对局已结束", self.snapshot_unlocked()
            if self.pending is None:
                return False, "当前没有待提交的决策", self.snapshot_unlocked()
            pending_id = action.get("pending_id")
            if pending_id and pending_id != self.pending.get("id"):
                return False, "pending_id 不匹配", self.snapshot_unlocked()

            # 人类已提交、即将进入 AI 回合：清空上一批 AI 动作，避免陈旧数据累积。
            # 保留到此刻是为了让人类在提交前一直能看到 AI 上一步做了什么。
            self.ai_actions.clear()

            version = self._state_version
            self._answer = action
            self.lock.notify_all()

            deadline = time.time() + 10.0
            while self._state_version == version and not self._finished:
                remain = deadline - time.time()
                if remain <= 0:
                    break
                self.lock.wait(timeout=min(remain, 0.2))
            return True, "", self.snapshot_unlocked()

    # ------------------------------------------------------------------
    # 人类回合
    # ------------------------------------------------------------------
    def _players_from_seats(self, seats):
        return [p for s in seats if (p := _seat_player(self.engine, s)) is not None]

    def _play_human(self, player):
        fails = 0
        while not self._finished and self.engine.state != GameState.FINISHED:
            opts = self.compute_legal(player)
            ans = self.ask({
                "type": "play", "prompt": "出牌阶段", "player_seat": player.seat,
                "legal": opts,
            })
            if ans.get("cancel") or ans.get("type") == "end_play":
                return
            if ans.get("type") == "weapon":
                # 武器询问若在出牌循环出现（防守响应等），按 no-op 重新询问，避免误出牌
                continue
            ok = False
            atype = ans.get("type")
            if atype == "play_card":
                card = next((c for c in player.hand if c.id == ans.get("card_id")), None)
                if card is None:
                    # 武圣：红色装备牌也可当杀（牌在装备区，不在手牌里）
                    card = next(
                        (c for c in player.equipment.get_all_cards()
                         if c.id == ans.get("card_id")),
                        None,
                    )
                if card is not None:
                    targets = self._players_from_seats(ans.get("target_ids") or [])
                    if ans.get("via") == "wusheng" and card.is_red:
                        ok = self.engine.combat.use_sha(player, card, targets)
                    elif ans.get("via") == "zhangba":
                        ids = set(ans.get("card_ids") or [])
                        zcards = [c for c in player.hand if c.id in ids][:2]
                        weapon = player.equipment.weapon
                        if (
                            len(zcards) == 2
                            and card.id in ids
                            and card is not None
                            and weapon
                            and WEAPON_ID_BY_CARD.get(str(weapon.name)) == "zhangba"
                        ):
                            ok = self.engine.combat.use_sha_as_cards(
                                player, zcards, targets, primary=card
                            )
                        else:
                            ok = False
                    else:
                        ok = self.engine.play_hand_card(player, card, targets)
            elif atype == "use_skill":
                sid = ans.get("skill_id") or ""
                wanted = set(ans.get("card_ids") or [])
                cards = [c for c in player.hand if c.id in wanted]
                if sid == "zhiheng":
                    # 制衡：可弃装备区的牌（引擎 UseSkillAction 只从手牌取牌，这里走技能系统）
                    cards += [c for c in player.equipment.get_all_cards() if c.id in wanted]
                targets = self._players_from_seats(ans.get("target_ids") or [])
                if sid == "zhiheng":
                    ok = self.engine.skill_system.use_skill(
                        sid, player, targets=targets or None, cards=cards or None
                    )
                else:
                    ok = self.engine.use_active_skill(sid, player, targets=targets, cards=cards)
            if ok:
                fails = 0
            else:
                fails += 1
                if fails > 5:
                    return

    def _discard_human(self, player, count):
        hand = list(player.hand)
        ans = self.ask({
            "type": "discard", "prompt": "弃牌阶段", "player_seat": player.seat,
            "count": count, "hand": [_card_json(c) for c in hand],
        })
        if ans.get("cancel"):
            cards = []
        else:
            ids = set(ans.get("card_ids") or [])
            cards = [c for c in hand if c.id in ids][:count]
        if cards:
            self.engine.discard_for_turn(player, cards)

    # ------------------------------------------------------------------
    # 合法性（后端唯一规则来源）
    # ------------------------------------------------------------------
    def compute_legal(self, player):
        e = self.engine
        others = [p for p in e.get_other_players(player) if p.is_alive]
        cards = {}
        sha_ok = player.can_use_sha() and any(
            e.is_in_attack_range(player, p)
            and not (p.has_skill(SkillId.KONGCHENG) and p.hand_count == 0)
            for p in others
        )

        def add(card, usable, reason, target_mode="none", target_sets=None,
                min_targets=0, max_targets=0, via_wusheng=None, via_zhangba=None):
            sets = target_sets if target_sets is not None else ([] if not usable else [[]])
            candidates = sorted({seat for group in sets for seat in group})
            entry = {
                "usable": bool(usable), "reason": reason,
                "target_mode": target_mode,
                "target_sets": sets,
                "candidates": candidates,
                "min_targets": min_targets, "max_targets": max_targets,
                "name": card.display_name, "card_name": card.name,
                "suit": card.suit.symbol, "number_str": card.number_str,
            }
            if via_wusheng is not None:
                via = dict(via_wusheng)
                via["candidates"] = sorted(
                    {seat for group in via.get("target_sets", []) for seat in group}
                )
                entry["via_wusheng"] = via
            if via_zhangba is not None:
                via = dict(via_zhangba)
                via["candidates"] = sorted(
                    {seat for group in via.get("target_sets", []) for seat in group}
                )
                entry["via_zhangba"] = via
            # 丈八蛇矛：任意两张手牌可当杀。作为附加出牌方式，不覆盖牌本身
            # （桃/酒/锦囊等仍按原牌型使用），仅当本回合还能出杀且手牌≥2 时可用。
            elif weapon_id == "zhangba" and sha_ok and player.hand_count >= 2:
                zsets = [
                    [p.seat] for p in others
                    if e.is_in_attack_range(player, p)
                    and not (p.has_skill(SkillId.KONGCHENG) and p.hand_count == 0)
                ]
                entry["via_zhangba"] = {
                    "usable": bool(zsets), "target_sets": [s[:] for s in zsets],
                    "reason": "" if zsets else "无合法目标（距离不足或空城）",
                    "needs_card_ids": 2,
                    "candidates": sorted({seat for group in zsets for seat in group}),
                }
            cards[card.id] = entry

        # 武器 id（方天画戟 / 丈八蛇矛）
        weapon = player.equipment.weapon
        weapon_id = WEAPON_ID_BY_CARD.get(str(weapon.name)) if weapon else None

        def _wusheng_info():
            """武圣：任意红色牌当杀。返回统一的 via_wusheng 附加信息。"""
            sets_ws = [
                [p.seat] for p in others
                if e.is_in_attack_range(player, p)
                and not (p.has_skill(SkillId.KONGCHENG) and p.hand_count == 0)
            ] if sha_ok else []
            return {
                "usable": sha_ok,
                "target_sets": [s[:] for s in sets_ws],
                "reason": "" if sha_ok else (
                    "本回合已使用过杀" if not player.can_use_sha() else "无合法目标（距离不足或空城）"
                ),
            }

        has_wusheng = player.has_skill(SkillId.WUSHENG)

        for card in player.hand:
            name = card.name
            subtype = card.subtype
            # 闪 / 无懈不能主动用（但红色闪/无懈仍可被【武圣】当杀）
            if subtype == CardSubtype.DODGE or name == CardName.SHAN or subtype == CardSubtype.COUNTER:
                add(card, False, "被动牌，不能主动使用")
                if has_wusheng and card.is_red:
                    vw = _wusheng_info()
                    vw["candidates"] = sorted({s for grp in vw["target_sets"] for s in grp})
                    cards[card.id]["via_wusheng"] = vw
                continue
            # 杀（含火杀 / 雷杀）
            if _is_sha(card):
                sets = [
                    [p.seat] for p in others
                    if e.is_in_attack_range(player, p)
                    and not (p.has_skill(SkillId.KONGCHENG) and p.hand_count == 0)
                ] if sha_ok else []
                reason = "" if sha_ok else (
                    "本回合已使用过杀" if not player.can_use_sha() else "无合法目标（距离不足或空城）"
                )
                wusheng = _wusheng_info() if (has_wusheng and card.is_red) else None
                # 方天画戟：最后一张手牌时可额外选至多两个目标
                if weapon_id == "fangtian" and player.hand_count == 1 and sha_ok:
                    multi_sets = [s[:] for s in sets]
                    for i, s1 in enumerate(sets):
                        for s2 in sets[i + 1:]:
                            multi_sets.append(s1 + s2)
                    add(card, True, "", "multi", multi_sets, 1, 2, via_wusheng=wusheng)
                else:
                    add(card, sha_ok, reason, "single", sets, 1, 1, via_wusheng=wusheng)
            elif name == CardName.TAO:
                usable = player.hp < player.max_hp
                add(card, usable, "" if usable else "体力已满", "none", [[]] if usable else [])
            elif subtype == CardSubtype.ALCOHOL:
                usable = not player.alcohol_used
                add(card, usable, "" if usable else "本回合已使用过酒", "none", [[]] if usable else [])
            elif name in (
                CardName.WUZHONG, CardName.NANMAN, CardName.WANJIAN, CardName.TAOYUAN,
            ):
                add(card, True, "", "none", [[]])
            elif name == CardName.JUEDOU:
                sets = [
                    [p.seat] for p in others
                    if not (p.has_skill(SkillId.KONGCHENG) and p.hand_count == 0)
                ]
                add(card, bool(sets), "" if sets else "无合法目标", "single", sets, 1, 1)
            elif name == CardName.GUOHE:
                sets = [[p.seat] for p in others if p.has_any_card()]
                add(card, bool(sets), "" if sets else "目标无牌", "single", sets, 1, 1)
            elif name == CardName.SHUNSHOU:
                sets = [
                    [p.seat] for p in others
                    if p.has_any_card() and e.calculate_distance(player, p) <= 1
                ]
                add(card, bool(sets), "" if sets else "无距离 1 内有牌的目标", "single", sets, 1, 1)
            elif name == CardName.LEBUSISHU:
                sets = [
                    [p.seat] for p in others
                    if not any(c.name == CardName.LEBUSISHU for c in p.judge_area)
                ]
                add(card, bool(sets), "" if sets else "无合法目标", "single", sets, 1, 1)
            elif name == CardName.BINGLIANG:
                sets = [
                    [p.seat] for p in others
                    if e.calculate_distance(player, p) <= 1
                    and not any(c.name == CardName.BINGLIANG for c in p.judge_area)
                ]
                add(card, bool(sets), "" if sets else "无合法目标", "single", sets, 1, 1)
            elif name == CardName.SHANDIAN:
                usable = not any(c.name == CardName.SHANDIAN for c in player.judge_area)
                add(card, usable, "" if usable else "判定区已有闪电", "none", [[]] if usable else [])
            elif name == CardName.TIESUO:
                seats = [p.seat for p in e.get_alive_players()]
                sets = [[]]
                sets += [[s] for s in seats]
                for i, s1 in enumerate(seats):
                    for s2 in seats[i + 1:]:
                        sets.append([s1, s2])
                add(card, True, "", "multi", sets, 0, 2)
            elif name == CardName.HUOGONG:
                # 火攻可对自己使用：自己除火攻本身外还有手牌即可（引擎 use_huogong 允许 self）
                sets = [[p.seat] for p in others if p.hand_count > 0]
                if player.hand_count > 1:
                    sets = sets + [[player.seat]]
                add(card, bool(sets), "" if sets else "目标无手牌", "single", sets, 1, 1)
            elif name == CardName.JIEDAO:
                sets = []
                for w in others:
                    if not w.equipment.weapon:
                        continue
                    for s in e.get_alive_players():
                        if s is w or s is player:
                            continue
                        if e.is_in_attack_range(w, s):
                            sets.append([w.seat, s.seat])
                add(card, bool(sets), "" if sets else "无合法目标", "multi", sets, 2, 2)
            elif card.card_type == CardType.EQUIPMENT:
                add(card, True, "", "none", [[]])
            else:
                add(card, False, "暂不支持")

            # 武圣：非杀的红牌（桃/锦囊/酒等）也能当杀；via_wusheng 作为附加路径，
            # 不覆盖牌本身的原用途。杀分支已在上面挂过，这里只补非杀红牌。
            if has_wusheng and card.is_red and not _is_sha(card) and card.id in cards:
                cards[card.id]["via_wusheng"] = _wusheng_info()
                vw = cards[card.id]["via_wusheng"]
                vw["candidates"] = sorted({s for grp in vw["target_sets"] for s in grp})

        # 武圣：红色装备牌不在手牌循环里，单独加入 legal（仅武圣当杀一条路径）
        if has_wusheng:
            for ecard in player.equipment.get_all_cards():
                if not ecard.is_red or ecard.id in cards:
                    continue
                add(ecard, False, "装备牌仅可通过【武圣】当杀使用", "none", [])
                # 装备牌不参与丈八（丈八需两张手牌）
                cards[ecard.id].pop("via_zhangba", None)
                vw = _wusheng_info()
                vw["candidates"] = sorted({s for grp in vw["target_sets"] for s in grp})
                cards[ecard.id]["via_wusheng"] = vw

        # 主动技能
        skills = []
        skill_system = e.skill_system
        if skill_system:
            for sid in ("zhiheng", "fanjian", "yijue"):
                if not player.has_skill(sid):
                    continue
                usable = skill_system.can_use_skill(sid, player)
                entry = {
                    "id": sid, "name": player.get_skill(sid).display_name,
                    "usable": usable, "target_mode": "none",
                    "needs_card": False, "needs_target": False,
                }
                if sid == "zhiheng":
                    entry.update(needs_card=True, min_cards=1, any_card_count=True)
                elif sid == "fanjian":
                    entry.update(
                        needs_card=True, needs_target=True, min_cards=1, max_cards=1,
                        target_sets=[[p.seat] for p in others],
                    )
                skills.append(entry)
        return {"cards": cards, "skills": skills}

    # ------------------------------------------------------------------
    # 快照
    # ------------------------------------------------------------------
    def _player_snapshot(self, p):
        is_human = p.seat == self.human_seat
        equip = p.equipment
        equip_json = {
            slot: _card_json(getattr(equip, slot)) if getattr(equip, slot) else None
            for slot in ("weapon", "armor", "horse_minus", "horse_plus")
        }
        return {
            "seat": p.seat,
            "name": p.name,
            "is_human": is_human,
            "hero_id": p.hero.id if p.hero else None,
            "hero_name": p.hero.display_name if p.hero else None,
            "kingdom": p.hero.kingdom.value if p.hero else None,
            "hp": p.hp, "max_hp": p.max_hp, "alive": p.is_alive,
            "hand_count": p.hand_count,
            "hand": [_card_json(c) for c in p.hand] if is_human
                    else [{"id": c.id, "back": True} for c in p.hand],
            # equipment 是权威字段；equip 是与前端读取兼容的别名，指向同一内容。
            "equipment": equip_json,
            "equip": equip_json,
            "judge_area": [_card_json(c) for c in p.judge_area],
            "is_chained": p.is_chained,
            "can_use_sha": p.can_use_sha(),
            "hand_limit": p.hand_limit,
            "skills": [
                {
                    "id": s.id, "name": s.display_name,
                    "description": s.display_description,
                    "usable": bool(self.engine.skill_system
                                   and self.engine.skill_system.can_use_skill(s.id, p)),
                }
                for s in (p.hero.skills if p.hero else [])
            ],
        }

    def snapshot_unlocked(self):
        e = self.engine
        pending = dict(self.pending) if self.pending else None
        state = {
            "game_id": self.id,
            "seed": self.seed,
            "difficulty": self.difficulty,
            "first_seat": e._first_seat,
            "round": e.round_count,
            "phase": e.phase.value,
            "state": e.state.value,
            "finished": self._finished or e.state == GameState.FINISHED,
            "winner_seat": e.winner_seat,
            "error": self._error,
            "current_seat": e.current_player.seat if e.players else None,
            "deck_count": len(e.deck.draw_pile),
            "discard_count": len(e.deck.discard_pile),
            "pending": pending,
            "log": self.events[-200:],
            "events_seq": len(self.events),
            # AI 自上次人类 pending 以来的关键动作；不进入 state_hash。
            "ai_actions": list(self.ai_actions),
            "players": [self._player_snapshot(p) for p in e.players],
        }
        return state

    def snapshot(self):
        with self.lock:
            return self.snapshot_unlocked()

    def state_hash(self):
        e = self.engine
        material = {
            "winner": e.winner_seat,
            "round": e.round_count,
            "log": [entry["text"] for entry in self.events],
            "players": [
                {
                    "hp": p.hp, "max_hp": p.max_hp, "alive": p.is_alive,
                    "hand": sorted(c.display_name for c in p.hand),
                    "equip": [
                        getattr(p.equipment, s).display_name if getattr(p.equipment, s) else None
                        for s in ("weapon", "armor", "horse_minus", "horse_plus")
                    ],
                }
                for p in e.players
            ],
        }
        blob = json.dumps(material, ensure_ascii=False, sort_keys=True).encode("utf-8")
        return hashlib.md5(blob).hexdigest()

    @property
    def finished(self):
        return self._finished or self.engine.state == GameState.FINISHED
