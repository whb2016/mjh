# -*- coding: utf-8 -*-
"""Gacha (pokie wheel), shop purchases, item use, exchange, login rewards, mail, card strengthening."""
import json
import logging
import random
import time

from mjdata import GAME, SERVER_TZ_OFFSET
import msgs
import rewards

log = logging.getLogger("mj.more")

RET_OK = 0
RET_ERROR = 1
RET_NO_PHYSICAL = 10003
RET_NO_ENERGY = 10004
RET_NO_GOLD = 10005
RET_NO_SILVER = 10006
RET_LEVEL = 10012
RET_BAD_REQUEST = 10026
RET_MAX_CARD = 800
VIP_RET_GIFT_CLAIMED = 10099   # VIP每日礼包已经领过了
VIP_RET_SHOP_LIMIT = 10101     # 到达当日VIP商城购买次数

# activity types (ui.uiActivity.ActivityModel)
ACT_RECHARGE = 1
ACT_LOGIN = 2
ACT_LEVEL = 3
ACT_WINE = 4
ACT_ANGEL = 10
RET_ACT_NO_LEVEL = 10012     # 未达到相应等级！
RET_ACT_NOT_READY = 10041    # 大侠，你还没有达到领取条件！
RET_ACT_ALREADY = 10098      # 您已经领过奖励了！
RET_ACT_DAILY_DONE = 10113   # 大侠，您已领取今日奖励！请明天再来！
RET_ACT_NOT_TIME = 10163     # 未到领奖时间

POKIE_TICKET = 114
POKIE_TYPES = (1, 2)
POKIE_COUNTS = (1, 10, 50)


