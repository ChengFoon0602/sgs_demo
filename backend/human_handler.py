# -*- coding: utf-8 -*-
"""人类玩家请求处理器。

所有 request_handler 方法：AI 走引擎 DefaultRequestHandler 的同步分支；
人类走 GameSession.ask() 阻塞，等前端 / 脚本策略提交答案后返回。

答案通过 card_id 在 self._last_options 中查回真实 Card 对象。
权威设计见 HANDOFF.md §8.2。
"""
from __future__ import annotations

from game.card import CardName, CardSuit
from game.request_handler import DefaultRequestHandler


def _card_payload(card, *, back=False):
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
        "back": back,
    }


class BlockingRequestHandler(DefaultRequestHandler):
    def __init__(self, engine, session):
        super().__init__(engine)
        self.session = session
        self._last_options = {}

    # ---------- 内部工具 ----------
    def _is_human(self, player):
        return player is not None and player.seat == self.session.human_seat

    def _ask(self, payload, candidates):
        """阻塞等待答案，返回 (answer, card_map)。"""
        self._last_options = {c.id: c for c in candidates}
        payload = dict(payload)
        payload["options"] = [_card_payload(c, back=payload.pop("_back", False)) for c in candidates]
        ans = self.session.ask(payload)
        return ans, self._last_options

    @staticmethod
    def _card_from(ans, card_map):
        if not ans or ans.get("cancel"):
            return None
        cid = ans.get("card_id")
        return card_map.get(cid) if cid is not None else None

    @staticmethod
    def _confirm_value(ans, default=False):
        """前端 confirm 类可能用 value/use/pass/yes 任一布尔键。"""
        if not ans or ans.get("cancel"):
            return default
        for key in ("value", "use", "yes", "result", "confirmed"):
            if key in ans:
                v = ans[key]
                if isinstance(v, str):
                    return v.strip().lower() in ("true", "1", "yes", "y", "on")
                return bool(v)
        if ans.get("pass"):
            return not default
        return default

    @staticmethod
    def _suit_value(ans, default="spade"):
        """前端可能用 suit / value / suit_value 传花色（英文值）。"""
        if not ans or ans.get("cancel"):
            return default
        for key in ("suit", "suit_value", "value"):
            if key in ans and ans[key] is not None:
                return ans[key]
        return default

    # ---------- 出闪 ----------
    def request_shan(self, player):
        if not self._is_human(player):
            return super().request_shan(player)
        cards = player.get_cards_by_name(CardName.SHAN)
        ans, cmap = self._ask({"type": "respond", "kind": "shan", "prompt": "请选择【闪】"}, cards)
        return self._card_from(ans, cmap)

    # ---------- 出杀 ----------
    def request_sha(self, player):
        if not self._is_human(player):
            return super().request_sha(player)
        cards = player.get_cards_by_name(CardName.SHA)
        # 武圣红牌也可当杀打出（combat.request_sha 走 request_skill_card 分支；
        # 此处兜底保留红牌选项，Engine 的 RespondAction 按 skill_id=WUSHENG 校验）
        ans, cmap = self._ask({"type": "respond", "kind": "sha", "prompt": "请选择【杀】"}, cards)
        return self._card_from(ans, cmap)

    # ---------- 出桃 ----------
    def request_tao(self, savior, dying):
        if not self._is_human(savior):
            return super().request_tao(savior, dying)
        cards = savior.get_cards_by_name(CardName.TAO)
        self_save = savior is dying
        if self_save:
            # 濒死自救：有酒也可当【桃】用（酒只能救自己，不能救别人）
            jiu = savior.get_cards_by_name(CardName.JIU)
            cards = cards + jiu
            prompt = "你濒死（HP {}），是否使用【桃】或【酒】自救".format(dying.hp)
        else:
            prompt = "{} 濒死（HP {}），是否使用【桃】".format(dying.name, dying.hp)
        ans, cmap = self._ask(
            {
                "type": "respond", "kind": "tao",
                "prompt": prompt,
                "dying_seat": dying.seat, "dying_hp": dying.hp,
            },
            cards,
        )
        return self._card_from(ans, cmap)

    # ---------- 无懈可击 ----------
    def request_wuxie(self, responder, trick_card, source, target, is_cancelled):
        if not self._is_human(responder):
            return super().request_wuxie(responder, trick_card, source, target, is_cancelled)
        cards = responder.get_cards_by_name(CardName.WUXIE)
        ans, cmap = self._ask(
            {
                "type": "respond", "kind": "wuxie",
                "prompt": f"是否使用【无懈可击】抵消 {source.name} 的【{trick_card.name}】",
                "trick": trick_card.name, "source_seat": source.seat,
                "target_seat": target.seat if target else None, "is_cancelled": is_cancelled,
            },
            cards,
        )
        return self._card_from(ans, cmap)

    # ---------- 过河 / 顺手选牌 ----------
    def choose_card_from_player(self, chooser, target):
        if not self._is_human(chooser):
            return super().choose_card_from_player(chooser, target)
        cards = target.get_all_cards()
        ans, cmap = self._ask(
            {"type": "choose_card", "prompt": f"选择 {target.name} 的一张牌", "target_seat": target.seat},
            cards,
        )
        return self._card_from(ans, cmap)

    # ---------- 火攻展示 ----------
    def choose_card_to_show(self, player):
        if not self._is_human(player):
            return super().choose_card_to_show(player)
        cards = list(player.hand)
        ans, cmap = self._ask(
            {"type": "show_card", "prompt": "选择一张手牌展示（火攻）"}, cards
        )
        return self._card_from(ans, cmap)

    # ---------- 火攻弃同花色 ----------
    def choose_card_to_discard_for_huogong(self, player, suit):
        if not self._is_human(player):
            return super().choose_card_to_discard_for_huogong(player, suit)
        cards = [c for c in player.hand if c.suit == suit]
        ans, cmap = self._ask(
            {
                "type": "huogong_discard", "suit": suit.value,
                "prompt": f"弃置一张【{suit.symbol}】花色的手牌（火攻）",
            },
            cards,
        )
        return self._card_from(ans, cmap)

    # ---------- 选择花色（反间） ----------
    def choose_suit(self, player):
        if not self._is_human(player):
            return super().choose_suit(player)
        suits = list(CardSuit)
        self._last_options = {}
        payload = {
            "type": "suit", "prompt": "选择一种花色（反间）",
            "options": [{"value": s.value, "symbol": s.symbol} for s in suits],
        }
        ans = self.session.ask(payload)
        value = self._suit_value(ans, "spade")
        try:
            return CardSuit(value)
        except ValueError:
            return CardSuit.SPADE

    # ---------- 观星 ----------
    def guanxing_selection(self, player, cards):
        if not self._is_human(player):
            return super().guanxing_selection(player, cards)
        ans, cmap = self._ask(
            {"type": "guanxing", "prompt": "观星：排列牌堆顶/底（top 按期望摸牌顺序）"}, cards
        )
        if not ans or ans.get("cancel"):
            half = len(cards) // 2
            return cards[: half + 1], cards[half + 1 :]
        top_ids = ans.get("top_ids") or ans.get("order") or []
        bottom_ids = ans.get("bottom_ids") or []
        if not top_ids and not bottom_ids and ans.get("cancel"):
            half = len(cards) // 2
            return cards[: half + 1], cards[half + 1 :]
        top = [cmap[cid] for cid in top_ids if cid in cmap]
        bottom = [cmap[cid] for cid in bottom_ids if cid in cmap]
        seen = set(top_ids) | set(bottom_ids)
        for c in cards:
            if c.id not in seen:
                top.append(c)
        return top, bottom

    # ---------- 朱雀羽扇 ----------
    def ask_zhuque_convert(self, player):
        if not self._is_human(player):
            return super().ask_zhuque_convert(player)
        ans = self.session.ask(
            {"type": "confirm", "prompt": "是否发动朱雀羽扇将【杀】转为【火杀】", "options": [True, False]}
        )
        return self._confirm_value(ans, False)

    # ---------- 主公技：1v1 无 ----------
    def ask_for_jijiang(self, player):
        if not self._is_human(player):
            return super().ask_for_jijiang(player)
        return None

    def ask_for_hujia(self, player):
        if not self._is_human(player):
            return super().ask_for_hujia(player)
        return None

    # ---------- 技能选牌（武圣响应等） ----------
    def request_skill_card(self, player, skill_name, candidates):
        if not self._is_human(player):
            return super().request_skill_card(player, skill_name, candidates)
        ans, cmap = self._ask(
            {"type": "skill_card", "skill": skill_name, "prompt": f"为【{skill_name}】选择一张牌"},
            candidates,
        )
        return self._card_from(ans, cmap)

    # ---------- 突袭（Demo 新增） ----------
    def ask_tuxi(self, player, draw_count):
        if not self._is_human(player):
            return True  # AI 由 TurnManager._try_trigger_tuxi 自行处理，此处不会调用
        ans = self.session.ask(
            {
                "type": "confirm",
                "prompt": "是否发动【突袭】：少摸 1 张，获得对方 1 张手牌（本回合摸牌数 {}）".format(draw_count),
                "options": [True, False],
            }
        )
        return self._confirm_value(ans, False)

    # ---------- 武器效果（寒冰剑 / 贯石斧 / 麒麟弓） ----------
    def _ask_weapon_action(self, player, weapon, prompt, options, count, target, kind, owner=None):
        """构造 pending，人类阻塞询问；AI 同步取最低价值的前 count 张。"""
        from game.player import EquipmentSlot

        owner = owner or player

        def zone_of(card):
            equip = owner.equipment
            for slot in EquipmentSlot:
                if getattr(equip, slot.value, None) is card:
                    return slot.value
            return "hand"

        opt_payload = []
        for c in options:
            item = _card_payload(c)
            item["zone"] = zone_of(c)
            opt_payload.append(item)

        if not player.is_ai and self._is_human(player):
            if not options:
                return False, []
            ans = self.session.ask({
                "type": kind,
                "weapon": weapon,
                "prompt": prompt,
                "count": count,
                "available": len(options),
                "options": opt_payload,
                "player_seat": player.seat,
                "target_seat": target.seat if target else None,
                "can_pass": True,
            })
            if not ans or ans.get("cancel"):
                return False, []
            # 只有显式 action.type="weapon" 才算确认，避免其它 pending 的答案误触武器
            use = ans.get("type") == "weapon" and self._confirm_value(ans, False)
            if not use:
                return False, []
            ids = set(ans.get("card_ids") or [])
            cards = [c for c in options if c.id in ids]
            if len(cards) < count:
                return False, []
            return True, cards[:count]

        # AI 或无需询问的玩家：牌数足够就发动，取前 count 张（手牌优先）
        ordered = sorted(options, key=lambda c: (zone_of(c) != "hand", str(c.id)))
        if len(ordered) < count:
            return False, []
        return True, ordered[:count]

    def weapon_discard(self, player, weapon, prompt, options, count, target=None):
        # 寒冰剑弃目标牌（owner=target），贯石斧弃自己牌（owner=player）。
        # 寒冰剑「依次弃置其两张牌」是上限：按目标实际牌数强制弃 min(2, 牌数) 张，
        # 不是让玩家在 1~2 之间选；目标 0 张则无从发动。
        owner = target if weapon == "hanbing" else player
        if weapon == "hanbing":
            count = min(count, len(options))
        return self._ask_weapon_action(player, weapon, prompt, options, count, target,
                                       "weapon_discard", owner=owner)

    def ask_bagua(self, player):
        """八卦阵：AI 自动判定；人类弹「是否发动」确认窗。"""
        if not self._is_human(player):
            return True
        ans = self.session.ask({
            "type": "confirm_bagua",
            "weapon": "bagua",
            "prompt": "是否发动【八卦阵】判定？（红色判定牌视为打出【闪】）",
            "can_pass": True,
        })
        if not ans or ans.get("cancel"):
            return False
        return self._confirm_value(ans, False)

    def weapon_pick(self, player, weapon, prompt, options, count, target=None):
        return self._ask_weapon_action(player, weapon, prompt, options, count, target,
                                       "weapon_pick", owner=target or player)
