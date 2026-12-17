# -*- coding: utf-8 -*-
"""三国杀 1v1 数值实验室 —— 引擎适配层。

不修改引擎仓库本体；全部以子类 / 注入 / 全局补丁方式完成：
  1. sys.path 指向仓库、关闭引擎 logger 洪水、AI 身份全公开（对称 1v1）。
  2. DemoEngine：可观测日志、修复 deal_damage 结算顺序、无奖惩死亡、唯一存活判胜。
  3. DemoTurnManager：人类界张辽【突袭】分支。
  4. make_guanyu_local_hero / GuanyuStrategyWrapper：界关羽本地技能组（武圣+整军）。
  5. HERO_POOL / get_hero_meta / init_demo_engine：可玩路径初始化。

权威设计见 sgs_demo/HANDOFF.md §3 与 §8.1。
"""
from __future__ import annotations

import copy
import logging
import sys

from .paths import engine_root

REPO = str(engine_root())
if REPO not in sys.path:
    sys.path.insert(0, REPO)

logging.disable(logging.CRITICAL)

import i18n  # noqa: E402

i18n.set_locale("zh_CN")
from i18n import t as _t  # noqa: E402

import ai.hard_strategy as hard_strategy  # noqa: E402
import ai.strategy as strategy  # noqa: E402
from ai.bot import AIBot, AIDifficulty  # noqa: E402
from game.card import CardName, CardSubtype  # noqa: E402
from game.combat import CombatSystem  # noqa: E402
from game.constants import SkillId  # noqa: E402
from game.engine import GameEngine  # noqa: E402
from game.enums import GameState  # noqa: E402
from game.events import EventType  # noqa: E402
from game.player import Identity, Player  # noqa: E402
from game.skill import SkillSystem  # noqa: E402
from game.turn_manager import TurnManager  # noqa: E402


# ---------------------------------------------------------------------------
# AI 身份：对称 1v1 中双方互相已知，直接暴露 target.identity
# ---------------------------------------------------------------------------
def _visible_identity(player, target, *, engine=None):
    return target.identity


strategy.visible_identity = _visible_identity
hard_strategy.visible_identity = _visible_identity


# ---------------------------------------------------------------------------
# 制衡（孙权）：引擎 handler 只弃手牌，装备区的牌会被跳过。
# 覆盖全局技能注册表的 zhiheng 处理，使其可弃置手牌 + 装备区的任意牌。
# ---------------------------------------------------------------------------
def _demo_zhiheng(player, engine, cards=None, **kwargs):
    cards = list(cards or [])
    if not cards:
        return False
    discard_count = len(cards)
    equip_cards = player.equipment.get_all_cards()
    hand_cards = [c for c in cards if c not in equip_cards]
    equip_sel = [c for c in cards if c in equip_cards]
    for card in equip_sel:
        engine.equipment_sys.remove(player, card)
    removed = player.remove_cards(hand_cards)
    engine.deck.discard(list(removed) + equip_sel)
    new_cards = engine.deck.draw(discard_count)
    player.draw_cards(new_cards)
    engine.log_event(
        "skill",
        _t("skill_msg.zhiheng", name=player.name, discard=discard_count, draw=len(new_cards)),
    )
    return True


def _patch_zhiheng():
    from game.skills.registry import _SKILL_REGISTRY
    _SKILL_REGISTRY["zhiheng"] = _demo_zhiheng


_patch_zhiheng()


class DemoSkillSystem(SkillSystem):
    """制衡可弃装备区的牌：引擎 can_use_skill / get_usable_skills 只看手牌数。"""

    def _zhiheng_available(self, player):
        skill = player.get_skill(SkillId.ZHIHENG)
        if not skill:
            return False
        if skill.limit_per_turn > 0 and player.skill_used.get(SkillId.ZHIHENG, 0) >= skill.limit_per_turn:
            return False
        return bool(player.hand or player.equipment.get_all_cards())

    def can_use_skill(self, skill_id, player):
        if skill_id == SkillId.ZHIHENG:
            return self._zhiheng_available(player)
        return super().can_use_skill(skill_id, player)

    def get_usable_skills(self, player):
        usable = super().get_usable_skills(player)
        if (
            SkillId.ZHIHENG not in usable
            and player.has_skill(SkillId.ZHIHENG)
            and player.is_alive
            and self.engine.phase.value == "play"
            and self.engine.current_player is player
            and self._zhiheng_available(player)
        ):
            usable.append(SkillId.ZHIHENG)
        return usable


