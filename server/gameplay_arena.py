# -*- coding: utf-8 -*-
"""Arena (竞技场), arena shop, reports, rank list and the contest/PT list stubs."""
import logging
import random
import time

from mjdata import GAME
import combat
import rewards

log = logging.getLogger("mj.arena")

RET_OK = 0
RET_ERROR = 1
RET_NO_GOLD = 10005
RET_NO_TARGET = 10008
RET_LEVEL = 10012
RET_BAD_REQUEST = 10026
RET_BATTLE_CD = 10040
RET_MAX_PURCHASE = 10071
RET_NO_REPUTATION = 10156
RET_ARENA_COUNT_FULL = 10157
RET_MAX_ARENA = 10011
RET_RANK_CHANGED = 10566
RET_GOLD_NOT_ENOUGH = 10005

BOT_ID_BASE = 2000000
DAILY_ATTEMPTS = 10
ATTEMPTS_PER_BUY = 5

_BOT_NAMES = ["独孤求败", "东方未明", "风清扬", "令狐冲", "张无忌", "杨过", "郭靖", "黄蓉", "乔峰", "段誉",
              "虚竹", "王语嫣", "小龙女", "韦小宝", "赵敏", "周芷若", "胡斐", "苗人凤", "袁承志", "夏雪宜",
              "陈近南", "洪七公", "欧阳锋", "黄药师", "一灯大师", "周伯通", "任我行", "向问天", "左冷禅", "岳不群",
              "林平之", "谢逊", "张三丰", "灭绝师太", "金轮法王", "李莫愁", "梅超风", "阿紫", "游坦之", "慕容复"]
_BOT_KNIGHTS = [140, 133, 129, 128, 130, 100296, 100297, 100298, 100299, 100201, 20001, 20002, 20003, 20004]


def box_for_rank(rank):
    if rank <= 1:
        return 1
    if rank == 2:
        return 2
    if rank <= 5:
        return 3
    if rank <= 10:
        return 4
    if rank <= 20:
        return 5
    if rank <= 50:
        return 6
    return 7


