# -*- coding: utf-8 -*-
"""TCP game server: session handling and message dispatch."""
import asyncio
import logging
import time

import msgs
import net
import proto
import rewards
from gameplay import GameplayMixin
from gameplay_arena import ArenaMixin
from gameplay_dungeon import DungeonMixin
from gameplay_more import MoreMixin
from gameplay_growth import GrowthMixin
from gameplay_achievement import AchievementMixin
from gameplay_rank import RankMixin
from gameplay_sept import SeptMixin
from gameplay_worldboss import WorldBossMixin
from mjdata import GAME
from store import SLOT_COLUMNS, SLOT_COUNT

log = logging.getLogger("mj.game")

RET_OK = 0
RET_ERROR = 1
RET_ROLE_NAME_IS_REPEATED = 10013
RET_MONTHCARD_NOTACTIVE = 10076
RET_MONTHCARD_ALREAD_USED = 10077

ORDER_FAILED = 0
ORDER_OK = 1
ORDER_PENDING = 2
ORDER_REPEATED = 3

PICK_KNIGHTS = (140, 133, 129, 128, 130)


_card_knight = msgs.card_knight
_card_equipment = msgs.card_equipment
_role_msg = msgs.role_msg


class Session(RankMixin, AchievementMixin, ArenaMixin, DungeonMixin, MoreMixin, GrowthMixin, SeptMixin, WorldBossMixin, GameplayMixin):
    def __init__(self, server, reader, writer):
        self.server = server
        self.store = server.store
        self.cfg = server.cfg
        self.reader = reader
        self.writer = writer
        self.parser = net.FrameParser()
        self.account = None      # account uuid (after C2S_Login)
        self.zone = None
        self.role_id = None
        self.closed = False
        self.peer = writer.get_extra_info("peername")

    # ---------- io ----------
    def send(self, name, obj=None):
        if self.closed:
            return
        try:
            self.writer.write(net.pack(name, obj))
        except Exception:
            log.exception("send %s failed", name)
            self.closed = True

    def send_id(self, msg_id, name, obj=None):
        if self.closed:
            return
        try:
            self.writer.write(net.pack(name, obj, msg_id=msg_id))
        except Exception:
            log.exception("send_id %s failed", name)
            self.closed = True

    async def run(self):
        log.info("client connected %s", self.peer)
        try:
            while not self.closed:
                data = await self.reader.read(65536)
                if not data:
                    break
                try:
                    frames = self.parser.feed(data)
                except ValueError as e:
                    log.warning("frame error from %s: %s", self.peer, e)
                    break
                for msg_id, body in frames:
                    await self.dispatch(msg_id, body)
                await self.writer.drain()
        except (ConnectionResetError, BrokenPipeError, OSError):
            pass
        except Exception:
            log.exception("session error")
        finally:
            self.closed = True
            log.info("client disconnected %s", self.peer)
            try:
                self.writer.close()
                await self.writer.wait_closed()
            except Exception:
                pass

    # ---------- dispatch ----------
    async def dispatch(self, msg_id, body):
        name = net.C2S_BY_ID.get(msg_id)
        if name is None:
            log.info("unknown c2s id=%d len=%d from %s", msg_id, len(body), self.peer)
            return
        try:
            req = net.decode_msg(name, body)
        except Exception:
            log.exception("decode %s failed", name)
            req = {}
        method = getattr(self, "on_" + name, None)
        if method is None:
            log.info("unhandled %s id=%d req=%s", name, msg_id, req)
            return
        try:
            res = method(req)
            if asyncio.iscoroutine(res):
                await res
        except Exception:
            log.exception("handler %s failed req=%s", name, req)

    # ---------- helpers ----------
    def role(self):
        if not self.role_id:
            return None
        return self.store.tick_role(self.role_id)

    def require_role(self):
        r = self.role()
        if r is None:
            log.warning("message without selected role")
        return r

    # ---------- account / login ----------
    def on_Login(self, req):
        token = req.get("token", "")
        zone = self.cfg["zone_id"]
        if req.get("sid"):
            try:
                zone = int(req["sid"])
            except ValueError:
                pass
        info = self.store.lookup_token(token)
        if info is None:
            # lenient: accept unknown tokens as a new guest account
            uuid, _tok = self.store.issue_token("guest-" + (token[:24] or "anon"), zone)
            info = {"uuid": uuid, "zone": zone}
        self.account = info["uuid"]
        self.zone = zone
        roles = self.store.roles_for(self.account, self.zone)
        log.info("login account=%s zone=%s roles=%s", self.account, self.zone, [r["id"] for r in roles])
        self.send("Login", {"ret": RET_OK, "isNormal": bool(req.get("isNormal", True)),
                            "roleId": [r["id"] for r in roles]})

    def on_Create(self, req):
        if not self.account:
            self.send("Create", {"ret": RET_ERROR, "roleName": req.get("roleName", ""), "roleId": 0})
            return
        name = (req.get("roleName") or "").strip()
        if not name or len(name) > 12:
            self.send("Create", {"ret": RET_ERROR, "roleName": name, "roleId": 0})
            return
        if self.store.roles_for(self.account, self.zone):
            self.send("Create", {"ret": RET_ERROR, "roleName": name, "roleId": 0})
            return
        if self.store.role_name_exists(self.zone, name):
            self.send("Create", {"ret": RET_ROLE_NAME_IS_REPEATED, "roleName": name, "roleId": 0})
            return
        # With skip_tutorial=false the client starts at guide 0 and plays the
        # new-player tutorial (newPlayerGuide.xml); int.MAX_VALUE tells the
        # client that the tutorial is already finished.
        guide_id = 2147483647 if self.cfg.get("skip_tutorial", True) else 0
        role = self.store.create_role(self.account, self.zone, name,
                                      int(self.cfg.get("starting_silver", 1000)), guide_id)
        log.info("role created id=%s name=%s account=%s", role["id"], name, self.account)
        self.send("Create", {"ret": RET_OK, "roleName": name, "roleId": role["id"]})

    def on_Select(self, req):
        role_id = int(req.get("roleId", 0))
        role = self.store.get_role(role_id)
        if role is None or (self.account and role["uuid"] != self.account):
            self.send("Select", {"ret": RET_ERROR, "roleId": role_id})
            return
        self.role_id = role_id
        self.store.touch_login(role_id)
        log.info("role selected id=%s name=%s", role_id, role["name"])
        self.send("Select", {"ret": RET_OK, "roleId": role_id})

    # ---------- data pushes ----------
    def send_role(self):
        r = self.role()
        if r:
            self.send("GetRole", {"role": _role_msg(r)})
            if self.role_id:
                try:
                    self._sync_handbook()
                    self._sync_achievements()
                except Exception:
                    log.exception("achievement sync failed")

    def _equipped_ids(self):
        slots = self.store.get_slots(self.role_id)
        knight_ids, equip_ids = set(), set()
        for s in slots.values():
            if s["knight_id"]:
                knight_ids.add(s["knight_id"])
            for col in ("weapon_id", "armor_id", "horse_id", "book_id"):
                if s[col]:
                    equip_ids.add(s[col])
        return knight_ids, equip_ids

    def send_cards(self):
        cards = self.store.get_cards(self.role_id)
        knight_ids, equip_ids = self._equipped_ids()
        equipped_k, unequipped_k, equipped_e, unequipped_e = [], [], [], []
        for c in cards:
            if c["kind"] == 0:
                (equipped_k if c["id"] in knight_ids else unequipped_k).append(_card_knight(c))
            else:
                (equipped_e if c["id"] in equip_ids else unequipped_e).append(_card_equipment(c))
        self.send("GetCard", {
            "equippedKnight": equipped_k,
            "equippedEquipment": equipped_e,
            "unequippedKnight": unequipped_k,
            "unequippedEquipment": unequipped_e,
        })
        if self.role_id:
            try:
                self._sync_handbook()
                self._sync_achievements()
            except Exception:
                log.exception("achievement sync failed")

    def send_slots(self):
        slots = self.store.get_slots(self.role_id)
        out = []
        for i in range(1, SLOT_COUNT + 1):
            s = slots.get(i, {})
            item = {"slot": i}
            for ctype, col in SLOT_COLUMNS.items():
                field = {0: "knightId", 1: "weaponId", 2: "armorId", 3: "horseId", 4: "bookId"}[ctype]
                v = s.get(col, 0) or 0
                if v > 0:
                    item[field] = v
            out.append(item)
        self.send("GetSlotList", {"slot": out})

    def send_items(self):
        items = self.store.get_items(self.role_id)
        self.send("GetItem", {"item": [
            {"id": it["id"], "stackSize": it["stack_size"], "itemInfoId": it["xml_id"]} for it in items]})

    def send_simple_mails(self):
        mails = self.store.get_mails(self.role_id)
        self.send("GetSimpleMail", {"mail": [
            {"id": m["id"], "mailInfoId": m["mail_info_id"]} for m in mails]})

    def send_arena(self):
        ArenaMixin.arena_send_state(self)

    def send_month_card_info(self):
        self.send("GetMonthCardInfo", self._month_card_info_msg())

    def _month_card_info_msg(self):
        mc = self.store.get_active_month_card(self.role_id)
        if not mc:
            return {"ret": RET_OK, "mcInfoId": 0, "days": 0, "lastTime": 0, "canUse": False}
        used_today = mc["last_time"] > 0 and GAME.day_index(mc["last_time"]) == GAME.day_index()
        return {"ret": RET_OK, "mcInfoId": mc["mc_info_id"], "days": mc["days"],
                "lastTime": mc["last_time"], "canUse": (mc["days"] > 0 and not used_today)}

    # ---------- handlers: flush ----------
    def on_Flush(self, req):
        if not self.require_role():
            return
        # Data must arrive before Flush: the client handles frames synchronously
        # and HandlerGame.flush() immediately reads SlotModel/CardModel.
        self.send_role()
        self.send_cards()
        self.send_slots()
        self.send_items()
        self.send_simple_mails()
        self.send_arena()
        try:
            self._sept_war_tick()
        except Exception:
            log.exception("sept war tick failed")
        if self.role_id:
            self._sept_push_role(self.role_id)
        try:
            self._wb_check_end()
        except Exception:
            log.exception("world boss tick failed")
        self.send("GetActivity", {"activity": self._finished_activities()})
        self.send_privilege_items()
        self.send("Flush", {
            "ret": RET_OK, "isGetRole": True, "isGetCard": True, "isGetSlot": True,
            "isGetItem": True, "isGetMail": True, "isGetArena": True, "isGetActivity": True})

    # ---------- handlers: keepalive / time ----------
    def on_KeepAlive(self, req):
        self.send("KeepAlive", {"serial": int(req.get("serial", 0))})

    def on_GetTime(self, req):
        self.send("GetTime", {"ret": RET_OK, "time": int(time.time())})

    # ---------- handlers: cards ----------
    def on_Pick(self, req):
        r = self.require_role()
        if not r:
            return
        knight_info_id = int(req.get("knightInfoId", 0))
        if r["is_picked"]:
            self.send("Pick", {"ret": RET_ERROR, "knightInfoId": knight_info_id, "knightId": 0, "slot": 0})
            return
        info = GAME.knights.get(knight_info_id)
        if info is None or knight_info_id not in PICK_KNIGHTS:
            self.send("Pick", {"ret": RET_ERROR, "knightInfoId": knight_info_id, "knightId": 0, "slot": 0})
            return
        card_id = self.store.add_card(
            self.role_id, 0, knight_info_id,
            level=int(info.get("min_level", 1) or 1),
            exp=0, skill_info_id=0, advance=0, advance_exp=0,
            init_star=int(info.get("star", 1) or 1))
        self.store.update_role_fields(self.role_id, is_picked=1)
        card = self.store.get_card(self.role_id, card_id)
        # client expects the card to be present in CardModel before S2C_Pick
        self.send_id(net.IDS["ID_S2C_AddCard"], "GetCard", {"unequippedKnight": [_card_knight(card)]})
        self._sync_handbook()
        self._sync_achievements()
        self.send("Pick", {"ret": RET_OK, "knightInfoId": knight_info_id, "knightId": card_id, "slot": 0})
        log.info("role %s picked knight %s -> card %s", self.role_id, knight_info_id, card_id)

    def _slot_card_type_valid(self, card, card_type):
        if card_type not in SLOT_COLUMNS:
            return False
        return (card["kind"] == 0) if card_type == 0 else (card["kind"] == 1)

    def on_EquipCard(self, req):
        r = self.require_role()
        if not r:
            return
        card_id = int(req.get("id", 0))
        card_type = int(req.get("type", 0))
        slot = int(req.get("slot", 0))
        card = self.store.get_card(self.role_id, card_id) if self.role_id else None
        if card is None or not self._slot_card_type_valid(card, card_type) or not (1 <= slot <= SLOT_COUNT):
            self.send("EquipCard", {"ret": RET_ERROR, "id": card_id, "type": card_type, "slot": slot})
            return
        self.store.equip_card(self.role_id, slot, card_type, card_id)
        # The client's CardModel only resolves slot cards from the equipped arrays
        # (CardModel.getEquippedCKnigthById), and equipCard() does not move entries
        # between them, so resend the full card list before the reply.
        self.send_cards()
        self.send("EquipCard", {"ret": RET_OK, "id": card_id, "type": card_type, "slot": slot})

    def on_UnequipCard(self, req):
        r = self.require_role()
        if not r:
            return
        card_id = int(req.get("id", 0))
        card_type = int(req.get("type", 0))
        slot = int(req.get("slot", 0))
        if card_type not in SLOT_COLUMNS or not (1 <= slot <= SLOT_COUNT):
            self.send("UnequipCard", {"ret": RET_ERROR, "id": card_id, "type": card_type, "slot": slot})
            return
        self.store.unequip_card(self.role_id, slot, card_type)
        self.send_cards()
        self.send("UnequipCard", {"ret": RET_OK, "id": card_id, "type": card_type, "slot": slot})

    # ---------- handlers: misc flushOtherData ----------
    # Guide ids the client sends through C2S_Guide to ask for the fixed reward of
    # a tutorial dummy battle (see guideAssistant.xml <plunder/pt awardId>):
    #   52 -> 比武 tutorial dummy (drop 1003 + exp), 77 -> 夺宝 tutorial dummy (drop 1004 + exp)
    GUIDE_PLUNDER_AWARD_ID = 52
    GUIDE_PT_AWARD_ID = 77
    GUIDE_PLUNDER_EXP = 5      # matches the winExp the client shows in its fake result
    GUIDE_PT_EXP = 10          # matches winExp for the 夺宝 tutorial dummy

    def on_Guide(self, req):
        r = self.require_role()
        if not r:
            return
        gid = int(req.get("guideInfoId", 0))
        log.info("role %s guide -> %s", self.role_id, gid)
        resp = {"ret": RET_OK, "guideInfoId": gid, "exp": 0, "money": 0}
        if gid in (self.GUIDE_PLUNDER_AWARD_ID, self.GUIDE_PT_AWARD_ID):
            # Tutorial dummy battle: the client skips C2S_Challenge/C2S_Loot while
            # the guide is running and builds the fake result from this reply.
            # It sends this id twice: once explicitly for the award and once more
            # from guideOver (guide 51.1 / 77.1 are truncated to int 51 / 77),
            # so the reward is only handed out the first time.
            flag = "guide_award_%s" % gid
            if self.store.kv_get(self.role_id, flag, 0):
                log.info("role %s guide award %s already claimed", self.role_id, gid)
                self.send("Guide", resp)
                return
            self.store.kv_set(self.role_id, flag, 1)
            if gid == self.GUIDE_PLUNDER_AWARD_ID:
                drop_id, exp = 1003, self.GUIDE_PLUNDER_EXP
            else:
                drop_id, exp = 1004, self.GUIDE_PT_EXP
            out = rewards.grant_drop(self.store, self.role_id, drop_id)
            rewards.add_role_exp(self.store, self.role_id, exp)
            resp["exp"] = exp
            for item in out:
                if item[0] == "silver":
                    resp["money"] = resp.get("money", 0) + int(item[1])
                elif item[0] == "card" and resp.get("card") is None:
                    resp["card"] = {"id": item[2], "type": item[1]}
                elif item[0] == "item" and not resp.get("itemId") and item[3]:
                    resp["itemId"] = item[3]
            self.push_all()
            log.info("role %s guide award %s -> exp=%s rewards=%s", self.role_id, gid, exp, out)
        else:
            self.store.update_role_fields(self.role_id, guide_info_id=gid)
        self.send("Guide", resp)

    def on_GetRemainingDuration(self, req):
        lv = GAME.role_level(self.role()["level"] if self.role() else 1)
        self.send("GetRemainingDuration", {
            "peaceDuration": 0,
            "energyRecoverDuration": int(lv.get("energy_recover_duration", 180)),
            "physicalRecoverDuration": int(lv.get("physical_recover_duration", 10800)),
            "grantExploitDuration": self._sept_grant_remaining() if self.role_id else 0})




    def on_GetReturnStatus(self, req):
        self.send("GetReturnStatus", {"ret": RET_OK, "returnStatus": 0, "isGived": 1, "isOld": False, "rewardId": 0})

    def on_GetBoundaryInfo(self, req):
        self.send("GetBoundaryInfo", {"ret": RET_OK, "boundaryLevel": 0})

    def on_GetDeadBattleCredits(self, req):
        self.send("GetDeadBattleCredits", {"credits": 0})

    def on_GetCombinServerTime(self, req):
        self.send("GetCombinServerTime", {"ret": RET_OK, "startTime": 0, "endTime": 0})

    def on_GetFriendList(self, req):
        self.send("GetFriendList", {"friend": []})



    def on_GetMailCount(self, req):
        mails = self.store.get_mails(self.role_id) if self.role_id else []
        self.send("GetMailCount", {"newMailCount": sum(1 for m in mails if not m["state"])})

    # ---------- handlers: home UI status / notifications ----------
    def on_GetMainUIStatus(self, req):
        self.send("GetMainUIStatus", {"groupbuyStart": False, "hasWulin": False})

    def on_GetGodOfWealthStatus(self, req):
        self.send("GetGodOfWealthStatus", {"startTime": 0, "closeTime": 0, "godOfWealthInfoId": 0})

    def on_GetSecretAreaTime(self, req):
        self.send("GetSecretAreaTime", {"ret": RET_OK, "isOpen": 0, "startTime": 0, "endTime": 0, "closeTime": 0})

    def on_RequestCrossTime(self, req):
        self.send("RequestCrossTime", {"ret": RET_OK, "state": 0, "time": 0})

    def on_CheckFortuneBagStatus(self, req):
        self.send("CheckFortuneBagStatus", {"ret": RET_OK, "startTime": 0, "rewardTime": 0, "endTime": 0})

    def on_GetBRichTime(self, req):
        self.send("GetBRichTime", {"ret": RET_OK, "startTime": 0, "rewardTime": 0, "endTime": 0, "closeTime": 0})


    def on_GetGroupbuyStart(self, req):
        self.send("GetGroupbuyStart", {"ret": 0})

    def on_SaleItemCheck(self, req):
        self.send("SaleItemCheck", {
            "ret": RET_OK, "itemInfoId": int(req.get("itemInfoId", 0) or 0), "times": 1})

    def on_EnterActivitiesUI(self, req):
        self.send("EnterActivitiesUI", {"ret": RET_OK, "cas": []})

    def on_EnterActivityUI(self, req):
        self.send("EnterActivityUI", {"ret": RET_OK, "title": "", "des": "", "type": 0, "ca": [], "cabs": []})

    def on_ConfigurableActivityState(self, req):
        self.send("ConfigurableActivityState", {"ret": RET_OK, "id": int(req.get("id", 0) or 0)})

    def on_GetConfigurableActivityReward(self, req):
        self.send("GetConfigurableActivityReward", {
            "ret": RET_OK, "id": int(req.get("id", 0) or 0),
            "branchId": int(req.get("branchId", 0) or 0), "state": False, "rewards": []})

    def on_GetRecommandedActivity(self, req):
        self.send("GetRecommandedActivity", {"ret": RET_OK, "activities": []})

    def on_GetEvilActivityCount(self, req):
        self.send("GetEvilActivityCount", {"ret": RET_OK, "count": 0})



    def on_NewNotificationNum(self, req):
        self.send("NewNotificationNum", {"ret": RET_OK, "num": 0})

    def on_NotificationList(self, req):
        self.send("NotificationList", {"ret": RET_OK, "notification": []})

    def on_NotificationHaveRead(self, req):
        pass

    def on_SetRoleGoldConsume(self, req):
        r = self.require_role()
        if not r:
            return
        g = int(req.get("goldConsume", 0))
        self.store.update_role_fields(self.role_id, gold_consume=g)
        self.send("SetRoleGoldConsume", {"ret": RET_OK, "goldConsume": g})

    # ---------- handlers: vip (see gameplay_more.MoreMixin) ----------
    # ---------- handlers: month card ----------
    def on_BuyMonthCard(self, req):
        # sent by PayHelper.checkBeforePay right after the platform pay call
        r = self.require_role()
        if not r:
            return
        serial = req.get("serial", "")
        mc_id = int(req.get("mcInfoId", 0))
        if serial:
            self.store.add_pending_month_card(serial, self.role_id, mc_id)
            log.info("pending month card serial=%s role=%s mc=%s", serial, self.role_id, mc_id)

    def on_GetMonthCardInfo(self, req):
        if not self.require_role():
            return
        self.send("GetMonthCardInfo", self._month_card_info_msg())

    def on_UseMonthCard(self, req):
        r = self.require_role()
        if not r:
            return
        mc_id = int(req.get("mcInfoId", 0))
        mc = self.store.get_active_month_card(self.role_id)
        if not mc or mc["mc_info_id"] != mc_id:
            self.send("UseMonthCard", {"ret": RET_MONTHCARD_NOTACTIVE, "mcInfoId": mc_id})
            return
        used_today = mc["last_time"] > 0 and GAME.day_index(mc["last_time"]) == GAME.day_index()
        if used_today or mc["days"] <= 0:
            self.send("UseMonthCard", {"ret": RET_MONTHCARD_ALREAD_USED, "mcInfoId": mc_id})
            return
        info = GAME.month_cards.get(mc_id, {})
        gain = int(info.get("payback_gold", 0))
        self.store.use_month_card(self.role_id, mc_id, gain, mc["days"] - 1)
        self.send("UseMonthCard", {"ret": RET_OK, "mcInfoId": mc_id})
        self.send_role()

    # ---------- handlers: payment ----------
    def on_ProcessOrder(self, req):
        serial = req.get("serial", "")
        platform = int(req.get("platform", 0))
        order = self.store.get_order(serial) if serial else None
        if order is None:
            log.warning("ProcessOrder unknown serial=%s role=%s", serial, self.role_id)
            self.send("ProcessOrder", {"ret": RET_OK, "serial": serial, "platform": platform,
                                       "status": ORDER_FAILED})
            return
        if order["granted"]:
            self.send("ProcessOrder", {"ret": RET_OK, "serial": serial, "platform": platform,
                                       "status": ORDER_REPEATED})
            return
        if not order["notified"]:
            self.send("ProcessOrder", {"ret": RET_OK, "serial": serial, "platform": platform,
                                       "status": ORDER_PENDING})
            return
        if not order["role_id"] and self.role_id:
            order = dict(order)
            order["role_id"] = self.role_id
        result = self.store.grant_order(order)
        if result is None:
            log.warning("ProcessOrder cannot grant serial=%s order=%s", serial, order)
            self.send("ProcessOrder", {"ret": RET_OK, "serial": serial, "platform": platform,
                                       "status": ORDER_FAILED})
            return
        log.info("order granted serial=%s role=%s result=%s", serial, result.get("role_id"), result)
        # If the order belongs to the selected role, push updated data to the client
        if result.get("role_id") == self.role_id:
            self.send("ProcessOrder", {"ret": RET_OK, "serial": serial, "platform": platform,
                                       "status": ORDER_OK})
            if result["kind"] == "gold":
                # Send the fresh VIP exp BEFORE send_role(): when the VIP level
                # changes, the client's SELF.vip setter fires VIP_UPDATE and the
                # panel redraws with the exp from this GetVipInfo reply.
                self.push_vip_info()
            self.send_role()
            if result["kind"] == "gold":
                # VIP level may have gone up: refresh the daily 行动丹/体力丹
                # usable counts shown in UINoItemDialog
                self.send_privilege_items()
            if result["kind"] == "month_card":
                self.send_month_card_info()
        else:
            self.send("ProcessOrder", {"ret": RET_OK, "serial": serial, "platform": platform,
                                       "status": ORDER_OK})


class GameServer(object):
    def __init__(self, cfg, store):
        self.cfg = cfg
        self.store = store
        self.server = None
        self.sessions = set()

    async def handle(self, reader, writer):
        session = Session(self, reader, writer)
        self.sessions.add(session)
        try:
            await session.run()
        finally:
            self.sessions.discard(session)

    async def start(self):
        self.server = await asyncio.start_server(self.handle, self.cfg["bind_host"], self.cfg["game_port"])
        log.info("game TCP listening on %s:%s", self.cfg["bind_host"], self.cfg["game_port"])

    async def stop(self):
        if self.server:
            self.server.close()
            await self.server.wait_closed()