# ---------------------------------------------------------------------------
# 界关羽本地技能组：武圣 + 整军（yijue）。i18n 表已由 set_locale 预加载，
# 覆盖单个 key 不会破坏其余翻译键。
# ---------------------------------------------------------------------------
GUANYU_DISPLAY_NAME = "界关羽（本地技能组）"
i18n._tables.setdefault("zh_CN", {})["hero.name.guanyu"] = GUANYU_DISPLAY_NAME


def make_guanyu_local_hero(engine):
    """返回界关羽本地技能组英雄（deepcopy，避免污染仓库模板）。"""
    base = engine.hero_repo.get_hero("guanyu")
    if base is None:
        return None
    hero = copy.deepcopy(base)
    if getattr(hero, "_demo_guanyu", False):
        return hero
    hero.name = GUANYU_DISPLAY_NAME
    hero._demo_guanyu = True
    # 技能 id 沿用仓库：wusheng（武圣）+ yijue（整军）
    return hero


# ---------------------------------------------------------------------------
# 全局 Player 补丁：AI 界关羽在 inner.play_phase 期间抑制引擎内建武圣，
# 由 GuanyuStrategyWrapper 用 combat.use_sha 手动实现，避免红牌按原牌名结算。
# ---------------------------------------------------------------------------
_orig_has_skill = Player.has_skill
_orig_get_skill = Player.get_skill


def _demo_has_skill(self, skill_id):
    if str(skill_id) == SkillId.WUSHENG and getattr(self, "_suppress_wusheng", False):
        return False
    return _orig_has_skill(self, skill_id)


def _demo_get_skill(self, skill_id):
    if str(skill_id) == SkillId.WUSHENG and getattr(self, "_suppress_wusheng", False):
        return None
    return _orig_get_skill(self, skill_id)


Player.has_skill = _demo_has_skill
Player.get_skill = _demo_get_skill


class GuanyuStrategyWrapper:
    """包装 AI 的 NormalStrategy：先跑原策略（抑制内建武圣），再触发整军与手动武圣。"""

    def __init__(self, inner, engine=None):
        self._inner = inner
        self.engine = engine

    def __getattr__(self, name):
        return getattr(self._inner, name)

    @property
    def reached_action_limit(self):
        return getattr(self._inner, "reached_action_limit", False)

    def play_phase(self, player, engine):
        prev = getattr(player, "_suppress_wusheng", False)
        player._suppress_wusheng = True
        try:
            self._inner.play_phase(player, engine)
        finally:
            player._suppress_wusheng = prev

        skill_system = engine.skill_system
        # 【整军】出牌阶段限一次，手牌少于体力摸 1 张
        if skill_system and player.skill_used.get("yijue", 0) == 0:
            if player.hand_count < player.hp:
                skill_system.use_skill("yijue", player)

        # 【武圣】红牌当杀（本地口径：按普通攻击范围结算，无方块无距离变体）
        if not player.has_skill(SkillId.WUSHENG):
            return
        from ai.strategy import card_priority

        for _ in range(6):
            if not player.can_use_sha():
                break
            targets = [
                p for p in engine.get_other_players(player)
                if p.is_alive and engine.is_in_attack_range(player, p)
                and not (p.has_skill(SkillId.KONGCHENG) and p.hand_count == 0)
            ]
            if not targets:
                break
            targets.sort(key=lambda p: (p.hp, -p.hand_count))
            red_cards = [c for c in player.hand if c.is_red]
            if not red_cards:
                break
            # 优先转化非杀 / 非桃 / 非闪的低价值红牌；按 card_priority 降序等效升序价值
            red_cards.sort(key=lambda c: (0 if c.name == CardName.SHA else 1, -card_priority(c)))
            placed = False
            for target in targets:
                for card in red_cards:
                    engine.log_event(
                        "skill",
                        f"{player.name} 发动【武圣】，将 {card.display_name} 当【杀】使用",
                        source=player, target=target, card=card,
                    )
                    if engine.combat.use_sha(player, card, [target]):
                        placed = True
                        break
                if placed:
                    break
            if not placed:
                break
            # 无连弩/咆哮时每回合只能出一次杀，循环会在 can_use_sha 处停下
            if not (player.equipment.weapon and player.equipment.weapon.name == CardName.ZHUGENU):
                break