def _bot_for_rank(rank):
    """Deterministic arena bot for a given rank."""
    rng = random.Random(rank * 7919 + 13)
    name = _BOT_NAMES[rank % len(_BOT_NAMES)]
    level = max(1, min(750, 1 + (10000 - rank) // 25))
    power = int(700 + max(0, 10000 - rank) * 3)
    atk_role = power // 4
    dfn_role = power // 4
    rest = power - atk_role - dfn_role
    n = 2 if rank > 9000 else 3
    knights = []
    for i in range(n):
        kid = rng.choice(_BOT_KNIGHTS)
        a = rest // 2 // n
        d = rest - rest // 2 // n
        d = max(1, d // n)
        knights.append({"id": -(i + 1), "knightInfoId": kid, "attack": a, "defend": d,
                        "knightAdvance": 0})
    role = {"id": BOT_ID_BASE + rank, "name": name, "level": level,
            "attack": atk_role + sum(k["attack"] for k in knights),
            "defend": dfn_role + sum(k["defend"] for k in knights)}
    return {"id": BOT_ID_BASE + rank, "name": name, "level": level, "rank": rank,
            "role": role, "knights": knights}


class ArenaMixin(object):
    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    def _arena_int(self, key, default=0):
        v = self.store.kv_get(self.role_id, key, None)
        try:
            return int(v) if v not in (None, "") else default
        except (TypeError, ValueError):
            return default

    def _spend_gold(self, gold):
        r = self.store.get_role(self.role_id)
        have = (r["purchased_gold"] or 0) + (r["presented_gold"] or 0)
        if have < gold:
            return False
        if gold <= 0:
            return True
        p = min(r["presented_gold"] or 0, gold)
        self.store.update_role_fields(
            self.role_id, presented_gold=(r["presented_gold"] or 0) - p,
            purchased_gold=(r["purchased_gold"] or 0) - (gold - p))
        return True

    def _arena_ensure_day(self):
        """Daily reset of attempts and purchases."""
        today = GAME.day_index()
        if self._arena_int("arena_day", -1) != today:
            self.store.kv_set(self.role_id, "arena_day", today)
            self.store.kv_set(self.role_id, "arena_count", DAILY_ATTEMPTS)
            self.store.kv_set(self.role_id, "arena_bought", 0)
            self.store.db.execute("DELETE FROM arena_shop WHERE role_id=?", (self.role_id,))
            self.store._commit()

    def _arena_next_award_ts(self):
        """Next daily settlement: 21:00 UTC+8."""
        ts = int(time.time())
        shifted = ts + 8 * 3600
        day_start = shifted - (shifted % 86400)
        target = day_start + 21 * 3600
        if ts >= target:
            target += 86400
        return target - 8 * 3600

    def _arena_settle(self):
        a = self.store.get_arena(self.role_id)
        next_at = self._arena_int("arena_next_award", 0)
        if next_at == 0:
            next_at = self._arena_next_award_ts()
            self.store.kv_set(self.role_id, "arena_next_award", next_at)
        now = int(time.time())
        if now >= next_at:
            if self._arena_int("arena_award_box", 0) == 0 and a["amount"] is not None:
                self.store.kv_set(self.role_id, "arena_award_box", box_for_rank(a["rank"]))
            next_at = self._arena_next_award_ts()
            while next_at <= now:
                next_at += 86400
            self.store.kv_set(self.role_id, "arena_next_award", next_at)
        return next_at

    def _arena_state(self):
        self._arena_ensure_day()
        a = self.store.get_arena(self.role_id)
        cd = self._arena_int("arena_cd_until", 0)
        cooldown = max(0, cd - int(time.time()))
        count = self._arena_int("arena_count", DAILY_ATTEMPTS)
        return a, count, cooldown

    def _arena_role_msg(self, aid, name, level, rank, win_exp=0, win_amount=0):
        return {"id": aid, "name": name, "level": level, "rank": rank,
                "winMoney": 0, "winAmount": win_amount, "winExp": win_exp,
                "loseMoney": 0, "loseAmount": 0, "loseExp": 0}

    def _own_preview_knight(self):
        r = self.role()
        _, knights, _, _ = combat.own_battle_side(self.store, r)
        return {"id": knights[0]["id"] if knights else 0,
                "knightInfoId": knights[0]["knightInfoId"] if knights else 0,
                "knightAdvance": knights[0].get("knightAdvance", 0) if knights else 0}

    # ------------------------------------------------------------------
    # handlers
    # ------------------------------------------------------------------
    def arena_send_state(self):
        """Pushes S2C_GetArena (also used by game.Session.send_arena)."""
        if not self.role_id or not self.store.get_role(self.role_id):
            return
        a, count, cooldown = self._arena_state()
        self.send("GetArena", {"arena": {
            "id": 1, "rank": a["rank"], "highestRank": a["highest_rank"],
            "lastRank": a["last_rank"], "remainingCooldown": cooldown,
            "remainingCount": count, "amount": a["amount"], "roleId": self.role_id}})

    def on_GetRemainingArenaAwardDuration(self, req):
        if not self.require_role():
            return
        next_at = self._arena_settle()
        self.send("GetRemainingArenaAwardDuration",
                  {"ret": RET_OK, "duration": max(0, next_at - int(time.time()))})

    def on_GetArenaAward(self, req):
        if not self.require_role():
            return
        self._arena_settle()
        self.send("GetArenaAward", {"ret": RET_OK,
                                    "arenaAwardInfoId": self._arena_int("arena_award_box", 0)})

    def _ranking_rows(self, limit=50, include_self=True):
        rows = []
        me = self.store.get_role(self.role_id) if self.role_id else None
        seen_self = False
        for r, a in self.store.arena_top_roles(limit):
            rows.append(self._arena_role_msg(r["id"], r["name"], r["level"], a["rank"]))
            if me and r["id"] == me["id"]:
                seen_self = True
        if include_self and me and not seen_self:
            a = self.store.get_arena(me["id"])
            rows.append(self._arena_role_msg(me["id"], me["name"], me["level"], a["rank"]))
        rows.sort(key=lambda x: (x["rank"], x["id"]))
        return rows

    def on_GetRanking(self, req):
        rows = self._ranking_rows(50, include_self=True)
        self.send("GetRanking", {"role": rows})

    def on_GetArenaRole(self, req):
        r = self.require_role()
        if not r:
            return
        a, count, cooldown = self._arena_state()
        my_rank = a["rank"]
        win_exp = 10 + r["level"] * 2
        entries = []
        my_knight = self._own_preview_knight()
        entries.append((my_rank, {"id": r["id"], "name": r["name"], "level": r["level"], "rank": my_rank,
                                  "winMoney": 0, "winAmount": 30, "winExp": win_exp,
                                  "loseMoney": 0, "loseAmount": 0, "loseExp": 0}, my_knight))
        for delta in (-4, -3, -2, -1, 1, 2, 3, 4):
            rk = my_rank + delta
            if rk < 1 or rk > 99999:
                continue
            bot = _bot_for_rank(rk)
            lead = bot["knights"][0]["knightInfoId"] if bot["knights"] else 0
            entries.append((rk, {"id": bot["id"], "name": bot["name"], "level": bot["level"], "rank": rk,
                                 "winMoney": 0, "winAmount": 30 + max(0, my_rank - rk), "winExp": 15 + bot["level"] * 2,
                                 "loseMoney": 0, "loseAmount": 0, "loseExp": 0},
                            {"id": bot["id"], "knightInfoId": lead, "knightAdvance": 0}))
        entries.sort(key=lambda x: x[0])
        self.send("GetArenaRole", {"ret": RET_OK,
                                   "role": [e[1] for e in entries],
                                   "knight": [e[2] for e in entries]})

    def on_Arena(self, req):
        r = self.require_role()
        if not r:
            return
        opp_id = int(req.get("roleId", 0) or 0)
        opp_rank_req = int(req.get("roleRank", 0) or 0)
        a, count, cooldown = self._arena_state()
        if cooldown > 0:
            self.send("Arena", {"ret": RET_BATTLE_CD})
            return
        if count <= 0:
            self.send("Arena", {"ret": RET_MAX_ARENA})
            return
        if opp_id < BOT_ID_BASE + 1 or opp_id > BOT_ID_BASE + 99999:
            self.send("Arena", {"ret": RET_NO_TARGET})
            return
        opp_rank = opp_id - BOT_ID_BASE
        opp = _bot_for_rank(opp_rank)
        if opp_rank_req and opp_rank_req != opp_rank:
            self.send("Arena", {"ret": RET_RANK_CHANGED})
            return
        own_role, own_knights, own_atk, own_def = combat.own_battle_side(self.store, r)
        opp_role = opp["role"]
        opp_knights = opp["knights"]
        win = combat.decide_win(own_atk, own_def, opp_role["attack"], opp_role["defend"], 1)
        even = abs((own_atk + own_def) - (opp_role["attack"] + opp_role["defend"]))
        if even < 60:
            win = own_atk + own_def >= opp_role["attack"] + opp_role["defend"]

        win_exp = 10 + max(1, opp["level"]) * 2
        win_amount = 30 + max(0, a["rank"] - opp_rank)
        lose_exp = 5
        lose_amount = 5
        old_rank = a["rank"]
        new_rank = old_rank
        fields = {}
        if win:
            rewards.add_role_exp(self.store, self.role_id, win_exp)
            fields["amount"] = (a["amount"] or 0) + win_amount
            if opp_rank < old_rank:
                new_rank = opp_rank
                fields["rank"] = new_rank
                fields["last_rank"] = old_rank
                fields["highest_rank"] = min(a["highest_rank"] or old_rank, new_rank)
        else:
            rewards.add_role_exp(self.store, self.role_id, lose_exp)
            fields["amount"] = (a["amount"] or 0) + lose_amount
        if fields:
            self.store.update_arena(self.role_id, **fields)
        self.store.kv_set(self.role_id, "arena_count", max(0, count - 1))
        cooldown_s = int(self.cfg.get("arena_cooldown", 0) if hasattr(self, "cfg") else 0)
        if cooldown_s > 0:
            self.store.kv_set(self.role_id, "arena_cd_until", int(time.time()) + cooldown_s)
        rank_change = new_rank if new_rank != old_rank else 0
        self.store.add_arena_report(self.role_id, opp["name"], win, True, rank_change)

        lv = r["level"]
        preview = {"id": opp["id"], "name": opp["name"], "level": opp["level"],
                   "minAttack": opp_role["attack"] // 2, "maxAttack": opp_role["attack"],
                   "winMoney": 0, "winMoneyBonus": 0, "winExp": win_exp, "winExpBonus": 0,
                   "loseMoney": 0, "loseExp": lose_exp, "winAmount": win_amount, "loseAmount": lose_amount}
        self.send("Arena", {
            "ret": RET_OK, "isOwnWinning": bool(win),
            "winAmount": win_amount if win else 0, "winExp": win_exp if win else 0,
            "loseAmount": lose_amount if not win else 0, "loseExp": lose_exp if not win else 0,
            "winMoney": 0, "loseMoney": 0, "isOwnOffensive": True,
            "preview": preview,
            "ownRole": own_role, "opponentRole": opp_role,
            "ownKnight": own_knights, "opponentKnight": opp_knights})
        self.send_role()
        self.arena_send_state()
        log.info("role %s arena vs %s(rank %s) win=%s rank %s->%s", self.role_id, opp["name"], opp_rank,
                 win, old_rank, new_rank)

    def on_ReceiveArenaAward(self, req):
        r = self.require_role()
        if not r:
            return
        self._arena_settle()
        box = self._arena_int("arena_award_box", 0)
        info = GAME.arena_award.get(box)
        if not info:
            self.send("ReceiveArenaAward", {"ret": RET_NO_TARGET})
            return
        amount = int(info.get("value_2", 0) or 0)
        a = self.store.get_arena(self.role_id)
        self.store.update_arena(self.role_id, amount=(a["amount"] or 0) + amount)
        out = []
        drop_id = int(info.get("value_1", 0) or 0)
        if drop_id:
            out = rewards.grant_drop(self.store, self.role_id, drop_id)
        award_items = []
        card_msg = None
        for item in out:
            if item[0] == "card" and card_msg is None:
                card_msg = {"id": item[2], "type": item[1]}
            elif item[0] == "item":
                inst = item[3] or item[1]
                row = self.store.get_item(self.role_id, inst)
                if row:
                    award_items.append({"itemId": row["id"], "itemSize": row["stack_size"]})
        if not award_items and card_msg is None:
            # the client dereferences awardItem[0] when there is no card
            inst = self.store.add_item(self.role_id, 109, 2)
            row = self.store.get_item(self.role_id, inst)
            if row:
                award_items.append({"itemId": row["id"], "itemSize": row["stack_size"]})
        self.store.kv_set(self.role_id, "arena_award_box", 0)
        self.store.kv_set(self.role_id, "arena_next_award", self._arena_next_award_ts())
        self.push_all()
        resp = {"ret": RET_OK, "gold": 0, "money": 0, "amount": amount, "awardItem": award_items}
        if card_msg:
            resp["card"] = card_msg
        self.send("ReceiveArenaAward", resp)
        self.arena_send_state()
        log.info("role %s arena award box %s -> amount %s items %s", self.role_id, box, amount, award_items)

    def on_NewArenaReportNum(self, req):
        if not self.require_role():
            return
        self.send("NewArenaReportNum", {"ret": RET_OK,
                                        "num": self.store.arena_unread_reports(self.role_id)})

    def on_ArenaReportList(self, req):
        if not self.require_role():
            return
        rows = self.store.arena_reports(self.role_id, 50)
        self.store.arena_mark_reports_read(self.role_id)
        self.send("ArenaReportList", {"ret": RET_OK, "reports": [
            {"opponentRoleName": x["opponent_name"], "time": x["time"], "isWin": bool(x["is_win"]),
             "isInitiative": bool(x["is_initiative"]), "rank": x["rank"]} for x in rows]})

    def on_GetArenaShopUI(self, req):
        r = self.require_role()
        if not r:
            return
        self._arena_ensure_day()
        mall = int(req.get("mall", 1) or 1)
        bought = self.store.arena_shop_counts(self.role_id)
        rows = [x for x in GAME.shop_items if x.get("mall") == mall]
        self.send("GetArenaShopUI", {"ret": RET_OK, "ass": [
            {"xmlId": x["id"], "count": bought.get(x["id"], 0)} for x in rows]})

    def on_PurchaseGoods(self, req):
        r = self.require_role()
        if not r:
            return
        self._arena_ensure_day()
        row_id = int(req.get("xmlId", 0) or 0)
        num = max(1, int(req.get("num", 1) or 1))
        row = GAME.shop_items_by_id.get(row_id)
        if not row or row.get("mall") != 1:
            self.send("PurchaseGoods", {"ret": RET_BAD_REQUEST})
            return
        if r["level"] < int(row.get("level", 0) or 0):
            self.send("PurchaseGoods", {"ret": RET_LEVEL})
            return
        bought = self.store.arena_shop_counts(self.role_id).get(row_id, 0)
        if row.get("shop_type") == 1 and bought + num > int(row.get("num", 0) or 0):
            self.send("PurchaseGoods", {"ret": RET_MAX_PURCHASE})
            return
        cost = int(row.get("cost", 0) or 0) * num
        a = self.store.get_arena(self.role_id)
        if (a["amount"] or 0) < cost:
            self.send("PurchaseGoods", {"ret": RET_NO_REPUTATION})
            return
        self.store.update_arena(self.role_id, amount=(a["amount"] or 0) - cost)
        self.store.arena_shop_add(self.role_id, row_id, num)
        goods = int(row.get("goods_id", 0) or 0)
        if goods:
            rewards.grant_item(self.store, self.role_id, goods, num)
        self.send_items()
        self.send("PurchaseGoods", {"ret": RET_OK, "amount": self.store.get_arena(self.role_id)["amount"]})
        self.arena_send_state()

    def on_GetArenaDekaronBuyCost(self, req):
        if not self.require_role():
            return
        self._arena_ensure_day()
        n = self._arena_int("arena_bought", 0)
        gold = GAME.dekaron_buy.get(n)
        if gold is None:
            self.send("GetArenaDekaronBuyCost", {"ret": RET_MAX_PURCHASE, "goldCost": 0, "boughtCount": n})
            return
        self.send("GetArenaDekaronBuyCost", {"ret": RET_OK, "goldCost": gold, "boughtCount": n})

    def on_BuyArenaDekaron(self, req):
        r = self.require_role()
        if not r:
            return
        self._arena_ensure_day()
        a, count, cooldown = self._arena_state()
        if count >= DAILY_ATTEMPTS:
            self.send("BuyArenaDekaron", {"ret": RET_ARENA_COUNT_FULL})
            return
        n = self._arena_int("arena_bought", 0)
        gold = GAME.dekaron_buy.get(n)
        if gold is None:
            self.send("BuyArenaDekaron", {"ret": RET_MAX_PURCHASE})
            return
        if not self._spend_gold(gold):
            self.send("BuyArenaDekaron", {"ret": RET_NO_GOLD})
            return
        self.store.kv_set(self.role_id, "arena_bought", n + 1)
        self.store.kv_set(self.role_id, "arena_count", count + ATTEMPTS_PER_BUY)
        self.send("BuyArenaDekaron", {"ret": RET_OK})
        self.send_role()
        self.arena_send_state()

    # ------------------------------------------------------------------
    # contest (比武) + chivalrous (武道) + PT (夺宝)
    # ------------------------------------------------------------------
    def _preview_for_role(self, target):
        role, knights, atk, dfn = combat.own_battle_side(self.store, target)
        prev = {"id": role["id"], "name": role["name"], "level": role["level"],
                "minAttack": role["attack"] // 2, "maxAttack": role["attack"],
                "winMoney": 0, "winMoneyBonus": 0, "winExp": 10, "winExpBonus": 0,
                "loseMoney": 0, "loseExp": 0, "winAmount": 0, "loseAmount": 0}
        pk = {"id": knights[0]["id"] if knights else 0,
              "knightInfoId": knights[0]["knightInfoId"] if knights else 0, "knightAdvance": 0}
        return {"role": prev, "knight": pk, "role_raw": role, "knights": knights}

    def _ct_int_of(self, role_id, key, default=0):
        try:
            v = self.store.kv_get(role_id, key, None)
            return int(v) if v not in (None, "") else default
        except (TypeError, ValueError):
            return default

    def _ct_int(self, key, default=0):
        return self._ct_int_of(self.role_id, key, default)

    def _ct_set(self, key, value):
        self.store.kv_set(self.role_id, key, int(value))

    def _ct_all_budo(self):
        out = {}
        for row in self.store.db.execute("SELECT role_id, value FROM kv WHERE key='ct_budo'").fetchall():
            try:
                out[row["role_id"]] = int(row["value"])
            except (TypeError, ValueError):
                pass
        return out

    def _ct_rank(self, budo):
        if budo <= 0:
            return 0
        return 1 + sum(1 for v in self._ct_all_budo().values() if v > budo)

    def _ct_title(self, rank, budo):
        rows = sorted(GAME.fight_titles.values(), key=lambda x: -int(x.get("low_martial", 0) or 0))
        for row in rows:
            low_martial = int(row.get("low_martial", 0) or 0)
            low_rank = int(row.get("low_rank", 0) or 0)
            if budo < low_martial:
                continue
            if low_rank > 0 and not (0 < rank <= low_rank):
                continue
            return int(row["id"])
        return 8

    def _ct_state(self):
        budo = self._ct_int("ct_budo", 0)
        rank = self._ct_rank(budo)
        return {"budo": budo, "rank": rank, "title": self._ct_title(rank, budo),
                "amount": self._ct_int("ct_integration", 0),
                "double_buy": self._ct_int("ct_double_buy", 0), "double_count": self._ct_int("ct_double_count", 0),
                "triple_buy": self._ct_int("ct_triple_buy", 0), "triple_count": self._ct_int("ct_triple_count", 0)}

    def _ct_pool(self):
        rows = self.store.db.execute("SELECT id FROM roles WHERE level > 2 AND id != ? ORDER BY id",
                                     (self.role_id,)).fetchall()
        pool = [r["id"] for r in rows][:30]
        for i in range(1, 21):
            pool.append(BOT_ID_BASE + 9900 + i)
        return pool

    def _ct_bot(self, tid):
        return _bot_for_rank(tid - BOT_ID_BASE)

    def _ct_bot_budo(self, bot):
        rank = bot["rank"] - 9900
        return 300 + max(0, rank) * 40

    def _ct_fallback_knight(self):
        kid = 140 if 140 in GAME.knights else next(iter(sorted(GAME.knights)), 140)
        return {"id": 0, "knightInfoId": kid, "knightAdvance": 0}

    def _ct_preview_target(self, tid):
        """Returns dict(preview, knight, budo, title, role, knights, atk, def, kind, level) or None."""
        if BOT_ID_BASE + 1 <= tid <= BOT_ID_BASE + 99999:
            bot = self._ct_bot(tid)
            role = bot["role"]
            knights = [combat._battle_knight(k["id"], k["knightInfoId"], k["attack"], k["defend"],
                                             k.get("knightAdvance", 0)) for k in bot["knights"]]
            budo = self._ct_bot_budo(bot)
            prev = {"id": bot["id"], "name": bot["name"], "level": bot["level"],
                    "minAttack": role["attack"] // 2, "maxAttack": role["attack"],
                    "winMoney": 0, "winMoneyBonus": 0, "winExp": 10 + bot["level"] * 2, "winExpBonus": 0,
                    "loseMoney": 0, "loseExp": 5, "winAmount": 15, "loseAmount": 0}
            lead = self._ct_fallback_knight()
            if knights:
                lead = {"id": knights[0]["id"], "knightInfoId": knights[0]["knightInfoId"],
                        "knightAdvance": knights[0].get("knightAdvance", 0)}
            return {"preview": prev, "knight": lead, "budo": budo, "title": self._ct_title(0, budo),
                    "role": role, "knights": knights, "atk": role["attack"], "def": role["defend"],
                    "kind": "bot", "level": bot["level"], "bid": bot["id"]}
        target = self.store.get_role(tid)
        if not target or tid == self.role_id:
            return None
        pv = self._preview_for_role(target)
        role = pv["role_raw"]
        knights = pv["knights"]
        budo = self._ct_int_of(tid, "ct_budo", 0)
        lead = pv["knight"]
        if not lead.get("knightInfoId"):
            lead = self._ct_fallback_knight()
        prev = dict(pv["role"])
        prev.update({"winMoney": 20 + target["level"] * 5, "winExp": 10 + target["level"] * 2,
                     "loseExp": 5, "winAmount": _ct_rate(budo)})
        return {"preview": prev, "knight": lead, "budo": budo, "title": self._ct_title(0, budo),
                "role": role, "knights": knights, "atk": role["attack"], "def": role["defend"],
                "kind": "role", "level": target["level"], "target": target, "bid": target["id"]}

    def _ct_list(self, begin, end):
        pool = self._ct_pool()
        pages = max(1, (len(pool) + 9) // 10)
        page = (begin // 10) % pages
        chunk = pool[page * 10: page * 10 + 10]
        roles, knights, ci, titles = [], [], [], []
        for tid in chunk:
            t = self._ct_preview_target(tid)
            if not t:
                continue
            roles.append(t["preview"])
            knights.append(t["knight"])
            ci.append(t["budo"])
            titles.append(t["title"])
        return {"ret": RET_OK, "beginIndex": begin, "endIndex": begin + 10,
                "role": roles, "knight": knights, "ci": ci, "titleIds": titles}

    def on_GetChallengeRole(self, req):
        if not self.require_role():
            return
        begin = int(req.get("beginIndex", 0) or 0)
        end = int(req.get("endIndex", begin + 10) or begin + 10)
        self.send("GetChallengeRole", self._ct_list(begin, end))

    def on_GetEnemyRole(self, req):
        if not self.require_role():
            return
        begin = int(req.get("beginIndex", 0) or 0)
        end = int(req.get("endIndex", begin + 10) or begin + 10)
        self.send("GetEnemyRole", self._ct_list(begin, end))

    def on_SearchChallengeRole(self, req):
        if not self.require_role():
            return
        name = str(req.get("name", ""))
        target = self.store.find_role_by_name(name)
        if not target or target["id"] == self.role_id:
            self.send("SearchChallengeRole", {"ret": RET_OK, "name": name})
            return
        t = self._ct_preview_target(target["id"])
        if not t:
            self.send("SearchChallengeRole", {"ret": RET_OK, "name": name})
            return
        self.send("SearchChallengeRole", {"ret": RET_OK, "name": target["name"], "role": t["preview"],
                                          "knight": t["knight"], "ci": t["budo"], "titleId": t["title"]})

    def on_GetChivalrousInfo(self, req):
        st = self._ct_state() if self.role_id and self.store.get_role(self.role_id) else {"budo": 0, "amount": 0}
        self.send("GetChivalrousInfo", {"value": st["budo"], "amount": st["amount"]})

    def on_GetChivalrousUI(self, req):
        if not self.require_role():
            return
        st = self._ct_state()
        self.send("GetChivalrousUI", {"ret": RET_OK, "titleId": st["title"], "rankId": st["rank"],
                                      "doubleBuy": st["double_buy"], "doubleCount": st["double_count"],
                                      "tripleBuy": st["triple_buy"], "tripleCount": st["triple_count"]})

    @staticmethod
    def _ct_double_cost(n):
        if n <= 0:
            return 0
        if n == 1:
            return 20
        if n == 2:
            return 40
        return min(75, 60 + 5 * (n - 3))

    @staticmethod
    def _ct_triple_cost(n):
        if n == 0:
            return 60
        if n == 1:
            return 80
        if n == 2:
            return 120
        return min(150, 135 + 5 * (n - 3))

    def on_BuyChivalrousBuf(self, req):
        r = self.require_role()
        if not r:
            return
        btype = int(req.get("type", 0) or 0)
        if btype not in (1, 2):
            self.send("BuyChivalrousBuf", {"ret": RET_ERROR, "type": btype})
            return
        if btype == 1:
            n = self._ct_int("ct_double_buy", 0)
            cost = self._ct_double_cost(n)
            if cost > 0 and not self.store.spend_gold(self.role_id, cost):
                self.send("BuyChivalrousBuf", {"ret": RET_NO_GOLD, "type": btype})
                return
            self._ct_set("ct_double_buy", n + 1)
            self._ct_set("ct_double_count", self._ct_int("ct_double_count", 0) + 10)
        else:
            n = self._ct_int("ct_triple_buy", 0)
            free = 1 if int(r["vip_level"] or 0) >= 4 else 0
            cost = 0 if n < free else self._ct_triple_cost(n)
            if cost > 0 and not self.store.spend_gold(self.role_id, cost):
                self.send("BuyChivalrousBuf", {"ret": RET_NO_GOLD, "type": btype})
                return
            self._ct_set("ct_triple_buy", n + 1)
            self._ct_set("ct_triple_count", self._ct_int("ct_triple_count", 0) + 10)
        self.send("BuyChivalrousBuf", {"ret": RET_OK, "type": btype})
        self.send_role()
        self.send("ChangeChivalrousValue", {})

    def on_GetChivalrousReward(self, req):
        if not self.require_role():
            return
        week = time.strftime("%Y-%W")
        if str(self.store.kv_get(self.role_id, "ct_reward_week", "") or "") == week:
            self.send("GetChivalrousReward", {"ret": RET_BAD_REQUEST})
            return
        st = self._ct_state()
        rank = st["rank"] if 1 <= st["rank"] <= 10 else 10
        row = None
        for rr in GAME.rank_rewards:
            if int(rr.get("min_ranking", 0) or 0) <= rank <= int(rr.get("max_ranking", 0) or 0):
                row = rr
                break
        out, rw = [], []
        if row:
            for i in (1, 2, 3):
                rt = int(row.get("reward_type_%d" % i, 0) or 0)
                v = int(row.get("value_%d" % i, 0) or 0)
                sz = int(row.get("size_%d" % i, 0) or 0)
                if rt and sz:
                    self._grant_reward(rt, v, sz, out)
                    rw.append({"type": rt, "value": v, "size": sz})
        self.store.kv_set(self.role_id, "ct_reward_week", week)
        self._push_granted(out)
        self.send("GetChivalrousReward", {"ret": RET_OK, "rewards": {"rewards": rw}})
        self.send("ChangeChivalrousValue", {})

    def on_GetChivalrousRank(self, req):
        if not self.require_role():
            return
        rtype = int(req.get("type", 0) or 0)
        budos = self._ct_all_budo()
        ranked = sorted([(v, rid) for rid, v in budos.items() if v > 0], key=lambda x: (-x[0], x[1]))[:50]
        ranks = []
        for idx, (val, rid) in enumerate(ranked):
            role = self.store.get_role(rid)
            name = role["name"] if role else ""
            knight_id = 0
            if role:
                try:
                    _r, ks, _a, _d = combat.own_battle_side(self.store, role)
                    knight_id = ks[0]["knightInfoId"] if ks else 0
                except Exception:
                    knight_id = 0
            ranks.append({"titleId": self._ct_title(idx + 1, val), "value": val, "roleName": name,
                          "knightId": knight_id, "roleId": rid})
        self.send("GetChivalrousRank", {"ret": RET_OK, "type": rtype, "ranks": ranks})

    # ------------------------------------------------------------------
    # contest battle (C2S_Challenge / S2C_Challenge)
    # ------------------------------------------------------------------
    def on_Challenge(self, req):
        r = self.require_role()
        if not r:
            return
        tid = int(req.get("roleId", 0) or 0)
        if not tid or tid == self.role_id:
            self.send("Challenge", {"ret": RET_NO_TARGET})
            return
        t = self._ct_preview_target(tid)
        if not t or t["level"] <= 2:
            self.send("Challenge", {"ret": RET_NO_TARGET})
            return
        if int(r["physical"] or 0) < 1:
            self.send("Challenge", {"ret": 10003})
            return
        own_role, own_knights, own_atk, own_def = combat.own_battle_side(self.store, r)
        fallback = [combat._battle_knight(-1, self._ct_fallback_knight()["knightInfoId"], 100, 100, 0)]
        if not own_knights:
            own_knights = fallback
        opp_role = dict(t["role"])
        opp_knights = t["knights"] or fallback
        st = self._ct_state()
        my_budo = st["budo"]
        def_budo = int(t["budo"] or 0)
        win = combat.decide_win(own_atk, own_def, t["atk"], t["def"], 1)
        even = abs((own_atk + own_def) - (t["atk"] + t["def"]))
        if even < 60:
            win = (own_atk + own_def) >= (t["atk"] + t["def"])
        self.store.add_physical(self.role_id, -1)
        win_exp = win_money = win_budo = win_amount = lose_exp = lose_value = 0
        att_double = att_triple = 0
        if win:
            win_exp = 10 + int(t["level"]) * 2
            win_money = 20 + int(t["level"]) * 5
            win_budo = 10 + min(120, def_budo // 100) + max(0, (def_budo - my_budo) // 100)
            if int(r["vip_level"] or 0) > 0:
                win_budo += 10
            d = st["double_count"] > 0
            tr = st["triple_count"] > 0
            mult = 15 if (d and tr) else (10 if tr else (5 if d else 1))
            win_amount = _ct_rate(def_budo) * mult
            if d:
                att_double = 1
                self._ct_set("ct_double_count", st["double_count"] - 1)
            if tr:
                att_triple = 1
                self._ct_set("ct_triple_count", st["triple_count"] - 1)
            if t["kind"] == "role":
                tgt = t["target"]
                steal = min(int(tgt["unsafe_money"] or 0), win_money)
                if steal > 0:
                    self.store.update_role_fields(tgt["id"], unsafe_money=int(tgt["unsafe_money"] or 0) - steal)
            rewards.add_role_exp(self.store, self.role_id, win_exp)
            rewards.grant_silver(self.store, self.role_id, win_money)
            self._ct_set("ct_budo", my_budo + win_budo)
            self._ct_set("ct_integration", st["amount"] + win_amount)
        else:
            lose_exp = 5
            lose_value = my_budo // 50
            rewards.add_role_exp(self.store, self.role_id, lose_exp)
            self._ct_set("ct_budo", max(0, my_budo - lose_value))
        new_budo = self._ct_int("ct_budo", 0)
        self.send("Challenge", {
            "ret": RET_OK, "isWinning": bool(win), "winMoney": win_money, "winMoneyBonus": 0,
            "winExp": win_exp, "winExpBonus": 0, "loseMoney": 0, "loseExp": lose_exp,
            "preview": t["preview"], "ownRole": own_role, "opponentRole": opp_role,
            "ownKnight": own_knights, "opponentKnight": opp_knights,
            "winValue": win_budo, "winAmount": win_amount, "loseValue": lose_value,
            "attDoubleBuf": att_double, "attTripleBuf": att_triple, "defValue": def_budo})
        self.send_role()
        self.send("ChangeChivalrousValue", {})
        log.info("role %s contest vs %s win=%s budo %s->%s", self.role_id, opp_role.get("name"), win, my_budo, new_budo)

    # ------------------------------------------------------------------
    # PT (夺宝)
    # ------------------------------------------------------------------
    def on_GetLootRole(self, req):
        if not self.require_role():
            return
        item = int(req.get("itemInfoId", 0) or 0)
        begin = int(req.get("beginIndex", 0) or 0)
        end = int(req.get("endIndex", begin + 10) or begin + 10)
        if item not in GAME.items:
            self.send("GetLootRole", {"ret": RET_NO_TARGET, "itemInfoId": item, "beginIndex": begin,
                                      "endIndex": end, "role": [], "knight": []})
            return
        lst = self._ct_list(begin, end)
        self.send("GetLootRole", {"ret": RET_OK, "itemInfoId": item, "beginIndex": begin, "endIndex": lst["endIndex"],
                                  "role": lst["role"], "knight": lst["knight"]})

    def on_Loot(self, req):
        r = self.require_role()
        if not r:
            return
        tid = int(req.get("roleId", 0) or 0)
        item_xml = int(req.get("itemInfoId", 0) or 0)
        if item_xml not in GAME.items or not tid or tid == self.role_id:
            self.send("Loot", {"ret": RET_NO_TARGET})
            return
        t = self._ct_preview_target(tid)
        if not t:
            self.send("Loot", {"ret": RET_NO_TARGET})
            return
        if int(r["physical"] or 0) < 1:
            self.send("Loot", {"ret": 10003})
            return
        own_role, own_knights, own_atk, own_def = combat.own_battle_side(self.store, r)
        fallback = [combat._battle_knight(-1, self._ct_fallback_knight()["knightInfoId"], 100, 100, 0)]
        if not own_knights:
            own_knights = fallback
        opp_role = dict(t["role"])
        opp_knights = t["knights"] or fallback
        win = combat.decide_win(own_atk, own_def, t["atk"], t["def"], 1)
        even = abs((own_atk + own_def) - (t["atk"] + t["def"]))
        if even < 60:
            win = (own_atk + own_def) >= (t["atk"] + t["def"])
        self.store.add_physical(self.role_id, -1)
        win_exp = lose_exp = 0
        item_inst = 0
        if win:
            win_exp = 10 + int(t["level"]) * 2
            rewards.add_role_exp(self.store, self.role_id, win_exp)
            item_inst = rewards.grant_item(self.store, self.role_id, item_xml, 1)
        else:
            lose_exp = 5
            rewards.add_role_exp(self.store, self.role_id, lose_exp)
        resp = {"ret": RET_OK, "isWinning": bool(win), "winMoney": 0, "winMoneyBonus": 0,
                "winExp": win_exp, "winExpBonus": 0, "loseMoney": 0, "loseExp": lose_exp,
                "preview": t["preview"], "ownRole": own_role, "opponentRole": opp_role,
                "ownKnight": own_knights, "opponentKnight": opp_knights}
        if item_inst:
            resp["itemId"] = item_inst
        self.send("Loot", resp)
        self.send_role()
        self.send_items()


def _ct_rate(def_budo):
    for limit, rate in ((499, 15), (1499, 20), (3499, 22), (8499, 24), (18499, 26), (36499, 28)):
        if def_budo <= limit:
            return rate
    return 30
