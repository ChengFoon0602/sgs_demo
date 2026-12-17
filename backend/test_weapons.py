# -*- coding: utf-8 -*-
"""武器效果专项测试：直接驱动 DemoCombatSystem / GameSession，覆盖 5 把武器。

运行（cwd=sgs_demo）：
  D:\\桌面文件\\简历\\构建缓存\\spike_sgs_repo\\.venv\\Scripts\\python.exe backend\\test_weapons.py

构造局面通过直接注入装备与手牌（不靠摸牌运气）；武器 effect 只在装备对应
武器时触发。失败抛 AssertionError / 退出码 1；全部通过打印 "WEAPONS PASS"。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.rules_patch import (  # noqa: E402
    init_demo_engine, WEAPON_ID_BY_CARD,
)
from game.card import Card, CardName, CardSuit, CardSubtype, CardType  # noqa: E402

RESULTS = []


def _safe(text):
    return str(text).encode("ascii", "backslashreplace").decode("ascii")


def _new_card(name, subtype, suit=CardSuit.SPADE, number=7, *, ctype=None, **kw):
    return Card(
        id=f"wpn_{name}_{subtype.value}_{number}_{suit.value}",
        name=name,
        card_type=ctype or (CardType.EQUIPMENT if subtype in (
            CardSubtype.WEAPON, CardSubtype.ARMOR,
            CardSubtype.HORSE_MINUS, CardSubtype.HORSE_PLUS,
        ) else CardType.BASIC),
        subtype=subtype,
        suit=suit,
        number=number,
        **kw,
    )


def _setup(weapon_name, *, hero0="zhouyu", hero1="lvbu", seed=123):
    e = init_demo_engine(seed, hero0, hero1)
    p, t = e.players[0], e.players[1]
    weapon = _new_card(weapon_name, CardSubtype.WEAPON, range=5)
    p.equipment.weapon = weapon
    return e, p, t, weapon


def _sha_card(number=7):
    return _new_card(CardName.SHA, CardSubtype.ATTACK, number=number)


def _give(p, *cards):
    p.hand.extend(cards)


def _texts(e):
    return [entry["text"] for entry in e.log_entries]


def _has(e, keyword):
    return any(keyword in text for text in _texts(e))


def _assert(condition, message):
    if not condition:
        raise AssertionError(message)


# ---------------------------------------------------------------------------
# 1. 寒冰剑：伤害前防止伤害、弃目标两张牌；不发动则正常掉血
# ---------------------------------------------------------------------------
def test_hanbing():
    # 发动：目标有 3 张牌，攻击方按 handler 同步决策（目标牌数 >= 2 即发动）
    e, p, t, _ = _setup(CardName.HANBING)
    e.request_handler = _WeaponTestHandler(use_weapon=True)
    hp_before = t.hp
    _give(t, *[_new_card("手牌", CardSubtype.SINGLE_TARGET, number=i) for i in (1, 2, 3)])
    before = len(t.get_all_cards())
    sha = _sha_card()
    _give(p, sha)
    ok = e.combat.use_sha(p, sha, [t])
    _assert(ok, "寒冰剑：杀未成功")
    _assert(t.hp == hp_before, f"寒冰剑发动后目标不应掉血，实际 {hp_before}->{t.hp}")
    discarded = before - len(t.get_all_cards())
    _assert(discarded == 2, f"寒冰剑应弃目标 2 张牌，实际弃 {discarded} 张")
    _assert(_has(e, "寒冰剑"), "寒冰剑：缺少发动日志")

    # 不发动：目标只有 1 张牌（不足 2），走伤害
    e, p, t, _ = _setup(CardName.HANBING)
    e.request_handler = _WeaponTestHandler(use_weapon=False)
    hp_before = t.hp
    _give(t, _new_card("手牌", CardSubtype.SINGLE_TARGET, number=9))
    sha = _sha_card()
    _give(p, sha)
    ok = e.combat.use_sha(p, sha, [t])
    _assert(ok, "寒冰剑不发动路径：杀未成功")
    _assert(t.hp == hp_before - 1, f"寒冰剑不发动应正常掉 1 血：{hp_before}->{t.hp}")

    # 目标只有 1 张牌也可发动：强制弃 1 张（min(2,牌数)），伤害被防止
    e, p, t, _ = _setup(CardName.HANBING)
    e.request_handler = _WeaponTestHandler(use_weapon=True)
    hp_before = t.hp
    t.hand.clear()  # 清空起手牌，构造目标恰好 1 张
    _give(t, _new_card("手牌", CardSubtype.SINGLE_TARGET, number=10))
    before = len(t.get_all_cards())
    sha = _sha_card()
    _give(p, sha)
    ok = e.combat.use_sha(p, sha, [t])
    _assert(ok, "寒冰剑目标1张发动路径：杀未成功")
    _assert(t.hp == hp_before, f"寒冰剑目标1张发动应不掉血，实际 {hp_before}->{t.hp}")
    _assert(before - len(t.get_all_cards()) == 1,
            f"寒冰剑目标仅1张时应弃1张牌，实际弃 {before - len(t.get_all_cards())} 张")
    RESULTS.append("寒冰剑：目标≥2弃2牌/仅1张弃1牌，不掉血；不发动→正常掉血")


# ---------------------------------------------------------------------------
# 2. 贯石斧：杀被闪抵消后弃自己两张牌强制命中
# ---------------------------------------------------------------------------
class _WeaponTestHandler:
    """测试用请求处理器：模拟 handler 的武器同步决策（AI 分支），可控制是否发动。"""
    def __init__(self, *, use_weapon=True):
        self.use_weapon = use_weapon

    def request_shan(self, player):
        shans = player.get_cards_by_name(CardName.SHAN)
        return shans[0] if shans else None

    def request_skill_card(self, player, skill_name, candidates):
        return None

    def weapon_discard(self, player, weapon, prompt, options, count, target=None):
        if not self.use_weapon or len(options) < count:
            return False, []
        return True, options[:count]

    def weapon_pick(self, player, weapon, prompt, options, count, target=None):
        if not self.use_weapon or len(options) < count:
            return False, []
        return True, options[:count]


def test_guanshi():
    e, p, t, _ = _setup(CardName.GUANSHI)
    e.request_handler = _WeaponTestHandler(use_weapon=True)
    _give(t, _new_card(CardName.SHAN, CardSubtype.DODGE, number=12))
    hp_before = t.hp
    # 清空初始手牌，只留注入的两张，确保弃牌一定是它们
    p.hand.clear()
    d1 = _new_card("手牌", CardSubtype.SINGLE_TARGET, number=20)
    d2 = _new_card("手牌", CardSubtype.SINGLE_TARGET, number=21)
    _give(p, d1, d2)
    sha = _sha_card()
    _give(p, sha)
    ok = e.combat.use_sha(p, sha, [t])
    _assert(ok, "贯石斧：杀未成功")
    _assert(t.hp == hp_before - 1, f"贯石斧应强制命中掉 1 血：{hp_before}->{t.hp}")
    _assert(d1 in e.deck.discard_pile and d2 in e.deck.discard_pile,
            "贯石斧：攻击方弃置的两张牌未进弃牌堆")
    _assert(_has(e, "贯石斧"), "贯石斧：缺少发动日志")
    RESULTS.append("贯石斧：杀被闪→弃2牌强制命中（目标掉血）")


# ---------------------------------------------------------------------------
# 3. 麒麟弓：造成伤害时弃目标一匹马，伤害照常结算
# ---------------------------------------------------------------------------
def test_qilin():
    e, p, t, _ = _setup(CardName.QILIN)
    e.request_handler = _WeaponTestHandler(use_weapon=True)
    horse = _new_card("的卢", CardSubtype.HORSE_PLUS)
    t.equipment.horse_plus = horse
    _give(t, _new_card("手牌", CardSubtype.SINGLE_TARGET, number=5))
    hp_before = t.hp
    sha = _sha_card()
    _give(p, sha)
    ok = e.combat.use_sha(p, sha, [t])
    _assert(ok, "麒麟弓：杀未成功")
    _assert(t.equipment.horse_plus is None, "麒麟弓：目标马未被弃")
    _assert(horse in e.deck.discard_pile, "麒麟弓：弃掉的马未进弃牌堆")
    _assert(t.hp == hp_before - 1, f"麒麟弓：伤害应照常结算：{hp_before}->{t.hp}")
    _assert(_has(e, "麒麟弓"), "麒麟弓：缺少发动日志")
    RESULTS.append("麒麟弓：造成伤害→目标马被弃且照常掉血")


# ---------------------------------------------------------------------------
# 4. 丈八蛇矛：两张手牌当杀成功
# ---------------------------------------------------------------------------
def test_zhangba():
    e, p, t, _ = _setup(CardName.ZHANGBA)
    e.request_handler = _WeaponTestHandler(use_weapon=True)
    hp_before = t.hp
    c1 = _new_card("手牌", CardSubtype.SINGLE_TARGET, suit=CardSuit.HEART, number=3)
    c2 = _new_card("手牌", CardSubtype.SINGLE_TARGET, suit=CardSuit.CLUB, number=4)
    _give(p, c1, c2)
    ok = e.combat.use_sha_as_cards(p, [c1, c2], [t])
    _assert(ok, "丈八蛇矛：两牌当杀失败")
    _assert(t.hp == hp_before - 1, f"丈八蛇矛：目标应掉 1 血：{hp_before}->{t.hp}")
    _assert(c1 not in p.hand and c2 not in p.hand, "丈八蛇矛：两张牌未消耗")
    _assert(_has(e, "丈八蛇矛"), "丈八蛇矛：缺少发动日志")

    # compute_legal 标出 via_zhangba（新局面，避免本回合杀已使用）
    from backend.game_session import GameSession
    e2, p2, _, _ = _setup(CardName.ZHANGBA)
    _give(p2, _new_card("手牌", CardSubtype.SINGLE_TARGET, number=6),
          _new_card("手牌", CardSubtype.SINGLE_TARGET, number=8))
    fake = GameSession.__new__(GameSession)
    fake.engine = e2
    legal = GameSession.compute_legal(fake, p2)
    flagged = [info for info in legal["cards"].values() if info.get("via_zhangba")]
    _assert(flagged, "丈八蛇矛：compute_legal 未标出 via_zhangba")

    # 关键回归：装备丈八时，桃/酒仍按原牌型对自己使用，不能被 via_zhangba 覆盖成"选对方当杀"
    tao = _new_card("桃", CardSubtype.SINGLE_TARGET, suit=CardSuit.HEART, number=4)
    tao.name = CardName.TAO
    jiu = _new_card("酒", CardSubtype.ALCOHOL, suit=CardSuit.DIAMOND, number=3)
    jiu.name = CardName.JIU
    p2.hp = p2.max_hp - 1  # 让桃可用
    _give(p2, tao, jiu)
    legal2 = GameSession.compute_legal(fake, p2)
    for label, card in (("桃", tao), ("酒", jiu)):
        info = legal2["cards"].get(card.id)
        _assert(info is not None, f"丈八时{label}缺失合法性")
        _assert(info["target_mode"] == "none",
                f"丈八时{label}应动画对自己使用(target_mode=none)，实际 {info['target_mode']}")
        _assert(info["target_sets"] == [[]],
                f"丈八时{label}的 target_sets 应为 [[]]（无目标），实际 {info['target_sets']}")
    RESULTS.append("丈八蛇矛：两牌当杀成功 + via_zhangba 标记 + 桃/酒仍对自己使用")


# ---------------------------------------------------------------------------
# 5. 方天画戟：最后一张手牌多目标 target_sets + use_sha 支持多目标依次结算
# ---------------------------------------------------------------------------
def test_fangtian():
    # 1v1 只有一个对手：验证 compute_legal 在最后一张杀时给出 multi（单目标集合）
    e, p, t, _ = _setup(CardName.FANGTAN)
    e.request_handler = _WeaponTestHandler(use_weapon=True)
    sha = _sha_card()
    p.hand.clear()
    _give(p, sha)
    from backend.game_session import GameSession
    fake = GameSession.__new__(GameSession)
    fake.engine = e
    legal = GameSession.compute_legal(fake, p)
    info = legal["cards"][sha.id]
    _assert(info["target_mode"] == "multi", "方天画戟：最后一张杀应为 multi 模式")
    _assert(info["min_targets"] == 1 and info["max_targets"] == 2,
            "方天画戟：min/max targets 应为 1/2")
    _assert(info["target_sets"] == [[t.seat]], "方天画戟：1v1 目标集合应退化为单目标")

    # use_sha 多目标代码路径：构造 3 人临时局面，验证卡牌只消耗一次且依次掉血
    third = _new_card("旁观", CardSubtype.SINGLE_TARGET)
    third_player = type(t)(id="tmp3", seat=2, name="临时角色", is_ai=True)
    third_player.hero = t.hero
    third_player.hp = third_player.max_hp = 3
    third_player.identity = t.identity
    e.players.append(third_player)
    hp_t, hp_3 = t.hp, third_player.hp
    ok = e.combat.use_sha(p, sha, [t, third_player])
    _assert(ok, "方天画戟：多目标杀失败")
    _assert(t.hp == hp_t - 1 and third_player.hp == hp_3 - 1,
            "方天画戟：多目标应依次各掉 1 血")
    _assert(sha not in p.hand and sha in e.deck.discard_pile,
            "方天画戟：卡牌应只消耗一次并进弃牌堆")
    RESULTS.append("方天画戟：最后一张杀 multi 目标集，use_sha 多目标依次结算")


def test_session_regression():
    """现有 test_session 仍 PASS 且 state_hash 不变。"""
    import hashlib
    import subprocess
    proc = subprocess.run(
        [sys.executable, "backend/test_session.py"],
        cwd=str(Path(__file__).resolve().parents[1]),
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    _assert(proc.returncode == 0 and "PASS" in proc.stdout,
            f"test_session 未 PASS：{proc.stdout[-500:]} {proc.stderr[-500:]}")
    expected = "d80d2c21f31ec036d60db24ea0fcfcec"
    _assert(expected in proc.stdout,
            f"state_hash 不是基线 {expected}：{proc.stdout[-500:]}")
    RESULTS.append("test_session：PASS，state_hash=d80d2c21f31ec036d60db24ea0fcfcec")


def main():
    test_hanbing()
    test_guanshi()
    test_qilin()
    test_zhangba()
    test_fangtian()
    test_session_regression()
    for line in RESULTS:
        print(f"[OK] {_safe(line)}")
    print("WEAPONS PASS")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"WEAPONS FAIL: {exc}")
        raise SystemExit(1)