# ---------------------------------------------------------------------------
# 武器效果：DemoCombatSystem（不改引擎仓库，注入 engine.combat）
# 契约见 _scratch/WEAPON_CONTRACT.md。单目标无武器路径逐字等价引擎原 use_sha，
# 保证 test_session 的 state_hash 不变。
# ---------------------------------------------------------------------------
WEAPON_ID_BY_CARD = {
    CardName.HANBING: "hanbing",
    CardName.GUANSHI: "guanshi",
    CardName.QILIN: "qilin",
    CardName.ZHANGBA: "zhangba",
    CardName.FANGTAN: "fangtian",
}

SHA_SUBTYPES = (
    CardSubtype.ATTACK, CardSubtype.FIRE_ATTACK, CardSubtype.THUNDER_ATTACK
)


def _is_attack(primary):
    return (
        primary is not None
        and (str(primary.name) in ("杀", "火杀", "雷杀")
             or primary.subtype in SHA_SUBTYPES)
    )


class DemoCombatSystem(CombatSystem):
    """在引擎 CombatSystem 上插入 5 把武器的 Demo 层效果。"""

    # ---------- 工具 ----------
    def _weapon_id(self, player):
        weapon = player.equipment.weapon
        return WEAPON_ID_BY_CARD.get(str(weapon.name)) if weapon else None

    def _discard_cards(self, player, cards):
        """弃置任意区域的手牌/装备，正确 unequip 并进弃牌堆。"""
        equip = player.equipment.get_all_cards()
        equip_cards = [c for c in cards if c in equip]
        hand_cards = [c for c in cards if c not in equip]
        removed = []
        for card in equip_cards:
            self.ctx.equipment_sys.remove(player, card)
            removed.append(card)
        removed.extend(player.remove_cards(hand_cards))
        self.ctx.deck.discard(removed)
        return removed

    def _ask_weapon(self, player, weapon_id, kind, prompt, options, count, target):
        """通过 handler 询问；AI 同步决策，人类走 session.ask，永不阻塞 AI。"""
        handler = getattr(self.ctx, "request_handler", None)
        if handler is None:
            return False, []
        method_name = "weapon_discard" if kind == "discard" else "weapon_pick"
        method = getattr(handler, method_name, None)
        if method is None:
            return False, []
        # 寒冰剑按目标实际牌数强制弃 min(2, 牌数) 张（不是玩家在 1~2 间自选）
        effective_count = min(count, len(options)) if weapon_id == "hanbing" else count
        result = method(player, weapon_id, prompt, options, effective_count, target)
        if not result or len(result) != 2:
            return False, []
        use, cards = result
        if not use or not cards or len(cards) < effective_count:
            return False, []
        return True, cards[:effective_count]

    # ---------- 闪请求（八卦阵改为手动决定） ----------
    def request_shan(self, player, count=1) -> int:
        """逐字照抄引擎 CombatSystem.request_shan，仅把八卦阵判定改为人类手动决定。"""
        from game.constants import SkillId as _SID
        ctx = self.ctx
        shan_played = 0
        card = None
        for _ in range(count):
            # 八卦阵：AI 沿用引擎自动判定；人类先询问是否发动
            if player.equipment.armor and player.equipment.armor.name == CardName.BAGUA:
                ask = getattr(ctx.request_handler, "ask_bagua", None)
                use_bagua = ask(player) if ask else True
                if use_bagua and self._trigger_bagua(player):
                    shan_played += 1
                    continue
            # 龙胆: 杀当闪
            if player.has_skill(_SID.LONGDAN):
                sha_cards = player.get_cards_by_name(CardName.SHA)
                if sha_cards:
                    if player.is_ai:
                        card = sha_cards[0]
                    else:
                        card = ctx.request_handler.request_skill_card(
                            player, "longdan_as_shan", sha_cards
                        )
                    if card and ctx.respond_with_card(player, card, "shan", _SID.LONGDAN):
                        ctx.log_event(
                            "skill",
                            _t("combat.longdan_as_shan", name=player.name, card=card.display_name),
                        )
                        shan_played += 1
                        continue
            card = ctx.request_handler.request_shan(player)
            if card and ctx.respond_with_card(player, card, "shan"):
                shan_played += 1
            else:
                break
        return shan_played

    # ---------- 杀 ----------
    def use_sha(self, player, card, targets) -> bool:
        return self._resolve_sha(player, card, targets, via_zhangba=False)

    def use_sha_as_cards(self, player, cards, targets, primary=None) -> bool:
        """丈八蛇矛：两张手牌当杀。"""
        cards = list(cards or [])
        primary = primary or cards[0] if cards else None
        if len(cards) != 2 or primary is None:
            self.ctx.log_event("error", "【丈八蛇矛】需要两张手牌")
            return False
        self.ctx.log_event(
            "skill",
            f"{player.name} 发动【丈八蛇矛】，将 {cards[0].display_name} 和 "
            f"{cards[1].display_name} 当【杀】使用",
            source=player,
        )
        return self._resolve_sha(
            player, primary, targets, extra_cards=[c for c in cards if c is not primary],
            via_zhangba=True,
        )

    def _resolve_sha(self, player, primary, targets, *, extra_cards=None, via_zhangba=False) -> bool:
        ctx = self.ctx
        weapon_id = self._weapon_id(player)
        extra_cards = list(extra_cards or [])
        if primary is None:
            ctx.log_event("error", "无效的杀")
            return False

        # 方天画戟：最后一张手牌时可多目标
        if weapon_id == "fangtian" and player.hand_count == 1:
            if len(targets) not in (1, 2):
                ctx.log_event("error", "【方天画戟】只能指定 1 到 2 个目标")
                return False
        elif len(targets) != 1:
            ctx.log_event("error", "无效的目标")
            return False
        if any(t is player for t in targets) or len({t.id for t in targets}) != len(targets):
            ctx.log_event("error", "无效的目标")
            return False
        if not player.can_use_sha():
            ctx.log_event("error", f"{player.name} 本回合已使用过杀")
            return False
        for target in targets:
            if not ctx.is_in_attack_range(player, target):
                ctx.log_event("error", f"目标 {target.name} 不在攻击范围内")
                return False
            if target.has_skill(SkillId.KONGCHENG) and target.hand_count == 0:
                ctx.log_event("skill", f"{target.name} 空城，杀无效")
                return False

        # ===========================================================
        # 以下严格照抄引擎 combat.py:60-150（朱雀/仁王/藤甲/酒/无双/青龙/古锭），
        # 仅插入武器钩子；所有原日志语义保持不变以保证 state_hash 稳定。
        # ===========================================================
        # 武圣可用红色装备牌当杀：若 primary 在装备区，先卸装再消耗
        if primary in player.equipment.get_all_cards():
            ctx.equipment_sys.remove(player, primary)
        else:
            player.remove_card(primary)
        if extra_cards:
            player.remove_cards(extra_cards)

        card_name_i18n = str(primary.name)
        if not via_zhangba and primary.subtype == CardSubtype.FIRE_ATTACK:
            card_name_i18n = _t("card.fire_sha")
            damage_type = "fire"
        elif not via_zhangba and primary.subtype == CardSubtype.THUNDER_ATTACK:
            card_name_i18n = _t("card.thunder_sha")
            damage_type = "thunder"
        else:
            damage_type = "normal"
            if player.equipment.weapon and player.equipment.weapon.name == CardName.ZHUQUEYUSHAN:
                if ctx.request_handler.ask_zhuque_convert(player):
                    damage_type = "fire"
                    card_name_i18n = _t("card.fire_sha")
                    ctx.log_event("equipment", _t("combat.zhuque_convert", name=player.name))

        # 仁王盾（对黑色普通杀）
        armor = targets[0].equipment.armor
        if primary.is_black and damage_type == "normal" and armor \
                and armor.name == CardName.RENWANG:
            ctx.log_event("equipment", _t("combat.renwang_block", name=targets[0].name))
            player.use_sha()
            ctx.deck.discard([primary] + extra_cards)
            return True

        # 藤甲
        if damage_type == "normal" and armor and armor.name == CardName.TENGJIA:
            ctx.log_event("equipment", _t("combat.tengjia_block", name=targets[0].name))
            player.use_sha()
            ctx.deck.discard([primary] + extra_cards)
            return True

        base_damage = 1
        if player.consume_drunk():
            base_damage += 1
            ctx.log_event("effect", _t("combat.drunk_bonus", name=player.name))

        player.use_sha()
        dist = ctx.calculate_distance(player, targets[0])
        type_icon = {"fire": "🔥", "thunder": "⚡"}.get(damage_type, "⚔")
        ctx.log_event(
            "use_card",
            _t(
                "combat.use_sha",
                icon=type_icon,
                player=player.name,
                target="、".join(t.name for t in targets),
                card=card_name_i18n,
                suit=primary.suit.symbol,
                number=primary.number_str,
                distance=dist,
            ),
            source=player, target=targets[0], card=primary,
        )

        required_shan = 2 if player.has_skill(SkillId.WUSHUANG) else 1
        if required_shan > 1:
            ctx.log_event(
                "skill", _t("combat.wushuang_require", name=player.name, count=required_shan)
            )

        for target in targets:
            shan_count = self.request_shan(target, required_shan)
            if shan_count >= required_shan:
                ctx.log_event("dodge", _t("combat.dodge_success", name=target.name))
                if player.equipment.weapon and player.equipment.weapon.name == CardName.QINGLONG:
                    self._trigger_qinglong(player, target)
                # 贯石斧：被闪后弃自己两张牌强制命中
                # 注意：贯石斧自身正装备着，不能把自己弃掉（否则武器效果凭空消失）
                if weapon_id == "guanshi":
                    gf_weapon = player.equipment.weapon
                    options = [c for c in player.get_all_cards() if c is not gf_weapon]
                    use, discard = self._ask_weapon(
                        player, "guanshi", "discard",
                        "是否发动【贯石斧】：弃置两张牌，令此杀仍然生效",
                        options, 2, target,
                    )
                    if use:
                        self._discard_cards(player, discard)
                        ctx.log_event(
                            "equipment",
                            f"{player.name} 发动【贯石斧】，弃置 2 张牌强制命中",
                            source=player, target=target,
                        )
                    else:
                        continue
                else:
                    continue

            damage = base_damage
            # 古锭刀（每个目标分别判断手牌数）
            if player.equipment.weapon and player.equipment.weapon.name == CardName.GUDINGDAO:
                if target.hand_count == 0:
                    damage += 1
                    ctx.log_event(
                        "equipment",
                        _t("combat.gudingdao_bonus", player=player.name, target=target.name),
                    )

            # 寒冰剑：伤害前防止伤害并弃目标两张牌
            if weapon_id == "hanbing":
                options = target.get_all_cards()
                hb_count = min(2, len(options))
                use, discard = self._ask_weapon(
                    player, "hanbing", "discard",
                    f"是否发动【寒冰剑】：防止伤害，改为弃置目标{hb_count}张牌",
                    options, hb_count, target,
                )
                if use:
                    self._discard_cards(target, discard)
                    ctx.log_event(
                        "equipment",
                        f"{player.name} 发动【寒冰剑】，弃置 {target.name} {len(discard)} 张牌",
                        source=player, target=target,
                    )
                    continue

            # 麒麟弓：伤害前弃目标一匹马，伤害照常结算
            if weapon_id == "qilin":
                horses = [c for c in target.equipment.get_all_cards()
                          if c.subtype in (CardSubtype.HORSE_MINUS, CardSubtype.HORSE_PLUS)]
                if horses:
                    use, discard = self._ask_weapon(
                        player, "qilin", "pick",
                        "是否发动【麒麟弓】：弃置目标装备区的一匹马",
                        horses, 1, target,
                    )
                    if use:
                        self._discard_cards(target, discard)
                        ctx.log_event(
                            "equipment",
                            f"{player.name} 发动【麒麟弓】，弃置 {target.name} 的 {discard[0].display_name}",
                            source=player, target=target,
                        )

            ctx.deal_damage(player, target, damage, damage_type)

        ctx.deck.discard([primary] + extra_cards)
        return True


