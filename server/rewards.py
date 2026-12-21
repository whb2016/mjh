# -*- coding: utf-8 -*-
"""Reward granting helpers shared by gameplay handlers (tasks, dungeons, lottery...)."""
import logging
import random
import re
import time

from mjdata import GAME

log = logging.getLogger("mj.rewards")

FACTION_NAMES = {"义侠": 1, "豪侠": 2, "情侠": 3, "群侠": 4}
CN_NUM = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
EQUIP_TYPE_BY_NAME = {"武器": 1, "防具": 2, "灵兽": 3, "坐骑": 3, "书": 4}

# item names that differ between drop names and item_info.xml
_EXTRA_ITEM_ALIASES = {
    "大行动力丹药": 102, "行动力丹(大)": 102, "行动力丹（大）": 102, "行动丹(大)": 102,
    "行动丹(小)": 101, "行动力丹(小)": 101,
    "体力大还丹": 103, "转生丹": 109, "合成石": 113, "造化丹": 115,
    "混元丹": 280, "精华": 121, "转生晶石": 123, "转盘礼券": 114, "刷新令": 120,
    "小喇叭": 108, "侠客兑换令": 125, "装备兑换令": 126, "兑换符": 133,
    "巧克力": 119, "魔教召唤符": 122, "改名令": 116, "帮会改名令": 117,
    "免战牌(小)": 110, "免战牌": 110, "免战牌(大)": 111, "归隐令": 112, "银票(小)": 106, "银票(大)": 107,
    "超五星武器碎片": 3001, "超五星防具碎片": 3002, "超五星灵兽碎片": 3003,
    "四星武器碎片": 2001, "四星防具碎片": 2002, "四星灵兽碎片": 2003,
    "五星武器碎片": 2004, "五星防具碎片": 2005, "五星灵兽碎片": 2006,
}


# strengthening-material / debug cards that live in the card tables but are
# never part of random reward pools (e.g. 武将狗粮1W一个, 装备狗粮1W一个, 测试用武器/防具)
_FODDER_IDS = (9998, 9999, 10000, 10001)


def _pick_knight(star=None, faction=None, min_star=False, exclude_faction=None):
    cands = []
    for k in GAME.knights.values():
        # reincarnate_code == 0 marks NPC / monster knights that are never
        # meant to be owned by players; they have no card UI and render blank.
        if int(k.get("reincarnate_code") or 0) <= 0:
            continue
        if k["id"] in _FODDER_IDS:
            continue
        s = k.get("star") or 1
        if star is not None:
            if min_star:
                if s < star:
                    continue
            elif s != star:
                continue
        if faction is not None and k.get("faction") != faction:
            continue
        if exclude_faction is not None and k.get("faction") == exclude_faction:
            continue
        if k.get("min_level", 1) > 1:
            continue
        cands.append(k)
    return random.choice(cands) if cands else None


def _pick_equipment(eq_type=None, star=None, min_star=False):
    cands = []
    for e in GAME.equipment.values():
        if e["id"] in _FODDER_IDS:
            continue
        s = e.get("star") or 1
        if eq_type is not None and e.get("type") != eq_type:
            continue
        if star is not None:
            if min_star:
                if s < star:
                    continue
            elif s != star:
                continue
        if e.get("min_level", 1) > 1:
            continue
        cands.append(e)
    return random.choice(cands) if cands else None


def item_id_by_name(name):
    name = (name or "").strip()
    if not name:
        return 0
    if name in _EXTRA_ITEM_ALIASES:
        return _EXTRA_ITEM_ALIASES[name]
    if name in GAME.items_by_name:
        return GAME.items_by_name[name]
    # "四星义侠侠客碎片" -> "四星义侠碎片"; "超五豪侠侠客碎片" -> "超五豪侠碎片"
    for alt in (name.replace("侠客碎片", "碎片"), name.replace("超五", "超五星").replace("侠客碎片", "碎片")):
        if alt in GAME.items_by_name:
            return GAME.items_by_name[alt]
        if alt in _EXTRA_ITEM_ALIASES:
            return _EXTRA_ITEM_ALIASES[alt]
    return 0


def grant_item(store, role_id, item_id, count=1):
    if item_id and count > 0 and item_id in GAME.items:
        return store.add_item(role_id, item_id, int(count))
    return 0