class MoreMixin(object):
    # ==================================================================
    # generic helpers
    # ==================================================================
    def _silver(self):
        r = self.store.get_role(self.role_id)
        return int(r["unsafe_money"] or 0)

    def _spend_silver(self, amount):
        r = self.store.get_role(self.role_id)
        if amount <= 0:
            return True
        if (r["unsafe_money"] or 0) < amount:
            return False
        self.store.update_role_fields(self.role_id, unsafe_money=(r["unsafe_money"] or 0) - amount)
        return True

    def _kv_int(self, key, default=0):
        v = self.store.kv_get(self.role_id, key, None)
        try:
            return int(v) if v not in (None, "") else default
        except (TypeError, ValueError):
            return default

    def _grant_reward(self, rtype, value, size, out=None):
        """Grants one ChildNewActivityGoodInfo reward. Appends tuples to `out` (if given). Returns out."""
        if out is None:
            out = []
        rtype = int(rtype or 0)
        value = int(value or 0)
        size = int(size or 0)
        if rtype == 1:      # gold
            rewards.grant_gold(self.store, self.role_id, size)
            out.append(("gold", size))
        elif rtype == 2:    # silver
            rewards.grant_silver(self.store, self.role_id, size)
            out.append(("silver", size))
        elif rtype == 3:    # knight card
            cid = rewards.add_knight(self.store, self.role_id, value)
            if not cid:
                kid = rewards._pick_knight()
                cid = rewards.add_knight(self.store, self.role_id, kid["id"]) if kid else 0
            if cid:
                c = self.store.get_card(self.role_id, cid)
                out.append(("card", 0, cid, c["xml_id"]))
        elif rtype == 4:    # equipment card
            cid = rewards.add_equipment(self.store, self.role_id, value)
            if not cid:
                eid = rewards._pick_equipment()
                cid = rewards.add_equipment(self.store, self.role_id, eid["id"]) if eid else 0
            if cid:
                c = self.store.get_card(self.role_id, cid)
                out.append(("card", 1, cid, c["xml_id"]))
        elif rtype == 5:    # item
            inst = rewards.grant_item(self.store, self.role_id, value, max(1, size))
            if inst:
                out.append(("item", value, size, inst))
        elif rtype == 6:    # box / drop
            out.extend(rewards.grant_drop(self.store, self.role_id, value, max(1, size)))
        return out

    def _push_granted(self, out):
        """Pushes fresh state (role/cards/items) so the client can resolve newly granted things."""
        cards = [x for x in out if x[0] == "card"]
        items = [x for x in out if x[0] == "item"]
        if cards:
            self.send_cards()
        if items:
            self.send_items()
        self.send_role()

    # ==================================================================
    # PokieActivity (幸运转盘) — the main gacha
    # ==================================================================
    def _pokie_pool(self, ptype):
        if ptype == 2:
            pool = [i for i, r in GAME.pokie_rewards.items()
                    if int(r.get("colour", 0) or 0) >= 2 or i >= 113]
        else:
            pool = [i for i, r in GAME.pokie_rewards.items()
                    if int(r.get("colour", 0) or 0) < 2 and i < 113]
        pool.sort()
        return pool

    def _pokie_window(self):
        now = int(time.time())
        start = self._kv_int("pokie_start", 0)
        if not start:
            start = now - 3600
            self.store.kv_set(self.role_id, "pokie_start", start)
        reward_at = start + 7 * 86400
        end = reward_at + 86400
        return start, reward_at, end

    def on_CheckPokieStatus(self, req):
        start, reward_at, end = self._pokie_window()
        self.send("CheckPokieStatus", {"ret": RET_OK, "startTime": start, "rewardTime": reward_at,
                                       "endTime": end})

    def on_PokieBaseInfo(self, req):
        if not self.require_role():
            return
        self.send("PokieBaseInfo", {"ret": RET_OK, "point": self._kv_int("pokie_point", 0),
                                    "score": self._kv_int("pokie_score", 0),
                                    "give": 1 if self._kv_int("pokie_give", 0) else 0})

    def _pokie_ids(self, ptype):
        raw = self.store.kv_get(self.role_id, "pokie_ids_%d" % ptype, None)
        ids = []
        if raw:
            try:
                ids = [int(x) for x in json.loads(raw)]
            except (TypeError, ValueError):
                ids = []
        ids = [i for i in ids if i in GAME.pokie_rewards]
        if len(ids) != 8:
            pool = self._pokie_pool(ptype)
            ids = random.sample(pool, 8) if len(pool) >= 8 else (pool * 3)[:8]
            self.store.kv_set(self.role_id, "pokie_ids_%d" % ptype, json.dumps(ids))
        return ids

    def on_ApplyPokieList(self, req):
        if not self.require_role():
            return
        ptype = int(req.get("type", 1) or 1)
        is_reset = bool(req.get("isReset", False))
        if ptype not in POKIE_TYPES:
            self.send("ApplyPokieList", {"ret": RET_ERROR, "type": ptype, "isReset": is_reset, "ids": []})
            return
        if is_reset:
            pool = self._pokie_pool(ptype)
            ids = random.sample(pool, 8)
            self.store.kv_set(self.role_id, "pokie_ids_%d" % ptype, json.dumps(ids))
        else:
            ids = self._pokie_ids(ptype)
        self.send("ApplyPokieList", {"ret": RET_OK, "type": ptype, "isReset": is_reset, "ids": ids})

    def on_StartPlayPokie(self, req):
        r = self.require_role()
        if not r:
            return
        ptype = int(req.get("type", 1) or 1)
        count = int(req.get("count", 1) or 1)
        if ptype not in POKIE_TYPES or count not in POKIE_COUNTS:
            self.send("StartPlayPokie", {"ret": RET_ERROR, "type": ptype, "count": 0, "id": [],
                                         "rewards": [], "code": 0})
            return
        per = 1 if ptype == 1 else 10
        need = count * per
        have = self.store.count_item(self.role_id, POKIE_TICKET)
        n = min(count, have // per)
        code = 0
        if n <= 0:
            self.send("StartPlayPokie", {"ret": RET_OK, "type": ptype, "count": 0, "id": [],
                                         "rewards": [], "code": 3})
            return
        if n < count:
            code = 3
        if n > 0:
            self.store.consume_item(self.role_id, POKIE_TICKET, n * per)
        pool = self._pokie_ids(ptype)
        out = []
        ids = []
        rw = []
        score_add = 0
        point_add = 0
        for _ in range(n):
            if len(self.store.get_cards(self.role_id)) >= RET_MAX_CARD:
                code = 1
                break
            rid = random.choice(pool)
            row = GAME.pokie_rewards[rid]
            self._grant_reward(row.get("type", 0), row.get("value", 0), row.get("size", 0), out)
            ids.append(rid)
            rw.append({"type": int(row.get("type", 0) or 0), "value": int(row.get("value", 0) or 0),
                       "size": int(row.get("size", 0) or 0)})
            score_add += 10
            point_add += 5 * (int(row.get("colour", 0) or 0) + 1)
        self.store.kv_set(self.role_id, "pokie_score", self._kv_int("pokie_score", 0) + score_add)
        self.store.kv_set(self.role_id, "pokie_point", self._kv_int("pokie_point", 0) + point_add)
        self.push_all()
        self.send("StartPlayPokie", {"ret": RET_OK, "type": ptype, "count": len(ids), "id": ids,
                                     "rewards": rw, "code": code})
        log.info("role %s pokie type=%s count=%s -> ids=%s code=%s", self.role_id, ptype, len(ids), ids, code)

    def on_GetPokieRank(self, req):
        r = self.require_role()
        if not r:
            return
        mine = self._kv_int("pokie_point", 0)
        rows = [{"id": 900001, "name": "江湖新秀", "point": 100},
                {"id": 900002, "name": "武林豪杰", "point": 350},
                {"id": 900003, "name": "一代宗师", "point": 800},
                {"id": 900004, "name": "华山论剑", "point": 1500},
                {"id": 900005, "name": "天下第一", "point": 3000},
                {"id": r["id"], "name": r["name"], "point": mine}]
        rows.sort(key=lambda x: x["point"])
        self.send("GetPokieRank", {"ret": RET_OK, "ranks": rows})

    def on_GetPokieRankReward(self, req):
        r = self.require_role()
        if not r:
            return
        if self._kv_int("pokie_give", 0):
            self.send("GetPokieRankReward", {"ret": RET_OK, "rewards": []})
            return
        mine = self._kv_int("pokie_point", 0)
        # rank = 1 + number of bots with a higher score
        rank = 1 + sum(1 for p in (100, 350, 800, 1500, 3000) if p > mine)
        row = None
        for rr in GAME.pokie_rank_rewards:
            if int(rr.get("min_ranking", 0) or 0) <= rank <= int(rr.get("max_ranking", 0) or 0):
                row = rr
                break
        if row is None and GAME.pokie_rank_rewards:
            row = GAME.pokie_rank_rewards[-1]
        out = []
        rw = []
        if row:
            for i in range(1, 5):
                t = int(row.get("type_%d" % i, 0) or 0)
                v = int(row.get("value_%d" % i, 0) or 0)
                s = int(row.get("size_%d" % i, 0) or 0)
                if t and s:
                    self._grant_reward(t, v, s, out)
                    rw.append({"type": t, "value": v, "size": s})
        self.store.kv_set(self.role_id, "pokie_give", 1)
        self._push_granted(out)
        self.send("GetPokieRankReward", {"ret": RET_OK, "rewards": rw})

    # ==================================================================
    # Shop: sale items (chests / packs), items, exchange, use item
    # ==================================================================
    def _pay_currency(self, pay, cost):
        """Deducts `cost` of currency `pay` (1 silver, 2 gold, 4 pokie score)."""
        if cost <= 0:
            return True
        if pay == 1:
            return self._spend_silver(cost)
        if pay == 2:
            return self.store.spend_gold(self.role_id, cost)
        if pay == 4:
            have = self._kv_int("pokie_score", 0)
            if have < cost:
                return False
            self.store.kv_set(self.role_id, "pokie_score", have - cost)
            return True
        if pay == 3:   # guild personal contribution (帮贡)
            row = self.store.db.execute("SELECT contribute FROM sept_members WHERE role_id=?",
                                        (self.role_id,)).fetchone()
            if not row or int(row["contribute"] or 0) < cost:
                return False
            self.store.db.execute("UPDATE sept_members SET contribute=contribute-? WHERE role_id=?",
                                  (cost, self.role_id))
            self.store._commit()
            return True
        if pay == 7:   # guild soul (英魂)
            have = self._kv_int("sept_soul", 0)
            if have < cost:
                return False
            self.store.kv_set(self.role_id, "sept_soul", have - cost)
            return True
        return False

    def on_PurchaseItem(self, req):
        r = self.require_role()
        if not r:
            return
        iid = int(req.get("itemInfoId", 0) or 0)
        size = max(1, int(req.get("size", 1) or 1))
        pay = int(req.get("purchaseType", 1) or 1)
        if pay == 6:
            self._purchase_vip_shop_item(r, iid, size)
            return
        info = GAME.items.get(iid)
        if not info:
            self.send("PurchaseItem", {"ret": RET_BAD_REQUEST, "itemInfoId": iid, "size": 0})
            return
        open_lv = int(info.get("open_level", 0) or 0)
        if open_lv > 0 and r["level"] < open_lv:
            self.send("PurchaseItem", {"ret": RET_LEVEL, "itemInfoId": iid, "size": 0})
            return
        price_key = {1: "price_1", 2: "price_2", 3: "price_3", 4: "price_4", 5: "price_5",
                     6: "price_6", 7: "price_7"}.get(pay, "price_1")
        unit = int(info.get(price_key, 0) or 0)
        if unit <= 0:
            self.send("PurchaseItem", {"ret": RET_ERROR, "itemInfoId": iid, "size": 0})
            return
        if not self._pay_currency(pay, unit * size):
            code = RET_NO_SILVER if pay == 1 else (RET_NO_GOLD if pay == 2 else RET_ERROR)
            self.send("PurchaseItem", {"ret": code, "itemInfoId": iid, "size": 0})
            return
        rewards.grant_item(self.store, self.role_id, iid, size)
        self.push_all()
        self.send("PurchaseItem", {"ret": RET_OK, "itemInfoId": iid, "size": size})

    def on_PurchaseSaleItem(self, req):
        r = self.require_role()
        if not r:
            return
        sid = int(req.get("saleItemInfoId", 0) or 0)
        pay = int(req.get("purchaseType", 1) or 1)
        if pay == 6:
            self._purchase_vip_shop_saleitem(r, sid)
            return
        sale = GAME.sale_items.get(sid)
        if not sale:
            self.send("PurchaseSaleItem", {"ret": RET_BAD_REQUEST, "saleItemInfoId": sid})
            return
        open_lv = int(sale.get("open_level", 0) or 0)
        if open_lv > 0 and r["level"] < open_lv:
            self.send("PurchaseSaleItem", {"ret": RET_LEVEL, "saleItemInfoId": sid})
            return
        price_key = {1: "price_1", 2: "price_2", 3: "price_3", 4: "price_4", 5: "price_5",
                     6: "price_6", 7: "price_7"}.get(pay, "price_1")
        cost = int(sale.get(price_key, 0) or 0)
        if cost <= 0:
            self.send("PurchaseSaleItem", {"ret": RET_ERROR, "saleItemInfoId": sid})
            return
        if not self._pay_currency(pay, cost):
            code = RET_NO_SILVER if pay == 1 else (RET_NO_GOLD if pay == 2 else RET_ERROR)
            self.send("PurchaseSaleItem", {"ret": code, "saleItemInfoId": sid})
            return
        out = self._grant_sale_item(sale)
        resp = {"ret": RET_OK, "saleItemInfoId": sid}
        card = next((x for x in out if x[0] == "card"), None)
        item = next((x for x in out if x[0] == "item"), None)
        self.push_all()
        if card:
            resp["card"] = {"id": card[2], "type": card[1]}
            resp["dropSize"] = max(1, len([x for x in out if x[0] == "card"]))
        elif item:
            resp["itemId"] = item[3] or item[1]
            resp["dropSize"] = item[2]
        self.send("PurchaseSaleItem", resp)
        log.info("role %s purchase sale item %s pay=%s cost=%s -> %s", self.role_id, sid, pay, cost, out)

    def _grant_sale_item(self, sale):
        """Grants the contents of a sale_item_info.xml row; returns granted tuples."""
        stype = int(sale.get("type", 0) or 0)
        v1 = int(sale.get("value_1", 0) or 0)
        v2 = max(1, int(sale.get("value_2", 1) or 1))
        out = []
        if stype == 1:
            out = rewards.grant_drop(self.store, self.role_id, v1, v2)
        elif v1 in GAME.knights and v1 not in GAME.items:
            for _ in range(v2):
                cid = rewards.add_knight(self.store, self.role_id, v1)
                if cid:
                    out.append(("card", 0, cid, v1))
        elif v1 in GAME.equipment and v1 not in GAME.items:
            for _ in range(v2):
                cid = rewards.add_equipment(self.store, self.role_id, v1)
                if cid:
                    out.append(("card", 1, cid, v1))
        elif v1 in GAME.items:
            inst = rewards.grant_item(self.store, self.role_id, v1, v2)
            out.append(("item", v1, v2, inst))
        elif v1:
            out = rewards.grant_drop(self.store, self.role_id, v1, v2)
        return out

    def _exchange_for_item(self, it):
        info = GAME.items.get(it["xml_id"])
        if not info or int(info.get("type", 0) or 0) not in (9, 11, 14):
            return None
        ex = GAME.exchange.get(int(info.get("value", 0) or 0))
        if ex and int(ex.get("fragment_id", 0) or 0) == int(it["xml_id"]):
            return ex
        return GAME.exchange_by_item.get(it["xml_id"])

    def on_ExchangeCard(self, req):
        r = self.require_role()
        if not r:
            return
        inst = int(req.get("id", 0) or 0)
        it = self.store.get_item(self.role_id, inst)
        ex = self._exchange_for_item(it) if it else None
        if not ex:
            self.send("ExchangeCard", {"ret": RET_ERROR, "id": inst})
            return
        need = max(1, int(ex.get("value_2", 1) or 1))
        if it["stack_size"] < need:
            self.send("ExchangeCard", {"ret": RET_ERROR, "id": inst})
            return
        self.store.consume_item_by_id(self.role_id, inst, need)
        out = rewards.grant_drop(self.store, self.role_id, int(ex.get("box_id", 0) or 0), 1)
        card = next((x for x in out if x[0] == "card"), None)
        if not card and int(ex.get("card_type", 0) or 0) == 1:
            # fallback: grant any knight of the requested star
            kid = rewards._pick_knight(star=int(ex.get("star", 0) or 0) or None)
            if kid:
                cid = rewards.add_knight(self.store, self.role_id, kid["id"])
                c = self.store.get_card(self.role_id, cid)
                card = ("card", 0, cid, c["xml_id"])
        self.push_all()
        resp = {"ret": RET_OK, "id": inst}
        if card:
            resp["card"] = {"id": card[2], "type": card[1]}
        self.send("ExchangeCard", resp)
        log.info("role %s exchange item %s (xml %s) -> %s", self.role_id, inst, it["xml_id"], out)

    # ==================================================================
    # VIP privilege items: daily 行动丹 / 体力丹 usage limits
    # ==================================================================
    # The client (UINoItemDialog.updateVip) shows
    #   "今日可使用次数：{count}/{limit}"
    # where count comes from S2C_FlushPrivilegeItemStatus.pitem and limit is
    # SELF.vipPowerByType(3 for 行动丹 / 4 for 体力丹) for VIP, or the flat
    # Setting.noVipEnergyUserCounts / noVipPhysicalUserCounts (8) for non-VIP.
    # UINoItemDialog.useHandler also refuses to send C2S_UseItem when count <= 0.
    PILL_ITEM_IDS = (101, 102)     # 行动丹(小) / 行动丹(大): share the type-3 limit
    PHYSICAL_PILL_ITEM_ID = 103    # 体力大还丹: type-4 limit
    NO_VIP_PILL_LIMIT = 8
    RET_PILL_USE_LIMIT = 10102     # 到达当日最大使用次数
    RET_ENERGY_AT_MAX = 10158      # 行动力已达到上限
    RET_PHYSICAL_AT_MAX = 10159    # 体力已达到上限

    def _pill_kind(self, xml_id):
        if xml_id in self.PILL_ITEM_IDS:
            return "energy"
        if xml_id == self.PHYSICAL_PILL_ITEM_ID:
            return "physical"
        return None

    def _pill_daily_limit(self, r, kind):
        vip = int(r["vip_level"] or 0)
        if vip > 0:
            return GAME.vip_function_value(vip, 3 if kind == "energy" else 4)
        return self.NO_VIP_PILL_LIMIT

    def _pill_used_today(self, kind):
        if self._kv_int("pill_%s_day" % kind, -1) != self._today():
            return 0
        return self._kv_int("pill_%s_used" % kind, 0)

    def _pill_add_used(self, kind):
        used = self._pill_used_today(kind)   # read before the day key is rolled over
        self.store.kv_set(self.role_id, "pill_%s_day" % kind, self._today())
        self.store.kv_set(self.role_id, "pill_%s_used" % kind, used + 1)

    def _pill_remaining(self, r, kind):
        return max(0, self._pill_daily_limit(r, kind) - self._pill_used_today(kind))

    def send_privilege_items(self):
        r = self.store.get_role(self.role_id) if self.role_id else None
        if not r:
            return
        energy_left = self._pill_remaining(r, "energy")
        physical_left = self._pill_remaining(r, "physical")
        pitem = [{"itemInfoId": iid, "count": energy_left} for iid in self.PILL_ITEM_IDS]
        pitem.append({"itemInfoId": self.PHYSICAL_PILL_ITEM_ID, "count": physical_left})
        self.send("FlushPrivilegeItemStatus", {"pitem": pitem})

    def on_UseItem(self, req):
        r = self.require_role()
        if not r:
            return
        inst = int(req.get("itemId", 0) or 0)
        it = self.store.get_item(self.role_id, inst)
        if not it:
            self.send("UseItem", {"ret": RET_ERROR, "itemId": inst, "itemInfoId": 0})
            return
        info = GAME.items.get(it["xml_id"], {})
        itype = int(info.get("type", 0) or 0)
        value = int(info.get("value", 0) or 0)
        ok = False
        pill_kind = self._pill_kind(it["xml_id"])
        if itype == 1:      # energy potion: `value` permille of max energy
            lv = GAME.role_level_floor(r["level"])
            max_e = int(lv.get("max_energy", 8) or 8)
            if int(r["energy"] or 0) >= max_e:
                self.send("UseItem", {"ret": self.RET_ENERGY_AT_MAX, "itemId": inst, "itemInfoId": it["xml_id"]})
                return
            if self._pill_used_today("energy") >= self._pill_daily_limit(r, "energy"):
                self.send("UseItem", {"ret": self.RET_PILL_USE_LIMIT, "itemId": inst, "itemInfoId": it["xml_id"]})
                return
            amount = max(1, max_e * value // 1000)
            self.store.add_energy(self.role_id, amount)
            ok = True
        elif itype == 2:    # physical potion
            lv = GAME.role_level_floor(r["level"])
            max_p = int(lv.get("max_physical", 3) or 3)
            if int(r["physical"] or 0) >= max_p:
                self.send("UseItem", {"ret": self.RET_PHYSICAL_AT_MAX, "itemId": inst, "itemInfoId": it["xml_id"]})
                return
            if self._pill_used_today("physical") >= self._pill_daily_limit(r, "physical"):
                self.send("UseItem", {"ret": self.RET_PILL_USE_LIMIT, "itemId": inst, "itemInfoId": it["xml_id"]})
                return
            amount = max(1, max_p * value // 1000) if value else max_p
            self.store.add_physical(self.role_id, amount)
            ok = True
        elif itype == 3:    # silver ticket
            if it["xml_id"] in (104, 105):
                rewards.grant_safe_silver(self.store, self.role_id, value)
            else:
                rewards.grant_silver(self.store, self.role_id, value)
            ok = True
        elif itype == 6:    # peace shield / reclusion token: consumed only
            ok = True
        if not ok:
            self.send("UseItem", {"ret": RET_ERROR, "itemId": inst, "itemInfoId": it["xml_id"]})
            return
        self.store.consume_item_by_id(self.role_id, inst, 1)
        if pill_kind:
            self._pill_add_used(pill_kind)
            log.info("role %s used %s pill %s (xml %s): today %s/%s", self.role_id, pill_kind, inst,
                     it["xml_id"], self._pill_used_today(pill_kind), self._pill_daily_limit(r, pill_kind))
        self.push_all()
        if pill_kind:
            self.send_privilege_items()
        self.send("UseItem", {"ret": RET_OK, "itemId": inst, "itemInfoId": it["xml_id"]})

    # ==================================================================
    # Login rewards
    # ==================================================================
    def _login_reward_state(self, today):
        """Returns (claimed_ids, reset_ts) for today's 3 free-knight cards.

        Each of the 3 cards (id 1/2/3) can be claimed once per day; the client
        greys a card out while its times[i] is in the future and disables card 1
        once `timer` (remaining count) reaches 0.
        """
        reset_ts = int((today + 1) * 86400 - SERVER_TZ_OFFSET)
        claimed = set()
        if self._kv_int("loginreward_day", -1) == today:
            raw = self.store.kv_get(self.role_id, "loginreward_slots", None)
            if raw not in (None, ""):
                try:
                    mask = int(raw)
                    claimed = set(i for i in (1, 2, 3) if mask & (1 << (i - 1)))
                except (TypeError, ValueError):
                    claimed = set()
            else:
                # legacy kv: count only, first N slots treated as claimed
                n = max(0, min(3, self._kv_int("loginreward_count", 0)))
                claimed = set(range(1, n + 1))
        return claimed, reset_ts

    def on_LoginReward(self, req):
        if not self.require_role():
            return
        today = self._today()
        claimed, reset_ts = self._login_reward_state(today)
        now = int(time.time())
        times = [reset_ts if i in claimed else now - 1 for i in (1, 2, 3)]
        self.send("LoginReward", {"ret": RET_OK, "times": times,
                                  "timer": max(0, 3 - len(claimed))})

    def _today(self):
        return GAME.day_index()

    def _login_reward_knight(self, bid):
        # Card mapping in UIShopAward.swf (left to right): getAwardBtn3, 2, 1.
        # bid 3 = mostly 5-star, guaranteed 4-star; bid 2 = mostly 4-star,
        # guaranteed 3-star; bid 1 = small chance of 4-star, mostly 3-star.
        r = random.random()
        if bid == 3:
            stars = (5, 4) if r < 0.7 else (4, 3)
        elif bid == 2:
            stars = (4, 3) if r < 0.7 else (3,)
        else:
            stars = (4,) if r < 0.2 else (3, 4)
        for st in stars:
            k = rewards._pick_knight(star=st)
            if k:
                return k
        return rewards._pick_knight(star=4)

    def on_LoginRewardBranch(self, req):
        r = self.require_role()
        if not r:
            return
        bid = int(req.get("id", 0) or 0)
        today = self._today()
        claimed, _reset_ts = self._login_reward_state(today)
        if bid not in (1, 2, 3) or bid in claimed:
            self.send("LoginRewardBranch", {"ret": RET_ERROR})
            return
        knight = self._login_reward_knight(bid)
        cid = rewards.add_knight(self.store, self.role_id, knight["id"]) if knight else 0
        if not cid:
            self.send("LoginRewardBranch", {"ret": RET_ERROR})
            return
        claimed.add(bid)
        mask = 0
        for i in claimed:
            mask |= 1 << (i - 1)
        self.store.kv_set(self.role_id, "loginreward_day", today)
        self.store.kv_set(self.role_id, "loginreward_slots", mask)
        self.store.kv_set(self.role_id, "loginreward_count", len(claimed))
        card = self.store.get_card(self.role_id, cid)
        self.send_id(10016, "GetCard", {"unequippedKnight": [msgs.card_knight(card)]})
        self.send("LoginRewardBranch", {"ret": RET_OK, "card": {"id": cid, "type": 0}})
        log.info("role %s login reward card %s -> slot %s knight %s", self.role_id, bid, knight["id"], cid)

    # ==================================================================
    # VIP: info, daily gift, level gifts (大礼包), VIP shop
    # ==================================================================
    # Client flow for 充值 -> 查看详情 (UIVipPanel):
    #   GetVipInfo -> GetVipGiftStatus -> GetVipShopItemStatus -> load UIVipHome.swf
    # Every reply is required: a missing handler leaves the panel stuck on
    # "正在请求VIP数据" (UIWaiting is only removed in onLoaded).
    def _vip_level(self, r):
        return max(0, int(r["vip_level"] or 0))

    def _vip_daily_claimed(self, today):
        return self._kv_int("vip_daily_gift_day", -1) == today

    def _vip_gifts_bought(self):
        raw = self.store.kv_get(self.role_id, "vip_gifts_bought", "") or ""
        out = set()
        for part in str(raw).split(","):
            part = part.strip()
            if part.isdigit():
                out.add(int(part))
        return out

    def _vip_shop_bought(self, today):
        raw = self.store.kv_get(self.role_id, "vip_shop_bought", "") or ""
        try:
            obj = json.loads(raw)
            if int(obj.get("day", -1)) == today:
                return {str(k): int(v) for k, v in dict(obj.get("counts", {})).items()}
        except (ValueError, TypeError, AttributeError):
            pass
        return {}

    def _vip_shop_save(self, today, bought):
        self.store.kv_set(self.role_id, "vip_shop_bought",
                          json.dumps({"day": today, "counts": bought}))

    def _vip_shop_remaining(self, sid, row, bought):
        limit = int(row.get("ban_num", 0) or 0)
        return max(0, limit - int(bought.get(str(sid), 0)))

    def _vip_shop_status(self, today=None, only_sid=None):
        today = self._today() if today is None else today
        bought = self._vip_shop_bought(today)
        ids = [only_sid] if only_sid is not None else sorted(GAME.vip_shop_items)
        out = []
        for sid in ids:
            row = GAME.vip_shop_items.get(sid)
            if not row or not int(row.get("open", 1) or 0):
                continue
            out.append({"infoId": sid, "count": self._vip_shop_remaining(sid, row, bought)})
        return out

    def _vip_shop_row(self, r, re_type, re_id):
        lv = self._vip_level(r)
        for sid in sorted(GAME.vip_shop_items):
            row = GAME.vip_shop_items[sid]
            if (int(row.get("re_type", 0) or 0) == re_type
                    and int(row.get("re_id", 0) or 0) == re_id
                    and int(row.get("vip_level", 0) or 0) == lv
                    and int(row.get("open", 0) or 0)):
                return sid, row
        return None, None

    def _vip_shop_take(self, r, sid, row, size, today):
        """Checks the daily limit and deducts currency. Returns (ret, bought_map)."""
        bought = self._vip_shop_bought(today)
        used = int(bought.get(str(sid), 0))
        if used + size > int(row.get("ban_num", 0) or 0):
            return VIP_RET_SHOP_LIMIT, bought
        pay = int(row.get("buy_type", 2) or 2)
        cost = int(row.get("cost", 0) or 0) * size
        if cost <= 0 or not self._pay_currency(pay, cost):
            return (RET_NO_GOLD if pay == 2 else RET_NO_SILVER), bought
        bought[str(sid)] = used + size
        return RET_OK, bought

    def _vip_info_payload(self, r):
        lv = self._vip_level(r)
        can = lv >= 1 and not self._vip_daily_claimed(self._today())
        return {"ret": RET_OK, "vip": {
            "level": lv, "exp": int(r["vip_exp"] or 0), "canGetGift": can}}

    def push_vip_info(self):
        """Pushes the current VIP level/exp to every live VipService on the client.

        The client's VIP panel / recharge dialog keep the exp received from the
        last GetVipInfo; without this push a recharge only updates gold and
        (on level-up) the VIP level, leaving the progress text stale."""
        r = self.require_role()
        if not r:
            return
        self.send("GetVipInfo", self._vip_info_payload(r))

    def on_GetVipInfo(self, req):
        r = self.require_role()
        if not r:
            self.send("GetVipInfo", {"ret": RET_ERROR,
                                     "vip": {"level": 0, "exp": 0, "canGetGift": False}})
            return
        self.send("GetVipInfo", self._vip_info_payload(r))

    def on_GetVipGiftStatus(self, req):
        if not self.require_role():
            return
        bought = self._vip_gifts_bought()
        gifts = [{"id": gid, "canBuy": gid not in bought}
                 for gid in sorted(GAME.vip_level_gifts)]
        self.send("GetVipGiftStatus", {"ret": RET_OK, "gifts": gifts})

    def on_GetVipShopItemStatus(self, req):
        if not self.require_role():
            return
        self.send("GetVipShopItemStatus", {"ret": RET_OK,
                                           "vipItem": self._vip_shop_status()})

    def on_GetVipDailyGift(self, req):
        r = self.require_role()
        if not r:
            return
        lv = self._vip_level(r)
        today = self._today()
        if lv < 1:
            self.send("GetVipDailyGift", {"ret": RET_ERROR, "rewards": {"rewards": []}})
            return
        if self._vip_daily_claimed(today):
            self.send("GetVipDailyGift", {"ret": VIP_RET_GIFT_CLAIMED,
                                          "rewards": {"rewards": []}})
            return
        row = GAME.vip_level_rows.get(lv) or GAME.vip_level_rows[max(GAME.vip_level_rows)]
        out = []
        rw = []
        for i in range(1, 5):
            t = int(row.get("day_type_%d" % i, 0) or 0)
            v = int(row.get("day_value_%d" % i, 0) or 0)
            a = int(row.get("day_amount_%d" % i, 0) or 0)
            if t and a:
                self._grant_reward(t, v, a, out)
                rw.append({"type": t, "value": v, "size": a})
        self.store.kv_set(self.role_id, "vip_daily_gift_day", today)
        self._push_granted(out)
        self.send("GetVipDailyGift", {"ret": RET_OK, "rewards": {"rewards": rw}})
        log.info("role %s vip daily gift lv=%s -> %s", self.role_id, lv, rw)

    def on_BuyVipGift(self, req):
        r = self.require_role()
        if not r:
            return
        gid = int(req.get("id", 0) or 0)
        row = GAME.vip_level_gifts.get(gid)
        if not row:
            self.send("BuyVipGift", {"ret": RET_BAD_REQUEST, "id": gid})
            return
        if gid in self._vip_gifts_bought():
            self.send("BuyVipGift", {"ret": VIP_RET_SHOP_LIMIT, "id": gid})
            return
        if self._vip_level(r) < int(row.get("vip_level", 0) or 0):
            self.send("BuyVipGift", {"ret": RET_ERROR, "id": gid})
            return
        pay = int(row.get("buy_type", 2) or 2)
        cost = int(row.get("cost", 0) or 0)
        if not self._pay_currency(pay, cost):
            code = RET_NO_GOLD if pay == 2 else RET_NO_SILVER
            self.send("BuyVipGift", {"ret": code, "id": gid})
            return
        out = []
        rw = []
        for i in range(1, 6):
            t = int(row.get("type_%d" % i, 0) or 0)
            v = int(row.get("value_%d" % i, 0) or 0)
            a = int(row.get("amount_%d" % i, 1 if t else 0) or 0)
            if not t:
                continue
            out = self._grant_reward(t, v, a, out)
            rw.append({"type": t, "value": v, "size": a})
        bought = self._vip_gifts_bought()
        bought.add(gid)
        self.store.kv_set(self.role_id, "vip_gifts_bought", ",".join(str(x) for x in sorted(bought)))
        self._push_granted(out)
        self.send("BuyVipGift", {"ret": RET_OK, "id": gid, "rewards": {"rewards": rw}})
        log.info("role %s buy vip gift %s cost=%s -> %s", self.role_id, gid, cost, out)

    def _purchase_vip_shop_item(self, r, iid, size):
        if size < 1 or size > 999:
            self.send("PurchaseItem", {"ret": RET_BAD_REQUEST, "itemInfoId": iid, "size": 0})
            return
        sid, row = self._vip_shop_row(r, 2, iid)
        if not row:
            self.send("PurchaseItem", {"ret": RET_ERROR, "itemInfoId": iid, "size": 0})
            return
        today = self._today()
        code, bought = self._vip_shop_take(r, sid, row, size, today)
        if code != RET_OK:
            self.send("PurchaseItem", {"ret": code, "itemInfoId": iid, "size": 0})
            return
        self._vip_shop_save(today, bought)
        rewards.grant_item(self.store, self.role_id, iid, size)
        self.push_all()
        # Push only the changed row: the client's updateRewardItems() picks the
        # first shop item present in the status list, so a single-entry list
        # refreshes exactly the unit that was bought.
        self.send("GetVipShopItemStatus", {"ret": RET_OK,
                                           "vipItem": self._vip_shop_status(today, sid)})
        self.send("PurchaseItem", {"ret": RET_OK, "itemInfoId": iid, "size": size})
        log.info("role %s vip shop buy item %s x%s row=%s cost=%s", self.role_id, iid, size, sid,
                 row.get("cost"))

    def _purchase_vip_shop_saleitem(self, r, sale_id):
        sale = GAME.sale_items.get(sale_id)
        sid, row = self._vip_shop_row(r, 1, sale_id)
        if not row or not sale:
            self.send("PurchaseSaleItem", {"ret": RET_BAD_REQUEST, "saleItemInfoId": sale_id})
            return
        today = self._today()
        code, bought = self._vip_shop_take(r, sid, row, 1, today)
        if code != RET_OK:
            self.send("PurchaseSaleItem", {"ret": code, "saleItemInfoId": sale_id})
            return
        self._vip_shop_save(today, bought)
        out = self._grant_sale_item(sale)
        resp = {"ret": RET_OK, "saleItemInfoId": sale_id}
        card = next((x for x in out if x[0] == "card"), None)
        item = next((x for x in out if x[0] == "item"), None)
        self.push_all()
        if card:
            resp["card"] = {"id": card[2], "type": card[1]}
            resp["dropSize"] = max(1, len([x for x in out if x[0] == "card"]))
        elif item:
            resp["itemId"] = item[3] or item[1]
            resp["dropSize"] = item[2]
        self.send("GetVipShopItemStatus", {"ret": RET_OK,
                                           "vipItem": self._vip_shop_status(today, sid)})
        self.send("PurchaseSaleItem", resp)
        log.info("role %s vip shop buy sale item %s row=%s cost=%s -> %s", self.role_id, sale_id,
                 sid, row.get("cost"), out)

    # ==================================================================
    # Activities (升级礼包 / 首充礼包 / 100天奖励 / 对酒 / 参拜神仙)
    # ==================================================================
    def _activity_done_ts(self, aid, atype=None):
        """Unix ts when a permanent activity (first-recharge/login/level gift) was
        claimed, or 0. Migrates rows written by the old daily-only stub."""
        ts = self._kv_int("activity_done_%d" % aid, 0)
        if ts:
            return ts
        raw = self.store.kv_get(self.role_id, "activity_day_%d" % aid, None)
        if raw not in (None, ""):
            try:
                v = int(raw)
            except (TypeError, ValueError):
                return 0
            if v:
                ts = v if v >= 1000000 else int(time.time())
                self.store.kv_set(self.role_id, "activity_done_%d" % aid, ts)
                return ts
        return 0

    def _activity_day_ts(self, aid):
        """Unix ts when a daily activity (对酒) was claimed today, or 0."""
        raw = self.store.kv_get(self.role_id, "activity_day_%d" % aid, None)
        if raw in (None, ""):
            return 0
        try:
            v = int(raw)
        except (TypeError, ValueError):
            return 0
        today = self._today()
        if v >= 1000000:
            return v if GAME.day_index(v) == today else 0
        return int(time.time()) if v == today else 0  # legacy day-index value

    def _angel_ids(self):
        return sorted(aid for aid, row in GAME.activities.items()
                      if int(row.get("type", 0) or 0) == ACT_ANGEL)

    def _angel_state(self, today):
        """Returns (last claim day index, streak); resets a broken streak."""
        last = self._kv_int("angel_day", -1)
        streak = self._kv_int("angel_streak", 0)
        if last < today - 1:
            if streak:
                streak = 0
                self.store.kv_set(self.role_id, "angel_streak", 0)
            for x in self._angel_ids():
                if self._kv_int("angel_done_%d" % x, 0):
                    self.store.kv_set(self.role_id, "angel_done_%d" % x, "")
        # last == today (already claimed) keeps the streak as stored
        return last, streak

    def _finished_activities(self):
        """Finished activities pushed with GetActivity on Flush (id + endTime)."""
        out = []
        today = self._today()
        last_day, streak = self._angel_state(today)
        angel_ids = self._angel_ids()
        angel_done = set(angel_ids[:min(streak, len(angel_ids))]) if last_day in (today, today - 1) else set()
        for aid, row in GAME.activities.items():
            aid = int(aid)
            atype = int(row.get("type", 0) or 0)
            ts = 0
            if atype in (ACT_RECHARGE, ACT_LOGIN, ACT_LEVEL):
                ts = self._activity_done_ts(aid, atype)
            elif atype == ACT_WINE:
                ts = self._activity_day_ts(aid)
            elif atype == ACT_ANGEL:
                ts = self._kv_int("angel_done_%d" % aid, 0)
                if not ts and aid in angel_done:
                    # legacy row: claimed by the old stub, which stored no per-id timestamp
                    ts = int(time.time()) - (today - last_day) * 86400
                    self.store.kv_set(self.role_id, "angel_done_%d" % aid, ts)
            if ts:
                out.append({"id": aid, "endTime": int(ts)})
        return out

    def _activity_drop_count(self, drop_id, summary):
        """Activity awards carry the quantity in `summary` (e.g. 小喇叭 x10); drop
        names that already embed a count ("大行动力丹药*5") use their own."""
        name = GAME.drops.get(drop_id, "") or ""
        if "*" in name or "个" in name:
            return 1
        s = str(summary or "").strip()
        if s.isdigit() and int(s) > 0:
            return int(s)
        return 1

    def _push_activity_finished(self, aid, now):
        """Tells the client the activity is done so its button turns gray and
        the activity badges are recounted."""
        self.send("AddActivity", {"activity": {"id": int(aid), "endTime": int(now)}})

    def on_FinishActivity(self, req):
        r = self.require_role()
        if not r:
            return
        aid = int(req.get("activityInfoId", 0) or 0)
        row = GAME.activities.get(aid)
        if not row:
            self.send("FinishActivity", {"ret": RET_BAD_REQUEST, "activityInfoId": aid})
            return
        atype = int(row.get("type", 0) or 0)
        today = self._today()
        now = int(time.time())
        if atype == ACT_ANGEL:  # 参拜神仙: once a day, 80 / 100 / 120 gold by streak
            last, streak = self._angel_state(today)
            if last == today:
                self.send("FinishActivity", {"ret": RET_ACT_DAILY_DONE, "activityInfoId": aid})
                return
            ids = self._angel_ids()
            if not ids:
                self.send("FinishActivity", {"ret": RET_BAD_REQUEST, "activityInfoId": aid})
                return
            streak = streak + 1 if last == today - 1 else 1
            want = ids[min(streak, len(ids)) - 1]
            arow = GAME.activities.get(want, row)
            gold = int(arow.get("award_value_1", 0) or 0)
            if gold:
                rewards.grant_gold(self.store, self.role_id, gold)
            self.store.kv_set(self.role_id, "angel_day", today)
            self.store.kv_set(self.role_id, "angel_streak", streak)
            self.store.kv_set(self.role_id, "angel_done_%d" % want, now)
            self.send_role()
            self._push_activity_finished(want, now)
            self.send("FinishActivity", {"ret": RET_OK, "activityInfoId": int(want),
                                         "exp": 0, "money": 0, "gold": gold,
                                         "energy": 0, "physical": 0})
            log.info("role %s angel worship streak=%s -> %s gold=%s", self.role_id, streak, want, gold)
            return
        if atype == ACT_RECHARGE:
            if self._activity_done_ts(aid, atype):
                self.send("FinishActivity", {"ret": RET_ACT_ALREADY, "activityInfoId": aid})
                return
            if int(r["recharge_count"] or 0) < 1:
                self.send("FinishActivity", {"ret": RET_ACT_NOT_READY, "activityInfoId": aid})
                return
        elif atype == ACT_LOGIN:
            if self._activity_done_ts(aid, atype):
                self.send("FinishActivity", {"ret": RET_ACT_ALREADY, "activityInfoId": aid})
                return
            if int(r["login_count"] or 0) < int(row.get("value_1", 0) or 0):
                self.send("FinishActivity", {"ret": RET_ACT_NOT_READY, "activityInfoId": aid})
                return
        elif atype == ACT_LEVEL:
            if self._activity_done_ts(aid, atype):
                self.send("FinishActivity", {"ret": RET_ACT_ALREADY, "activityInfoId": aid})
                return
            if int(r["level"] or 0) < int(row.get("value_1", 0) or 0):
                self.send("FinishActivity", {"ret": RET_ACT_NO_LEVEL, "activityInfoId": aid})
                return
        elif atype == ACT_WINE:
            if self._activity_day_ts(aid):
                self.send("FinishActivity", {"ret": RET_ACT_DAILY_DONE, "activityInfoId": aid})
                return
            hour = ((now // 3600) + 8) % 24
            if not (int(row.get("value_1", 0) or 0) <= hour < int(row.get("value_2", 0) or 0)):
                self.send("FinishActivity", {"ret": RET_ACT_NOT_TIME, "activityInfoId": aid})
                return
        else:
            self.send("FinishActivity", {"ret": RET_BAD_REQUEST, "activityInfoId": aid})
            return

        out = []
        gold = money = 0
        energy = physical = 0
        if atype == ACT_WINE:
            # 对酒 restores all energy and physical power
            lv = GAME.role_level_floor(r["level"])
            max_e = int(lv.get("max_energy", 8) or 8)
            max_p = int(lv.get("max_physical", 3) or 3)
            energy = max(0, max_e - int(r["energy"] or 0))
            physical = max(0, max_p - int(r["physical"] or 0))
            self.store.update_role_fields(self.role_id, energy=max_e, physical=max_p,
                                          energy_ts=now, physical_ts=now)
        else:
            for i in (1, 2, 3, 4):
                rt = int(row.get("award_type_%d" % i, 0) or 0)
                val = int(row.get("award_value_%d" % i, 0) or 0)
                if not rt or not val:
                    continue
                if rt == 2:
                    rewards.grant_silver(self.store, self.role_id, val)
                    money += val
                elif rt == 3:
                    rewards.grant_gold(self.store, self.role_id, val)
                    gold += val
                elif rt == 4:
                    cnt = self._activity_drop_count(val, row.get("summary_%d" % i, ""))
                    out.extend(rewards.grant_drop(self.store, self.role_id, val, cnt))
                else:
                    log.warning("role %s activity %s award_type %s value %s not handled",
                                self.role_id, aid, rt, val)
        if atype == ACT_WINE:
            self.store.kv_set(self.role_id, "activity_day_%d" % aid, now)
        else:
            self.store.kv_set(self.role_id, "activity_done_%d" % aid, now)
        self._push_granted(out)
        self._push_activity_finished(aid, now)
        self.send("FinishActivity", {"ret": RET_OK, "activityInfoId": aid,
                                     "exp": 0, "money": money, "gold": gold,
                                     "energy": energy, "physical": physical})
        log.info("role %s finish activity %s type=%s gold=%s money=%s -> %s",
                 self.role_id, aid, atype, gold, money, out)

    # ==================================================================
    # 收集活动 (Collection_info.xml): get state + claim once collected cards
    # ==================================================================
    def _collection_done_ts(self, cid):
        return self._kv_int("collection_done_%d" % cid, 0)

    def _collection_codes(self):
        """combo codes of every card the role owns: knights -> reincarnate_code
        (same as client CCard.comboCode), equipment -> compound_code."""
        knight_codes = set()
        equip_codes = set()
        for c in self.store.get_cards(self.role_id):
            if c["kind"] == 0:
                info = GAME.knights.get(c["xml_id"])
                if info:
                    code = int(info.get("reincarnate_code", 0) or 0)
                    if code:
                        knight_codes.add(code)
            else:
                info = GAME.equipment.get(c["xml_id"])
                if info:
                    code = int(info.get("compound_code", 0) or 0)
                    if code:
                        equip_codes.add(code)
        return knight_codes, equip_codes

    def _collection_ready(self, row, knight_codes, equip_codes):
        for i in range(1, 7):
            t = int(row.get("type%d" % i, 0) or 0)
            code = int(row.get("id%d" % i, 0) or 0)
            if not t or not code:
                continue
            if t == 1 and code not in knight_codes:
                return False
            if t == 2 and code not in equip_codes:
                return False
        return True

    def on_GetCollectionUI(self, req):
        r = self.require_role()
        if not r:
            self.send("GetCollectionUI", {"ret": RET_ERROR, "collection": []})
            return
        out = []
        for cid in sorted(GAME.collections):
            ts = self._collection_done_ts(cid)
            out.append({"id": int(cid), "isAward": bool(ts), "rewardTime": int(ts)})
        self.send("GetCollectionUI", {"ret": RET_OK, "collection": out})

    def on_ExecuteCollectionTask(self, req):
        r = self.require_role()
        if not r:
            return
        cid = int(req.get("collectionId", 0) or 0)
        row = GAME.collections.get(cid)
        if not row:
            self.send("ExecuteCollectionTask", {"ret": RET_BAD_REQUEST, "collectionId": cid})
            return
        if self._collection_done_ts(cid):
            self.send("ExecuteCollectionTask", {"ret": RET_ACT_ALREADY, "collectionId": cid})
            return
        knight_codes, equip_codes = self._collection_codes()
        if not self._collection_ready(row, knight_codes, equip_codes):
            self.send("ExecuteCollectionTask", {"ret": RET_ACT_NOT_READY, "collectionId": cid})
            return
        rt = int(row.get("rewardtype", 0) or 0)
        val = int(row.get("value", 0) or 0)
        size = max(1, int(row.get("size", 1) or 1))
        granted = 0
        for _ in range(size):
            if rt == 1:
                granted += 1 if rewards.add_knight(self.store, self.role_id, val) else 0
            elif rt == 2:
                granted += 1 if rewards.add_equipment(self.store, self.role_id, val) else 0
            else:
                log.warning("role %s collection %s rewardtype %s not handled", self.role_id, cid, rt)
                break
        now = int(time.time())
        self.store.kv_set(self.role_id, "collection_done_%d" % cid, now)
        self.send_cards()
        self.send("ExecuteCollectionTask", {"ret": RET_OK, "collectionId": cid,
                                            "rewardType": rt, "value": val, "size": size})
        log.info("role %s collection task %s reward type=%s value=%s size=%s granted=%s",
                 self.role_id, cid, rt, val, size, granted)

    # DailyLoginRewards (今天可抽奖次数)
    def _daily_claimed(self):
        today = self._today()
        if self._kv_int("dailylogin_day", -1) != today:
            return set()
        raw = self.store.kv_get(self.role_id, "dailylogin_ids", "[]")
        try:
            return set(int(x) for x in json.loads(raw))
        except (TypeError, ValueError):
            return set()

    def _daily_remaining(self, r):
        claimed = self._daily_claimed()
        return [row for row in GAME.daily_login_rewards
                if int(row.get("level", 0) or 0) <= r["level"] and int(row["id"]) not in claimed]

    def on_GetDailyLoginRewards(self, req):
        r = self.require_role()
        if not r:
            return
        rem = self._daily_remaining(r)
        self.send("GetDailyLoginRewards", {"ret": RET_OK, "totalCount": len(GAME.daily_login_rewards),
                                           "remainCount": len(rem),
                                           "rewardIds": [int(x["id"]) for x in rem]})

    def on_ExecuteDailyLoginRewards(self, req):
        r = self.require_role()
        if not r:
            return
        rem = self._daily_remaining(r)
        if not rem:
            self.send("ExecuteDailyLoginRewards", {"ret": RET_ERROR, "rewardId": 0, "remainCount": 0,
                                                   "type": 0, "size": 0, "value": 0})
            return
        row = rem[0]
        out = self._grant_reward(row.get("type", 5), row.get("value", 0), row.get("size", 0))
        claimed = self._daily_claimed()
        claimed.add(int(row["id"]))
        self.store.kv_set(self.role_id, "dailylogin_day", self._today())
        self.store.kv_set(self.role_id, "dailylogin_ids", json.dumps(sorted(claimed)))
        left = len(self._daily_remaining(r))
        self._push_granted(out)
        self.send("ExecuteDailyLoginRewards", {"ret": RET_OK, "rewardId": int(row["id"]), "remainCount": left,
                                               "type": int(row.get("type", 5) or 5),
                                               "size": int(row.get("size", 0) or 0),
                                               "value": int(row.get("value", 0) or 0)})

    # ==================================================================
    # Mail
    # ==================================================================
    def on_GetMail(self, req):
        if not self.require_role():
            return
        ids = req.get("id") or []
        if isinstance(ids, int):
            ids = [ids]
        out = []
        for mid in ids:
            m = self.store.get_mail(self.role_id, int(mid))
            if not m:
                continue
            body = self.store.get_mail_body(m["id"])
            key, value, source_id = [], [], 0
            if body:
                source_id = int(body.get("source_id") or 0)
                try:
                    data = json.loads(body.get("content") or "{}")
                    key = [str(x) for x in (data.get("key") or [])]
                    value = [str(x) for x in (data.get("value") or [])]
                except (TypeError, ValueError):
                    pass
            out.append({"id": m["id"], "sourceId": source_id, "state": max(1, int(m["state"] or 0)),
                        "key": key, "value": value, "mailInfoId": m["mail_info_id"]})
        self.send("GetMail", {"ret": RET_OK, "mail": out})

    def on_ReadMail(self, req):
        if not self.require_role():
            return
        ids = req.get("id") or []
        if isinstance(ids, int):
            ids = [ids]
        done = []
        for mid in ids:
            if self.store.set_mail_state(self.role_id, int(mid), 2):
                done.append(int(mid))
        self.send("ReadMail", {"ret": RET_OK, "id": done})

    def on_ProcessMail(self, req):
        if not self.require_role():
            return
        mid = int(req.get("id", 0) or 0)
        if not self.store.set_mail_state(self.role_id, mid, 3):
            self.send("ProcessMail", {"ret": RET_ERROR, "id": mid})
            return
        self.send("ProcessMail", {"ret": RET_OK, "id": mid})

    # ==================================================================
    # Fixed activity page (精华商店 tab) minimal responses so the page
    # does not hang on its loading mask and 江湖BOSS tab stays reachable
    # ==================================================================
    def on_GetSecretShopData(self, req):
        if not self.require_role():
            return
        self.send("GetSecretShopData", {"ret": RET_OK, "list": {"ss": []},
                                        "refreshRemainTime": 3600, "freeRefreshCount": 1})

    def on_RefreshSecretShop(self, req):
        if not self.require_role():
            return
        self.send("RefreshSecretShop", {"ret": RET_OK, "list": {"ss": []},
                                        "refreshRemainTime": 3600, "freeRefreshCount": 1})

    # ==================================================================
    # Card growth: StrengthenCard (强化)
    # ==================================================================
    def _total_exp(self, info, card):
        min_level = int(info.get("min_level", 1) or 1)
        total = int(card["exp"] or 0)
        for lv in range(min_level, int(card["level"] or 1)):
            total += rewards.card_exp_need(info, lv)
        return total

    def on_StrengthenCard(self, req):
        r = self.require_role()
        if not r:
            return
        tid = int(req.get("targetCardId", 0) or 0)
        ttype = int(req.get("targetCardType", 0) or 0)
        src_ids = [int(x) for x in (req.get("sourceCardId") or [])]
        err = {"ret": RET_ERROR, "targetCardId": tid, "targetCardType": ttype, "sourceCardInfoId": []}
        tgt = self.store.get_card(self.role_id, tid)
        if not tgt or not src_ids:
            self.send("StrengthenCard", err)
            return
        tgt_kind = 0 if ttype == 0 else 1
        if tgt["kind"] != tgt_kind:
            self.send("StrengthenCard", err)
            return
        info = (GAME.knights if tgt["kind"] == 0 else GAME.equipment).get(tgt["xml_id"])
        if not info or int(tgt["level"] or 1) >= int(info.get("max_level", 1) or 1):
            self.send("StrengthenCard", err)
            return
        knight_ids, equip_ids = self._equipped_ids()
        equipped = knight_ids | equip_ids
        srcs = []
        for sid in src_ids:
            if sid == tid or sid in equipped or sid in [s["id"] for s in srcs]:
                self.send("StrengthenCard", err)
                return
            s = self.store.get_card(self.role_id, sid)
            if not s or s["kind"] != tgt_kind:
                self.send("StrengthenCard", err)
                return
            srcs.append(s)
        cost = 0
        gain = 0
        for s in srcs:
            sinfo = (GAME.knights if s["kind"] == 0 else GAME.equipment).get(s["xml_id"], {})
            star = int(s.get("init_star", 0) or sinfo.get("star", 1) or 1)
            mult = 1.0
            if s["kind"] == 0:
                if star == 4:
                    mult = 1.7
                elif star in (5, 6):
                    mult = 3.0
            cost += int(int(sinfo.get("sacrifice_cost", 0) or 0) * mult)
            gain += self._total_exp(sinfo, s) + int(sinfo.get("sacrifice_exp", 0) or 0)
        if not self._spend_silver(cost):
            self.send("StrengthenCard", dict(err, ret=RET_NO_SILVER))
            return
        if gain > 0:
            gain = int(gain * random.uniform(0.6, 0.7))
            gain = max(1, gain) if gain else 0
        for s in srcs:
            self.store.delete_card(self.role_id, s["id"])
        if gain > 0:
            rewards.add_card_exp(self.store, self.role_id, tgt, gain)
        self.push_all()
        self.send("StrengthenCard", {"ret": RET_OK, "targetCardId": tid, "targetCardType": ttype,
                                     "sourceCardInfoId": [s["xml_id"] for s in srcs]})
        log.info("role %s strengthen card %s with %s cost=%s gain=%s", self.role_id, tid,
                 [s["id"] for s in srcs], cost, gain)