# ---------------------------------------------------------------------------
# DemoTurnManager：人类界张辽突袭分支
# ---------------------------------------------------------------------------
class DemoTurnManager(TurnManager):
    def _execute_draw_phase(self, player):
        if player.is_ai or not player.has_skill(SkillId.TUXI):
            return super()._execute_draw_phase(player)

        engine = self.engine
        if player.skip_draw_phase:
            engine.log_event("phase", i18n.t("turn.draw_skipped"))
            player.skip_draw_phase = False
            return

        engine.log_event("phase", i18n.t("turn.phase_draw"))
        draw_count = 2
        if player.has_skill(SkillId.YINGZI):
            draw_count += 1
            engine.log_event("skill", i18n.t("turn.yingzi", name=player.name))

        handler = getattr(engine, "request_handler", None)
        opponents = [p for p in engine.get_other_players(player) if p.hand_count > 0]
        use_tuxi = bool(opponents and handler and getattr(handler, "session", None)
                        and handler.ask_tuxi(player, draw_count))
        if use_tuxi:
            opp = opponents[0]
            card = opp.hand[engine.rng.randrange(len(opp.hand))]
            opp.remove_card(card)
            player.draw_cards([card])
            engine.log_event(
                "skill",
                i18n.t("skill_msg.tuxi", name=player.name, target=opp.name),
                source=player, target=opp, card=card,
            )
        cards = engine.deck.draw(draw_count - 1 if use_tuxi else draw_count)
        player.draw_cards(cards)
        engine.log_event(
            "draw_cards", i18n.t("resolver.drew_cards", name=player.name, count=len(cards))
        )


