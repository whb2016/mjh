# -*- coding: utf-8 -*-
"""Card growth: advance (up-order), up-star, reincarnate, refining, resolve,
equipment compound, book fusion, fragment exchange, card reproduce, book synthesis."""
import json
import logging
import random
import time

from mjdata import GAME
import msgs
import net
import rewards

log = logging.getLogger("mj.growth")

RET_OK = 0
RET_ERROR = 1
RET_NO_MONEY = 10006
RET_BOOK_FRAGMENT = 10010
RET_LEVEL = 10012
RET_MAX_COMPOUND = 10051
RET_MAX_ADVANCE = 10093
RET_NOT_ADVANCE_TYPE = 10092
RET_NOT_FIND_REINCARNATE = 10578
RET_REINCARNATE_STAR = 10579
RET_SOURCE_CARD_NOT_ENOUGH = 10580
RET_SOURCE_CARD_ID = 10581
RET_SOURCE_ITEM_ID = 10582
RET_SOURCE_ITEM_NOT_ENOUGH = 10583
RET_RAISE_STAR_QUALITY = 10584
RET_RAISE_STAR_STAR = 10585
RET_NOT_FIND_RAISE_COST = 10586
RET_SOURCE_CARD_COUNT = 10587
RET_SOURCE_ITEM_COUNT = 10588
RET_NOT_FIND_REPRODUCE = 10589
RET_NOT_FIND_REPRODUCE_COST = 10590
RET_INTEGRATE_LEVEL = 10103
RET_INTEGRATE_COUNT = 10104
RET_INTEGRATE_ERROR = 10105

ADVANCE_ITEM = 115   # 造化丹
REINCARNATE_ITEM = 109  # 转生丹
GEM_ITEM = 123       # 转生晶石
COMPOUND_ITEM = 113  # 合成石
RESOLVE_ITEM = 121   # 精华
SYNTH_SECONDS = 3600
BOOK_MATERIAL_MIN_LEVEL = 30

CARD_ADD = 10016