def grant_silver(store, role_id, amount):
    if amount <= 0:
        return
    r = store.get_role(role_id)
    if r:
        store.update_role_fields(role_id, unsafe_money=r["unsafe_money"] + int(amount))


def grant_safe_silver(store, role_id, amount):
    if amount <= 0:
        return
    r = store.get_role(role_id)
    if r:
        store.update_role_fields(role_id, safe_money=r["safe_money"] + int(amount))


def grant_gold(store, role_id, amount):
    if amount <= 0:
        return
    r = store.get_role(role_id)
    if r:
        store.update_role_fields(role_id, presented_gold=r["presented_gold"] + int(amount))


def add_knight(store, role_id, knight_info_id, level=None, star=None):
    info = GAME.knights.get(knight_info_id)
    if not info:
        return 0
    lv = int(level or info.get("min_level", 1) or 1)
    return store.add_card(role_id, 0, knight_info_id, level=lv, exp=0, skill_info_id=0,
                          advance=0, advance_exp=0, init_star=int(star or info.get("star", 1) or 1))


def add_equipment(store, role_id, equipment_info_id, level=None, star=None):
    info = GAME.equipment.get(equipment_info_id)
    if not info:
        return 0
    lv = int(level or info.get("min_level", 1) or 1)
    return store.add_card(role_id, 1, equipment_info_id, level=lv, exp=0, skill_info_id=0,
                          advance=0, advance_exp=0, init_star=int(star or info.get("star", 1) or 1))


def grant_card(store, role_id, kind, xml_id, level=None, star=None):
    if kind == 0:
        return add_knight(store, role_id, xml_id, level, star)
    return add_equipment(store, role_id, xml_id, level, star)


def _grant_chest(store, role_id, name, count, out, exclude_faction=None):
    """Grants `count` treasure chests described by drop name, e.g. 三星武器宝箱."""
    m = re.search(r"([一二三四五六七八九十\d]+)星(超?)([^\s，,（(]*)", name)
    star = None
    if m:
        s = m.group(1)
        star = int(s) if s.isdigit() else CN_NUM.get(s, 1)
        if m.group(2) == "超":
            star = 6
    faction = None
    for fn, fid in FACTION_NAMES.items():
        if fn in name:
            faction = fid
            break
    min_star = bool(star and star <= 5 and ("宝箱" in name)) and star in (4, 5) and (
        "必出" in name or "宝箱" in name) and False
    # Chests named "X星Y宝箱" conventionally yield exactly X-star (or better) cards.
    is_knight = ("侠客" in name) or (m and not any(t in name for t in ("武器", "防具", "灵兽", "坐骑")))
    eq_type = None
    for tn, tid in EQUIP_TYPE_BY_NAME.items():
        if tn in name:
            eq_type = tid
            break
    for _ in range(max(1, count)):
        if is_knight and eq_type is None:
            k = _pick_knight(star=star, faction=faction, exclude_faction=exclude_faction)
            if k:
                cid = add_knight(store, role_id, k["id"], level=int(k.get("min_level", 1) or 1))
                if cid:
                    card = store.get_card(role_id, cid)
                    out.append(("card", 0, cid, card["xml_id"]))
                continue
        # equipment chest (default)
        e = _pick_equipment(eq_type=eq_type, star=star)
        if not e and star is not None:
            e = _pick_equipment(eq_type=eq_type, star=star, min_star=True)
        if e:
            cid = add_equipment(store, role_id, e["id"], level=int(e.get("min_level", 1) or 1))
            if cid:
                card = store.get_card(role_id, cid)
                out.append(("card", 1, cid, card["xml_id"]))


# Tutorial drops (drop_info.xml only carries a prose name for them; the original
# server hands out fixed contents that the new-player guide relies on):
#   1001 新手引导三星固定侠客掉落   -> fixed 3-star knight ("高级侠客卡牌")
#   1002 新手引导1、2星侠客掉落      -> one 1-2 star knight (strengthen material)
#   1003 新手引导假人比武固定发放    -> silver for the dummy 比武 (exp is added by on_Guide)
#   1004 新手引导假人夺宝固定发放    -> 《游龙神掌》残卷一
TUTORIAL_DROP_FIXED_KNIGHT = 93                  # 郭傲宇 (3星, 义侠)
TUTORIAL_DROP_LOW_KNIGHTS = tuple(range(1, 89))  # 1星 1-49 / 2星 50-88
TUTORIAL_DROP_PLUNDER_SILVER = 50
TUTORIAL_DROP_PT_FRAGMENT = 213                  # 《游龙神掌》残卷一
TUTORIAL_DROP_TASK_CHEST = 5                     # 任务宝箱掉落