# ---------------------------------------------------------------------------
# DemoEngine
# ---------------------------------------------------------------------------
class DemoEngine(GameEngine):
    """对称 1v1：无主公、无奖惩；修复伤害结算顺序；全量可观测日志。"""

    def __init__(self):
        super().__init__()
        self.winner_seat = -1
        self.log_entries = []
        self._first_seat = 0
        self._log_seq = 0
        self._on_log_cb = None
        self.turn_manager = DemoTurnManager(self)

    @property
    def lord_player_index(self):
        """让 next_turn 回到先手座时回合数 +1（对称 1v1 无主公）。"""
        return self._first_seat

    def log_event(self, event_type, message, source=None, target=None, card=None, **extra):
        self._log_seq += 1
        self.log_entries.append({
            "seq": self._log_seq,
            "type": event_type,
            "text": message,
            "source": source.seat if source else None,
            "target": target.seat if target else None,
            "card": card.display_name if card else None,
            "extra": dict(extra),
        })
        super().log_event(event_type, message, source=source, target=target, card=card, **extra)
        if self._on_log_cb:
            self._on_log_cb(self.log_entries[-1])

    def deal_damage(self, source, target, damage, damage_type="normal", _chain_propagating=False):
        """先 take_damage → 记日志 → emit → 濒死 → FINISHED 即停 → 最后传铁索。"""
        if damage <= 0 or not target or not target.is_alive:
            return
        if self.state == GameState.FINISHED:
            return

        damage = self.equipment_sys.modify_damage(target, damage, damage_type)
        old_hp = target.hp
        target.take_damage(damage, source)

        self.log_event(
            "damage",
            i18n.t(
                "game.damage",
                target=target.name,
                source=source.name if source else i18n.t("game.damage_system"),
                damage=damage,
                type="" if damage_type == "normal" else damage_type,
                old_hp=old_hp,
                new_hp=target.hp,
                max_hp=target.max_hp,
            ),
            source=source, target=target,
            damage=damage, old_hp=old_hp, new_hp=target.hp,
            max_hp=target.max_hp, damage_type=damage_type,
        )
        self.event_bus.emit(
            EventType.DAMAGE_INFLICTED,
            source=source, target=target, damage=damage, damage_type=damage_type,
        )
        if source is not None and source is not target:
            for bot in self.ai_bots.values():
                bot.record_behavior(source, "attack", target)

        if target.is_dying:
            self._handle_dying(target, source)
        if self.state == GameState.FINISHED:
            return

        if damage_type in ("fire", "thunder") and target.is_chained and not _chain_propagating:
            target.break_chain()
            for p in self.players:
                if self.state == GameState.FINISHED:
                    break
                if p.is_alive and p != target and p.is_chained:
                    p.break_chain()
                    self.deal_damage(source, p, damage, damage_type, _chain_propagating=True)

    def respond_with_card(self, player, card, response_kind, skill_id=None):
        """濒死求桃时，允许自己用酒自救（酒只能救自己，不能救别人）。

        引擎 RespondAction 只认桃名；这里在酒+濒死+tao 响应时改走 card_resolver.use_jiu。
        """
        if (
            response_kind == "tao"
            and card is not None
            and card.name == CardName.JIU
            and getattr(player, "is_dying", False)
        ):
            return self.card_resolver.use_jiu(player, card)
        return super().respond_with_card(player, card, response_kind, skill_id)

    def _handle_death(self, player, source=None):
        player.die()
        all_cards = player.get_all_cards()
        player.hand.clear()
        player.judge_area.clear()
        player.equipment = type(player.equipment)()
        self.deck.discard(all_cards)
        # 对称 1v1：无杀死反贼摸三张 / 主公杀忠臣弃牌等奖惩
        self.check_game_over()

    def check_game_over(self):
        alive = [p for p in self.players if p.is_alive]
        if len(alive) == 1:
            self.winner_seat = alive[0].seat
            self.winner_identity = (
                Identity.LOYALIST if self.winner_seat == 0 else Identity.REBEL
            )
            self.state = GameState.FINISHED
            try:
                self._finish_match_timing()
            except Exception:
                pass
            return True
        if len(alive) == 0:
            self.winner_seat = -1
            self.winner_identity = None
            self.state = GameState.FINISHED
            return True
        return False


