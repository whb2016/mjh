# -*- coding: utf-8 -*-
"""Dungeons: HideCity (normal / elite), auto sweep, fragment activity, festival."""
import json
import logging
import random
import time

from mjdata import GAME
import combat
import rewards

log = logging.getLogger("mj.dungeon")

RET_OK = 0
RET_ERROR = 1
RET_NO_ENERGY = 10004
RET_NO_GOLD = 10005
RET_LEVEL = 10012
RET_BAD_REQUEST = 10026
RET_MAX_RESET = 10100
RET_ACT_MAX_RESET = 10075
RET_ATTEMPTS = 10108
RET_NOT_OPEN = 10161
RET_ALREADY = 10157

STATUS_WAIT = 1
STATUS_READY = 2
STATUS_DONE = 3

DUNGEON_RESET_GOLD = {0: 50, 1: 100}
FRAG_RESET_GOLD = 30
FRAG_DAILY_RUNS = 3
FEST_DAILY_RUNS = 3
AUTO_STEP_SECONDS = 30


def _vip_reset_bonus(vip_level, ftype):
    """Extra resets granted by VIP function type 11 (normal) / 12 (elite)."""
    if vip_level >= 8 and ftype == 11:
        return 2
    if vip_level >= 6 and ftype == 11:
        return 1
    if vip_level >= 7 and ftype == 12:
        return 1
    return 0