def grant_tutorial_drop(store, role_id, drop_id, count, out):
    """Handles the tutorial-only drops 5 and 1001-1004. Returns True when handled."""
    n = max(1, int(count or 1))
    if drop_id == TUTORIAL_DROP_TASK_CHEST:
        # The task chest always yields an item: the guide's getAwardClose step
        # (13/26) needs the award popup, which the client only opens for a
        # card or an item.
        for _ in range(n):
            iid, cnt = random.choice(_FALLBACK_ITEMS)
            inst = grant_item(store, role_id, iid, cnt)
            out.append(("item", iid, cnt, inst))
        return True
    if drop_id == 1001:
        for _ in range(n):
            cid = add_knight(store, role_id, TUTORIAL_DROP_FIXED_KNIGHT)
            if cid:
                out.append(("card", 0, cid, TUTORIAL_DROP_FIXED_KNIGHT))
        return True
    if drop_id == 1002:
        for _ in range(n):
            kid = random.choice(TUTORIAL_DROP_LOW_KNIGHTS)
            cid = add_knight(store, role_id, kid)
            if cid:
                out.append(("card", 0, cid, kid))
        return True
    if drop_id == 1003:
        amt = TUTORIAL_DROP_PLUNDER_SILVER * n
        grant_silver(store, role_id, amt)
        out.append(("silver", amt))
        return True
    if drop_id == 1004:
        for _ in range(n):
            inst = grant_item(store, role_id, TUTORIAL_DROP_PT_FRAGMENT, 1)
            out.append(("item", TUTORIAL_DROP_PT_FRAGMENT, 1, inst))
        return True
    return False


def grant_drop(store, role_id, drop_id, count=1):
    """Grants the contents described by drop_info.xml entry `drop_id`.

    Returns a list of tuples describing what was granted:
      ("item", item_id, count) / ("silver", amount) / ("gold", amount)
      ("card", kind, card_id, xml_id) / ("energy", amount) / ("physical", amount)
    """
    did = int(drop_id or 0)
    name = GAME.drops.get(did)
    out = []
    if grant_tutorial_drop(store, role_id, did, count, out):
        return out
    if not name:
        return out
    grant_by_text(store, role_id, name, count, out)
    if not out and any(k in name for k in ("掉落", "宝箱", "怪", "福袋")):
        _grant_fallback_drop(store, role_id, did, count, out)
    return out


_FALLBACK_ITEMS = (
    (106, 1),   # 银票(小)
    (101, 1),   # 行动丹(小)
    (103, 1),   # 体力大还丹
    (109, 1),   # 转生丹
    (113, 1),   # 合成石
    (115, 1),   # 造化丹
)


def _grant_fallback_drop(store, role_id, drop_id, count, out):
    """Generic drop tables whose contents are only described in Chinese prose."""
    for _ in range(max(1, count)):
        roll = random.random()
        if roll < 0.35:
            amt = random.randint(1, 3) * 50
            grant_silver(store, role_id, amt)
            out.append(("silver", amt))
        elif roll < 0.75:
            iid, cnt = random.choice(_FALLBACK_ITEMS)
            inst = grant_item(store, role_id, iid, cnt)
            out.append(("item", iid, cnt, inst))
        else:
            # a random 1-3 star knight or equipment shard
            frags = [1001, 1002, 1003, 1008, 2001, 2002, 2003, 2004, 2005, 2006]
            iid = random.choice(frags)
            inst = grant_item(store, role_id, iid, 1)
            out.append(("item", iid, 1, inst))