class GrowthMixin(object):
    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    def _card_info(self, card):
        if card["kind"] == 0:
            return GAME.knights.get(card["xml_id"]) or {}
        return GAME.equipment.get(card["xml_id"]) or {}

    def _card_label(self, card):
        """Client CCard.type: 0 knight, 1..4 equipment type."""
        if card["kind"] == 0:
            return 0
        return int(self._card_info(card).get("type", 1) or 1)

    def _is_equipped(self, card):
        knight_ids, equip_ids = self._equipped_ids()
        return (card["id"] in knight_ids) if card["kind"] == 0 else (card["id"] in equip_ids)

    def _push_del_card(self, card):
        field = "unequippedKnightId" if card["kind"] == 0 else "unequippedEquipmentId"
        self.send_id(net.IDS["ID_S2C_DelCard"], "DelCard", {field: [card["id"]]})

    def _push_set_card(self, card):
        field = "unequippedKnight" if card["kind"] == 0 else "unequippedEquipment"
        self.send_id(net.IDS["ID_S2C_SetCard"], "SetCard", {field: msgs.card_msg(card)})

    def _push_add_card(self, card):
        field = "unequippedKnight" if card["kind"] == 0 else "unequippedEquipment"
        self.send_id(CARD_ADD, "GetCard", {field: [msgs.card_msg(card)]})

    def _card_count_in_slots(self):
        return len(self.store.get_cards(self.role_id))

    def _total_exp_with_own(self, info, card):
        return self._total_exp(info, card) + int(info.get("own_exp", 0) or 0)

    # ------------------------------------------------------------------
    # AdvanceCard (up-order) 15000 / 15001
    # ------------------------------------------------------------------
    def _adv_need(self, cfg, lv):
        if lv <= 1:
            return max(1, int(cfg.get("max_1", 0) or 0))
        prev = int(cfg.get("max_%d" % (lv - 1), 0) or 0)
        extra = int(cfg.get("max_extra_prob_%d" % (lv - 1), 0) or 0)
        return max(1, int(cfg.get("max_%d" % lv, 0) or 0) - prev - extra)

    def on_AdvanceCard(self, req):
        r = self.require_role()
        if not r:
            return
        cid = int(req.get("cardId", 0) or 0)
        item_id = int(req.get("itemId", 0) or 0)
        ctype = int(req.get("cardType", 0) or 0)
        resp = {"ret": RET_ERROR, "cardId": cid, "itemId": item_id, "advanceType": 0, "cardType": ctype}
        card = self.store.get_card(self.role_id, cid)
        if not card or self._card_label(card) != ctype:
            self.send("AdvanceCard", resp)
            return
        info = self._card_info(card)
        aid = int(info.get("advanced_id", 0) or 0)
        cfg = (GAME.knight_advanced if card["kind"] == 0 else GAME.equip_advanced).get(aid)
        if not aid or not cfg:
            resp["ret"] = RET_NOT_ADVANCE_TYPE
            self.send("AdvanceCard", resp)
            return
        adv = int(card["advance"] or 0)
        max_lv = int(cfg.get("max_level", 0) or info.get("advance_max_level", 0) or 0)
        if adv >= max_lv:
            resp["ret"] = RET_MAX_ADVANCE
            self.send("AdvanceCard", resp)
            return
        lv = adv + 1
        num = int(cfg.get("num_%d" % lv, 0) or 0)
        cost = int(cfg.get("cost_%d" % lv, 0) or 0)
        item = self.store.get_item(self.role_id, item_id)
        if not item or item["xml_id"] != ADVANCE_ITEM or item["stack_size"] < num:
            resp["ret"] = RET_SOURCE_ITEM_NOT_ENOUGH
            self.send("AdvanceCard", resp)
            return
        if (r["unsafe_money"] or 0) < cost:
            resp["ret"] = RET_NO_MONEY
            self.send("AdvanceCard", resp)
            return
        base = max(1, int(cfg.get("base_%d" % lv, 0) or 1))
        extra_max = int(cfg.get("max_extra_prob_%d" % lv, 0) or 0)
        gain = base + (extra_max // 10 if extra_max and random.random() < 0.35 else 0)
        bcrit = int(cfg.get("bcrit_%d" % lv, 0) or 0)
        scrit = int(cfg.get("scrit_%d" % lv, 0) or 0)
        roll = random.randint(1, 100)
        if roll <= bcrit:
            adv_type = 3
        elif roll <= bcrit + scrit:
            adv_type = 2
        else:
            adv_type = 1
        exp = int(card["advance_exp"] or 0) + gain
        while adv < max_lv:
            need = self._adv_need(cfg, adv + 1)
            if exp < need:
                break
            exp -= need
            adv += 1
        if adv >= max_lv:
            adv = max_lv
            exp = 0
        self.store.consume_item_by_id(self.role_id, item_id, num)
        self._spend_silver(cost)
        self.store.update_card(self.role_id, cid, advance=adv, advance_exp=exp)
        card = self.store.get_card(self.role_id, cid)
        self.send_items()
        self.send_role()
        self._push_set_card(card)
        resp.update({"ret": RET_OK, "advanceType": adv_type})
        self.send("AdvanceCard", resp)

    # ------------------------------------------------------------------
    # RaiseStar 17515 / 17516
    # ------------------------------------------------------------------
    def on_RaiseStar(self, req):
        r = self.require_role()
        if not r:
            return
        tid = int(req.get("targetCardId", 0) or 0)
        ttype = int(req.get("targetCardType", 0) or 0)
        src_ids = [int(x) for x in (req.get("sourceCardId") or [])]
        src_item_id = int(req.get("sourceItemId", 0) or 0)
        resp = {"ret": RET_ERROR, "targetCardType": ttype, "targetCardId": tid,
                "sourceCardInfoId": [], "sourceItemInfoId": 0, "oldTargetCardInfoId": 0}
        tgt = self.store.get_card(self.role_id, tid)
        if not tgt or self._card_label(tgt) != ttype or self._is_equipped(tgt):
            self.send("RaiseStar", resp)
            return
        info = self._card_info(tgt)
        row = GAME.raise_star.get((ttype, tgt["xml_id"]))
        if not row:
            resp["ret"] = RET_NOT_FIND_RAISE_COST
            self.send("RaiseStar", resp)
            return
        if int(tgt["level"]) < int(info.get("max_level", 1) or 1):
            resp["ret"] = RET_LEVEL
            self.send("RaiseStar", resp)
            return
        new_xml = int(info.get("raise_star_knight_info_id" if tgt["kind"] == 0 else "raise_star_equip_info_id", 0) or 0)
        if not new_xml:
            resp["ret"] = RET_RAISE_STAR_STAR
            self.send("RaiseStar", resp)
            return
        ninfo = (GAME.knights if tgt["kind"] == 0 else GAME.equipment).get(new_xml)
        if not ninfo:
            resp["ret"] = RET_RAISE_STAR_STAR
            self.send("RaiseStar", resp)
            return
        card_count = int(row.get("card_count", 0) or 0)
        item_info_id = int(row.get("item_info_id", 0) or 0)
        item_count = int(row.get("item_count", 0) or 0)
        cost = int(row.get("cost_money", 0) or 0)
        sources = []
        if card_count > 0:
            if len(src_ids) != card_count:
                resp["ret"] = RET_SOURCE_CARD_COUNT
                self.send("RaiseStar", resp)
                return
            for sid in src_ids:
                c = self.store.get_card(self.role_id, sid)
                if not c or c["id"] == tgt["id"] or c["kind"] != tgt["kind"] or c["xml_id"] != row.get("card_info_id"):
                    resp["ret"] = RET_SOURCE_CARD_ID
                    self.send("RaiseStar", resp)
                    return
                if self._is_equipped(c):
                    resp["ret"] = RET_SOURCE_CARD_ID
                    self.send("RaiseStar", resp)
                    return
                sources.append(c)
        elif src_ids:
            resp["ret"] = RET_SOURCE_CARD_COUNT
            self.send("RaiseStar", resp)
            return
        item = None
        if item_count > 0:
            item = self.store.get_item(self.role_id, src_item_id)
            if not item or item["xml_id"] != item_info_id or item["stack_size"] < item_count:
                resp["ret"] = RET_SOURCE_ITEM_NOT_ENOUGH
                self.send("RaiseStar", resp)
                return
        if (r["unsafe_money"] or 0) < cost:
            resp["ret"] = RET_NO_MONEY
            self.send("RaiseStar", resp)
            return
        old_xml = tgt["xml_id"]
        old_skill = int(tgt["skill_info_id"] or 0)
        for c in sources:
            self.store.delete_card(self.role_id, c["id"])
        if item_count > 0:
            self.store.consume_item_by_id(self.role_id, src_item_id, item_count)
        self._spend_silver(cost)
        if tgt["kind"] == 0:
            new_skill = int(info.get("star_skill", 0) or 0) or old_skill
        else:
            new_skill = int(info.get("raise_star_equip_buff_id", 0) or 0) or old_skill
        self.store.update_card(self.role_id, tid, xml_id=new_xml,
                               init_star=int(ninfo.get("star", 1) or 1), skill_info_id=new_skill)
        tgt = self.store.get_card(self.role_id, tid)
        for c in sources:
            self._push_del_card(c)
        self.send_items()
        self.send_role()
        self._push_set_card(tgt)
        resp.update({"ret": RET_OK, "sourceCardInfoId": [c["xml_id"] for c in sources],
                     "sourceItemInfoId": item_info_id if item_count > 0 else 0,
                     "oldTargetCardInfoId": old_xml})
        self.send("RaiseStar", resp)

    # ------------------------------------------------------------------
    # Reincarnate 10022 / 10023
    # ------------------------------------------------------------------
    def _next_reincarnate_xml(self, xml_id):
        info = GAME.knights.get(xml_id) or {}
        code = int(info.get("reincarnate_code", 0) or 0)
        if not code:
            return 0
        ids = GAME.reincarnate_groups.get(code) or []
        try:
            idx = ids.index(xml_id)
        except ValueError:
            return 0
        if idx + 1 >= len(ids):
            return 0
        return ids[idx + 1]

    def _reincarnate_skill(self, old_skill, new_skill, force_type, force_up):
        if not new_skill:
            return new_skill
        old_row = GAME.skills.get(old_skill)
        new_row = GAME.skills.get(new_skill)
        if not old_row or not new_row:
            return new_skill
        want_type, want_level = new_row.get("type"), new_row.get("level")
        if force_up and old_row.get("type") == want_type:
            want_level = int(old_row.get("level", 1) or 1) + 1
        if force_type:
            want_type = old_row.get("type")
        for sid, sr in GAME.skills.items():
            if sr.get("type") == want_type and sr.get("level") == want_level:
                return sid
        return new_skill

    def on_Reincarnate(self, req):
        if not self.require_role():
            return
        tid = int(req.get("targetCardId", 0) or 0)
        src_ids = [int(x) for x in (req.get("sourceCardId") or [])]
        src_item_id = int(req.get("sourceItemId", 0) or 0)
        force_type = bool(req.get("forceSkillType"))
        force_up = bool(req.get("forceSkillUp"))
        gem_id = int(req.get("sourceGemId", 0) or 0)
        resp = {"ret": RET_ERROR, "targetCardId": tid, "sourceCardInfoId": [],
                "sourceItemInfoId": 0, "oldTargetCardInfoId": 0, "sourceGemId": gem_id}
        tgt = self.store.get_card(self.role_id, tid)
        if not tgt or tgt["kind"] != 0 or self._is_equipped(tgt):
            self.send("Reincarnate", resp)
            return
        info = self._card_info(tgt)
        if int(tgt["level"]) < int(info.get("max_level", 1) or 1):
            resp["ret"] = RET_LEVEL
            self.send("Reincarnate", resp)
            return
        new_xml = self._next_reincarnate_xml(tgt["xml_id"])
        if not new_xml:
            resp["ret"] = RET_REINCARNATE_STAR
            self.send("Reincarnate", resp)
            return
        ninfo = GAME.knights.get(new_xml)
        if not ninfo:
            resp["ret"] = RET_NOT_FIND_REINCARNATE
            self.send("Reincarnate", resp)
            return
        sources = []
        if src_ids:
            need = int(info.get("reincarnate_knight_size", 0) or 0)
            if need <= 0 or len(src_ids) != need:
                resp["ret"] = RET_SOURCE_CARD_COUNT
                self.send("Reincarnate", resp)
                return
            for sid in src_ids:
                c = self.store.get_card(self.role_id, sid)
                if not c or c["id"] == tid or c["kind"] != 0 or c["xml_id"] != tgt["xml_id"] or self._is_equipped(c):
                    resp["ret"] = RET_SOURCE_CARD_ID
                    self.send("Reincarnate", resp)
                    return
                sources.append(c)
        else:
            need = int(info.get("reincarnate_prop_size", 0) or 0)
            item = self.store.get_item(self.role_id, src_item_id)
            if need <= 0 or not item or item["xml_id"] != REINCARNATE_ITEM or item["stack_size"] < need:
                resp["ret"] = RET_SOURCE_ITEM_NOT_ENOUGH
                self.send("Reincarnate", resp)
                return
        old_skill = int(tgt["skill_info_id"] or 0) or int(info.get("skill_info_id_1", 0) or 0)
        gem_cost = 0
        srow = GAME.skills.get(old_skill)
        if srow:
            if force_type:
                gem_cost += int(srow.get("reincarnate_force_type_gem", 0) or 0)
            if force_up:
                gem_cost += int(srow.get("reincarnate_force_up_gem", 0) or 0)
        if gem_cost > 0:
            gem = self.store.get_item(self.role_id, gem_id)
            if not gem or gem["xml_id"] != GEM_ITEM or gem["stack_size"] < gem_cost:
                resp["ret"] = RET_SOURCE_ITEM_NOT_ENOUGH
                self.send("Reincarnate", resp)
                return
        old_xml = tgt["xml_id"]
        for c in sources:
            self.store.delete_card(self.role_id, c["id"])
        if not src_ids:
            self.store.consume_item_by_id(self.role_id, src_item_id, int(info.get("reincarnate_prop_size", 0) or 0))
        if gem_cost > 0:
            self.store.consume_item_by_id(self.role_id, gem_id, gem_cost)
        new_skill = self._reincarnate_skill(old_skill, int(ninfo.get("skill_info_id_1", 0) or 0) or old_skill,
                                            force_type, force_up)
        level = max(int(tgt["level"] or 1), int(ninfo.get("min_level", 1) or 1))
        self.store.update_card(self.role_id, tid, xml_id=new_xml, level=level, exp=0,
                               init_star=int(ninfo.get("star", 1) or 1), skill_info_id=new_skill)
        tgt = self.store.get_card(self.role_id, tid)
        for c in sources:
            self._push_del_card(c)
        self.send_items()
        self._push_set_card(tgt)
        self.store.kv_set(self.role_id, "ach_reinc_count",
                          int(self.store.kv_get(self.role_id, "ach_reinc_count", 0) or 0) + 1)
        self._sync_handbook()
        self._sync_achievements()
        resp.update({"ret": RET_OK, "sourceCardInfoId": [c["xml_id"] for c in sources],
                     "sourceItemInfoId": REINCARNATE_ITEM if not src_ids else 0,
                     "oldTargetCardInfoId": old_xml})
        self.send("Reincarnate", resp)

    # ------------------------------------------------------------------
    # Refining 17400 / 17401 ("炼化")
    # ------------------------------------------------------------------
    def on_Refining(self, req):
        r = self.require_role()
        if not r:
            return
        ctype = int(req.get("type", 0) or 0)
        cid = int(req.get("id", 0) or 0)
        resp = {"ret": RET_ERROR, "type": ctype, "id": cid, "money": 0,
                "itemId": [], "itemSize": [], "knightInfoId": 0, "knightCount": 0,
                "equipmentInfoId": 0, "equipmentCount": 0}
        card = self.store.get_card(self.role_id, cid)
        if not card or self._card_label(card) != ctype or self._is_equipped(card):
            self.send("Refining", resp)
            return
        info = self._card_info(card)
        star_lev = int(info.get("star", 1) or 1)
        if star_lev <= 2 or int(card["level"] or 1) <= 1:
            self.send("Refining", resp)
            return
        init_star = int(card["init_star"] or star_lev or 1)
        quality = int(info.get("quality", 0) or 0)
        items = {}

        def add_item(xml_id, cnt):
            if xml_id and cnt > 0:
                items[int(xml_id)] = items.get(int(xml_id), 0) + int(cnt)

        money = 0
        if int(card["level"] or 1) > 1:
            base = int(GAME.refining_money.get((ctype, init_star, quality), 0) or 0)
            money = self._total_exp_with_own(info, card) * base
        combo_lev = int(info.get("reincarnate_icon" if card["kind"] == 0 else "compound_icon", 0) or 0)
        if combo_lev:
            skill_id = int(card["skill_info_id"] or 0) or int(info.get("skill_info_id_1", 0) or 0)
            if card["kind"] == 0:
                srow = GAME.skills.get(skill_id)
                if srow:
                    lv = int(srow.get("level", 0) or 0)
                    add_item(REINCARNATE_ITEM, GAME.knight_skill_refining.get((init_star, quality, lv), 0))
            else:
                brow = GAME.equip_buff_refining.get(skill_id)
                if brow:
                    add_item(COMPOUND_ITEM, brow.get("refining_num_%d_%d" % (init_star, quality), 0))
        order_lv = int(card["advance"] or 0)
        order_exp = int(card["advance_exp"] or 0)
        if order_lv > 0 or order_exp > 0:
            table = GAME.knight_adv_refining if card["kind"] == 0 else GAME.equip_adv_refining
            total = 0
            for lv in range(1, order_lv + 1):
                row = table.get((init_star, quality, lv))
                if row:
                    total += int(row.get("num", 0) or 0)
            if order_exp > 0:
                row = table.get((init_star, quality, order_lv + 1))
                if row and int(row.get("max_exp", 0) or 0) > 0:
                    total += int(row.get("num", 0)) * order_exp // int(row.get("max_exp", 1))
            add_item(ADVANCE_ITEM, total)
        equip_info_id = 0
        equip_count = 0
        uprow = GAME.equip_raise_refining.get(card["xml_id"])
        if uprow:
            if int(uprow.get("type", 0) or 0) == 0:
                add_item(uprow.get("item_id", 0), uprow.get("item_count", 0))
            else:
                equip_info_id = int(uprow.get("card_info_id", 0) or 0)
                equip_count = int(uprow.get("card_count", 0) or 0)
        self.store.delete_card(self.role_id, cid)
        self._push_del_card(card)
        if money > 0:
            rewards.grant_silver(self.store, self.role_id, money)
        for xml_id, cnt in sorted(items.items()):
            self.store.add_item(self.role_id, xml_id, cnt)
        new_cards = []
        if equip_info_id and equip_count > 0:
            for _ in range(min(equip_count, 10)):
                nid = rewards.grant_card(self.store, self.role_id,
                                         1 if equip_info_id in GAME.equipment else 0,
                                         equip_info_id)
                if nid:
                    new_cards.append(self.store.get_card(self.role_id, nid))
        self.send_items()
        for nc in new_cards:
            self._push_add_card(nc)
        if money > 0:
            self.send_role()
        item_ids = sorted(items.keys())[:3]
        item_sizes = [items[x] for x in item_ids]
        resp.update({"ret": RET_OK, "money": money, "itemId": item_ids, "itemSize": item_sizes,
                     "equipmentInfoId": equip_info_id, "equipmentCount": equip_count})
        self.send("Refining", resp)

    # ------------------------------------------------------------------
    # Resolve 17450 / 17451 ("分解")
    # ------------------------------------------------------------------
    def on_Resolve(self, req):
        if not self.require_role():
            return
        ctype = int(req.get("type", 0) or 0)
        cid = int(req.get("id", 0) or 0)
        resp = {"ret": RET_ERROR, "type": ctype, "id": cid, "itemIds": [], "itemSizes": []}
        card = self.store.get_card(self.role_id, cid)
        if not card or self._card_label(card) != ctype or self._is_equipped(card):
            self.send("Resolve", resp)
            return
        info = self._card_info(card)
        if self._total_exp(info, card) != 0:
            self.send("Resolve", resp)
            return
        star = int(card["init_star"] or info.get("star", 1) or 1)
        row = GAME.resolve.get((ctype, star, int(info.get("quality", 0) or 0)))
        if not row or int(row.get("open", 0) or 0) != 1 or int(row.get("essencer", 0) or 0) <= 0:
            self.send("Resolve", resp)
            return
        amount = int(row["essencer"])
        self.store.delete_card(self.role_id, cid)
        self.store.add_item(self.role_id, RESOLVE_ITEM, amount)
        self._push_del_card(card)
        self.send_items()
        resp.update({"ret": RET_OK, "itemIds": [RESOLVE_ITEM], "itemSizes": [amount]})
        self.send("Resolve", resp)

    # ------------------------------------------------------------------
    # Compound 11010 / 11011 (equipment composition)
    # ------------------------------------------------------------------
    def on_Compound(self, req):
        if not self.require_role():
            return
        tid = int(req.get("targetCardId", 0) or 0)
        src_ids = [int(x) for x in (req.get("sourceCardId") or [])]
        src_item_id = int(req.get("sourceItemId", 0) or 0)
        resp = {"ret": RET_ERROR, "targetCardId": tid, "sourceCardInfoId": [],
                "sourceItemInfoId": 0, "oldTargetCardInfoId": 0}
        tgt = self.store.get_card(self.role_id, tid)
        if not tgt or tgt["kind"] != 1 or self._is_equipped(tgt):
            self.send("Compound", resp)
            return
        info = self._card_info(tgt)
        if int(info.get("star", 1) or 1) < 3:
            self.send("Compound", resp)
            return
        if int(tgt["level"] or 1) < int(info.get("max_level", 1) or 1):
            resp["ret"] = RET_LEVEL
            self.send("Compound", resp)
            return
        code = int(info.get("compound_code", 0) or 0)
        max_lv = int(info.get("max_level", 0) or 0)
        nxt = None
        for e in GAME.equipment.values():
            if int(e.get("compound_code", 0) or 0) != code or e["id"] == tgt["xml_id"]:
                continue
            if int(e.get("max_level", 0) or 0) > max_lv:
                if nxt is None or int(e.get("max_level", 0)) < int(nxt.get("max_level", 0)):
                    nxt = e
        if not nxt:
            resp["ret"] = RET_MAX_COMPOUND
            self.send("Compound", resp)
            return
        es = int(info.get("compound_equipment_size", 0) or 0)
        ps = int(info.get("compound_prop_size", 0) or 0)
        sources = []
        if len(src_ids) != es:
            resp["ret"] = RET_SOURCE_CARD_COUNT
            self.send("Compound", resp)
            return
        for sid in src_ids:
            c = self.store.get_card(self.role_id, sid)
            if not c or c["id"] == tid or c["kind"] != 1 or c["xml_id"] != tgt["xml_id"] or self._is_equipped(c):
                resp["ret"] = RET_SOURCE_CARD_ID
                self.send("Compound", resp)
                return
            if int(c["level"] or 1) < int(info.get("max_level", 1) or 1):
                resp["ret"] = RET_SOURCE_CARD_ID
                self.send("Compound", resp)
                return
            sources.append(c)
        item = None
        if ps > 0:
            item = self.store.get_item(self.role_id, src_item_id)
            if not item or item["xml_id"] != COMPOUND_ITEM or item["stack_size"] < ps:
                resp["ret"] = RET_SOURCE_ITEM_NOT_ENOUGH
                self.send("Compound", resp)
                return
        old_xml = tgt["xml_id"]
        for c in sources:
            self.store.delete_card(self.role_id, c["id"])
        if ps > 0:
            self.store.consume_item_by_id(self.role_id, src_item_id, ps)
        self.store.update_card(self.role_id, tid, xml_id=nxt["id"], init_star=int(nxt.get("star", 1) or 1))
        tgt = self.store.get_card(self.role_id, tid)
        for c in sources:
            self._push_del_card(c)
        self.send_items()
        self._push_set_card(tgt)
        resp.update({"ret": RET_OK, "sourceCardInfoId": [c["xml_id"] for c in sources],
                     "sourceItemInfoId": COMPOUND_ITEM if ps > 0 else 0,
                     "oldTargetCardInfoId": old_xml})
        self.send("Compound", resp)

    # ------------------------------------------------------------------
    # ExecuteIntegrate 15213 / 15214 (book fusion)
    # ------------------------------------------------------------------
    def on_ExecuteIntegrate(self, req):
        if not self.require_role():
            return
        product = int(req.get("id", 0) or 0)
        mat_ids = [int(x) for x in (req.get("equipmentId") or [])]
        resp = {"ret": RET_ERROR, "id": product, "equipmentId": 0}
        row = GAME.book_integrate.get(product)
        if not row:
            self.send("ExecuteIntegrate", resp)
            return
        if len(mat_ids) != 2:
            resp["ret"] = RET_INTEGRATE_COUNT
            self.send("ExecuteIntegrate", resp)
            return
        mats = []
        for mid in mat_ids:
            c = self.store.get_card(self.role_id, mid)
            if not c or c["kind"] != 1 or self._is_equipped(c):
                resp["ret"] = RET_INTEGRATE_ERROR
                self.send("ExecuteIntegrate", resp)
                return
            info = self._card_info(c)
            if int(info.get("type", 0) or 0) != 4:
                resp["ret"] = RET_INTEGRATE_ERROR
                self.send("ExecuteIntegrate", resp)
                return
            if int(c["level"] or 1) < BOOK_MATERIAL_MIN_LEVEL:
                resp["ret"] = RET_INTEGRATE_LEVEL
                self.send("ExecuteIntegrate", resp)
                return
            mats.append(c)
        want = {int(row.get("id_req_book1", 0) or 0), int(row.get("id_req_book2", 0) or 0)}
        if {mats[0]["xml_id"], mats[1]["xml_id"]} != want or mats[0]["id"] == mats[1]["id"]:
            resp["ret"] = RET_INTEGRATE_COUNT
            self.send("ExecuteIntegrate", resp)
            return
        for c in mats:
            self.store.delete_card(self.role_id, c["id"])
            self._push_del_card(c)
        new_id = rewards.add_equipment(self.store, self.role_id, product)
        new_card = self.store.get_card(self.role_id, new_id)
        self._push_add_card(new_card)
        resp.update({"ret": RET_OK, "equipmentId": new_id})
        self.send("ExecuteIntegrate", resp)

    # ------------------------------------------------------------------
    # ExchangeFragment 12000 / 12001 (card -> fragment)
    # ------------------------------------------------------------------
    def on_ExchangeFragment(self, req):
        if not self.require_role():
            return
        ctype = int(req.get("type", 0) or 0)
        cid = int(req.get("id", 0) or 0)
        resp = {"ret": RET_ERROR, "id": cid, "itemId": 0, "type": ctype}
        card = self.store.get_card(self.role_id, cid)
        if not card or self._card_label(card) != ctype or self._is_equipped(card):
            self.send("ExchangeFragment", resp)
            return
        info = self._card_info(card)
        star = int(info.get("star", 1) or 1)
        if star not in (3, 4) or (card["kind"] == 1 and int(info.get("type", 0) or 0) == 4):
            self.send("ExchangeFragment", resp)
            return
        if card["kind"] == 0:
            ct, typ = 1, int(info.get("faction", 0) or 0)
        else:
            ct, typ = int(info.get("type", 0) or 0) + 1, 0
        row = None
        for r in GAME.exchange.values():
            if (int(r.get("card_type", 0) or 0) == ct and int(r.get("star", 0) or 0) == star
                    and int(r.get("quality", 0) or 0) == int(info.get("quality", 0) or 0)
                    and int(r.get("type", 0) or 0) == typ):
                row = r
                break
        if not row:
            self.send("ExchangeFragment", resp)
            return
        frag_xml = GAME.fragment_item.get(int(row["id"]))
        if not frag_xml:
            self.send("ExchangeFragment", resp)
            return
        amount = max(1, int(row.get("value_1", 1) or 1))
        self.store.delete_card(self.role_id, cid)
        inst = self.store.add_item(self.role_id, frag_xml, amount)
        self._push_del_card(card)
        self.send_items()
        resp.update({"ret": RET_OK, "itemId": inst})
        self.send("ExchangeFragment", resp)

    # ------------------------------------------------------------------
    # GetReproduceCardData 17519 / 17520 and ReproduceCard 17517 / 17518
    # ------------------------------------------------------------------
    def on_GetReproduceCardData(self, req):
        if not self.require_role():
            return
        out = []
        for row in self.store.kv_items(self.role_id, "repro:"):
            parts = row["key"].split(":")
            if len(parts) == 3:
                try:
                    out.append({"type": int(parts[1]), "infoId": int(parts[2]), "num": int(row["value"] or 0)})
                except ValueError:
                    continue
        self.send("GetReproduceCardData", {"reproduceCardData": out})

    def on_ReproduceCard(self, req):
        if not self.require_role():
            return
        stype = int(req.get("sourceCardType", 0) or 0)
        sid = int(req.get("sourceCardId", 0) or 0)
        item_id = int(req.get("sourceItemId", 0) or 0)
        resp = {"ret": RET_ERROR, "cardType": 0, "cardId": 0, "sourceItemInfoId": 0,
                "reproduceCard": {"type": 0, "infoId": 0, "num": 0}}
        src = self.store.get_card(self.role_id, sid)
        if not src or self._card_label(src) != stype or self._is_equipped(src):
            self.send("ReproduceCard", resp)
            return
        sinfo = self._card_info(src)
        if int(sinfo.get("star", 0) or 0) < 5:
            self.send("ReproduceCard", resp)
            return
        row = None
        for r in GAME.reproduce_info.values():
            if int(r.get("type", 0) or 0) == stype and int(r.get("card_info_id", 0) or 0) == src["xml_id"]:
                row = r
                break
        if not row:
            resp["ret"] = RET_NOT_FIND_REPRODUCE
            self.send("ReproduceCard", resp)
            return
        target_xml = int(row.get("reproduce_info_id", 0) or 0)
        if target_xml in GAME.knights:
            tinfo, tkind = GAME.knights[target_xml], 0
            cost_type = 0
            card_type = 0
        elif target_xml in GAME.equipment:
            tinfo, tkind = GAME.equipment[target_xml], 1
            cost_type = int(tinfo.get("type", 1) or 1)
            card_type = cost_type
        else:
            resp["ret"] = RET_NOT_FIND_REPRODUCE
            self.send("ReproduceCard", resp)
            return
        key = "repro:%d:%d" % (cost_type, target_xml)
        try:
            n = int(self.store.kv_get(self.role_id, key, 0) or 0)
        except (TypeError, ValueError):
            n = 0
        cost = GAME.reproduce_cost.get((cost_type, int(tinfo.get("star", 0) or 0),
                                        int(tinfo.get("quality", 0) or 0), n))
        if not cost:
            resp["ret"] = RET_NOT_FIND_REPRODUCE_COST
            self.send("ReproduceCard", resp)
            return
        c1 = int(cost.get("item_info_id_1", 0) or 0)
        n1 = int(cost.get("item_count_1", 0) or 0)
        c2 = int(cost.get("item_info_id_2", 0) or 0)
        n2 = int(cost.get("item_count_2", 0) or 0)
        it1 = self.store.get_item(self.role_id, item_id)
        if c1 and (not it1 or it1["xml_id"] != c1 or it1["stack_size"] < n1):
            resp["ret"] = RET_SOURCE_ITEM_NOT_ENOUGH
            self.send("ReproduceCard", resp)
            return
        if c2 and self.store.count_item(self.role_id, c2) < n2:
            resp["ret"] = RET_SOURCE_ITEM_NOT_ENOUGH
            self.send("ReproduceCard", resp)
            return
        self.store.delete_card(self.role_id, sid)
        self._push_del_card(src)
        if c1 and n1:
            self.store.consume_item_by_id(self.role_id, item_id, n1)
        if c2 and n2:
            self.store.consume_item(self.role_id, c2, n2)
        new_id = rewards.grant_card(self.store, self.role_id, tkind, target_xml)
        self.store.kv_set(self.role_id, key, n + 1)
        self.send_items()
        if new_id:
            self._push_add_card(self.store.get_card(self.role_id, new_id))
        resp.update({"ret": RET_OK if new_id else RET_ERROR, "cardType": card_type, "cardId": new_id,
                     "sourceItemInfoId": c1,
                     "reproduceCard": {"type": cost_type, "infoId": target_xml, "num": n + 1}})
        self.send("ReproduceCard", resp)

    # ------------------------------------------------------------------
    # Synthesis (book fragments -> book) 10080-10085
    # ------------------------------------------------------------------
    def _synth_list(self):
        raw = self.store.kv_get(self.role_id, "synthesis", "[]")
        try:
            rows = json.loads(raw)
            return rows if isinstance(rows, list) else []
        except (TypeError, ValueError):
            return []

    def _synth_save(self, rows):
        self.store.kv_set(self.role_id, "synthesis", json.dumps(rows))

    def _book_materials(self, book_xml):
        return sorted(int(it["id"]) for it in GAME.items.values()
                      if int(it.get("type", 0) or 0) == 8 and int(it.get("value", 0) or 0) == book_xml)

    def on_GetSynthesis(self, req):
        if not self.require_role():
            return
        now = int(time.time())
        out = []
        for s in self._synth_list():
            rem = int(s.get("startTime", 0)) + SYNTH_SECONDS - now
            out.append({"id": int(s.get("id", 0)), "equipmentInfoId": int(s.get("equipmentInfoId", 0)),
                        "remainingDuration": max(0, rem)})
        self.send("GetSynthesis", {"synthesis": out})

    def on_StartSynthesis(self, req):
        if not self.require_role():
            return
        book = int(req.get("equipmentInfoId", 0) or 0)
        info = GAME.equipment.get(book)
        resp = {"ret": RET_ERROR, "equipmentInfoId": book}
        if not info or int(info.get("type", 0) or 0) != 4 or int(info.get("is_robbed", 0) or 0) != 1:
            self.send("StartSynthesis", resp)
            return
        rows = self._synth_list()
        for s in rows:
            if int(s.get("equipmentInfoId", 0)) == book:
                self.send("StartSynthesis", resp)
                return
        mats = self._book_materials(book)
        if not mats:
            resp["ret"] = RET_BOOK_FRAGMENT
            self.send("StartSynthesis", resp)
            return
        for xml_id in mats:
            if self.store.count_item(self.role_id, xml_id) < 1:
                resp["ret"] = RET_BOOK_FRAGMENT
                self.send("StartSynthesis", resp)
                return
        for xml_id in mats:
            self.store.consume_item(self.role_id, xml_id, 1)
        seq = int(self.store.kv_get(self.role_id, "synthesis_seq", 0) or 0) + 1
        self.store.kv_set(self.role_id, "synthesis_seq", seq)
        rows.append({"id": seq, "equipmentInfoId": book, "startTime": int(time.time())})
        self._synth_save(rows)
        self.send_items()
        resp["ret"] = RET_OK
        self.send("StartSynthesis", resp)

    def on_EndSynthesis(self, req):
        if not self.require_role():
            return
        sid = int(req.get("id", 0) or 0)
        resp = {"ret": RET_ERROR, "id": sid, "equipmentId": 0}
        rows = self._synth_list()
        found = None
        for s in rows:
            if int(s.get("id", 0)) == sid:
                found = s
                break
        if not found:
            self.send("EndSynthesis", resp)
            return
        if int(time.time()) < int(found.get("startTime", 0)) + SYNTH_SECONDS:
            self.send("EndSynthesis", resp)
            return
        rows = [s for s in rows if int(s.get("id", 0)) != sid]
        self._synth_save(rows)
        book = int(found.get("equipmentInfoId", 0))
        new_id = rewards.add_equipment(self.store, self.role_id, book)
        if new_id:
            self._push_add_card(self.store.get_card(self.role_id, new_id))
        resp.update({"ret": RET_OK if new_id else RET_ERROR, "equipmentId": new_id})
        self.send("EndSynthesis", resp)