# ---------------------------------------------------------------------------
# 武将池与元数据
# ---------------------------------------------------------------------------
HERO_POOL = [
    "zhangliao", "lvbu", "guanyu", "zhouyu",
    "zhangfei", "sunquan", "zhugeliang",
]
# caocao 奸雄依赖 DAMAGE_INFLICTED 携带 card，当前引擎路径无法满足 → 移出池


def get_hero_meta(engine, hero_id):
    """从 engine.hero_repo 读取武将元数据（纯 dict）。"""
    hero = engine.hero_repo.get_hero(hero_id)
    if hero is None:
        return None
    return {
        "id": hero.id,
        "name": hero.display_name,
        "raw_name": hero.name,
        "kingdom": hero.kingdom.value,
        "max_hp": hero.max_hp,
        "skills": [
            {
                "id": s.id,
                "name": s.display_name,
                "description": s.display_description,
                "type": s.skill_type.value,
            }
            for s in hero.skills
        ],
    }


def init_demo_engine(seed=123, hero_id="zhangliao", enemy_id="lvbu", difficulty="normal"):
    """完整可玩路径初始化，返回 DemoEngine。"""
    engine = DemoEngine()
    engine.setup_game(2, human_player_index=0, seed=seed)

    for p in engine.players:
        p.identity = Identity.LOYALIST if p.seat == 0 else Identity.REBEL

    first = seed % 2
    engine._first_seat = first

    # 界关羽本地技能组替换仓库模板（武圣+整军）
    engine.hero_repo._heroes["guanyu"] = make_guanyu_local_hero(engine)

    engine.choose_heroes({0: hero_id, 1: enemy_id})

    for p in engine.players:
        p.max_hp = p.hero.max_hp
        p.hp = p.max_hp

    engine.start_game()
    engine.set_skill_system(DemoSkillSystem(engine))

    # 武器效果以子类覆盖 engine.combat，不修改引擎仓库本体
    engine.combat = DemoCombatSystem(engine)

    diff = AIDifficulty.NORMAL if difficulty != "hard" else AIDifficulty.HARD
    engine.ai_bots = {1: AIBot(engine.players[1], diff)}
    if engine.players[1].hero and engine.players[1].hero.id == "guanyu":
        engine.ai_bots[1]._strategy = GuanyuStrategyWrapper(
            engine.ai_bots[1]._strategy, engine
        )

    engine.current_player_index = first
    engine.winner_seat = -1
    return engine
