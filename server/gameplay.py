# -*- coding: utf-8 -*-
"""Gameplay handlers mixed into game.Session (tasks, battles, arenas, dungeons...)."""
import logging
import random
import time

from mjdata import GAME
import combat
import msgs
import rewards

log = logging.getLogger("mj.gameplay")

RET_OK = 0
RET_ERROR = 1
RET_NO_PHYSICAL = 10003
RET_NO_ENERGY = 10004
RET_NO_GOLD = 10005
RET_NO_SILVER = 10006
RET_NO_TARGET = 10008
RET_LEVEL = 10012
RET_BAD_REQUEST = 10026
RET_CARD_MAX = 10151

MAX_TASK_DIFFICULTY = 5


class GameplayMixin(object):
    # =====================================================================
    # shared helpers
    # =====================================================================
    def push_all(self):
        """Pushes full role / card / item state (GetRole/GetCard/GetItem)."""
        self.send_role()
        self.send_cards()
        self.send_items()

    def _grant_result(self, out, resp):
        """Fills S2C card/itemId references from a rewards.grant_* output list."""
        for item in out:
            kind = item[0]
            if kind == "card":
                _, ckind, cid, _xml_id = item[:4]
                if resp.get("card") is None:
                    resp["card"] = {"id": cid, "type": ckind}
            elif kind == "item":
                _, iid, _cnt, inst = (item + (0, 0, 0))[:4]
                if not resp.get("itemId") and inst:
                    # itemId must be an item *instance* id
                    resp["itemId"] = inst
        return resp

    # =====================================================================
    # tasks (任务 / 闯荡江湖)
    # =====================================================================
    def _task_rows(self, r):
        out = []
        for d in self.store.get_done_tasks(r["id"]):
            out.append({"id": d["task_id"], "difficulty": d["difficulty"], "progress": d["progress"]})
        cur = r.get("cur_task_id") or 0
        if cur and cur in GAME.tasks:
            out.append({"id": cur, "difficulty": r.get("cur_task_difficulty") or 1,
                        "progress": r.get("cur_task_progress") or 0})
        return out

    def on_TaskList(self, req):
        r = self.require_role()
        if not r:
            return
        self.send("TaskList", {"tasks": self._task_rows(r)})

    def on_ExecuteTask(self, req):
        r = self.require_role()
        if not r:
            return
        tid = int(req.get("id", 0) or 0)
        cur = int(r.get("cur_task_id") or 0)
        cfg = GAME.tasks.get(tid)
        if cfg is None or tid != cur:
            self.send("ExecuteTask", {"ret": RET_BAD_REQUEST, "id": tid})
            return
        diff = int(r.get("cur_task_difficulty") or 1)
        prog = int(r.get("cur_task_progress") or 0)
        ctype = int(cfg.get("complete_type", 1) or 1)
        cval = max(1, int(cfg.get("complete_val", 1) or 1))
        cost = GAME.task_cost_energy(tid, diff)
        if r["energy"] < cost:
            self.send("ExecuteTask", {"ret": RET_NO_ENERGY, "id": tid})
            return

        is_fight = (ctype == 2)
        own_role, own_knights, own_atk, own_def = combat.own_battle_side(self.store, r)
        opp_role = None
        opp_knights = []
        win = True
        if is_fight:
            opp_role, opp_knights, opp_atk, opp_def = combat.monster_battle_side(
                cval, diff, 0.12 * max(0, diff - 1))
            win = combat.decide_win(own_atk, own_def, opp_atk, opp_def, diff)
            if cval == 1001:
                win = True  # first boss of the tutorial chain
            new_prog = 100 if win else 0
        else:
            step = max(1, int(100 // cval))
            new_prog = min(100, prog + step)
        completed = (new_prog >= 100)

        # consume energy
        self.store.add_energy(r["id"], -cost)

        out = []
        exp_gain = 0
        money_gain = 0
        exp_total = GAME.task_award_exp(tid, diff)
        money_total = int(cfg.get("award_val_2", 0) or 0)
        if is_fight:
            if win:
                exp_gain, money_gain = exp_total, money_total
        else:
            # cumulative: every step pays its share so the sum equals the displayed reward
            exp_gain = max(0, exp_total * new_prog // 100 - exp_total * prog // 100)
            money_gain = max(0, money_total * new_prog // 100 - money_total * prog // 100)

        if exp_gain:
            rewards.add_role_exp(self.store, r["id"], exp_gain)
            out.append(("exp", exp_gain))
        if money_gain:
            rewards.grant_silver(self.store, r["id"], money_gain)
            out.append(("silver", money_gain))

        # New-player tutorial: guide step 9 waits for the level-up popup
        # (clickLevUPClose) right after the very first task, and steps 14+ need
        # the second knight slot unlocked at level 2.  The task table only pays
        # 3 exp for 101011 while level 1 needs 10, so top up the exp on the
        # first tutorial task completion (only while the guide is still active).
        if (completed and tid == 101011 and diff == 1 and not self.cfg.get("skip_tutorial", True)
                and int(r.get("guide_info_id") or 0) < 10):
            cur = self.store.get_role(r["id"])
            if cur and cur["level"] == 1:
                need = int(GAME.role_level(cur["level"]).get("max_exp", 0) or 0)
                bonus = need - int(cur["exp"] or 0)
                if bonus > 0:
                    rewards.add_role_exp(self.store, r["id"], bonus)
                    exp_gain += bonus
                    out.append(("exp", bonus))

        if completed:
            # award_type_3 / award_val_3 -> drop id (item/chest/silver...)
            if int(cfg.get("award_type_3", 0) or 0) == 3 and int(cfg.get("award_val_3", 0) or 0):
                out.extend(rewards.grant_drop(self.store, r["id"], int(cfg["award_val_3"])))
            elif int(cfg.get("award_type_3", 0) or 0) == 3 and cfg.get("award_val_3"):
                out.extend(rewards.grant_drop(self.store, r["id"], int(cfg["award_val_3"])))
            stype = int(cfg.get("special_award_type", 0) or 0)
            sval = int(cfg.get("special_award_val", 0) or 0)
            if stype == 3 and sval:
                out.extend(rewards.grant_drop(self.store, r["id"], sval))
            elif stype == 4 and sval:
                rewards.grant_gold(self.store, r["id"], sval)
                out.append(("gold", sval))

        # ---- progression ----
        add_task = None
        if completed:
            nxt = GAME.task_next_id(tid)
            if GAME.task_is_chapter_last(tid):
                ch_id = cfg.get("chapter_id", 0)
                if diff >= MAX_TASK_DIFFICULTY and nxt:
                    self.store.add_done_task(r["id"], tid, MAX_TASK_DIFFICULTY, 100)
                    self.store.set_cur_task(r["id"], nxt, 1, 0)
                    add_task = {"id": nxt, "difficulty": 1, "progress": 0}
                elif diff >= MAX_TASK_DIFFICULTY and not nxt:
                    # end of the whole chain
                    self.store.add_done_task(r["id"], tid, MAX_TASK_DIFFICULTY, 100)
                    self.store.set_cur_task(r["id"], 0, 0, 0)
                else:
                    # replay the chapter at the next difficulty
                    nd = min(MAX_TASK_DIFFICULTY, diff + 1)
                    first = GAME.chapter_first.get(ch_id, tid)
                    self.store.set_cur_task(r["id"], first, nd, 0)
                    add_task = {"id": first, "difficulty": nd, "progress": 0}
            elif nxt:
                self.store.set_cur_task(r["id"], nxt, diff, 0)
                add_task = {"id": nxt, "difficulty": diff, "progress": 0}
            else:
                self.store.set_cur_task(r["id"], 0, 0, 0)
        else:
            self.store.set_cur_task(r["id"], tid, diff, new_prog)

        resp = {"ret": RET_OK, "id": tid, "progress": new_prog, "completeType": ctype,
                "exp": exp_gain, "money": money_gain,
                "additionalExp": 0, "additionalMoney": 0, "equipExp": 0, "equipMoney": 0,
                "dropGold": 0, "dropMoney": 0}
        self._grant_result(out, resp)
        if is_fight:
            resp["own"] = own_role
            resp["opponent"] = opp_role
            resp["ownKnight"] = own_knights
            resp["opponentKnight"] = opp_knights

        # push fresh data before the response so the client can resolve card/item refs
        self.push_all()
        if add_task is not None:
            self.send("AddTask", {"task": [add_task]})
        self.send("ExecuteTask", resp)
        log.info("role %s execute task %s d%s -> progress %s win=%s add=%s rewards=%s",
                 self.role_id, tid, diff, new_prog, win, add_task, out)
