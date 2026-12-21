# -*- coding: utf-8 -*-
"""Battle data construction shared by tasks, arenas, dungeons and loot."""
from mjdata import GAME


def knight_stats(knight_info_id, level, advance=0):
    k = GAME.knights.get(knight_info_id)
    if not k:
        return 10, 10
    lvl = max(1, int(level or 1))
    real = max(0, lvl - int(k.get("min_level", 1) or 1))
    atk = (int(k.get("init_min_attack", 0) or 0) + int(k.get("init_max_attack", 0) or 0)) // 2
    dfn = (int(k.get("init_min_defend", 0) or 0) + int(k.get("init_max_defend", 0) or 0)) // 2
    atk += real * ((int(k.get("min_attack_growth", 0) or 0) + int(k.get("max_attack_growth", 0) or 0)) // 2)
    dfn += real * ((int(k.get("min_defend_growth", 0) or 0) + int(k.get("max_defend_growth", 0) or 0)) // 2)
    return max(1, int(atk)), max(1, int(dfn))


def equipment_stats(equipment_info_id, level):
    e = GAME.equipment.get(equipment_info_id)
    if not e:
        return 0, 0
    lvl = max(1, int(level or 1))
    real = max(0, lvl - int(e.get("min_level", 1) or 1))
    vt = e.get("value_type")
    val = int(e.get("value", 0) or 0) + real * int(e.get("value_growth", 0) or 0)
    atk = val if vt == 1 else 0
    dfn = val if vt == 2 else 0
    return atk, dfn


def _battle_knight(card_id, knight_info_id, attack, defend, advance=0):
    return {
        "id": card_id or 0,
        "knightInfoId": knight_info_id,
        "attack": int(attack),
        "defend": int(defend),
        "isResistant": False,
        "isResisted": False,
        "isCriticalatk": 0,
        "isCriticaldef": 0,
        "isRemoved": 0,
        "knightAdvance": int(advance or 0),
    }


def own_battle_side(store, r):
    """Builds (BattleRole, [BattleKnight], total_attack, total_defend) for a role."""
    slots = store.get_slots(r["id"])
    cards = {c["id"]: c for c in store.get_cards(r["id"])}
    knights = []
    equip_atk = 0
    equip_def = 0
    for slot_no in sorted(slots):
        s = slots[slot_no]
        kid = s.get("knight_id") or 0
        if kid and kid in cards:
            c = cards[kid]
            atk, dfn = knight_stats(c["xml_id"], c["level"], c["advance"])
            knights.append(_battle_knight(c["id"], c["xml_id"], atk, dfn, c["advance"]))
        for col in ("weapon_id", "armor_id", "horse_id", "book_id"):
            eid = s.get(col) or 0
            if eid and eid in cards:
                c = cards[eid]
                a, d = equipment_stats(c["xml_id"], c["level"])
                equip_atk += a
                equip_def += d
    if not knights:
        # Fallback: use the best knight card the role owns so the battle view has data.
        ks = [c for c in cards.values() if c["kind"] == 0]
        if ks:
            c = max(ks, key=lambda c: (GAME.knights.get(c["xml_id"], {}).get("star", 0) or 0,
                                       c["level"], c["id"]))
            atk, dfn = knight_stats(c["xml_id"], c["level"], c["advance"])
            knights.append(_battle_knight(c["id"], c["xml_id"], atk, dfn, c["advance"]))
    lv = GAME.role_level_floor(r["level"])
    base_atk = int(lv.get("attack", 0) or 0)
    base_def = int(lv.get("defend", 0) or 0)
    total_atk = base_atk + sum(k["attack"] for k in knights) + equip_atk
    total_def = base_def + sum(k["defend"] for k in knights) + equip_def
    role = {"id": r["id"], "name": r["name"], "level": r["level"],
            "attack": total_atk, "defend": total_def}
    return role, knights, total_atk, total_def


def monster_battle_side(monster_id, difficulty=1, level_mult=0.0):
    """Builds (BattleMonster, [BattleKnight], total_attack, total_defend) for a monster."""
    m = GAME.monsters.get(int(monster_id or 0))
    if not m:
        m = {"id": int(monster_id or 0), "name": "???", "level": 1, "attack": 10, "defend": 10, "knights": []}
    mult = 1.0 + max(0.0, level_mult)
    knights = []
    for i, mk in enumerate(m.get("knights", [])[:12]):
        if mk["knightInfoId"] not in GAME.knights:
            continue
        atk, dfn = knight_stats(mk["knightInfoId"], mk.get("level", 1))
        knights.append(_battle_knight(-(i + 1), mk["knightInfoId"], int(atk * mult), int(dfn * mult), 0))
    total_atk = int(m.get("attack", 0) * mult) + sum(k["attack"] for k in knights)
    total_def = int(m.get("defend", 0) * mult) + sum(k["defend"] for k in knights)
    role = {"id": m["id"], "name": m["name"], "level": m.get("level", 1),
            "attack": total_atk, "defend": total_def}
    return role, knights, total_atk, total_def


def monster_total_power(monster_id, difficulty=1):
    _, _, atk, dfn = monster_battle_side(monster_id, difficulty, 0.12 * max(0, int(difficulty or 1) - 1))
    return atk + dfn


def decide_win(own_atk, own_def, opp_atk, opp_def, difficulty=1):
    """Simple power comparison; favours the player slightly at low difficulty."""
    own_total = max(1, own_atk + own_def)
    opp_total = max(1, opp_atk + opp_def)
    need = 0.70 + 0.05 * max(0, int(difficulty or 1) - 1)
    return own_total >= opp_total * need