def grant_by_text(store, role_id, raw_name, count=1, out=None):
    out = out if out is not None else []
    name = (raw_name or "").strip()
    if not name:
        return out
    # strip trailing "*N"
    num = None
    m = re.search(r"\*(\d+)\s*$", name)
    if m:
        num = int(m.group(1))
        name = name[:m.start()].strip()
    if num is None:
        m = re.search(r"(\d+)个", name)
        if m:
            num = int(m.group(1))
    total = (num if num is not None else 1) * max(1, int(count))
    # flags parsed from the full prose before suffix stripping removes them
    excl_faction = 4 if "不出群侠" in name else None
    if "随机老超5星" in name:
        pool = [k for k in OLD_SUPER5_KNIGHTS if k in GAME.knights]
        for _ in range(total):
            if pool:
                kid = random.choice(pool)
                cid = add_knight(store, role_id, kid)
                if cid:
                    out.append(("card", 0, cid, kid))
        return out
    # remove explanatory suffix like "（概率获得）" or "-gift专用"
    core = re.split(r"[（(]|-{1,2}", name)[0].strip()
    if not core:
        return out
    if _grant_text_one(store, role_id, core, total, out, excl_faction):
        return out
    # Prose drop names such as "活动，首充掉落黄裳" / "3星武器，莫邪剑" /
    # "活动奖励，四星侠客": retry with the comma separated segments (reversed so
    # the concrete reward name wins over the category prefix).
    for part in reversed(re.split(r"[，,、]", core)):
        part = part.strip()
        if not part or part == core:
            continue
        cands = [part]
        if "掉落" in part:
            cands.append(part.split("掉落")[-1].strip())
        for cand in cands:
            if cand and cand != core and _grant_text_one(store, role_id, cand, total, out, excl_faction):
                return out
    log.debug("grant_by_text: unresolved reward %r", raw_name)
    return out


OLD_SUPER5_KNIGHTS = (4112, 1001, 163, 168)  # 荃女王 / 斗酒圣僧 / 杨情天 / 段唯情


def _grant_text_one(store, role_id, core, total, out, excl_faction=None):
    """Grants one reward described by the plain text `core`. Returns True if handled."""
    if "银两" in core:
        grant_silver(store, role_id, total)
        out.append(("silver", total))
        return True
    if "元宝" in core:
        grant_gold(store, role_id, total)
        out.append(("gold", total))
        return True
    if "行动力" in core or "行动丹" in core or "精力" in core:
        item = 102 if ("大" in core) else 101
        inst = grant_item(store, role_id, item, total)
        out.append(("item", item, total, inst))
        return True
    if "体力" in core:
        inst = grant_item(store, role_id, 103, total)
        out.append(("item", 103, total, inst))
        return True
    if "秘籍残卷" in core or "秘籍全本" in core:
        books = [i for i in GAME.items.values() if i.get("type") == 8]
        for _ in range(total):
            if books:
                b = random.choice(books)
                inst = grant_item(store, role_id, b["id"], 1)
                out.append(("item", b["id"], 1, inst))
        return True
    # named knight (exact name)
    if core in GAME.knights_by_name and "碎片" not in core and "宝箱" not in core:
        kid = GAME.knights_by_name[core]
        for _ in range(max(1, total)):
            cid = add_knight(store, role_id, kid)
            if cid:
                out.append(("card", 0, cid, kid))
        return True
    # equipment by exact name
    for e in GAME.equipment.values():
        if e.get("name") == core:
            for _ in range(total):
                cid = add_equipment(store, role_id, e["id"])
                if cid:
                    out.append(("card", 1, cid, e["id"]))
            return True
    # star category: "3星侠客", "四星武器", "四星灵兽", "五星群侠"
    mcat = re.match(r"^([一二三四五六七八九十\d]+)星([^，,、\s]*)$", core)
    if mcat and "宝箱" not in core and not core.startswith("必出"):
        star = int(mcat.group(1)) if mcat.group(1).isdigit() else CN_NUM.get(mcat.group(1), 0)
        rest = mcat.group(2)
        if star and any(t in rest for t in ("侠", "武器", "防具", "灵兽", "坐骑")):
            faction = None
            for fn, fid in FACTION_NAMES.items():
                if fn in rest:
                    faction = fid
                    break
            eq_type = None
            for tn, tid in EQUIP_TYPE_BY_NAME.items():
                if tn in rest:
                    eq_type = tid
                    break
            for _ in range(max(1, total)):
                if eq_type is None:
                    k = _pick_knight(star=star, faction=faction, exclude_faction=excl_faction)
                    if k:
                        cid = add_knight(store, role_id, k["id"], level=int(k.get("min_level", 1) or 1))
                        if cid:
                            out.append(("card", 0, cid, k["id"]))
                else:
                    e = _pick_equipment(eq_type=eq_type, star=star)
                    if e:
                        cid = add_equipment(store, role_id, e["id"], level=int(e.get("min_level", 1) or 1))
                        if cid:
                            out.append(("card", 1, cid, e["id"]))
            return True
    # chests: names like "三星武器宝箱*1" / "必出四星侠客" (must carry a star or 必出)
    if ("宝箱" in core or core.startswith("必出")) and (
            re.search(r"[一二三四五六七八九十\d]+星", core) or "必出" in core):
        _grant_chest(store, role_id, core, total, out, excl_faction)
        if out:
            return True
    # plain item by name
    iid = item_id_by_name(core)
    if iid:
        inst = grant_item(store, role_id, iid, total)
        out.append(("item", iid, total, inst))
        return True
    # 福袋 / misc: try partial matches with tokens
    for token in ("转生丹", "合成石", "造化丹", "混元丹", "精华", "转生晶石", "刷新令", "招募令", "兑换石", "兑换令"):
        if token in core:
            if token == "转生丹":
                iid = 109
            elif token == "合成石":
                iid = 113
            elif token == "造化丹":
                iid = 115
            elif token == "混元丹":
                iid = 280
            elif token == "精华":
                iid = 121
            elif token == "转生晶石":
                iid = 123
            elif token == "刷新令":
                iid = 120
            else:
                iid = item_id_by_name(core)
            if iid:
                inst = grant_item(store, role_id, iid, total)
                out.append(("item", iid, total, inst))
                return True
    return False