class DungeonMixin(object):
    # ==================================================================
    # shared helpers
    # ==================================================================
    def _kv_json(self, key, default=None):
        raw = self.store.kv_get(self.role_id, key, None)
        if not raw:
            return dict(default) if default else {}
        try:
            v = json.loads(raw)
            return v if isinstance(v, dict) else (dict(default) if default else {})
        except (TypeError, ValueError):
            return dict(default) if default else {}

    def _kv_json_set(self, key, value):
        self.store.kv_set(self.role_id, key, json.dumps(value))

    def _dungeon_energy_cost(self):
        try:
            return int(self.cfg.get("dungeon_energy_cost", 1))
        except Exception:
            return 1

    def _battle_fields(self, r, monster_id, level_mult=0.0):
        own_role, own_knights, own_atk, own_def = combat.own_battle_side(self.store, r)
        opp_role, opp_knights, opp_atk, opp_def = combat.monster_battle_side(monster_id, 1, level_mult)
        win = combat.decide_win(own_atk, own_def, opp_atk, opp_def, 1)
        return win, own_role, own_knights, opp_role, opp_knights

    def _push_drop_payload(self, out, resp, size_key=None):
        """Attaches card/item refs from rewards output; returns item size."""
        item_size = 0
        for item in out:
            kind = item[0]
            if kind == "card":
                if resp.get("card") is None:
                    resp["card"] = {"id": item[2], "type": item[1]}
            elif kind == "item":
                _, iid, cnt, inst = (item + (0, 0, 0))[:4]
                if inst and not resp.get("itemId"):
                    resp["itemId"] = inst
                    item_size = cnt
        if size_key and resp.get("itemId"):
            resp[size_key] = item_size
        return item_size

    # ==================================================================
    # HideCity normal / elite
    # ==================================================================
    def _hc_state(self, diff):
        st = self._kv_json("hc_%d" % diff, {"day": 0, "frontier": 0, "resets": 0})
        today = GAME.day_index()
        if st.get("day") != today:
            st = {"day": today, "frontier": 0, "resets": 0}
            self._kv_json_set("hc_%d" % diff, st)
        return st

    def _hc_save(self, diff, st):
        self._kv_json_set("hc_%d" % diff, st)

    def _hc_chain(self, diff):
        return sorted(GAME.dungeons[diff].keys())

    def _hc_status_map(self, diff, frontier):
        chain = self._hc_chain(diff)
        idx = chain.index(frontier) if frontier in chain else -1
        out = {}
        for i, did in enumerate(chain):
            if i <= idx:
                out[did] = STATUS_DONE
            elif i == idx + 1:
                out[did] = STATUS_READY
            else:
                out[did] = STATUS_WAIT
        return out

    def _hc_rows(self, diff, statuses):
        return [{"id": did, "status": statuses[did], "count": 0} for did in self._hc_chain(diff)]

    def _hc_max_resets(self, r, diff):
        vip = int(r.get("vip_level", 0) or 0)
        return 1 + _vip_reset_bonus(vip, 11 if diff == 0 else 12)

    def on_GetDungeon(self, req):
        r = self.require_role()
        if not r:
            return
        diff = 1 if int(req.get("difficulty", 0) or 0) else 0
        st = self._hc_state(diff)
        statuses = self._hc_status_map(diff, st["frontier"])
        self.send("GetDungeon", {"ret": RET_OK, "dungeon": self._hc_rows(diff, statuses),
                                 "difficulty": diff, "resetCount": int(st["resets"])})

    def _hc_clear(self, diff, st, did):
        """Marks dungeon `did` cleared in state and grants its rewards. Returns (exp, money, out)."""
        info = GAME.dungeons[diff][did]
        st["frontier"] = did
        exp = int(info.get("award_val_1", 0) or 0)
        money = int(info.get("award_val_2", 0) or 0)
        out = []
        if exp:
            rewards.add_role_exp(self.store, self.role_id, exp)
        if money:
            rewards.grant_silver(self.store, self.role_id, money)
        drop_id = int(info.get("award_val_3", 0) or 0)
        if drop_id and int(info.get("award_type_3", 3) or 3) == 3:
            out = rewards.grant_drop(self.store, self.role_id, drop_id)
        return exp, money, out

    def on_ExecuteDungeon(self, req):
        r = self.require_role()
        if not r:
            return
        diff = 1 if int(req.get("difficulty", 0) or 0) else 0
        did = int(req.get("id", 0) or 0)
        info = GAME.dungeons[diff].get(did)
        err = {"ret": RET_BAD_REQUEST, "id": did, "difficulty": diff}
        if not info:
            self.send("ExecuteDungeon", err)
            return
        st = self._hc_state(diff)
        statuses = self._hc_status_map(diff, st["frontier"])
        if statuses.get(did) != STATUS_READY:
            self.send("ExecuteDungeon", dict(err, ret=RET_BAD_REQUEST))
            return
        if r["level"] < int(info.get("open_level", 1) or 1):
            self.send("ExecuteDungeon", dict(err, ret=RET_LEVEL))
            return
        cost = self._dungeon_energy_cost()
        if r["energy"] < cost:
            self.send("ExecuteDungeon", dict(err, ret=RET_NO_ENERGY))
            return
        win, own_role, own_knights, opp_role, opp_knights = self._battle_fields(
            r, int(info.get("complete_val", 0) or 0))
        self.store.add_energy(self.role_id, -cost)
        resp = {"ret": RET_OK, "id": did, "difficulty": diff, "isComplete": bool(win),
                "exp": 0, "money": 0, "additionalExp": 0, "additionalMoney": 0,
                "equipExp": 0, "equipMoney": 0,
                "own": own_role, "opponent": opp_role,
                "ownKnight": own_knights, "opponentKnight": opp_knights}
        pushed = []
        if win:
            exp, money, out = self._hc_clear(diff, st, did)
            self._hc_save(diff, st)
            resp["exp"] = exp
            resp["money"] = money
            self._push_drop_payload(out, resp)
            statuses = self._hc_status_map(diff, st["frontier"])
            changed = [{"id": did, "status": statuses[did], "count": 0}]
            nxt = GAME.dungeon_next[diff].get(did)
            if nxt:
                changed.append({"id": nxt, "status": statuses[nxt], "count": 0})
            pushed = changed
        self.push_all()
        if pushed:
            self.send("SetDungeon", {"dungeon": pushed, "difficulty": diff})
        self.send("ExecuteDungeon", resp)
        log.info("role %s dungeon d%d %s win=%s exp=%s money=%s", self.role_id, diff, did, win,
                 resp["exp"], resp["money"])

    def on_GetResetDungeonPrice(self, req):
        if not self.require_role():
            return
        diff = 1 if int(req.get("difficulty", 0) or 0) else 0
        self.send("GetResetDungeonPrice", {"ret": RET_OK, "gold": DUNGEON_RESET_GOLD[diff], "difficulty": diff})

    def on_ResetDungeon(self, req):
        r = self.require_role()
        if not r:
            return
        diff = 1 if int(req.get("difficulty", 0) or 0) else 0
        st = self._hc_state(diff)
        if int(st["resets"]) >= self._hc_max_resets(r, diff):
            self.send("ResetDungeon", {"ret": RET_MAX_RESET, "difficulty": diff, "resetCount": int(st["resets"])})
            return
        price = DUNGEON_RESET_GOLD[diff]
        if not self.store.spend_gold(self.role_id, price):
            self.send("ResetDungeon", {"ret": RET_NO_GOLD, "difficulty": diff, "resetCount": int(st["resets"])})
            return
        st["resets"] = int(st["resets"]) + 1
        st["frontier"] = 0
        self._hc_save(diff, st)
        self._auto_interrupt_running(diff, reason=2)
        statuses = self._hc_status_map(diff, st["frontier"])
        self.send("ResetDungeon", {"ret": RET_OK, "difficulty": diff, "resetCount": int(st["resets"])})
        self.send_role()
        self.send("SetDungeon", {"dungeon": self._hc_rows(diff, statuses), "difficulty": diff})

    # ==================================================================
    # Auto dungeon (扫荡)
    # ==================================================================
    def _auto_state(self, diff):
        st = self._kv_json("auto_%d" % diff, {})
        if not st:
            return {"status": 0, "reason": 0, "currentDungeonId": 0, "endTime": 0, "results": []}
        return st

    def _auto_save(self, diff, st):
        self._kv_json_set("auto_%d" % diff, st)

    def _auto_interrupt_running(self, diff, reason):
        st = self._auto_state(diff)
        if st.get("status") in (1, 3):
            st["status"] = 2
            st["reason"] = reason
            self._auto_save(diff, st)
            self.send("InterruptAutoDungeon", {"reason": reason, "difficulty": diff})

    def _auto_step(self, diff, st):
        """Clears one dungeon of the sweep; returns the AutoDungeonResult dict or None."""
        did = int(st.get("currentDungeonId", 0) or 0)
        info = GAME.dungeons[diff].get(did)
        if not info:
            return None
        hc = self._hc_state(diff)
        if self._hc_status_map(diff, hc["frontier"]).get(did) != STATUS_READY:
            return None
        exp, money, out = self._hc_clear(diff, hc, did)
        self._hc_save(diff, hc)
        res = {"dungeonId": did, "endTime": int(time.time()), "exp": exp, "money": money,
               "expBonus": 0, "moneyBonus": 0}
        for item in out:
            if item[0] == "item" and "itemInfoId" not in res:
                res["itemInfoId"] = item[1]
                res["itemSize"] = item[2]
            elif item[0] == "card" and "knightInfoId" not in res and "equipmentInfoId" not in res:
                if item[1] == 0:
                    res["knightInfoId"] = item[3]
                else:
                    res["equipmentInfoId"] = item[3]
        nxt = GAME.dungeon_next[diff].get(did)
        st["currentDungeonId"] = nxt or 0
        return res

    def _auto_finalize(self, diff, st, push=True):
        """Processes elapsed sweep steps; when time is up pushes results + interrupt."""
        if st.get("status") not in (1, 3):
            return st
        now = int(time.time())
        while st.get("status") in (1, 3):
            did = int(st.get("currentDungeonId", 0) or 0)
            if not did:
                st["status"] = 2
                st["reason"] = 5
                break
            if st.get("status") == 1 and now < int(st.get("endTime", 0) or 0):
                break
            res = self._auto_step(diff, st)
            if res is None:
                st["status"] = 2
                st["reason"] = 5
                break
            st.setdefault("results", []).append(res)
            if push:
                self.send("AddAutoDungeonResult", {"result": res, "difficulty": diff})
            if not st.get("currentDungeonId"):
                st["status"] = 2
                st["reason"] = 5
                break
            if st.get("status") == 1:
                st["endTime"] = int(st.get("endTime", 0) or 0) + AUTO_STEP_SECONDS
            else:
                # sped up: keep clearing until time reached
                if now >= int(st.get("endTime", now) or now):
                    st["status"] = 2
                    st["reason"] = 1
                    break
        if st.get("status") == 2:
            st["currentDungeonId"] = 0
        self._auto_save(diff, st)
        if push and st.get("status") == 2:
            self.push_all()
            self.send("InterruptAutoDungeon", {"reason": int(st.get("reason", 1)), "difficulty": diff})
        return st

    def on_GetAutoDungeonStatus(self, req):
        # C2S uses 1 = normal / 2 = elite; S2C expects 0 / 1.
        if not self.require_role():
            return
        d = int(req.get("difficulty", 0) or 0)
        diff = max(0, d - 1) if d >= 1 else 0
        st = self._auto_state(diff)
        st = self._auto_finalize(diff, st, push=True)
        status = int(st.get("status", 0) or 0)
        if status == 2:
            status = 2
        self.send("GetAutoDungeonStatus", {"ret": RET_OK, "status": status, "difficulty": diff})

    def on_GetAutoDungeon(self, req):
        if not self.require_role():
            return
        diff = 1 if int(req.get("difficulty", 0) or 0) else 0
        st = self._auto_state(diff)
        if st.get("status") not in (1, 3):
            self.send("GetAutoDungeon", {"ret": RET_OK, "difficulty": diff,
                                         "autoDungeon": {"status": 0, "endTime": 0}})
            return
        st = self._auto_finalize(diff, st, push=True)
        if st.get("status") in (1, 2, 3):
            self.send("GetAutoDungeon", {"ret": RET_OK, "difficulty": diff, "autoDungeon": {
                "status": int(st["status"]), "reason": int(st.get("reason", 0)),
                "currentDungeonId": int(st.get("currentDungeonId", 0) or 0),
                "endTime": int(st.get("endTime", 0) or 0), "result": st.get("results", [])}})
        else:
            self.send("GetAutoDungeon", {"ret": RET_OK, "difficulty": diff,
                                         "autoDungeon": {"status": 0, "endTime": 0}})

    def on_OpenAutoDungeon(self, req):
        r = self.require_role()
        if not r:
            return
        diff = 1 if int(req.get("difficulty", 0) or 0) else 0
        st = self._auto_state(diff)
        st = self._auto_finalize(diff, st, push=True)
        if st.get("status") in (1, 3):
            self.send("OpenAutoDungeon", {"ret": RET_ALREADY, "difficulty": diff})
            return
        hc = self._hc_state(diff)
        statuses = self._hc_status_map(diff, hc["frontier"])
        ready = [did for did, s in statuses.items() if s == STATUS_READY]
        if not ready:
            self.send("OpenAutoDungeon", {"ret": RET_NOT_OPEN, "endTime": 0, "difficulty": diff})
            return
        end = int(time.time()) + AUTO_STEP_SECONDS
        st = {"status": 1, "reason": 0, "currentDungeonId": ready[0], "endTime": end, "results": []}
        self._auto_save(diff, st)
        self.send("OpenAutoDungeon", {"ret": RET_OK, "endTime": end, "difficulty": diff})

    def on_CloseAutoDungeon(self, req):
        if not self.require_role():
            return
        diff = 1 if int(req.get("difficulty", 0) or 0) else 0
        st = self._auto_state(diff)
        if st.get("status") in (1, 2, 3):
            st["status"] = 0
            st["reason"] = 0
            st["results"] = []
            st["currentDungeonId"] = 0
            st["endTime"] = 0
            self._auto_save(diff, st)
        self.send("CloseAutoDungeon", {"ret": RET_OK, "difficulty": diff})

    def on_SpeedAutoDungeon(self, req):
        r = self.require_role()
        if not r:
            return
        diff = 1 if int(req.get("difficulty", 0) or 0) else 0
        st = self._auto_state(diff)
        if st.get("status") != 1:
            self.send("SpeedAutoDungeon", {"ret": RET_BAD_REQUEST, "difficulty": diff})
            return
        remain = max(0, int(st.get("endTime", 0) or 0) - int(time.time()))
        gold = remain // AUTO_STEP_SECONDS + 1
        if not self.store.spend_gold(self.role_id, gold):
            self.send("SpeedAutoDungeon", {"ret": RET_NO_GOLD, "endTime": int(st.get("endTime", 0)), "difficulty": diff})
            return
        st["status"] = 3
        st["endTime"] = int(time.time())
        self._auto_save(diff, st)
        self.send("SpeedAutoDungeon", {"ret": RET_OK, "endTime": int(st["endTime"]), "difficulty": diff})
        self.send_role()
        self._auto_finalize(diff, st, push=True)

    # ==================================================================
    # Fragment dungeon (碎片副本)
    # ==================================================================
    def _frag_state(self):
        st = self._kv_json("frag", {"day": 0, "current_id": 0, "count": 0})
        today = GAME.day_index()
        if st.get("day") != today:
            st = {"day": today, "current_id": 0, "count": FRAG_DAILY_RUNS}
            self._kv_json_set("frag", st)
        return st

    def _frag_save(self, st):
        self._kv_json_set("frag", st)

    def on_GetActivityDungeon(self, req):
        if not self.require_role():
            return
        st = self._frag_state()
        self.send("GetActivityDungeon", {"ret": RET_OK, "id": int(st["current_id"]), "count": int(st["count"])})

    def on_GetResetActivityDungeonPrice(self, req):
        if not self.require_role():
            return
        self.send("GetResetActivityDungeonPrice", {"ret": RET_OK, "gold": FRAG_RESET_GOLD})

    def on_ResetActivityDungeon(self, req):
        if not self.require_role():
            return
        st = self._frag_state()
        if int(st["count"]) <= 0:
            self.send("ResetActivityDungeon", {"ret": RET_ACT_MAX_RESET})
            return
        if not self.store.spend_gold(self.role_id, FRAG_RESET_GOLD):
            self.send("ResetActivityDungeon", {"ret": RET_NO_GOLD})
            return
        st["count"] = int(st["count"]) - 1
        st["current_id"] = 0
        self._frag_save(st)
        self.send("ResetActivityDungeon", {"ret": RET_OK})
        self.send_role()

    def _activity_allowed(self, st, info):
        cur = int(st.get("current_id", 0))
        if cur == 0:
            return int(info.get("child_id", 0) or 0) == 1
        return int(info.get("id", 0)) == cur

    def on_ExecuteActivityDungeon(self, req):
        r = self.require_role()
        if not r:
            return
        did = int(req.get("id", 0) or 0)
        info = GAME.frag_info.get(did)
        if not info:
            self.send("ExecuteActivityDungeon", {"ret": RET_BAD_REQUEST, "id": did})
            return
        st = self._frag_state()
        if not self._activity_allowed(st, info):
            self.send("ExecuteActivityDungeon", {"ret": RET_BAD_REQUEST, "id": did})
            return
        if r["level"] < int(info.get("open_level", 1) or 1):
            self.send("ExecuteActivityDungeon", {"ret": RET_LEVEL, "id": did})
            return
        win, own_role, own_knights, opp_role, opp_knights = self._battle_fields(
            r, int(info.get("complete_val", 0) or 0))
        resp = {"ret": RET_OK, "id": did, "isComplete": bool(win), "money": 0, "equipMoney": 0,
                "own": own_role, "opponent": opp_role,
                "ownKnight": own_knights, "opponentKnight": opp_knights}
        if win:
            nxt = GAME.frag_next.get(did)
            st["current_id"] = nxt if nxt else -1
            self._frag_save(st)
            money = int(info.get("money", 0) or 0)
            if money:
                rewards.grant_silver(self.store, self.role_id, money)
            resp["money"] = money
            out = []
            for key in ("drop_1", "drop_2", "drop_3", "drop_4"):
                did = int(info.get(key, 0) or 0)
                if not did:
                    continue
                if key != "drop_1" and random.random() > 0.35:
                    continue
                if int(info.get("gua_val", 0) or 0) and key != "drop_1":
                    pass
                got = rewards.grant_drop(self.store, self.role_id, did)
                out.extend(got)
                if key not in ("drop_1", "drop_3") and got:
                    break
            self._push_drop_payload(out, resp, size_key="itemSize")
            self._grant_result(out, resp)
            self.push_all()
        else:
            self.push_all()
        self.send("ExecuteActivityDungeon", resp)
        log.info("role %s fragment dungeon %s win=%s cur=%s", self.role_id, did, win, st.get("current_id"))

    # ==================================================================
    # Festival dungeon (节日副本)
    # ==================================================================
    def _fest_window(self):
        now = int(time.time())
        try:
            start = int(self.cfg.get("festival_start", 0) or 0)
            end = int(self.cfg.get("festival_end", 0) or 0)
        except Exception:
            start, end = 0, 0
        if not start and not end:
            # always open by default
            start = now - 86400
            end = now + 365 * 86400
        return start, end

    def _fest_state(self):
        st = self._kv_json("fest", {"day": 0, "current_id": 0, "count": 0})
        today = GAME.day_index()
        if st.get("day") != today:
            st = {"day": today, "current_id": 0, "count": FEST_DAILY_RUNS}
            self._kv_json_set("fest", st)
        return st

    def _fest_save(self, st):
        self._kv_json_set("fest", st)

    def on_CheckFestivalStatus(self, req):
        start, end = self._fest_window()
        self.send("CheckFestivalStatus", {"ret": RET_OK, "startTime": start, "closeTime": end})

    def on_GetFestivalDungeon(self, req):
        if not self.require_role():
            return
        st = self._fest_state()
        start, end = self._fest_window()
        self.send("GetFestivalDungeon", {"ret": RET_OK, "festivalDungeonInfoId": int(st["current_id"]),
                                         "duration": max(0, end - int(time.time())),
                                         "remainCount": int(st["count"])})

    def on_ExecuteFestivalDungeon(self, req):
        r = self.require_role()
        if not r:
            return
        did = int(req.get("festivalDungeonInfoId", 0) or 0)
        info = GAME.fest_info.get(did)
        if not info:
            self.send("ExecuteFestivalDungeon", {"ret": RET_BAD_REQUEST, "festivalDungeonInfoId": did})
            return
        st = self._fest_state()
        if not self._activity_allowed(st, info):
            self.send("ExecuteFestivalDungeon", {"ret": RET_BAD_REQUEST, "festivalDungeonInfoId": did})
            return
        start, end = self._fest_window()
        now = int(time.time())
        if not (start <= now < end):
            self.send("ExecuteFestivalDungeon", {"ret": RET_NOT_OPEN, "festivalDungeonInfoId": did})
            return
        if int(st["count"]) <= 0:
            self.send("ExecuteFestivalDungeon", {"ret": RET_ATTEMPTS, "festivalDungeonInfoId": did})
            return
        if r["level"] < int(info.get("open_level", 1) or 1):
            self.send("ExecuteFestivalDungeon", {"ret": RET_LEVEL, "festivalDungeonInfoId": did})
            return
        win, own_role, own_knights, opp_role, opp_knights = self._battle_fields(
            r, int(info.get("complete_val", 0) or 0))
        resp = {"ret": RET_OK, "festivalDungeonInfoId": did, "isComplete": bool(win), "money": 0,
                "equipMoney": 0, "own": own_role, "opponent": opp_role,
                "ownKnight": own_knights, "opponentKnight": opp_knights}
        if win:
            nxt = GAME.fest_next.get(did)
            if nxt:
                st["current_id"] = nxt
            else:
                # map finished: reopen other maps and count one run
                st["current_id"] = 0
                st["count"] = max(0, int(st["count"]) - 1)
            self._fest_save(st)
            money = int(info.get("money", 0) or 0)
            if money:
                rewards.grant_silver(self.store, self.role_id, money)
            resp["money"] = money
            did = int(info.get("drop_1", 0) or 0)
            if did and did in GAME.drops and random.random() <= 0.8:
                out = rewards.grant_drop(self.store, self.role_id, did)
                self._push_drop_payload(out, resp, size_key="itemSize")
            self.push_all()
        else:
            self.push_all()
        self.send("ExecuteFestivalDungeon", resp)
        log.info("role %s festival dungeon %s win=%s cur=%s", self.role_id, did, win, st.get("current_id"))