def grant_item_id_drop(store, role_id, item_id, count=1):
    """Grants an item by item_info id (item.xml `type` semantics for the item itself)."""
    if item_id in GAME.items:
        inst = grant_item(store, role_id, item_id, count)
        return [("item", item_id, count, inst)]
    return []


def grant_award_fields(store, role_id, cfg, exp=0, money=0, drop_ids=(), out=None):
    """Common award_type_1/2/3 handling for task/dungeon configs."""
    out = out if out is not None else []
    if exp:
        add_role_exp(store, role_id, exp)
        out.append(("exp", exp))
    if money:
        grant_silver(store, role_id, money)
        out.append(("silver", money))
    for did in drop_ids:
        if did:
            out.extend(grant_drop(store, role_id, did))
    return out


def add_role_exp(store, role_id, amount):
    """Adds role exp and levels up as needed. Returns (levels_gained, new_level)."""
    if amount <= 0:
        return 0, 0
    r = store.get_role(role_id)
    if not r:
        return 0, 0
    level = r["level"]
    exp = r["exp"] + int(amount)
    gained = 0
    max_lv = max(GAME.role_levels)
    while level < max_lv:
        need = int(GAME.role_level(level).get("max_exp", 0) or 0)
        if need <= 0 or exp < need:
            break
        exp -= need
        level += 1
        gained += 1
    lv = GAME.role_level_floor(level)
    fields = {"level": level, "exp": exp}
    if gained > 0:
        # level-up refills 行动力 to the new level's cap and restarts its recovery timer
        # (体力 keeps its current value; its cap only grows with level)
        fields["energy"] = int(lv.get("max_energy", 8) or 8)
        fields["energy_ts"] = int(time.time())
    store.update_role_fields(role_id, **fields)
    return gained, level


def add_card_exp(store, role_id, card, exp_gain):
    """Adds exp to a knight/equipment card using the XML exp growth table."""
    if exp_gain <= 0:
        return
    kind = card["kind"]
    info = (GAME.knights if kind == 0 else GAME.equipment).get(card["xml_id"])
    if not info:
        return
    level = card["level"]
    exp = card["exp"] + int(exp_gain)
    max_level = int(info.get("max_level", 1) or 1)
    while level < max_level:
        need = card_exp_need(info, level)
        if need <= 0 or exp < need:
            break
        exp -= need
        level += 1
    store.update_card(role_id, card["id"], level=level, exp=exp)


def card_exp_need(info, level):
    """Exp required to go from `level` to `level+1` (matches CCard.getExpByLev)."""
    init_exp = int(info.get("init_exp", 1) or 1)
    growth = int(info.get("exp_growth", 1) or 1)
    min_level = int(info.get("min_level", 1) or 1)
    return max(1, init_exp + max(0, int(level) - min_level) * growth)
